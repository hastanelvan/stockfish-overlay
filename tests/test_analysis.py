import unittest

import chess
import chess.engine

from analysis import Evaluation, Iteration, Snapshot
from engine import resource_options
from positions import legal_move, parse_fen, validate_position


class EvaluationTests(unittest.TestCase):
    def test_bishop_disambiguation_does_not_become_coordinate_input(self):
        board = parse_fen('8/7k/8/4B3/8/8/K7/1N2B3 w - - 0 1')
        self.assertEqual(legal_move(board, 'B1c3').uci(), 'e1c3')
        self.assertEqual(legal_move(board, 'b1c3').uci(), 'b1c3')
        castling = parse_fen('r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1')
        self.assertEqual(legal_move(castling, 'O-O'), legal_move(castling, 'e1g1'))
        for move in ('e1h1', 'e1a1', '0000', '--', 'Ra3#'):
            with self.subTest(move=move), self.assertRaises(ValueError):
                legal_move(castling, move)

    def test_inconsistent_move_stack_rejected_before_analysis(self):
        for move in ('e2e5', '0000'):
            board = chess.Board()
            board.push(chess.Move.from_uci(move))
            self.assertTrue(board.is_valid())
            with self.assertRaises(ValueError):
                validate_position(board)
        board = chess.Board()
        board.push_san('e4')
        board.fullmove_number = 10
        with self.assertRaises(ValueError):
            validate_position(board)

    def test_rank_one_bound_cannot_be_replaced_by_exact_lower_score(self):
        board = chess.Board()
        iteration = Iteration(board, 3)
        for rank, move, cp in ((1, 'e4', 90), (2, 'd4', 10), (3, 'Nf3', 1)):
            iteration.add(dict(depth=3, multipv=rank, pv=[board.parse_san(move)],
                               lowerbound=rank == 1, score=chess.engine.PovScore(chess.engine.Cp(cp), True)))
        snapshot = iteration.snapshot(board.parse_san('e4'), 3)
        self.assertEqual([line.san for line in snapshot.lines], ['e4', 'd4', 'Nf3'])
        self.assertIsNone(snapshot.evaluation)
        self.assertEqual(snapshot.lines[1].evaluation.cp, 10)

    def test_unknown_score_preserves_its_slot_without_disabling_exact_comparisons(self):
        initial = chess.Board('7k/8/8/8/8/8/RP6/K7 w - - 149 80')
        for board, draw, better, unknown, label in (
            (initial, 'Ra3', 'b3', 'b4', '+2.5'),
            (initial.mirror(), 'Ra6', 'b6', 'b5', '-2.5'),
        ):
            for slot in range(3):
                for bound in ('upperbound', 'lowerbound', None):
                    with self.subTest(turn=board.turn, slot=slot, bound=bound):
                        iteration = Iteration(board, 3)
                        choices = [(draw, 500), (better, 250)]
                        choices.insert(slot, (unknown, 150))
                        for rank, (san, cp) in enumerate(choices, 1):
                            row = dict(depth=4, multipv=rank, pv=[board.parse_san(san)])
                            if san != unknown or bound:
                                row['score'] = chess.engine.PovScore(chess.engine.Cp(cp), board.turn)
                            if san == unknown and bound:
                                row[bound] = True
                            iteration.add(row)
                        selected = board.parse_san(draw)
                        iteration.finish(selected)
                        snapshot = iteration.snapshot(selected, 3)
                        expected = [(better, label), (draw, '0.0')]
                        expected.insert(slot, (unknown, None))
                        self.assertEqual(
                            [
                                (line.san, line.evaluation.text if line.evaluation else None)
                                for line in snapshot.lines
                            ],
                            expected,
                        )
                        self.assertEqual(snapshot.recommended.san, draw)
                        self.assertEqual(snapshot.recommended.evaluation.cp, 0)
                        self.assertIs(snapshot.evaluation, snapshot.lines[0].evaluation)
                        self.assertEqual({line.depth for line in snapshot.lines}, {4})

    def test_mate_zero_cannot_declare_a_result_at_a_playable_root(self):
        for board in (chess.Board(), chess.Board().mirror()):
            move = next(iter(board.legal_moves))
            for reported in (chess.engine.Mate(0), chess.engine.MateGiven):
                with self.subTest(turn=board.turn, reported=reported):
                    iteration = Iteration(board, 1)
                    score = chess.engine.PovScore(reported, board.turn)
                    iteration.add(dict(depth=4, pv=[move], score=score))
                    self.assertIsNone(iteration.scores()[move])
                    self.assertFalse(iteration.complete)
                    snapshot = iteration.snapshot(move, 1)
                    self.assertIsNone(snapshot.outcome)
                    self.assertIsNone(snapshot.evaluation)
                    self.assertEqual(snapshot.lines[0].uci, move.uci())

    def test_pv_stops_on_an_automatic_draw(self):
        board = parse_fen('7k/8/8/8/8/8/R7/K7 w - - 149 80')
        iteration = Iteration(board, 1)
        first = board.parse_san('Ra3')
        iteration.add(dict(pv=[first, chess.Move.from_uci('h8g7')]))
        self.assertEqual(iteration.snapshot(first, 1).lines[0].pv, ('Ra3',))
        board = chess.Board()
        for san in ('Nf3', 'Nf6', 'Ng1', 'Ng8') * 3 + ('Nf3', 'Nf6', 'Ng1'):
            board.push_san(san)
        iteration = Iteration(board, 1)
        first = board.parse_san('Ng8')
        iteration.add(dict(pv=[first, chess.Move.from_uci('e2e4')]))
        self.assertEqual(iteration.snapshot(first, 1).lines[0].pv, ('Ng8',))

    def test_terminal_board_overrides_an_unexpected_pv(self):
        board = parse_fen('7k/8/8/8/8/8/R7/K7 w - - 150 80')
        iteration = Iteration(board, 1)
        first = board.parse_san('Ra3')
        iteration.add(dict(pv=[first]))
        result = iteration.snapshot(first, 1)
        self.assertEqual(result, Snapshot.terminal(board))
        self.assertFalse(result.lines)

    def test_white_perspective_for_both_turns(self):
        for pov, score, label in (
            (False, chess.engine.Cp(20), '-0.2'),
            (True, chess.engine.Cp(140), '+1.4'),
            (False, chess.engine.Cp(-3), '+0.03'),
            (True, chess.engine.Cp(0), '0.0'),
            (True, chess.engine.Mate(3), 'M3'),
            (False, chess.engine.Mate(5), '-M5'),
            (True, chess.engine.Mate(0), '0-1'),
            (True, chess.engine.MateGiven, '1-0'),
        ):
            with self.subTest(label=label):
                result = Evaluation.from_score(chess.engine.PovScore(score, pov))
                self.assertEqual(result.text, label)

    def test_scale_is_symmetric_monotone_and_bounded(self):
        values = [Evaluation(cp=cp).white_fraction for cp in (-32000, -200, 0, 200, 32000)]
        self.assertEqual(values, sorted(set(values)))
        self.assertGreater(values[0], 0)
        self.assertLess(values[-1], 1)
        self.assertAlmostEqual(values[1] + values[-2], 1)
        self.assertEqual(values[2], 0.5)
        self.assertEqual(Evaluation(mate=3).white_fraction, 1)
        self.assertEqual(Evaluation(mate=-3).white_fraction, 0)
        for fields in ({}, {'cp': 0, 'mate': 1}, {'result': '*'}):
            with self.assertRaises(ValueError):
                Evaluation(**fields)

    def test_terminal_outcomes_and_claimable_draw(self):
        for fen, outcome, fraction in (
            ('7k/6Q1/6K1/8/8/8/8/8 b - - 0 1', '1-0', 1),
            ('7k/5Q2/6K1/8/8/8/8/8 b - - 0 1', '1/2-1/2', 0.5),
            ('7k/8/8/8/8/8/8/K7 w - - 0 1', '1/2-1/2', 0.5),
            ('8/8/8/8/8/1k6/1q6/K7 w - - 0 1', '0-1', 0),
            ('7k/8/8/8/8/8/R7/K7 w - - 150 79', '1/2-1/2', 0.5),
        ):
            with self.subTest(fen=fen):
                board = parse_fen(fen)
                snapshot = Snapshot.terminal(board)
                self.assertEqual(snapshot.evaluation.text, outcome)
                self.assertEqual(snapshot.evaluation.white_fraction, fraction)
                self.assertEqual(snapshot.lines, ())
                with self.assertRaises(ValueError):
                    legal_move(board, 'a2b2')
        board = chess.Board()
        for cycle in range(4):
            for san in ('Nf3', 'Nf6', 'Ng1', 'Ng8'):
                board.push(legal_move(board, san))
            if cycle == 1:
                self.assertTrue(board.can_claim_draw())
                self.assertIsNone(Snapshot.terminal(board))
        self.assertEqual(Snapshot.terminal(board).outcome.termination, chess.Termination.FIVEFOLD_REPETITION)

    def test_rank_is_side_relative_independent_of_training_choice(self):
        board = chess.Board()
        # Keep a real White mate in one as the unranked training choice.
        for san in ('e4', 'f6', 'd4'):
            board.push_san(san)
        iteration = Iteration(board, 4)
        for rank, move, score in (
            (1, 'e5', chess.engine.Cp(20)),
            (2, 'd5', chess.engine.Cp(-20)),
            (3, 'c5', chess.engine.Mate(-4)),
            (4, 'g5', chess.engine.Mate(1)),
        ):
            iteration.add(dict(multipv=rank, depth=9, pv=[board.parse_san(move)],
                               score=chess.engine.PovScore(score, chess.WHITE)))
        self.assertEqual(board.variation_san([board.parse_san('g5'), chess.Move.from_uci('d1h5')]),
                         '2...g5 3. Qh5#')
        snapshot = iteration.snapshot(board.parse_san('g5'), 3)
        self.assertEqual([line.san for line in snapshot.lines], ['c5', 'd5', 'e5'])
        self.assertEqual(snapshot.recommended.san, 'g5')
        self.assertEqual(snapshot.evaluation.text, '-M4')
        self.assertEqual(snapshot.recommended.evaluation.text, 'M1')
        self.assertEqual(snapshot.fen, board.fen())

    def test_mover_mate_in_one_must_be_checkmate_before_a_sweep_is_complete(self):
        example = chess.Board('7k/8/5KQ1/8/8/8/8/8 w - - 0 50')
        for original, san in ((chess.Board(), 'e4'), (example, 'Qg8+'), (example, 'Qg7#')):
            chosen = original.parse_san(san)
            for flip, same_pov in ((False, True), (True, True), (False, False), (True, False)):
                with self.subTest(san=san, flip=flip, same_pov=same_pov):
                    board = original.mirror() if flip else original
                    move = chess.Move(chess.square_mirror(chosen.from_square),
                                      chess.square_mirror(chosen.to_square)) if flip else chosen
                    self.assertTrue(board.is_legal(move))
                    score = chess.engine.PovScore(chess.engine.Mate(1 if same_pov else -1),
                                                  board.turn if same_pov else not board.turn)
                    iteration = Iteration(board, 1)
                    iteration.add(dict(depth=11, multipv=1, pv=[move], score=score))
                    result = iteration.snapshot(move, 1)
                    if san.endswith('#'):
                        self.assertTrue(iteration.complete)
                        self.assertEqual(result.evaluation.text, '-M1' if flip else 'M1')
                    else:
                        self.assertFalse(iteration.complete)
                        self.assertIsNone(iteration.scores()[move])
                        self.assertIsNone(result.evaluation)
                        self.assertIsNone(result.recommended.evaluation)

    def test_immediate_mating_reply_must_agree_with_its_score_in_both_orientations(self):
        original = chess.Board()
        original.push_san('f3')
        original.push_san('e5')
        for mirrored in (False, True):
            board = original.mirror() if mirrored else original
            first, mate, quiet = map(chess.Move.from_uci, (
                ('g7g5', 'd1h5', 'g1f3') if mirrored else ('g2g4', 'd8h4', 'g8f6')
            ))
            start = board.fen()
            for second in (mate, quiet):
                for reported in (chess.engine.Cp(140), chess.engine.Mate(-2), chess.engine.Mate(-1)):
                    for perspective in (chess.WHITE, chess.BLACK):
                        with self.subTest(reply=second, reported=reported, perspective=perspective):
                            score = chess.engine.PovScore(
                                reported if perspective == board.turn else -reported, perspective
                            )
                            iteration = Iteration(board, 1)
                            iteration.add(dict(depth=8, multipv=1, pv=[first, second], score=score))
                            answer = iteration.snapshot(first, 1)
                            valid = (second == mate) == (reported.mate() == -1)
                            self.assertEqual(bool(iteration.complete), valid)
                            self.assertEqual(iteration.scores()[first], score if valid else None)
                            self.assertEqual(answer.evaluation, Evaluation.from_score(score) if valid else None)
                            self.assertIs(answer.evaluation, answer.recommended.evaluation)
                            self.assertEqual(answer.recommended.pv[-1].endswith('#'), second == mate)
                            self.assertEqual(board.fen(), start)

    def test_missing_or_illegal_reply_can_only_report_a_real_mate_in_one(self):
        for prefix, san, valid in (('', 'e4', False), ('e4', 'Nc6', False), ('e4 f6 d4', 'g5', True)):
            board = chess.Board()
            for token in prefix.split():
                board.push_san(token)
            move = board.parse_san(san)
            for tail in ([], [chess.Move.null()], [move]):
                with self.subTest(san=san, tail=tail):
                    score = chess.engine.PovScore(chess.engine.Mate(-1), board.turn)
                    iteration = Iteration(board, 1)
                    iteration.add(dict(depth=4, pv=[move, *tail], score=score))
                    answer = iteration.snapshot(move, 1)
                    self.assertEqual(bool(iteration.complete), valid)
                    self.assertEqual(answer.evaluation, Evaluation.from_score(score) if valid else None)
                    self.assertEqual(answer.lines[0].pv, (san,))

    def test_bad_mating_reply_cannot_replace_the_last_coherent_iteration(self):
        board = chess.Board()
        board.push_san('f3')
        board.push_san('e5')
        move, reply = map(chess.Move.from_uci, ('g2g4', 'd8h4'))
        iteration = Iteration(board, 1)
        for depth, reported in ((7, chess.engine.Mate(-1)), (8, chess.engine.Cp(140))):
            iteration.add(dict(depth=depth, pv=[move, reply],
                               score=chess.engine.PovScore(reported, chess.WHITE)))
        self.assertIsNone(iteration.scores()[move])
        iteration.finish(move)
        answer = iteration.snapshot(move, 1)
        self.assertEqual(answer.evaluation.text, '-M1')
        self.assertEqual(answer.lines[0].depth, 7)
        self.assertEqual(answer.lines[0].pv, ('g4', 'Qh4#'))

    def test_missing_scores_and_bad_or_duplicate_lines(self):
        board = chess.Board()
        iteration = Iteration(board, 3)
        e4 = board.parse_san('e4')
        d4 = board.parse_san('d4')
        iteration.add({})
        iteration.add(dict(multipv=4, depth=22, pv=[d4]))
        iteration.add(dict(pv=[chess.Move.null()]))
        iteration.add(dict(depth=9, pv=[e4, chess.Move.from_uci('e7e5'), chess.Move.null()],
                           lowerbound=True, score=chess.engine.PovScore(chess.engine.Cp(70), True)))
        iteration.add(dict(depth=8, pv=[d4]))
        iteration.add(dict(depth=9, multipv=2, pv=[e4]))
        result = iteration.snapshot(e4, 3)
        self.assertIsNone(result.evaluation)
        self.assertEqual(len(result.lines), 1)
        self.assertEqual(result.lines[0].pv, ('e4', 'e5'))
        self.assertEqual(board.fen(), chess.STARTING_FEN)
        with self.assertRaises(ValueError):
            iteration.snapshot(chess.Move.null(), 1)
        self.assertIsNone(Iteration(board, 3).snapshot(e4, 3).evaluation)

    def test_stockfish_incomplete_sweep_retains_last_coherent_depth(self):
        board = chess.Board()
        iteration = Iteration(board, 3)
        for rank, san in enumerate(('e4', 'd4', 'Nf3'), 1):
            iteration.add(dict(multipv=rank, depth=13, pv=[board.parse_san(san)],
                               score=chess.engine.PovScore(chess.engine.Cp(30-rank), True)))
        choice = board.parse_san('d4')
        iteration.add(dict(depth=14, pv=[choice], upperbound=True,
                           score=chess.engine.PovScore(chess.engine.Cp(6), True)))
        iteration.add(dict(depth=13, multipv=2, pv=[choice]))
        iteration.finish(choice)
        result = iteration.snapshot(choice, 3)
        self.assertEqual([line.depth for line in result.lines], [13, 13, 13])
        self.assertEqual(result.recommended.evaluation.cp, 28)

    def test_broken_first_row_breaks_the_sweep_but_telemetry_does_not(self):
        board = chess.Board()
        old = ('e4', 'd4', 'c4')
        new = ('b3', 'Nf3', 'g3')

        def row(rank, san):
            score = chess.engine.PovScore(chess.engine.Cp(100 - rank), True)
            return dict(depth=10, multipv=rank, pv=[board.parse_san(san)], score=score)

        for pv in (None, [], [chess.Move.from_uci('e2e5')], [chess.Move.null()]):
            with self.subTest(pv=pv):
                iteration = Iteration(board, 3)
                for rank, san in enumerate(old, 1):
                    iteration.add(row(rank, san))
                broken = row(1, new[0])
                if pv is None:
                    broken.pop('pv')
                else:
                    broken['pv'] = pv
                iteration.add(broken)
                for rank, san in enumerate(new[1:], 2):
                    iteration.add(row(rank, san))
                best = board.parse_san('e4')
                iteration.finish(best)
                self.assertEqual(tuple(line.san for line in iteration.snapshot(best, 3).lines), old)
                for rank, san in enumerate(new, 1):
                    iteration.add(row(rank, san))
                    iteration.add(dict(depth=11, nodes=3000, currmove=board.parse_san('e4')))
                self.assertEqual(tuple(line.san for line in iteration.snapshot(best, 3).lines), new)

    def test_proven_mate_overrules_missing_or_bound_only_rows_for_both_sides(self):
        original = chess.Board('7k/8/5KQ1/8/8/8/8/8 w - - 0 50')
        for board, best, other, score in (
            (original, 'Qg7#', 'Qf5', 'M1'), (original.mirror(), 'Qg2#', 'Qf4', '-M1')
        ):
            for count in (1, 3):
                for include in (True, False):
                    with self.subTest(score=score, count=count, include=include):
                        iteration = Iteration(board, count)
                        move = board.parse_san(best)
                        iteration.add(dict(multipv=1, pv=[board.parse_san(other)], lowerbound=True))
                        if include:
                            iteration.add(dict(multipv=2, pv=[move]))
                        iteration.finish(move)
                        snapshot = iteration.snapshot(move, count)
                        self.assertEqual(snapshot.evaluation.text, score)
                        self.assertEqual(snapshot.recommended, snapshot.lines[0])
                        self.assertEqual(snapshot.lines[0].san, best)
                        self.assertEqual(snapshot.lines[0].pv, (best,))
                        self.assertLessEqual(len(snapshot.lines), count)

    def test_resource_caps(self):
        class TestEngine:
            options = {
                'Threads': chess.engine.Option('Threads', 'spin', 1, 1, 32, None),
                'Hash': chess.engine.Option('Hash', 'spin', 16, 8, 1024, None),
            }
        self.assertEqual(resource_options(TestEngine, 2, 64), {'Threads': 2, 'Hash': 64})
        for threads, memory in ((0, 8), (17, 128), (1, 4), (2, 513)):
            with self.assertRaises(ValueError):
                resource_options(TestEngine, threads, memory)

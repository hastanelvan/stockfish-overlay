"""Independent-review reproductions for irreversible moves, hidden state and forced outcomes."""

import random
import tempfile
import unittest
from itertools import combinations, permutations
from pathlib import Path

import chess
import chess.engine

from analysis import Iteration, Snapshot
from game_history import GameHistory
from notation import export_pgn, parse_history, parse_pgn
from positions import legal_move, parse_fen, possible_pawn_origins, validate_position, validate_transition
from study import Study


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.history = GameHistory()

    def record(self, board, *moves):
        for san in moves:
            board.push_san(san)
        self.history.record(board, len(moves), self.folder)
        self.history.save()

    def reopen(self):
        return parse_history(self.history.path.read_text(encoding='utf-8'))

    def test_fivefold_and_reread_start_separate_records(self):
        board = chess.Board()
        for _ in range(4):
            self.record(board, 'Nf3', 'Nf6')
            self.record(board, 'Ng1', 'Ng8')
            board = chess.Board(board.fen())
        self.record(chess.Board(), 'd4')
        original, other = self.reopen()
        self.assertTrue(original.end().board().is_fivefold_repetition())
        self.assertEqual(original.headers['Result'], '1/2-1/2')
        self.assertEqual(list(other.mainline_moves()), [chess.Move.from_uci('d2d4')])

    def test_reread_at_149_cannot_append_two_moves_across_a_forced_draw(self):
        board = chess.Board('7k/8/8/8/8/8/R7/K7 w - - 148 80')
        self.record(board, 'Ra3')
        reread = chess.Board(board.fen())
        reread.halfmove_clock = 0
        reread.fullmove_number = 1
        self.record(reread, 'Kg7', 'Ra4')
        original, other = self.reopen()
        self.assertEqual(original.end().board().fen(), board.fen())
        self.assertEqual(other.end().board().fen(), reread.fen())

    def test_count_draw_on_last_move_and_preserve_literal_target(self):
        board = chess.Board('7k/8/8/8/8/8/R7/K7 w - - 148 80')
        self.record(board, 'Ra3')
        reread = chess.Board(board.fen())
        reread.halfmove_clock = 0
        self.record(reread, 'Kg7')
        board = chess.Board()
        board.push_san('e4')
        literal = board.fen(en_passant='fen')
        self.record(board, 'c5')
        original, other = self.reopen()
        self.assertEqual(original.headers['Result'], '1/2-1/2')
        self.assertEqual(other.headers['FEN'], literal)

    def test_broken_observation_cannot_overwrite_the_last_good_record(self):
        board = chess.Board()
        self.record(board, 'e4')
        original = self.history.text
        for count in (0, -1, 2):
            with self.subTest(count=count), self.assertRaises(ValueError):
                self.history.record(board, count, self.folder)
        self.assertFalse(self.history.unsaved)
        self.assertEqual(self.history.text, original)

    def test_detached_tail_cannot_hide_an_invalid_prefix(self):
        board = chess.Board()
        for san in ('Nf3', 'Nf6', 'Ng1', 'Ng8') * 4:
            board.push_san(san)
        board.push_san('e4')
        with self.assertRaises(ValueError):
            self.history.record(board, 1, self.folder)
        self.assertIsNone(self.history.path)
        self.assertEqual(self.history.text, '')
        self.assertFalse(self.history.unsaved)


class BoundaryTests(unittest.TestCase):
    def test_adjacent_navigation_agrees_with_replay_without_changing_either_stack(self):
        rng = random.Random(5873)
        positions = [chess.Board()]
        for _ in range(88):
            following = positions[-1].copy()
            if following.is_game_over():
                break
            following.push(rng.choice(list(following.legal_moves)))
            positions.append(validate_position(following))
        self.assertEqual(len(positions), 89)
        for prior, board in zip(positions, positions[1:], strict=False):
            moves = board.move_stack.copy()
            self.assertIs(validate_transition(board, prior), board)
            self.assertIs(validate_transition(board, board), board)
            self.assertIs(validate_transition(prior, board), prior)
            self.assertEqual(board.move_stack, moves)
            self.assertEqual(prior.move_stack, moves[:-1])
            changed = board.copy()
            changed.fullmove_number += 1
            with self.assertRaises(ValueError):
                validate_transition(changed, prior)
        self.assertIs(validate_transition(positions[82], positions[80]), positions[82])
        self.assertIs(validate_transition(positions[65], positions[3]), positions[65])

    def test_changed_root_branch_and_forced_outcome_invalidate_reuse(self):
        first = chess.Board()
        first.push_san('e4')
        variation = chess.Board()
        variation.push_san('d4')
        self.assertIs(validate_transition(variation, first), variation)
        different = chess.Board()
        different.fullmove_number = 9
        different.push_san('e4')
        self.assertIs(validate_transition(different, first), different)
        dead = chess.Board('7k/8/8/8/8/8/R7/K7 w - - 149 80')
        beyond = dead.copy()
        beyond.push_san('Ra3')
        beyond.push_san('Kg7')
        with self.assertRaises(ValueError):
            validate_transition(beyond, dead)
        with self.assertRaises(ValueError):
            validate_transition(chess.Board(None), first)

    def test_normalized_fen_does_not_hide_invalid_castling_at_the_root(self):
        previous = chess.Board()
        board = previous.copy()
        board.castling_rights |= chess.BB_A3
        board.push_san('e4')
        self.assertTrue(board.is_valid())
        self.assertFalse(board.root().is_valid())
        self.assertEqual(board.root().fen(), previous.fen())
        with self.assertRaises(ValueError):
            validate_position(board)
        with self.assertRaises(ValueError):
            validate_transition(board, previous)

    def test_every_reachable_continuation_of_the_wall_is_mate_free(self):
        # Independently enumerate the reachable king pairs using legal
        # move generation alone. Ignore clocks and repetitions to allow
        # every possible continuation, even beyond the automatic draw.
        initial = chess.Board('7k/8/8/p1p1p1p1/P1P1P1P1/8/8/K7 w - - 0 50')
        pending = [initial]
        visited = set()
        while pending:
            board = pending.pop()
            key = (board.kings, board.turn)
            if key in visited:
                continue
            visited.add(key)
            self.assertFalse(board.is_checkmate())
            self.assertEqual(Snapshot.terminal(board).outcome.result(), '1/2-1/2')
            for move in board.legal_moves:
                self.assertFalse(board.is_capture(move))
                self.assertEqual(board.piece_type_at(move.from_square), chess.KING)
                successor = board.copy(stack=False)
                successor.push(move)
                pending.append(successor)
        self.assertEqual(len(visited), 24 * 24 * 2)

    def test_automatic_draw_competes_with_a_zeroing_move(self):
        board = parse_fen('7k/8/8/8/8/8/RP6/K7 w - - 149 80')
        moves = [legal_move(board, san) for san in ('Ra3', 'b3')]
        iteration = Iteration(board, 2)
        for rank, move in enumerate(moves, 1):
            score = chess.engine.PovScore(chess.engine.Cp(500 // rank), True)
            iteration.add(dict(multipv=rank, depth=12, pv=[move], score=score))
        snapshot = iteration.snapshot(moves[0], 2)
        self.assertEqual([line.san for line in snapshot.lines], ['b3', 'Ra3'])
        self.assertEqual(snapshot.evaluation.cp, 250)
        self.assertEqual(snapshot.recommended.evaluation.cp, 0)
        self.assertEqual(Iteration(board, 1).snapshot(moves[0], 1).evaluation.cp, 0)

    def test_illegal_predecessor_cannot_supply_en_passant(self):
        # The pawn on d7 was already checking the opponent before it advanced.
        wrong = chess.Board('7k/8/2K5/3pP3/8/8/8/8 w - d6 0 30')
        for board in (wrong, wrong.mirror()):
            fen = board.fen(en_passant='fen')
            self.assertTrue(board.has_legal_en_passant())
            with self.subTest(fen=fen), self.assertRaises(ValueError):
                parse_fen(fen)
        with self.assertRaises(ValueError):
            parse_pgn(f'[SetUp "1"]\n[FEN "{wrong.fen()}"]\n30. exd6 *')

    def test_double_push_can_give_check_or_block_one(self):
        for fen in (
            '7k/8/8/3p4/4K3/8/8/8 w - d6 0 30',
            '8/8/8/R2p3k/8/8/8/K7 w - d6 0 30',
            '7k/8/8/3pP3/8/8/8/2K5 w - d6 0 30',
        ):
            with self.subTest(fen=fen):
                self.assertEqual(parse_fen(fen).fen(en_passant='fen'), fen)

    def test_promotion_budget_includes_bishop_complexes(self):
        for pieces in ('KQQ5', 'K1B1B3', 'KNNN4', 'KRRR4'):
            fen = f'7k/8/8/8/8/8/PPPPPPPP/{pieces} w - - 0 30'
            board = chess.Board(fen)
            for position in (board, board.mirror()):
                with self.subTest(fen=position.fen()), self.assertRaises(ValueError):
                    validate_position(position)
            parse_fen(fen.replace('PPPPPPPP', '1PPPPPPP'))
        parse_fen('7k/8/8/8/8/8/PPPPPPPP/KBB5 w - - 0 30')

    def test_surviving_pawns_require_distinct_origins_and_enough_captures(self):
        for layout in (
            # All 32 pieces survive. Neither a file change nor a crossed pair is possible.
            'rnbqkbnr/pppppppp/8/8/8/1P6/1PPPPPPP/RNBQKBNR',
            'rnbqkbnr/1ppppppp/8/8/P7/p7/1PPPPPPP/RNBQKBNR',
            # A missing White piece cannot pay for a White pawn capture.
            'rnbqkbnr/pppppppp/8/8/8/1P6/1PPPPPPP/R1BQKBNR',
            # a3 cannot have come from c2. Pawns already occupy a2 and b2.
            '7k/8/8/8/8/P7/PP6/7K',
            # a4 could have started on c2, but two captures would be required.
            'rnbqkbnr/1ppppppp/8/8/P7/8/PP6/7K',
        ):
            white = chess.Board(f'{layout} w - - 0 24')
            for board in (white, white.mirror()):
                fen = board.fen()
                self.assertTrue(board.is_valid())
                with self.subTest(fen=fen), self.assertRaises(ValueError):
                    parse_fen(fen)
                with self.subTest(pgn=fen), self.assertRaises(ValueError):
                    parse_pgn(f'[SetUp "1"]\n[FEN "{fen}"]\n*')

    def test_en_passant_target_fixes_the_last_pawns_original_file(self):
        # Without a target the two advanced pawns could have come from b7 and c7.
        # A freshly doubled b-pawn means the pawn on a6 has no possible origin.
        white = chess.Board('7k/p7/p7/1p6/8/8/8/7K w - b6 0 24')
        for board in (white, white.mirror()):
            parse_fen(board.fen(en_passant='legal'))
            fen = board.fen(en_passant='fen')
            with self.subTest(fen=fen), self.assertRaises(ValueError):
                parse_fen(fen)

    def test_file_assignment_accepts_legal_capture_sequences_and_triples(self):
        for line in ('e4 a6 e5 d5 exd6', 'd4 e5 dxe5 d6 exd6', 'e4 d5 exd5 c6 dxc6'):
            board = chess.Board()
            for san in line.split():
                board.push_san(san)
                for side in (board, board.mirror()):
                    fen = side.fen(en_passant='fen')
                    with self.subTest(fen=fen):
                        self.assertEqual(parse_fen(fen).fen(en_passant='fen'), fen)
        # Exactly enough missing pieces for an unmoved a-pawn, b2xa3 and c2xb3xa4.
        parse_fen('rnbqkbnr/3ppppp/8/8/P7/P7/P7/7K w - - 0 24')

    def test_three_pawn_assignments_match_exhaustive_minimum(self):
        # Check both colours against all 336 ordered, distinct starting triples.
        squares = [chess.square(file, rank) for rank in (1, 2, 3) for file in range(4)]
        for places in combinations(squares, 3):
            minimum = 16
            for starts in permutations(range(8), 3):
                total = 0
                for square, start in zip(places, starts, strict=True):
                    distance = abs(start - chess.square_file(square))
                    if distance > chess.square_rank(square) - 1:
                        break
                    total += distance
                else:
                    minimum = min(minimum, total)
            board = chess.Board('rnbqkbnr/pppppppp/8/8/8/8/8/7K w - - 0 20')
            for square in places:
                board.set_piece_at(square, chess.Piece(chess.PAWN, chess.WHITE))
            for missing in range(4):
                for position in (board, board.mirror()):
                    self.assertEqual(possible_pawn_origins(position), minimum <= missing, position.fen())
                board.remove_piece_at(chess.A7 + missing)

    def test_resume_selected_duplicate_variation(self):
        study = Study(parse_pgn('1.e4 {A} (1.e4 {B} c5) e5 *'))
        study.next(1)
        study.previous()
        study.play('e4')
        self.assertEqual(study.node.comment, 'B')
        study.next()
        self.assertEqual(study.board.peek().uci(), 'c7c5')
        self.assertFalse(study.dirty)
        self.assertIn('{ A }', export_pgn(study.games))

    def test_require_boundary_after_a_numeric_result(self):
        for marker in ('1-0', '0-1', '1/2-1/2'):
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                parse_pgn(f'1. e4 {marker}d4 *')
            self.assertEqual(len(parse_pgn(f'1. e4 {marker}\n1. d4 *')), 2)

    def test_immediate_outcome_beats_a_contradictory_estimate(self):
        for fen, san, expected in (
            ('7k/8/8/8/8/8/R7/K7 w - - 149 80', 'Ra3', '0.0'),
            ('7k/8/5KQ1/8/8/8/8/8 w - - 149 80', 'Qg7#', 'M1'),
            ('8/8/8/8/8/5kq1/8/7K b - - 149 80', 'Qg2#', '-M1'),
        ):
            board = parse_fen(fen)
            iteration = Iteration(board, 1)
            move = legal_move(board, san)
            iteration.add(dict(pv=[move], score=chess.engine.PovScore(chess.engine.Cp(500), True)))
            snapshot = iteration.snapshot(move, 1)
            with self.subTest(fen=fen):
                self.assertEqual(snapshot.evaluation.text, expected)
                self.assertEqual(snapshot.recommended.evaluation, snapshot.evaluation)

    def test_locked_pawn_wall_with_no_possible_captures_is_dead(self):
        fen = '7k/8/8/p1p1p1p1/P1P1P1P1/8/8/K7 w - - 0 50'
        board = parse_fen(fen)
        self.assertEqual(Snapshot.terminal(board).evaluation.text, '1/2-1/2')
        self.assertEqual(Study.from_board(board).game.headers['Result'], '1/2-1/2')
        with self.assertRaises(ValueError):
            legal_move(board, 'Kb2')
        for open_fen in (
            fen.replace('p1p1p1p1', '2p1p1p1'),
            fen.replace('P1P1P1P1', '2P1P1P1'),
            '7k/8/8/p1p1p3/P1P1P3/8/8/K7 w - - 0 50',
            fen.replace('/8/K7', '/7R/K7').replace('7k/', '6k1/'),
        ):
            with self.subTest(open_fen=open_fen):
                self.assertIsNone(Snapshot.terminal(parse_fen(open_fen)))

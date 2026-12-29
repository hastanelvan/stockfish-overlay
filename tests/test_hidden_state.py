"""The same pieces can represent different games, turns or en passant rights."""

import random
import unittest

import chess
from test_tracker import render_svg

from positions import possible_ep_targets
from tracker import BoardTracker, CalibrationError


class RecordedPositionTests(unittest.TestCase):
    def tracked(self, moves, *, trusted=True):
        board = chess.Board()
        tracker = BoardTracker(render_svg(board), None, trust_highlights=trusted, remember_theme=False)
        for san in moves.split():
            board.push_san(san)
            image = render_svg(board, lastmove=board.peek())
            self.assertIsNone(tracker.observe(image))
            self.assertEqual(tracker.observe(image).moves, [board.peek().uci()])
        self.assertEqual(tracker.board.fen(), board.fen())
        return tracker, board

    def test_same_layout_after_a_hidden_king_return_requires_a_new_section(self):
        for flip in (False, True):
            with self.subTest(flip=flip):
                tracker, board = self.tracked('e4 e5 Bc4 Bc5')
                before = board.copy()
                tracker.interrupt()
                for san in 'Kf1 Nf6 Ke2 Ng8 Ke1'.split():
                    board.push_san(san)
                self.assertEqual(board.board_fen(), before.board_fen())
                self.assertNotEqual(board.turn, before.turn)
                self.assertEqual(board.castling_xfen(), 'kq')
                image = render_svg(board, flipped=flip, lastmove=board.peek())
                results = [tracker.observe(image) for _ in range(3)]
                self.assertTrue(any(r and r.needs_confirmation for r in results))
                self.assertFalse(tracker.last_position_matches)
                self.assertEqual(tracker.board.move_stack, before.move_stack)
                self.assertEqual(tracker.board.fen(), before.fen())
                # A deliberate read may use the new last move. It cannot
                # recover any earlier castling rights or reversible moves.
                fresh = tracker.resync(image)
                self.assertEqual(fresh.turn, chess.BLACK)
                self.assertEqual(fresh.castling_xfen(), '-')
                self.assertTrue(tracker.partial_state)
                self.assertFalse(tracker.turn_assumed)
                self.assertFalse(fresh.move_stack)
                self.assertEqual(tracker.black_bottom, flip)

    def test_starting_pieces_do_not_restore_a_lost_rook_right_on_correction(self):
        for opening, rights in (
            ('Nf3 Nf6 Rg1 Ng8 Rh1 Nf6 Ng1 Ng8', 'Qkq'),
            ('Nc3 Nc6 Nb1 Rb8 Nc3 Ra8 Nb1 Nb8', 'KQk'),
        ):
            tracker, board = self.tracked(opening)
            self.assertEqual(board.board_fen(), chess.STARTING_BOARD_FEN)
            self.assertEqual(board.castling_xfen(), rights)
            for automatic in (False, True):
                tracker.set_orientation(False, automatic=automatic)
                image = render_svg(board, flipped=automatic)
                with self.subTest(rights=rights, automatic=automatic):
                    for kwargs in ({'turn': board.turn}, {'en_passant': '-'}):
                        with self.assertRaisesRegex(CalibrationError, 'castling rights'):
                            tracker.resync(image, **kwargs)
                        self.assertEqual(tracker.board.fen(), board.fen())
                        self.assertEqual(tracker.board.move_stack, board.move_stack)
                        self.assertFalse(tracker.black_bottom)
                    # An unedited, consistent read is only a change of view.
                    self.assertEqual(tracker.resync(image).fen(), board.fen())
                    self.assertEqual(tracker.board.move_stack, board.move_stack)
                    self.assertEqual(tracker.black_bottom, automatic)
            # A deliberate reset to a fresh game is still possible.
            fresh = tracker.resync(render_svg(chess.Board()), chess.WHITE, 'KQkq')
            self.assertEqual(fresh.fen(), chess.STARTING_FEN)
            self.assertFalse(fresh.move_stack)

    def test_trusted_knight_return_is_not_a_fresh_start(self):
        board = chess.Board()
        for san in 'Nf3 Nf6 Rg1 Ng8 Rh1 Nf6 Ng1 Ng8'.split():
            board.push_san(san)
        for flip in (False, True):
            image = render_svg(board, flipped=flip, lastmove=board.peek())
            with self.subTest(flip=flip):
                with self.assertRaisesRegex(CalibrationError, 'castling rights'):
                    BoardTracker(image, None, remember_theme=False)
                view = BoardTracker(image, None, castling='Qkq', remember_theme=False)
                self.assertEqual(view.black_bottom, flip)
                self.assertEqual(view.board.castling_xfen(), 'Qkq')
                self.assertTrue(view.partial_state)

    def test_earlier_opening_cannot_override_a_conflicting_preview(self):
        tracker, board = self.tracked('Nf3 Nf6')
        # The same return can be a rewind or a continuation with both
        # kingside rights lost. A brief rook move rules out a safe reset.
        board.push_san('Rg1')
        tracker.observe(render_svg(board), preview=True)
        for san in 'Rg8 Rh1 Rh8 Ng1 Ng8'.split():
            board.push_san(san)
        start = render_svg(board)
        self.assertEqual(board.board_fen(), chess.STARTING_BOARD_FEN)
        self.assertEqual(board.castling_xfen(), 'Qq')
        for _ in range(2):
            with self.assertRaisesRegex(CalibrationError, 'castling rights'):
                tracker.resync(start)
        self.assertEqual(len(tracker.board.move_stack), 2)
        self.assertEqual(tracker.resync(start, castling='Qq').castling_xfen(), 'Qq')

    def test_an_old_diagram_can_be_a_new_forward_move(self):
        cases = (
            ('Nf3 Nf6 Ng1 Ng8', 'Nf3', 'Nf6 Rg1 Ng8 Rh1 Nf6 Ng1 Ng8'),
            ('Nf3 Nf6 Ng1 Ng8', 'Nf3 Nf6', 'Rg1 Ng8 Rh1 Nf6 Ng1 Ng8'),
            ('Nf3 Nf6 Ng1', 'Ng8', 'Nf3 Nf6 Rg1 Ng8 Rh1 Nf6 Ng1'),
            ('Nf3 Nf6', 'Ng1 Ng8', 'Nf3 Nf6 Rg1 Rg8 Rh1 Rh8'),
        )
        for setup, past, hidden in cases:
            for flipped in (False, True):
                with self.subTest(setup=setup, past=past, flipped=flipped):
                    tracker, game = self.tracked(setup, trusted=False)
                    verified = game.copy()
                    for move in past.split():
                        game.push_san(move)
                    glimpse = render_svg(game, flipped=flipped)
                    self.assertIsNone(tracker.observe(glimpse, preview=flipped))
                    if flipped:
                        tracker.interrupt()
                    for move in hidden.split():
                        game.push_san(move)
                    self.assertEqual(verified.board_fen(), game.board_fen())
                    self.assertNotEqual(verified.castling_xfen(), game.castling_xfen())
                    returned = render_svg(game)
                    reports = [tracker.observe(returned) for _ in range(3)]
                    self.assertTrue(any(r and r.needs_confirmation for r in reports))
                    self.assertFalse(tracker.last_position_matches)
                    self.assertEqual(tracker.board.move_stack, verified.move_stack)
                    self.assertEqual(tracker.board.fen(), verified.fen())
                    confirmed = tracker.resync(returned, game.turn, game.castling_xfen())
                    self.assertEqual(confirmed.castling_xfen(), game.castling_xfen())
                    self.assertFalse(confirmed.move_stack)

    def test_rewinding_to_an_earlier_occurrence_does_not_prove_which_cycle_returned(self):
        for count in (1, 2):
            with self.subTest(count=count):
                tracker, game = self.tracked('Nf3 Nf6 Ng1 Ng8', trusted=False)
                original = game.copy()
                tracker.interrupt()
                cycle = 'Nf3 Nf6 Rg1 Ng8 Rh1 Nf6 Ng1 Ng8'.split()
                for move in cycle[:count]:
                    game.push_san(move)
                glimpse = render_svg(game)
                tracker.observe(glimpse)
                self.assertTrue(tracker.observe(glimpse).needs_confirmation)
                for move in cycle[count:]:
                    game.push_san(move)
                self.assertEqual(game.board_fen(), original.board_fen())
                self.assertNotEqual(game.castling_xfen(), original.castling_xfen())
                for _ in range(3):
                    tracker.observe(render_svg(game))
                    self.assertFalse(tracker.last_position_matches)
                    self.assertEqual(tracker.board.move_stack, original.move_stack)

    def test_a_past_placement_must_also_explain_its_trusted_move(self):
        for witness, rest, flip, votes in (
            ('Rg1 Ng8 Rh1', 'Nf6', True, 1),
            ('Rg1 Ng8 Rh1', 'Nf6', False, 2),
            ('Ng1 Ng8', 'Nf3 Nf6 Rg1 Ng8 Rh1 Nf6', True, 2),
        ):
            with self.subTest(witness=witness, flip=flip):
                tracker, game = self.tracked('Nf3 Nf6')
                verified = game.copy()
                for move in witness.split():
                    game.push_san(move)
                marked = render_svg(game, flipped=flip, lastmove=game.peek())
                for _ in range(votes):
                    tracker.observe(marked)
                tracker.interrupt()
                for move in rest.split():
                    game.push_san(move)
                self.assertEqual(game.board_fen(), verified.board_fen())
                self.assertEqual(game.castling_xfen(), 'Qkq')
                for _ in range(3):
                    tracker.observe(render_svg(game, flipped=not flip, lastmove=game.peek()))
                    self.assertFalse(tracker.last_position_matches)
                    self.assertEqual(tracker.board.fen(), verified.fen())
                # Explicit rights can still start a new section.
                fresh = tracker.resync(render_svg(game), game.turn, game.castling_xfen())
                self.assertEqual(fresh.castling_xfen(), 'Qkq')

    def test_repeated_position_is_still_ambiguous_after_rotation_or_an_earlier_rewind(self):
        for prefix in ('rotation', 'earlier'):
            for stable in (False, True):
                with self.subTest(prefix=prefix, stable=stable):
                    tracker, game = self.tracked('Nf3 Nf6 Ng1 Ng8', trusted=False)
                    verified = game.copy()
                    if prefix == 'rotation':
                        tracker.observe(render_svg(game, flipped=True), preview=True)
                    else:
                        for move in 'Nf3 Nf6 Ng1'.split():
                            game.push_san(move)
                        for _ in range(2):
                            tracker.observe(render_svg(game))
                        game.push_san('Ng8')
                    game.push_san('Nf3')
                    if stable:
                        tracker.interrupt()
                        for _ in range(2):
                            tracker.observe(render_svg(game))
                    else:
                        tracker.observe(render_svg(game, flipped=True), preview=True)
                    for move in 'Nf6 Rg1 Ng8 Rh1 Nf6 Ng1 Ng8'.split():
                        game.push_san(move)
                    self.assertEqual(game.board_fen(), verified.board_fen())
                    self.assertEqual(game.castling_xfen(), 'Qkq')
                    for _ in range(3):
                        tracker.observe(render_svg(game))
                        self.assertFalse(tracker.last_position_matches)
                        self.assertEqual(tracker.board.move_stack, verified.move_stack)

    def test_a_prior_position_keeps_the_move_at_the_history_boundary(self):
        tracker, board = self.tracked('e4 e5 Nf3 Nf6')
        board.pop()
        board.pop()
        self.assertEqual(board.peek().uci(), 'e7e5')
        for flip in (False, True):
            image = render_svg(board, flipped=flip, lastmove=board.peek())
            symbols = [None] * 64
            for i in range(64):
                piece = board.piece_at(tracker._image_square(i, flip))
                symbols[i] = piece.symbol() if piece else None
            self.assertTrue(tracker._earlier_layout(symbols, (flip,), tracker._marks(image)))

    def test_forward_check_handles_castling_on_both_plies_without_indexing_every_reply(self):
        board = chess.Board('r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1')
        tracker = BoardTracker(render_svg(board), False, turn=board.turn, castling=board.castling_xfen())
        for san in ('O-O', 'O-O-O'):
            board.push_san(san)
            for flip in (False, True):
                symbols = []
                for i in range(64):
                    piece = board.piece_at(tracker._image_square(i, flip))
                    symbols.append(piece.symbol() if piece else None)
                self.assertTrue(tracker._could_advance(symbols, (False, True)))
                self.assertFalse(tracker.transition_cache)
        self.assertEqual(tracker.board.castling_xfen(), 'KQkq')
        self.assertFalse(tracker.board.move_stack)

    def test_trusted_return_cannot_restore_castling_rights(self):
        games = (
            ('e4 e5 Bc4 Bc5 Kf1 Nf6 Ke2 Ng8 Ke1', ('Kkq', 'Qkq')),
            ('e4 e5 Bc4 Bc5 Nc3 Kf8 Nf3 Ke7 Ng1 Ke8', ('KQk', 'KQq')),
            ('Nf3 Nf6 Rg1 d6 Rh1', ('KQkq',)),
            ('Nf3 Nf6 Rg1 Rg8 Rh1 Rh8', ('Qkq',)),
            ('Nc3 Nc6 Rb1 d6 Ra1', ('KQkq',)),
            ('Nc3 Nc6 Rb1 Rb8 Ra1 Ra8', ('Kkq',)),
        )
        for moves, conflicts in games:
            board = chess.Board()
            for san in moves.split():
                board.push_san(san)
            for flipped in (False, True):
                with self.subTest(moves=moves, flipped=flipped):
                    image = render_svg(board, flipped=flipped, lastmove=board.peek())
                    tracker = BoardTracker(image, None, castling=board.castling_xfen())
                    self.assertEqual(tracker.black_bottom, flipped)
                    self.assertEqual(tracker.board.turn, board.turn)
                    self.assertEqual(tracker.board.castling_xfen(), board.castling_xfen())
                    for rights in conflicts:
                        with self.assertRaisesRegex(CalibrationError, 'trusted last-move marks'):
                            BoardTracker(image, None, turn=board.turn, castling=rights)
                        # Explicitly untrusted highlights provide no such evidence.
                        unmarked = BoardTracker(image, flipped, turn=board.turn,
                                                castling=rights, trust_highlights=False)
                        self.assertEqual(unmarked.board.castling_xfen(), rights)

    def test_invalid_castling_correction_preserves_the_verified_section(self):
        tracker, board = self.tracked('e4 a6 e5 d5')
        self.assertTrue(board.has_legal_en_passant())
        changed = chess.Board()
        for san in 'Nf3 Nf6 Rg1 Rg8 Rh1 Rh8'.split():
            changed.push_san(san)
        image = render_svg(changed, flipped=True, lastmove=changed.peek())
        with self.assertRaisesRegex(CalibrationError, 'trusted last-move marks'):
            tracker.resync(image, changed.turn, 'Qkq')
        self.assertFalse(tracker.black_bottom)
        self.assertEqual(tracker.board.fen(), board.fen())
        self.assertEqual(tracker.board.move_stack, board.move_stack)

    def test_read_again_checks_marks_even_before_automatic_recovery(self):
        tracker, board = self.tracked('e4 a6 e5 d5')
        self.assertTrue(board.has_legal_en_passant())
        tracker.interrupt()
        for san in 'Nf3 Nf6 Ng1 Ng8'.split():
            board.push_san(san)
        fresh = tracker.resync(render_svg(board, lastmove=board.peek()))
        self.assertFalse(fresh.has_legal_en_passant())
        self.assertFalse(fresh.move_stack)
        self.assertEqual(fresh.turn, board.turn)
        self.assertTrue(tracker.partial_state)

    def test_contradictory_first_vote_cannot_be_erased_by_fading_marks(self):
        tracker, board = self.tracked('e4 a6 e5')
        tracker.interrupt()
        old = board.copy()
        for san in 'd5 Nf3 Nf6 Ng1 Ng8'.split():
            board.push_san(san)
        self.assertIsNone(tracker.observe(render_svg(board, lastmove=board.peek())))
        result = tracker.observe(render_svg(board))
        self.assertTrue(result.needs_confirmation)
        self.assertFalse(result.moves)
        self.assertFalse(tracker.last_position_matches)
        self.assertEqual(tracker.board.move_stack, old.move_stack)

    def test_shortcut_cannot_erase_an_observed_pawn_step_and_change_the_turn(self):
        for trusted in (False, True):
            for flip in (False, True):
                with self.subTest(trusted=trusted, flip=flip):
                    tracker, game = self.tracked('', trusted=trusted)
                    game.push_san('e3')
                    first = render_svg(game, flipped=not flip, lastmove=game.peek())
                    self.assertIsNone(tracker.observe(first))
                    tracker.interrupt()
                    game.push_san('a6')
                    game.push_san('e4')
                    image = render_svg(game, flipped=flip)
                    self.assertIsNone(tracker.observe(image))
                    result = tracker.observe(image)
                    self.assertTrue(result.needs_confirmation)
                    self.assertFalse(result.moves)
                    self.assertFalse(tracker.last_position_matches)
                    self.assertEqual(tracker.board.fen(), chess.STARTING_FEN)
                    self.assertFalse(tracker.black_bottom)
                    self.assertEqual(game.turn, chess.BLACK)
                    # Repeating, rotating or losing the marks cannot cure the conflict.
                    tracker.interrupt()
                    for _ in range(3):
                        tracker.observe(render_svg(game, flipped=not flip))
                        self.assertFalse(tracker.last_position_matches)
                    self.assertFalse(tracker.board.move_stack)
                    corrected = tracker.resync(image, turn=game.turn, castling='KQkq')
                    self.assertEqual(corrected.board_fen(), game.board_fen())
                    self.assertEqual(corrected.turn, game.turn)
                    self.assertFalse(corrected.move_stack)

    def test_shortcut_cannot_restore_lost_castling_even_with_matching_final_marks(self):
        for tail in ('', 'e4', 'e4 a6'):
            with self.subTest(tail=tail):
                tracker, game = self.tracked('Nf3 Nf6 g3 g6 Bg2 Bg7')
                original = game.copy()
                game.push_san('Rg1')
                self.assertIsNone(tracker.observe(render_svg(game, lastmove=game.peek())))
                tracker.interrupt()
                for san in ('Rg8 Rh1 Rh8 ' + tail).split():
                    game.push_san(san)
                self.assertEqual(game.castling_xfen(), 'Qq')
                image = render_svg(game, flipped=tail == 'e4 a6', lastmove=game.peek() if tail else None)
                answers = [tracker.observe(image) for _ in range(3)]
                self.assertTrue(any(answer and answer.needs_confirmation for answer in answers))
                self.assertFalse(any(answer and answer.moves for answer in answers))
                self.assertFalse(tracker.last_position_matches)
                self.assertEqual(tracker.board.move_stack, original.move_stack)
                self.assertEqual(tracker.board.fen(), original.fen())
                # The bishop's last move can recur in a longer game. Even
                # two identical copies cannot establish the old rights.
                restored = render_svg(original, lastmove=original.peek())
                for _ in range(3):
                    notice = tracker.observe(restored)
                    self.assertFalse(notice and notice.moves)
                    self.assertFalse(tracker.last_position_matches)
                self.assertEqual(tracker.board.move_stack, original.move_stack)
                confirmed = tracker.resync(restored, original.turn, original.castling_xfen())
                self.assertTrue(tracker.last_position_matches)
                self.assertEqual(confirmed.castling_xfen(), original.castling_xfen())
                self.assertFalse(confirmed.move_stack)

    def test_intermediate_marks_must_match_the_first_move_in_the_pair(self):
        for correct in (False, True):
            with self.subTest(correct=correct):
                tracker, game = self.tracked('Nf3 Nf6')
                original = game.copy()
                game.push_san('e4')
                mark = game.peek() if correct else chess.Move.from_uci('g1f3')
                self.assertIsNone(tracker.observe(render_svg(game, flipped=True, lastmove=mark)))
                tracker.interrupt()
                game.push_san('a6')
                image = render_svg(game, lastmove=game.peek())
                self.assertIsNone(tracker.observe(image))
                result = tracker.observe(image)
                if correct:
                    self.assertEqual(result.moves, ['e2e4', 'a7a6'])
                    self.assertEqual(tracker.board.move_stack, game.move_stack)
                else:
                    self.assertTrue(result.needs_confirmation)
                    self.assertFalse(result.moves)
                    self.assertEqual(tracker.board.move_stack, original.move_stack)

    def test_intermediate_positions_are_ordered_and_never_cast_a_second_vote(self):
        tracker, game = self.tracked('')
        game.push_san('e4')
        middle = render_svg(game)
        game.push_san('a6')
        final = render_svg(game)
        for frame in (final, middle, final):
            self.assertIsNone(tracker.observe(frame))
            self.assertFalse(tracker.board.move_stack)
        self.assertTrue(tracker.observe(final).needs_confirmation)
        self.assertFalse(tracker.board.move_stack)

    def test_lifting_the_moving_piece_is_neither_a_second_vote_nor_a_conflicting_move(self):
        for opening, san in (('', 'e4'), ('', 'Nf3'), ('e4 d5', 'exd5'), ('e4 e5 Nf3 Nc6 Bc4 Bc5', 'O-O')):
            with self.subTest(san=san):
                tracker, board = self.tracked(opening)
                before = tracker.board.fen()
                move = board.parse_san(san)
                lifted = board.copy()
                lifted.remove_piece_at(move.from_square)
                self.assertIsNone(tracker.observe(render_svg(lifted, flipped=True)))
                board.push(move)
                final = render_svg(board, lastmove=move)
                self.assertIsNone(tracker.observe(final))
                self.assertFalse(tracker.last_position_matches)
                self.assertEqual(tracker.board.fen(), before)
                self.assertEqual(tracker.observe(final).moves, [move.uci()])
                self.assertEqual(tracker.board.move_stack, board.move_stack)

    def test_a_distant_unmarked_position_can_still_disprove_a_shortcut(self):
        for middle, tail in (('Rg1 Rg8 Rh1', 'Rh8 e4'), ('Rg1 Rg8 e4', 'Rh8 Rh1 a6')):
            with self.subTest(middle=middle):
                tracker, game = self.tracked('Nf3 Nf6 g3 g6 Bg2 Bg7')
                original = game.copy()
                for san in middle.split():
                    game.push_san(san)
                tracker.interrupt()
                tracker.observe(render_svg(game, flipped=True))
                tracker.interrupt()
                for san in tail.split():
                    game.push_san(san)
                self.assertEqual(game.castling_xfen(), 'Qq')
                image = render_svg(game, lastmove=game.peek())
                self.assertIsNone(tracker.observe(image))
                self.assertTrue(tracker.observe(image).needs_confirmation)
                self.assertFalse(tracker.last_position_matches)
                self.assertEqual(tracker.board.move_stack, original.move_stack)

    def test_one_frame_of_the_original_position_does_not_clear_a_conflict(self):
        tracker, game = self.tracked('Nf3 Nf6')
        original = game.copy()
        game.push_san('e3')
        tracker.observe(render_svg(game, flipped=True, lastmove=game.peek()))
        tracker.interrupt()
        game.push_san('a6')
        game.push_san('e4')
        final = render_svg(game)
        self.assertIsNone(tracker.observe(final))
        self.assertTrue(tracker.observe(final).needs_confirmation)
        saved = render_svg(original, lastmove=original.peek())
        notice = tracker.observe(saved)
        self.assertTrue(notice.needs_confirmation)
        self.assertFalse(notice.moves)
        self.assertFalse(tracker.last_position_matches)
        self.assertIsNone(tracker.observe(final))
        self.assertTrue(tracker.observe(final).needs_confirmation)
        self.assertFalse(tracker.last_position_matches)
        self.assertEqual(tracker.board.move_stack, original.move_stack)
        for _ in range(2):
            tracker.observe(saved)
            self.assertFalse(tracker.last_position_matches)
        tracker.resync(saved, original.turn, original.castling_xfen())
        original.push_san('d4')
        image = render_svg(original)
        self.assertIsNone(tracker.observe(image))
        self.assertEqual(tracker.observe(image).moves, ['d2d4'])

    def test_forward_repetition_of_an_old_mark_never_restores_castling(self):
        for count in (1, 2, 3):
            for flip in (False, True):
                with self.subTest(count=count, flip=flip):
                    self.check_return_cycle(count, flip)

    def check_return_cycle(self, count, flip):
        tracker, game = self.tracked('Nf3 Nf6 g3 g6 Bg2 Bg7')
        original = game.copy()
        game.push_san('Rg1')
        tracker.observe(render_svg(game, lastmove=game.peek()))
        tracker.interrupt()
        for san in 'Rg8 Rh1 Rh8 Ng1'.split():
            game.push_san(san)
        image = render_svg(game, lastmove=game.peek())
        self.assertIsNone(tracker.observe(image))
        self.assertTrue(tracker.observe(image).needs_confirmation)
        tracker.interrupt()
        for san in 'Bf8 Nf3 Bg7'.split():
            game.push_san(san)
        self.assertEqual(game.board_fen(), original.board_fen())
        self.assertEqual(game.peek(), original.peek())
        self.assertEqual(game.castling_xfen(), 'Qq')
        for _ in range(count):
            notice = tracker.observe(render_svg(game, flipped=flip, lastmove=game.peek()))
            self.assertFalse(notice and notice.moves)
            self.assertFalse(tracker.last_position_matches)
        game.push_san('e4')
        image = render_svg(game, lastmove=game.peek())
        self.assertIsNone(tracker.observe(image))
        self.assertTrue(tracker.observe(image).needs_confirmation)
        self.assertFalse(tracker.last_position_matches)
        self.assertEqual(tracker.board.move_stack, original.move_stack)
        reread = tracker.resync(image, game.turn, game.castling_xfen())
        self.assertEqual(reread.castling_xfen(), 'Qq')
        self.assertNotIn(chess.Move.from_uci('e8g8'), reread.legal_moves)
        self.assertFalse(reread.move_stack)

    def test_reversible_glimpse_prevents_silent_return_to_the_same_bishop_mark(self):
        tracker, game = self.tracked('Nf3 Nf6 g3 g6 Bg2 Bg7')
        original = game.copy()
        game.push_san('Rg1')
        tracker.observe(render_svg(game, lastmove=game.peek()))
        tracker.interrupt()
        for san in 'Rg8 Rh1 Rh8 Ng1 Bf8 Nf3 Bg7'.split():
            game.push_san(san)
        restored = render_svg(game, lastmove=game.peek())
        self.assertEqual(game.board_fen(), original.board_fen())
        self.assertEqual(game.peek(), original.peek())
        self.assertEqual(game.castling_xfen(), 'Qq')
        for _ in range(3):
            tracker.observe(restored)
            self.assertFalse(tracker.last_position_matches)
        self.assertEqual(tracker.board.move_stack, original.move_stack)
        fresh = tracker.resync(restored)
        self.assertFalse(fresh.move_stack)
        self.assertEqual(fresh.castling_xfen(), '-')

    def test_a_second_gap_or_flip_cannot_erase_the_only_contradictory_mark(self):
        for reason in ('gap', 'crop', 'flip'):
            for stale in (True, False):
                with self.subTest(reason=reason, stale=stale):
                    tracker, board = self.tracked('e4 a6 e5')
                    tracker.interrupt()
                    old = board.copy()
                    board.push_san('d5')
                    if stale:
                        for san in 'Nf3 Nf6 Ng1 Ng8'.split():
                            board.push_san(san)
                    image = render_svg(board, lastmove=board.peek())
                    self.assertIsNone(tracker.observe(image))
                    if reason == 'gap':
                        tracker.interrupt()
                    if reason == 'crop':
                        tracker.observe(image[:250, :230])
                    clean = render_svg(board, flipped=reason == 'flip')
                    self.assertIsNone(tracker.observe(clean))
                    result = tracker.observe(clean)
                    if stale:
                        self.assertTrue(result.needs_confirmation)
                        self.assertFalse(tracker.last_position_matches)
                        self.assertEqual(tracker.board.move_stack, old.move_stack)
                    else:
                        self.assertEqual(result.moves, ['d7d5'])
                        self.assertEqual(tracker.board.fen(), board.fen())

    def test_view_change_with_original_last_move_preserves_en_passant(self):
        tracker, board = self.tracked('e4 a6 e5 d5')
        tracker.interrupt()
        image = render_svg(board, flipped=True, lastmove=board.peek())
        for _ in range(2):
            self.assertIsNone(tracker.observe(image))
        self.assertTrue(tracker.last_position_matches)
        self.assertTrue(tracker.black_bottom)
        self.assertEqual(tracker.resync(image).move_stack, board.move_stack)
        self.assertEqual(tracker.board.fen(), board.fen())
        self.assertTrue(tracker.board.has_legal_en_passant())

    def test_promotion_identity_comes_from_the_piece_and_not_the_two_marks(self):
        for flip in (False, True):
            for suffix in 'qrbn':
                with self.subTest(flip=flip, suffix=suffix):
                    board = chess.Board('7k/4P3/8/8/8/8/8/K7 w - - 0 1')
                    tracker = BoardTracker(render_svg(board, flipped=flip), flip, turn=True)
                    move = 'e7e8' + suffix
                    board.push_uci(move)
                    image = render_svg(board, flipped=flip, lastmove=board.peek())
                    self.assertIsNone(tracker.observe(image))
                    self.assertEqual(tracker.observe(image).moves, [move])
                    self.assertEqual(tracker.board.fen(), board.fen())
                    tracker.interrupt()
                    self.assertIsNone(tracker.observe(image))
                    self.assertTrue(tracker.last_position_matches)

    def test_new_trusted_mark_on_an_unmarked_recording_requires_a_read(self):
        board = chess.Board()
        for san in 'e4 e5 Bc4 Bc5'.split():
            board.push_san(san)
        tracker = BoardTracker(render_svg(board), False, turn=True, trust_highlights=True)
        self.assertFalse(tracker.board.move_stack)
        tracker.interrupt()
        for san in 'Kf1 Nf6 Ke2 Ng8 Ke1'.split():
            board.push_san(san)
        image = render_svg(board, lastmove=board.peek())
        self.assertTrue(tracker.observe(image).needs_confirmation)
        self.assertFalse(tracker.last_position_matches)
        self.assertEqual(tracker.resync(image).turn, chess.BLACK)

    def test_untrusted_annotations_cannot_invalidate_known_chess_state(self):
        tracker, board = self.tracked('e4 a6 e5 d5', trusted=False)
        tracker.interrupt()
        image = render_svg(board, lastmove=chess.Move.from_uci('f6g8'))
        for _ in range(2):
            self.assertIsNone(tracker.observe(image))
        self.assertTrue(tracker.last_position_matches)
        self.assertEqual(tracker.resync(image).fen(), board.fen())


class EnPassantEvidenceTests(unittest.TestCase):
    def test_generated_double_pushes_and_alternative_predecessors(self):
        randomizer = random.Random(12453)
        captures = alternatives = 0
        for _ in range(8):
            board = chess.Board()
            for _ in range(36):
                if board.is_game_over():
                    break
                moves = list(board.legal_moves)
                for move in moves:
                    if (abs(move.from_square - move.to_square) != 16
                            or board.piece_type_at(move.from_square) != chess.PAWN):
                        continue
                    board.push(move)
                    image = board.copy(stack=False)
                    image.ep_square = None
                    targets = possible_ep_targets(image)
                    self.assertIsNone(image.ep_square)
                    self.assertEqual(chess.square_name(board.ep_square) in targets, board.has_legal_en_passant())
                    captures += board.has_legal_en_passant()
                    alternatives += len(targets) > 1
                    for target in targets:
                        # Independently reconstruct and play the proposed
                        # predecessor, then check its legal move generator.
                        prior = image.copy(stack=False)
                        prior.turn = not board.turn
                        column = target[0]
                        origin, finish = ('2', '4') if prior.turn else ('7', '5')
                        push = chess.Move.from_uci(column + origin + column + finish)
                        pawn = prior.remove_piece_at(push.to_square)
                        self.assertEqual(pawn, chess.Piece(chess.PAWN, prior.turn))
                        self.assertIsNone(prior.piece_at(push.from_square))
                        prior.set_piece_at(push.from_square, pawn)
                        self.assertTrue(prior.is_valid())
                        self.assertIn(push, prior.legal_moves)
                        prior.push(push)
                        self.assertEqual(prior.board_fen(), image.board_fen())
                        self.assertTrue(any(prior.is_en_passant(m) for m in prior.legal_moves))
                    board.pop()
                board.push(randomizer.choice(moves))
        self.assertGreater(captures, 0)
        self.assertGreater(alternatives, 0)

    def test_ambiguous_double_push_offers_all_legal_targets_for_either_side(self):
        position = chess.Board('7k/8/8/2pPp3/8/8/8/K7 w - - 0 1')
        for board, targets in [(position, ('c6', 'e6')), (position.mirror(), ('c3', 'e3'))]:
            for flip in (True, False):
                with self.subTest(flip=flip, targets=targets):
                    image = render_svg(board, flipped=flip)
                    tracker = BoardTracker(image, flip, turn=board.turn)
                    self.assertEqual(tracker.ep_options, targets)
                    self.assertIsNone(tracker.board.ep_square)
                    for target in targets:
                        result = tracker.resync(image, en_passant=target)
                        self.assertEqual(result.turn, board.turn)
                        self.assertFalse(tracker.turn_assumed)
                        self.assertEqual(result.ep_square, chess.parse_square(target))
                        self.assertTrue(result.has_legal_en_passant())
                        self.assertFalse(tracker.ep_options)
                    result = tracker.resync(image, board.turn, en_passant='-')
                    self.assertIsNone(result.ep_square)
                    self.assertFalse(tracker.ep_options)

    def test_pin_or_occupied_pawn_origin_needs_no_prompt(self):
        for fen in ('k3r3/8/8/3pP3/8/8/8/4K3 w - - 0 1',
                    '7k/3b4/8/3pP3/8/8/8/K7 w - - 0 1'):
            with self.subTest(fen=fen):
                tracker = BoardTracker(render_svg(chess.Board(fen)), False, turn=chess.WHITE)
                self.assertFalse(tracker.ep_options)

    def test_invalid_target_cannot_replace_a_verified_section(self):
        original = chess.Board()
        tracker = BoardTracker(render_svg(original), None)
        image = render_svg(chess.Board('7k/8/8/3pP3/8/8/8/K7 w - - 0 1'), flipped=True)
        for turn, target in [(None, '99'), (None, 'd4'), (None, 'e6'), (False, 'd6')]:
            with self.subTest(turn=turn, target=target), self.assertRaises(CalibrationError):
                tracker.resync(image, turn, en_passant=target)
            self.assertEqual(tracker.board.fen(), original.fen())
            self.assertFalse(tracker.black_bottom)

    def test_expired_right_from_a_trusted_last_move_is_not_ambiguous(self):
        board = chess.Board()
        for san in 'e4 a6 e5 d5 Nf3 Nf6 Ng1 Ng8'.split():
            board.push_san(san)
        image = render_svg(board, lastmove=board.peek())
        tracker = BoardTracker(image, False, trust_highlights=True)
        self.assertEqual(tracker.board.turn, chess.WHITE)
        self.assertIsNone(tracker.board.ep_square)
        self.assertFalse(tracker.ep_options)

    def test_explicit_corrections_cannot_silently_disagree_with_trusted_marks(self):
        board = chess.Board()
        for san in 'e4 a6 e5 d5'.split():
            board.push_san(san)
        for move, target in [('d7d5', '-'), ('f6g8', 'd6')]:
            image = render_svg(board, lastmove=chess.Move.from_uci(move))
            with self.subTest(move=move), self.assertRaises(CalibrationError):
                BoardTracker(image, False, trust_highlights=True, en_passant=target)
            manual = BoardTracker(image, False, trust_highlights=False, en_passant=target)
            self.assertEqual(manual.board.has_legal_en_passant(), target == 'd6')

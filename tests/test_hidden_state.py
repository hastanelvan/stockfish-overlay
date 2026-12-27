"""The same pieces can represent different games, turns or en passant rights."""

import unittest

import chess
from test_tracker import render_svg

from tracker import BoardTracker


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

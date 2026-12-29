"""Equivalent piece drawings on a single recording frame supply a visibility check."""

import unittest

import chess
import cv2
from test_tracker import render_svg

from tools.vision_matrix import tile_board
from tracker import BoardTracker, ObscuredFrame, OrientationError


def coordinate_board(board, flip):
    image = render_svg(board, flipped=flip)
    light, dark = [tuple(map(int, image[0, x])) for x in (0, 60)]
    for i in range(8):
        text = str(i + 1 if flip else 8 - i)
        cv2.putText(
            image,
            text,
            (2, 60 * i + 10),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.35,
            light if i % 2 else dark,
            1,
            cv2.LINE_AA,
        )
    return image


def marked(frame, center, radius, shade, alpha):
    cover = frame.copy()
    cv2.circle(cover, center, radius, (shade,) * 3, -1, cv2.LINE_AA)
    return cv2.addWeighted(frame, 1 - alpha, cover, alpha, 0)


def fading_rook():
    board = chess.Board('1rb1kbnr/4p1pp/1qp5/ppp2p2/P5nP/3PP1PB/1PQ2P2/RNB1K1NR w KQk - 1 12')
    prior = render_svg(board, True, chess.Move.from_uci('a8b8'))
    board.push_uci('b2b4')
    clean = tile_board(board, 'cburnett', True, 'sage', 480)
    return board, prior, clean, marked(clean, (380, 442), 10, 30, 0.5), True


def rotated_pawn():
    board = chess.Board('2bqk1n1/r1ppp1br/2n4p/1p3Pp1/QPP2P2/P2P2KP/1B2P2R/RN3BN1 b - - 0 13')
    prior = tile_board(board, 'cburnett', True, 'walnut', 320)
    board.push_uci('c8a6')
    plain = tile_board(board, 'cburnett', False, 'walnut', 360)
    change = (10, 10, 10, 0)
    clean = cv2.add(plain, change)
    covered = cv2.add(marked(plain, (202, 67), 7, 0, 0.45), change)
    return board, prior, clean, covered, False


class PieceCopyTests(unittest.TestCase):
    def initial(self, board, prior):
        tracker = BoardTracker(prior, True, turn=not board.turn, trust_highlights=False)
        tracker.set_orientation(True, automatic=True)
        self.assertEqual(tracker.board.board_fen(), board.root().board_fen())
        return tracker

    def test_rank_coordinates_in_tile_corners_are_not_covered_pawns(self):
        for flip in (False, True):
            with self.subTest(flip=flip):
                board = chess.Board()
                start = coordinate_board(board, flip)
                tracker = BoardTracker(start, flip, trust_highlights=False)
                self.assertEqual(tracker.board.fen(), board.fen())
                board.push_uci('c2c4')
                following = coordinate_board(board, flip)
                exact = BoardTracker(following, flip, turn=board.turn, trust_highlights=False)
                self.assertEqual(exact.board.board_fen(), board.board_fen())
                self.assertIsNone(tracker.observe(following))
                self.assertEqual(tracker.observe(following).moves, ['c2c4'])
                self.assertEqual(tracker.board.fen(en_passant='fen'), board.fen(en_passant='fen'))

    def test_inconsistent_ink_needs_a_clean_still(self):
        for fixture in (fading_rook, rotated_pawn):
            with self.subTest(case=fixture.__name__):
                board, _, clean, covered, flip = fixture()
                visible = BoardTracker(clean, flip, turn=board.turn, trust_highlights=False)
                self.assertEqual(visible.board.board_fen(), board.board_fen())
                with self.assertRaises(ObscuredFrame):
                    BoardTracker(covered, flip, turn=board.turn, trust_highlights=False)

    def test_cover_cannot_be_confirmed_by_repetition_after_a_redraw(self):
        for fixture in (fading_rook, rotated_pawn):
            with self.subTest(case=fixture.__name__):
                board, prior, clean, covered, flip = fixture()
                tracker = self.initial(board, prior)
                for _ in range(4):
                    reading = tracker.observe(covered)
                    self.assertFalse(reading and reading.moves)
                    self.assertFalse(tracker.last_position_matches)
                    self.assertFalse(tracker.board.move_stack)
                    self.assertTrue(tracker.black_bottom)
                self.assertIsNone(tracker.observe(clean))
                self.assertFalse(tracker.last_position_matches)
                self.assertEqual(tracker.observe(clean).moves, [board.peek().uci()])
                self.assertEqual(tracker.board.board_fen(), board.board_fen())
                self.assertEqual(tracker.black_bottom, flip)

    def test_reread_cannot_replace_the_verified_board_until_the_mark_clears(self):
        for fixture in (fading_rook, rotated_pawn):
            with self.subTest(case=fixture.__name__):
                board, prior, clean, covered, flip = fixture()
                tracker = self.initial(board, prior)
                previous = tracker.board.fen()
                with self.assertRaises(ObscuredFrame):
                    tracker.resync(covered, board.turn)
                self.assertEqual(tracker.board.fen(), previous)
                self.assertTrue(tracker.black_bottom)
                self.assertFalse(tracker.last_position_matches)
                # The isolated clean midgame still admits either mapping.
                # The manual input supplies the orientation independently.
                with self.assertRaises(OrientationError):
                    tracker.resync(clean, board.turn)
                tracker.set_orientation(flip)
                restored = tracker.resync(clean, board.turn)
                self.assertEqual(restored.board_fen(), board.board_fen())
                self.assertEqual(tracker.black_bottom, flip)

    def test_confirming_orientation_cannot_override_an_obstruction(self):
        for fixture in (fading_rook, rotated_pawn):
            with self.subTest(case=fixture.__name__):
                board, prior, clean, covered, flip = fixture()
                tracker = self.initial(board, prior)
                tracker.set_orientation(flip)
                previous = tracker.board.fen()
                with self.assertRaises(ObscuredFrame):
                    tracker.resync(covered, board.turn)
                self.assertEqual(tracker.board.fen(), previous)
                self.assertEqual(tracker.resync(clean, board.turn).board_fen(), board.board_fen())

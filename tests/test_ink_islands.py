"""Small patches inside singleton pieces after redraws and exposure changes."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import chess
import cv2
from PySide6.QtGui import QImage
from test_board_alignment import custom

from board_visibility import GridVisibility
from study_import import recognize_file
from tools.vision_matrix import tile_board
from tracker import BoardTracker, CalibrationError, ObscuredFrame


def blended(image, center, radius, rgb, opacity):
    overlay = image.copy()
    cv2.circle(overlay, center, radius, rgb, -1, cv2.LINE_AA)
    return cv2.addWeighted(image, 1 - opacity, overlay, opacity, 0)


def queen():
    board = chess.Board('r1b1k2r/p2p1p1p/n5pb/qpp1p3/6n1/N1P1PPN1/PP1P2PP/R1BQKB1R w KQkq - 1 11')
    prior = tile_board(board, 'cburnett', True, 'sage', 480)
    board.push_uci('d1e2')
    clean = tile_board(board, 'cburnett', False, 'slate', 480)
    covered = blended(clean, (20, 202), 10, (30,) * 3, 0.5)
    return board, prior, clean, covered, False


def knight():
    board = chess.Board('1n1qkbn1/2pppp1Q/b3r2r/pN5p/1p1P4/6PN/PPPBPP1P/1R2KB1R w K - 3 11')
    prior = tile_board(board, 'cburnett', False, 'walnut', 520)
    board.push_uci('b1d1')
    clean = tile_board(board, 'cburnett', True, 'walnut', 213)
    covered = blended(clean, (173, 199), 4, (36, 39, 47), 0.45)
    shift = (1, 1, 1, 0)
    return board, prior, cv2.add(clean, shift), cv2.add(covered, shift), True


class SingletonInkTests(unittest.TestCase):
    def test_first_read_refuses_a_patch_even_with_explicit_turn(self):
        for fixture in (queen, knight):
            with self.subTest(piece=fixture.__name__):
                board, _, clean, covered, flipped = fixture()
                visible = BoardTracker(clean, flipped, turn=board.turn, remember_theme=False)
                self.assertEqual(visible.board.board_fen(), board.board_fen())
                with self.assertRaises(ObscuredFrame):
                    BoardTracker(covered, flipped, turn=board.turn, remember_theme=False)

    def test_cannot_vote_for_a_move_or_replace_the_last_good_position(self):
        for fixture in (queen, knight):
            with self.subTest(piece=fixture.__name__):
                board, prior, clean, covered, flipped = fixture()
                before = board.root()
                tracker = BoardTracker(
                    prior,
                    not flipped,
                    turn=before.turn,
                    castling=before.castling_xfen(),
                    trust_highlights=False,
                    remember_theme=False,
                )
                tracker.set_orientation(not flipped, automatic=True)
                self.assertEqual(tracker.board.board_fen(), before.board_fen())
                verified = tracker.board.fen()
                for _ in range(3):
                    result = tracker.observe(covered)
                    self.assertFalse(result and result.moves)
                    self.assertFalse(tracker.last_position_matches)
                    self.assertFalse(tracker.board.move_stack)
                    self.assertEqual(tracker.board.fen(), verified)
                    self.assertEqual(tracker.black_bottom, not flipped)
                with self.assertRaises(ObscuredFrame):
                    tracker.resync(covered, turn=board.turn)
                self.assertEqual(tracker.board.fen(), verified)
                self.assertIsNone(tracker.observe(clean))
                self.assertFalse(tracker.last_position_matches)
                self.assertEqual(tracker.observe(clean).moves, [board.peek().uci()])
                self.assertEqual(tracker.black_bottom, flipped)
                self.assertEqual(tracker.board.board_fen(), board.board_fen())

    def test_compression_cannot_turn_a_mark_into_an_import_choice(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'kayıt 98.jpg'
            profile = Path(folder) / 'profile.npz'

            def write_frame(pixels, margin):
                canvas = cv2.copyMakeBorder(pixels, *margin, cv2.BORDER_CONSTANT, value=(53, 54, 62))
                height, width = canvas.shape[:2]
                image = QImage(canvas.data, width, height, canvas.strides[0], QImage.Format.Format_RGB888)
                self.assertTrue(image.save(str(path), 'JPEG', 98))

            for fixture in (queen, knight):
                board, _, clean, covered, flipped = fixture()
                for margin in ((0, 0, 0, 0), (41, 136, 83, 155)):
                    with self.subTest(piece=fixture.__name__, margins=margin):
                        write_frame(clean, margin)
                        options = recognize_file(path, profile)
                        self.assertIn(
                            (board.board_fen(), flipped),
                            [(option.board.board_fen(), option.flipped) for option in options],
                        )
                        write_frame(covered, margin)
                        with self.assertRaises(CalibrationError):
                            recognize_file(path, profile)
                        self.assertFalse(profile.exists())

    def test_compressed_patch_cannot_confirm_a_rotated_move(self):
        def jpeg(frame):
            ok, data = cv2.imencode(
                '.jpg', cv2.cvtColor(frame, cv2.COLOR_RGB2BGR), (cv2.IMWRITE_JPEG_QUALITY, 98)
            )
            self.assertTrue(ok)
            return cv2.cvtColor(cv2.imdecode(data, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)

        for fixture in (queen, knight):
            with self.subTest(piece=fixture.__name__):
                board, prior, clean, covered, flipped = fixture()
                initial = board.root()
                tracker = BoardTracker(
                    prior,
                    not flipped,
                    turn=initial.turn,
                    castling=initial.castling_xfen(),
                    trust_highlights=False,
                    remember_theme=False,
                )
                tracker.set_orientation(not flipped, automatic=True)
                original = tracker.board.fen()
                patch = jpeg(covered)
                image = jpeg(clean)
                for _ in range(3):
                    reply = tracker.observe(patch)
                    self.assertFalse(reply and reply.moves)
                    self.assertEqual(tracker.board.fen(), original)
                    self.assertFalse(tracker.last_position_matches)
                    self.assertEqual(tracker.black_bottom, not flipped)
                self.assertIsNone(tracker.observe(image))
                self.assertEqual(tracker.observe(image).moves, [board.peek().uci()])
                self.assertEqual(tracker.black_bottom, flipped)
                self.assertEqual(tracker.board.board_fen(), board.board_fen())

    def test_an_explicit_custom_design_can_have_its_own_ink(self):
        def painted(board):
            image = custom(board)
            # An accent within the black queen, present in the approved design.
            image[28:33, 208:213] = 48
            return image

        board = chess.Board()
        start = painted(board)
        self.assertIs(BoardTracker.features(start).visibility, GridVisibility.EXTRA_INK)
        templates = BoardTracker.learn_reference(start, False)
        view = BoardTracker(start, False, templates=templates, remember_theme=False)
        board.push_uci('e2e4')
        clean = painted(board)
        self.assertIsNone(view.observe(clean))
        self.assertEqual(view.observe(clean).moves, ['e2e4'])
        self.assertEqual(view.board.fen(), board.fen())

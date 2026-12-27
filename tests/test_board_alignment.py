"""A grid-wide raster offset may be corrected only with independent piece evidence."""

import unittest

import chess
import cv2
import numpy as np
from PySide6.QtWidgets import QApplication
from test_calibration import silver
from test_tracker import render, render_svg

from board_view import BoardView
from preferences import Options
from tools.study_matrix import SCENES, board_crop
from tools.visibility_matrix import BADGES, PATCHES, cover
from tracker import BoardTracker, CalibrationError


def shifted(image, dx, dy):
    # Render a controlled residual pixel shift, including subpixel coverage
    # at a non-integral display scale, with no changes to piece labels.
    return cv2.warpAffine(
        image,
        np.float32([[1, 0, dx], [0, 1, dy]]),
        image.shape[1::-1],
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )


def custom(board, flipped=False):
    return np.maximum(silver(board, 480, 238, flipped), 30)


class StudyRedrawTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_a_queen_keeps_its_color_on_pale_and_dark_squares(self):
        view = BoardView(Options())
        self.addCleanup(view.close)
        for fen, flipped, scene in (
            (chess.STARTING_FEN, False, (470, 414, 21, 8, 1.25, 'png')),
            (
                'r1bqkbnr/p1p3pp/1n1p1p2/1p6/3P3P/1P2Pp2/PBP1QPP1/RN2KB1R w KQkq - 2 9',
                False,
                (397, 352, 21, 8, 1.5, 'png'),
            ),
            (
                'rn2k3/2p2pp1/4bn2/1p1Pp1p1/P4qPr/b1PP4/PBK2P2/R4BR1 b q - 0 19',
                True,
                (416, 382, 21, 8, 1.5, 'png'),
            ),
        ):
            with self.subTest(fen=fen):
                board = chess.Board(fen)
                crop = board_crop(view, board, flipped, scene)
                actual = BoardTracker(crop, flipped, turn=board.turn, remember_theme=False)
                self.assertEqual(actual.board.board_fen(), board.board_fen())

    def test_redrawing_thin_strokes_does_not_freeze_the_position(self):
        view = BoardView(Options())
        self.addCleanup(view.close)
        for opening, move, start, final, flipped in (
            (None, 'e2e4', SCENES[0], SCENES[2], False),
            (None, 'e2e4', SCENES[1], SCENES[3], True),
            ('b1a3', 'g8f6', (723, 634, 21, 8, 1.25, 'png'), (731, 640, 21, 8, 1.25, 'png'), True),
            (None, 'e2e4', SCENES[3], SCENES[0], False),
        ):
            with self.subTest(first=start, last=final):
                board = chess.Board()
                if opening:
                    board.push_uci(opening)
                first = board_crop(view, board, flipped, start)
                tracker = BoardTracker(
                    first,
                    flipped,
                    turn=board.turn,
                    castling=board.castling_xfen(),
                    trust_highlights=False,
                    remember_theme=False,
                )
                board.push_uci(move)
                second = board_crop(view, board, flipped, final)
                self.assertIsNone(tracker.observe(second))
                self.assertFalse(tracker.last_position_matches)
                self.assertEqual(tracker.observe(second).moves, [move])
                self.assertEqual(tracker.board.board_fen(), board.board_fen())


class AlignmentTests(unittest.TestCase):
    def test_fractional_scroll_across_the_board_is_not_a_local_badge(self):
        for draw in (render_svg, render, custom):
            for flip in (False, True):
                board = chess.Board()
                opening = draw(board, flip)
                bank = BoardTracker.learn_reference(opening, flip)
                board.push_san('e4')
                image = draw(board, flip)
                for dx, dy in ((0.25, 0), (0, 0.5), (0.25, 0.25)):
                    with self.subTest(art=draw.__name__, flip=flip, dx=dx, dy=dy):
                        tracker = BoardTracker(opening, None, templates=bank)
                        bad = shifted(cover(image, flip, BADGES['red']), dx, dy)
                        for _ in range(2):
                            tracker.observe(bad)
                            self.assertFalse(tracker.last_position_matches)
                            self.assertFalse(tracker.board.move_stack)
                        frame = shifted(image, dx, dy)
                        self.assertIsNone(tracker.observe(frame))
                        self.assertFalse(tracker.last_position_matches)
                        move = tracker.observe(frame)
                        self.assertIsNotNone(move)
                        self.assertEqual(move.moves, ['e2e4'])
                        self.assertEqual(tracker.board.fen(), board.fen())
                        self.assertEqual(tracker.black_bottom, flip)

    def test_local_badge_on_king_cannot_be_explained_by_a_shared_shift(self):
        for flipped in (False, True):
            board = chess.Board()
            start = custom(board, flipped)
            bank = BoardTracker.learn_reference(start, flipped)
            board.push_san('e4')
            clean = custom(board, flipped)
            changed = clean.copy()
            x, y = (180, 420) if flipped else (240, 0)
            tile = changed[y : y + 60, x : x + 60]
            cv2.circle(tile, (30, 29), 9, (30,) * 3, -1, cv2.LINE_AA)
            cv2.polylines(tile, [np.int32([(25, 29), (28, 32), (35, 25)])], False, (190,) * 3, 2, cv2.LINE_AA)
            for dy in (0, 0.75):
                with self.subTest(flipped=flipped, dy=dy):
                    view = BoardTracker(start, None, templates=bank)
                    frame = shifted(changed, -0.75, dy)
                    for _ in range(3):
                        view.observe(frame)
                        self.assertFalse(view.last_position_matches)
                        self.assertEqual(view.board.fen(), chess.STARTING_FEN)
                    restored = shifted(clean, -0.75, dy)
                    self.assertIsNone(view.observe(restored))
                    self.assertEqual(view.observe(restored).moves, ['e2e4'])

    def test_diagonal_shift_must_recover_only_after_obstruction_clears(self):
        for flipped in (False, True):
            board = chess.Board()
            opening = custom(board, flipped)
            bank = BoardTracker.learn_reference(opening, flipped)
            board.push_san('e4')
            moved = custom(board, flipped)
            for name, mark in (('badge', BADGES['green']), ('panel', PATCHES['pale panel'])):
                with self.subTest(flipped=flipped, mark=name):
                    view = BoardTracker(opening, None, templates=bank)
                    dirty = shifted(cover(moved, flipped, mark), -1, 1)
                    clear = shifted(moved, -1, 1)
                    for _ in range(3):
                        view.observe(dirty)
                        self.assertFalse(view.last_position_matches)
                        self.assertEqual(view.board.fen(), chess.STARTING_FEN)
                    self.assertIsNone(view.observe(clear))
                    second = view.observe(clear)
                    self.assertIsNotNone(second)
                    self.assertEqual(second.moves, ['e2e4'])
                    self.assertEqual(view.board.fen(), board.fen())

    def test_registered_single_scale_set_can_follow_a_shifted_source(self):
        for flipped in (True, False):
            board = chess.Board()
            start = custom(board, flipped)
            bank = BoardTracker.learn_reference(start, flipped)
            self.assertEqual(len(bank['K']), 1)
            view = BoardTracker(start, None, templates=bank)
            for san, dx, dy in [('e4', 0.75, 0.75), ('c5', -1, 0), ('Nf3', 0, -1)]:
                with self.subTest(flipped=flipped, san=san):
                    board.push_san(san)
                    photo = shifted(custom(board, flipped), dx, dy)
                    self.assertIsNone(view.observe(photo))
                    result = view.observe(photo)
                    self.assertIsNotNone(result)
                    self.assertEqual(result.moves, [board.peek().uci()])
                    self.assertEqual(view.board.move_stack, board.move_stack)
                    read = BoardTracker(photo, flipped, templates=bank, turn=board.turn)
                    self.assertEqual(read.board.board_fen(), board.board_fen())
                    read.resync(photo, turn=board.turn)
                    self.assertEqual(read.board.board_fen(), board.board_fen())

    def test_global_raster_shift_survives_both_orientations_and_resync(self):
        for flipped in (True, False):
            board = chess.Board()
            for san in ('e4', 'c5', 'Nf3'):
                board.push_san(san)
            for dx, dy in ((1, 0), (0, -1), (0.75, 0.75), (-0.75, 0.75)):
                with self.subTest(flipped=flipped, dx=dx, dy=dy):
                    photo = shifted(render_svg(board, flipped), dx, dy)
                    view = BoardTracker(photo, flipped, turn=board.turn, remember_theme=False)
                    self.assertEqual(view.board.board_fen(), board.board_fen())
                    self.assertEqual(view.board.turn, board.turn)
                    view.resync(photo, turn=board.turn)
                    self.assertEqual(view.board.board_fen(), board.board_fen())

    def test_shift_cannot_cast_an_extra_vote_or_lose_history(self):
        for flipped in (True, False):
            for palette in ('normal', 'silver'):
                with self.subTest(flipped=flipped, palette=palette):

                    def image(board, flip=flipped, style=palette):
                        return render_svg(board, flip) if style == 'normal' else silver(board, 480, 238, flip)

                    board = chess.Board()
                    view = BoardTracker(image(board), None, remember_theme=False)
                    self.assertEqual(view.black_bottom, flipped)
                    for san, dx, dy in [('e4', 0.75, 0.75), ('c5', -1, 0), ('Nf3', 0, 1)]:
                        board.push_san(san)
                        photo = shifted(image(board), dx, dy)
                        self.assertIsNone(view.observe(photo))
                        self.assertFalse(view.last_position_matches)
                        result = view.observe(photo)
                        self.assertIsNotNone(result)
                        self.assertEqual(result.moves, [board.peek().uci()])
                        self.assertEqual(view.board.move_stack, board.move_stack)
                        self.assertEqual(view.black_bottom, flipped)

    def test_obstruction_does_not_become_an_alignment_vote(self):
        board = chess.Board()
        opening = render_svg(board)
        board.push_san('e4')
        clean = render_svg(board)
        for name, mark in {**BADGES, **PATCHES}.items():
            with self.subTest(name=name):
                view = BoardTracker(opening, None, remember_theme=False)
                image = shifted(cover(clean, False, mark), 0.75, 0.75)
                for _ in range(3):
                    view.observe(image)
                    self.assertFalse(view.last_position_matches)
                    self.assertEqual(view.board.fen(), chess.STARTING_FEN)
                self.assertIsNone(view.observe(clean))
                self.assertEqual(view.observe(clean).moves, ['e2e4'])

    def test_one_displaced_piece_does_not_move_the_grid(self):
        board = chess.Board()
        # Use the single-scale reference. The built-in bank contains
        # extra scales and can already recognize this shifted bishop.
        clean = custom(board)
        view = BoardTracker(clean, None, templates=BoardTracker.learn_reference(clean))
        bad = clean.copy()
        bad[:60, 120:180] = shifted(clean[:60, 120:180], 1, 1)
        for _ in range(3):
            view.observe(bad)
            self.assertFalse(view.last_position_matches)
        self.assertIsNone(view.observe(clean))
        self.assertTrue(view.last_position_matches)

    def test_weak_separation_is_not_evidence_for_a_global_correction(self):
        # This geometric set has nearly identical silhouettes. A shift can
        # change which symbol is nearest. Keep its original ambiguity gate.
        board = chess.Board()
        bank = BoardTracker.learn_reference(render(board))
        with self.assertRaises(CalibrationError):
            BoardTracker(shifted(render(board), 1, 1), False, templates=bank)

"""Offline calibration with pale squares and independently painted piece designs."""

import tempfile
import unittest
from pathlib import Path

import chess
import chess.svg
import cv2
import numpy as np
from PySide6.QtCore import QByteArray
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from test_tracker import render

from piece_templates import import_reference_image
from study_import import DocumentReader
from tools.visibility_matrix import BADGES, PATCHES, cover
from tracker import BoardTracker, CalibrationError


def silver(board, side, shade, flipped):
    drawing = chess.svg.board(
        board=board,
        orientation=not flipped,
        coordinates=False,
        colors={'square light': '#' + f'{shade:02x}' * 3, 'square dark': '#999999'},
    )
    image = QImage(side, side, QImage.Format.Format_RGB888)
    with QPainter(image) as painter:
        QSvgRenderer(QByteArray(drawing.encode())).render(painter)
    rows = np.frombuffer(image.constBits(), np.uint8).reshape(side, image.bytesPerLine())
    return rows[:, : side * 3].reshape(side, side, 3).copy()


def striped_queens(board, flipped, *, stripe=3, damaged=False):
    """A distinctive wide crown, with a dark pattern on the White queen."""
    image = render(board, flipped)
    wood = [(200, 185, 110), (135, 120, 90)]
    for original, color in zip(((180, 190, 170), (85, 110, 90)), wood, strict=True):
        image[np.all(image == original, axis=-1)] = color
    for white in (False, True):
        (square,) = board.pieces(chess.QUEEN, white)
        row, col = divmod(square ^ (7 if flipped else 56), 8)
        tile = image[60 * row : 60 * row + 60, 60 * col : 60 * col + 60]
        ink = 235 if white else 12
        tile[12:32, 13:48] = ink
        tile[9:15, 15:18] = tile[9:15, 40:43] = ink
        if white:
            y, x = np.indices((60, 60))
            tile[(tile[..., 0] == ink) & ((x + 2 * y) % 9 < stripe)] = 12
            if damaged:
                tile[12:24, 10:35] = wood[(row + col) % 2]
    return image


class CalibrationTests(unittest.TestCase):
    def test_same_color_badge_cannot_extend_a_queen_outline(self):
        for flipped in (False, True):
            clean = striped_queens(chess.Board(), flipped, stripe=0)
            x, y = (240, 0) if flipped else (180, 420)
            changed = clean.copy()
            tile = changed[y : y + 60, x : x + 60]
            cv2.circle(tile, (28, 32), 12, (12,) * 3, -1, cv2.LINE_AA)
            cv2.line(tile, (21, 27), (33, 38), (235,) * 3, 2)
            repeated = cover(cover(clean, flipped, ('d1', 0.2, (12,) * 3)), flipped, ('e1', 0.2, (12,) * 3))
            for label, dirty in [('shared palette', changed), ('repeated icon', repeated)]:
                with self.subTest(flipped=flipped, artwork=label):
                    with self.assertRaises(CalibrationError):
                        BoardTracker.propose_reference(dirty)

    def test_pale_grid_rounding_never_fills_empty_squares(self):
        board = chess.Board()
        for side in (271, 273, 483, 487):
            for flipped in (False, True):
                with self.subTest(side=side, flipped=flipped):
                    image = silver(board, side, 230, flipped)
                    features = BoardTracker.features(image)
                    self.assertLessEqual(max(square[..., 0].mean() for square in features[16:48]), 0.025)
                    view = BoardTracker(image, None, remember_theme=False)
                    self.assertEqual(view.board.fen(), chess.STARTING_FEN)
                    self.assertEqual(view.black_bottom, flipped)
                    self.assertFalse(view.learned_start)

    def test_partially_recognized_rooks_cannot_be_learned_as_knights(self):
        exchanged = chess.Board('nrbqkbrn/pppppppp/8/8/8/8/PPPPPPPP/NRBQKBRN w - - 24 13')
        for flipped in (False, True):
            with self.subTest(flipped=flipped):
                # A gray ink shift retains only a subset of the familiar glyphs.
                changed = np.maximum(silver(exchanged, 480, 238, flipped), 30)
                with self.assertRaises(CalibrationError):
                    BoardTracker.propose_reference(changed)
                start = np.maximum(silver(chess.Board(), 480, 238, flipped), 30)
                bank = BoardTracker.learn_reference(start, flipped)
                reread = BoardTracker(changed, flipped, templates=bank)
                self.assertEqual(reread.board.board_fen(), exchanged.board_fen())

    def test_unfamiliar_set_does_not_certify_a_unique_stroke_inside_a_crown(self):
        # A badge may reuse both primary piece colors. Its narrow diagonal
        # mark is too small to form a flat panel and has no peer on the board.
        for flipped in (False, True):
            clean = striped_queens(chess.Board(), flipped, stripe=0)
            for square, ink in (('d1', 12), ('e1', 235), ('d8', 12), ('e8', 235)):
                with self.subTest(square=square, flipped=flipped):
                    image = cover(clean, flipped, (square, 0.16, (ink,) * 3))
                    with self.assertRaises(CalibrationError):
                        BoardTracker.propose_reference(image)

    def test_grid_border_cannot_flood_a_whole_pale_square(self):
        for flipped in (False, True):
            image = render(chess.Board(), flipped)
            image[np.all(image == [180, 190, 170], axis=-1)] = 238
            image[np.all(image == 235, axis=-1)] = 204
            grid = image.copy()
            for row in range(8):
                for column in range(8):
                    x, y = column * 60, row * 60
                    cv2.rectangle(grid, (x, y), (x + 59, y + 59), (92,) * 3, 1)
            with self.subTest(flipped=flipped):
                bank, side = BoardTracker.propose_reference(grid)
                self.assertEqual(side, flipped)
                view = BoardTracker(image, flipped, templates=bank)
                self.assertEqual(view.board.fen(), chess.STARTING_FEN)

    def test_badged_king_does_not_certify_an_exchanged_back_rank(self):
        exchanged = chess.Board()
        for san in (
            'Na3 Na6 Rb1 Rb8 Nb5 Nb4 Nd4 Nd5 Nb3 Nb6 Na1 Na8 Nh3 Nh6 Rg1 Rg8 Ng5 Ng4 Ne4 Ne5 Ng3 Ng6 Nh1 Nh8'
        ).split():
            exchanged.push_san(san)
        self.assertNotEqual(exchanged.board_fen(), chess.STARTING_BOARD_FEN)
        for flipped in (False, True):
            for board in (chess.Board(), exchanged):
                with self.subTest(flipped=flipped, board=board.board_fen()):
                    image = cover(silver(board, 480, 238, flipped), flipped, ('e8', 0.20, (255,) * 3))
                    with self.assertRaises(CalibrationError):
                        BoardTracker.propose_reference(image)
                    with self.assertRaises(CalibrationError):
                        BoardTracker.learn_reference(image, flipped)

    def test_badged_queen_cannot_overwrite_existing_profile(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            image = root / 'queen.png'
            for flipped in (False, True):
                with self.subTest(flipped=flipped):
                    profile = root / f'{flipped}.npz'
                    clean = striped_queens(chess.Board(), flipped, stripe=0)
                    bank = BoardTracker.learn_reference(clean, flipped)
                    BoardTracker.save_profile(profile, bank, reference=True)
                    before = profile.read_bytes()
                    bad = cover(clean, flipped, ('d1', 0.20, (12,) * 3))
                    self.assertTrue(
                        QImage(bad.data, 480, 480, 480 * 3, QImage.Format.Format_RGB888).save(str(image))
                    )
                    reader = DocumentReader(image, profile, reference=True)
                    reader.run()
                    self.assertIsNotNone(reader.error)
                    self.assertIsNone(reader.reference_sample)
                    with self.assertRaises(CalibrationError):
                        import_reference_image(image, None, profile, choose_side=lambda _, flip=flipped: flip)
                    self.assertEqual(profile.read_bytes(), before)
                    held = BoardTracker(clean, None, profile_path=profile, remember_theme=False)
                    self.assertEqual(held.board.fen(), chess.STARTING_FEN)
                    self.assertFalse(held.learned_start)

    def test_known_white_pieces_on_pale_squares_retain_their_interiors(self):
        for shade in (230, 238, 246, 255):
            for i, size in enumerate((240, 320, 480, 647, 800)):
                flipped = bool(i % 2)
                with self.subTest(shade=shade, size=size, flipped=flipped):
                    board = chess.Board()
                    view = BoardTracker(silver(board, size, shade, flipped), None, remember_theme=False)
                    self.assertFalse(view.learned_start)
                    self.assertEqual(view.black_bottom, flipped)
                    self.assertEqual(view.board.fen(), board.fen())
                    board.push_san('e4')
                    moved = silver(board, size, shade, flipped)
                    self.assertIsNone(view.observe(moved))
                    self.assertEqual(view.observe(moved).moves, ['e2e4'])
                    self.assertEqual(view.board.fen(), board.fen())

    def test_light_interior_recovery_preserves_obstruction_evidence(self):
        board = chess.Board()
        advanced = board.copy()
        advanced.push_san('e4')
        for flipped in (False, True):
            opening = silver(board, 480, 238, flipped)
            clean = silver(advanced, 480, 238, flipped)
            for patch in (BADGES['red'], BADGES['cream'], PATCHES['pale panel'], PATCHES['small empty']):
                with self.subTest(square=patch[0], flipped=flipped):
                    view = BoardTracker(opening, None, remember_theme=False)
                    hidden = cover(clean, flipped, patch)
                    with self.assertRaises(CalibrationError):
                        BoardTracker(hidden, None, remember_theme=False)
                    for _ in range(3):
                        view.observe(hidden)
                        self.assertFalse(view.last_position_matches)
                        self.assertEqual(view.board.fen(), board.fen())
                    self.assertIsNone(view.observe(clean))
                    self.assertEqual(view.observe(clean).moves, ['e2e4'])

    def test_decorated_queen_requires_matching_outline_and_army(self):
        for flipped in (False, True):
            with self.subTest(flipped=flipped):
                board = chess.Board()
                opening = striped_queens(board, flipped)
                bank, side = BoardTracker.propose_reference(opening)
                self.assertIs(side, flipped)
                for san in ('d4', 'd5', 'Qd3'):
                    board.push_san(san)
                view = BoardTracker(striped_queens(board, flipped), flipped, templates=bank)
                self.assertEqual(view.board.board_fen(), board.board_fen())

    def test_unrecognizable_queen_cannot_certify_an_opening(self):
        for flipped in (False, True):
            for change in ({'stripe': 6}, {'damaged': True}):
                with self.subTest(flipped=flipped, change=change):
                    opening = striped_queens(chess.Board(), flipped, **change)
                    with self.assertRaises(CalibrationError):
                        BoardTracker.propose_reference(opening)
                    with self.assertRaises(CalibrationError):
                        BoardTracker(opening, None, remember_theme=False)

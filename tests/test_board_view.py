"""Pixel, geometry, keyboard and pointer assertions on an offscreen study widget."""

import itertools
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import chess
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from analysis import Evaluation, Line, Snapshot
from board_layout import Layout
from board_view import BoardView, font
from preferences import LIMITS, Options


def example(board, moves=('e2e4', 'd2d4', 'g1f3'), scores=(140, 110, 30)):
    rows = []
    for uci, score in zip(moves, scores, strict=True):
        move = chess.Move.from_uci(uci)
        value = Evaluation(cp=score) if type(score) is int else score
        rows.append(Line(uci, board.san(move), value, (board.san(move),), 14))
    return Snapshot(board.fen(), tuple(rows), rows[0])


class BoardViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.view = BoardView(Options())
        self.view.resize(710, 652)
        self.addCleanup(self.view.close)

    def render(self, scale=1):
        view = self.view
        image = QImage(round(view.width() * scale), round(view.height() * scale), QImage.Format.Format_RGB32)
        image.setDevicePixelRatio(scale)
        image.fill(QColor('#101824'))
        view.render(image)
        return image

    def test_geometry_roundtrip_edges_orientations_and_bar_sides(self):
        for w, h, flip, right, visible in itertools.product(
            (342, 600, 950), (308, 660), (False, True), (False, True), (False, True)
        ):
            view = Layout.fit(w, h, Options(bar_right=right, bar_visible=visible), flip)
            self.assertEqual(view.board.height(), view.board.width())
            self.assertEqual(view.bar.isEmpty(), not visible)
            if visible:
                self.assertEqual(view.bar.height(), view.board.height())
                self.assertEqual(view.bar.left() > view.board.right(), right)
                self.assertFalse(view.board.intersects(view.bar))
                self.assertIsNone(view.at(view.bar.center()))
            for square in chess.SQUARES:
                center = view.cell(square).center()
                self.assertEqual(view.at(center), square)
            self.assertEqual(view.at(view.board.topLeft()), chess.H1 if flip else chess.A8)
            self.assertIsNone(view.at(view.board.bottomRight()))
            self.assertIsNone(view.at(view.board.topLeft() - QPointF(1, 0)))

    def test_signed_bar_rank_colors_and_high_dpi_pixels(self):
        board = self.view.board
        snapshot = example(board)
        self.assertTrue(QFontMetrics(font(13)).inFont('5'))
        for flip, right, alternative in itertools.product((False, True), repeat=3):
            self.view.configure(Options(bar_right=right, alternative_colors=alternative))
            self.view.set_position(board, flip)
            self.view.set_snapshot(snapshot)
            self.assertGreater(self.view.fraction, 0.5)
            bar = self.view.layout_info.bar
            markers = self.view.markers
            self.assertEqual([m.text for m in markers], ['+1.4', '+1.1', '+0.3'])
            self.assertEqual([m.rank for m in markers], [1, 2, 3])
            for scale in (1, 1.25, 1.5, 2):
                picture = self.render(scale)
                top = picture.pixelColor(round(bar.center().x() * scale), round((bar.top() + 40) * scale))
                bottom = picture.pixelColor(round(bar.center().x() * scale), round((bar.bottom() - 40) * scale))
                self.assertEqual(top.lightness() > bottom.lightness(), flip)
                for marker, color in zip(markers, self.view.options.colors, strict=True):
                    coordinate = QPointF(marker.label.left() + 6, marker.label.center().y()) * scale
                    pixel = picture.pixelColor(coordinate.toPoint())
                    self.assertEqual(pixel.name(), color)

    def test_missing_stale_terminal_and_animation_invalidation(self):
        view = self.view
        board = chess.Board()
        view.show()
        view.set_snapshot(example(board, scores=(Evaluation(mate=-5), 110, None)))
        self.assertEqual([m.text for m in view.markers], ['-M5', '+1.1', '—'])
        self.assertEqual(view.transition.endValue(), 0.0)
        QTest.qWait(55)
        self.assertLess(view.fraction, 0.5)
        view.set_snapshot(None)
        self.assertIsNone(view.fraction)
        self.assertFalse(view.markers)
        QTest.qWait(195)
        self.assertIsNone(view.fraction)
        self.assertIsNone(view.snapshot)
        ended = chess.Board('7k/5Q2/6K1/8/8/8/8/8 b - - 0 1')
        view.set_position(ended, True)
        view.set_snapshot(example(board))
        self.assertFalse(view.markers)
        view.set_snapshot(Snapshot.terminal(ended))
        self.assertEqual(view.snapshot.evaluation.text, '1/2-1/2')
        self.assertEqual(view.fraction, 0.5)
        self.assertFalse(view.markers)
        buttons = []
        view.move_requested.connect(buttons.append)
        view.choose(chess.F7)
        self.assertFalse(buttons)

    def test_coincident_promotions_keep_rank_piece_and_score_legible(self):
        for flip, file, size in itertools.product((False, True), ('a', 'h'), (10, 13, 20)):
            board = chess.Board('4k3/P6P/8/8/8/8/8/4K3 w - - 0 1')
            moves = tuple(file + '7' + file + '8' + piece for piece in 'qrn')
            self.view.resize(380, 310)
            self.view.configure(Options(label_size=size, bar_width=72, indicator_width=18))
            self.view.set_position(board, flip)
            self.view.set_snapshot(example(board, moves, (Evaluation(mate=3), 140, -20)))
            markers = self.view.markers
            self.assertEqual([m.text for m in markers], ['=Q M3', '=R +1.4', '=N -0.2'])
            for a, b in itertools.combinations(markers, 2):
                self.assertFalse(a.label.intersects(b.label))
                self.assertNotEqual(a.tip, b.tip)
            for marker in markers:
                self.assertTrue(self.view.layout_info.board.contains(marker.label))
                self.assertFalse(marker.label.contains(marker.tip))
                self.assertFalse(marker.label.contains(marker.start))

    def test_custom_count_visibility_and_empty_scores(self):
        self.view.set_snapshot(example(self.view.board, scores=(None, None, None)))
        self.assertIsNone(self.view.fraction)
        self.assertEqual(self.view.markers[0].text, '—')
        self.view.configure(Options(candidate_count=1, opacity=25, indicator_width=3))
        self.assertEqual(len(self.view.markers), 1)
        self.assertEqual(self.view.markers[0].width, 3)
        self.view.configure(Options(bar_visible=False, candidates_visible=False))
        self.assertFalse(self.view.markers)
        self.assertTrue(self.view.layout_info.bar.isEmpty())
        self.render()

    def test_lanes_and_crowded_promotion_labels_never_hide_arrow_tips(self):
        options = Options(label_size=20, bar_width=72, indicator_width=18)
        self.view.configure(options)
        for fen, moves in (
            ('7k/2PPP3/8/8/8/8/8/4K3 w - - 0 1', ('d7d8q', 'd7d8r', 'd7d8b')),
            ('7k/1PPPPP2/8/1RBQ1N2/8/8/8/4K3 w - - 0 1', ('d5e5', 'd7d8b', 'b7b8q')),
            (chess.STARTING_FEN, ('d2d3', 'b2b4', 'd2d4')),
        ):
            board = chess.Board(fen)
            self.assertTrue(board.is_valid())
            for (width, height), flip in itertools.product(((342, 300), (410, 378), (710, 652)), (False, True)):
                self.view.resize(width, height)
                self.view.set_position(board, flip)
                self.view.set_snapshot(example(board, moves, (140, 110, 90)))
                markers = self.view.markers
                self.assertEqual(len(markers), 3)
                for a, b in itertools.combinations(markers, 2):
                    self.assertFalse(a.label.intersects(b.label))
                for a, b in itertools.product(markers, repeat=2):
                    self.assertTrue(self.view.layout_info.board.contains(a.label))
                    self.assertFalse(a.label.contains(b.tip))
                    self.assertFalse(a.label.contains(b.start))

    def test_pointer_drag_keyboard_flip_and_promotion(self):
        view = self.view
        board = chess.Board()
        view.set_position(board, False)
        moves = []
        view.move_requested.connect(moves.append)
        for key in (Qt.Key.Key_Space, Qt.Key.Key_Up, Qt.Key.Key_Up, Qt.Key.Key_Return):
            QTest.keyClick(view, key)
        self.assertEqual(moves.pop()[0].uci(), 'e2e4')
        view.flip(True)
        QTest.keyClick(view, Qt.Key.Key_Right)
        self.assertEqual(view.cursor, chess.D4)
        QTest.keyClick(view, Qt.Key.Key_Escape)
        for square in (chess.D2, chess.D4):
            QTest.mouseClick(
                view, Qt.MouseButton.LeftButton, pos=view.layout_info.cell(square).center().toPoint()
            )
        self.assertEqual(moves.pop()[0].uci(), 'd2d4')
        view.set_position(chess.Board('7k/P7/8/8/8/8/8/7K w - - 0 1'), False)
        QTest.mousePress(
            view, Qt.MouseButton.LeftButton, pos=view.layout_info.cell(chess.A7).center().toPoint()
        )
        QTest.mouseRelease(
            view, Qt.MouseButton.LeftButton, pos=view.layout_info.cell(chess.A8).center().toPoint()
        )
        self.assertEqual({move.uci() for move in moves.pop()}, {'a7a8q', 'a7a8r', 'a7a8b', 'a7a8n'})
        self.assertTrue(view.board.turn)


class PreferencesTests(unittest.TestCase):
    def test_limits_roundtrip_and_invalid_values(self):
        for key, (low, high) in LIMITS.items():
            for bad in (low - 1, high + 1, True, None, '1'):
                with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                    replace(Options(), **{key: bad})
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'preferences.json'
            self.assertEqual(Options.load(path), Options())
            expected = Options(dark=False, language='tr', depth=14, candidate_count=2, threads=3)
            expected.save(path)
            self.assertEqual(Options.load(path), expected)
            for value in ('{}[]', '[]', '{"dark":0}', '{"language":"fr"}', '{"engine":"program.exe"}'):
                path.write_text(value, encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'Invalid settings'):
                    Options.load(path)

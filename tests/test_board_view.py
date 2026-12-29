"""Pixel, geometry, keyboard and pointer assertions on an offscreen study widget."""

import itertools
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import chess
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QImage
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication

from analysis import Evaluation, Line, Snapshot
from board_layout import Layout
from board_view import BoardView, font
from preferences import LIMITS, Options
from tools.label_matrix import shaft_fraction, tip_distance


def example(board, moves=('e2e4', 'd2d4', 'g1f3'), scores=(140, 110, 30)):
    rows = []
    for uci, score in zip(moves, scores, strict=True):
        move = chess.Move.from_uci(uci)
        value = Evaluation(cp=score) if type(score) is int else score
        rows.append(Line(uci, board.san(move), value, (board.san(move),), 14))
    return Snapshot(board.fen(), tuple(rows), rows[0])


class MeasurementTests(unittest.TestCase):
    def test_centerline_fraction_excludes_tangents_and_handles_reversal(self):
        box = QRectF(2, 2, 4, 4)
        for start, tip, expected in (
            ((0, 0), (8, 8), 0.5),
            ((3, 4), (4, 5), 1),
            ((4, 0), (4, 8), 0.5),
            ((0, 3), (4, 3), 0.5),
            ((0, 2), (8, 2), 0),
            ((0, 4), (4, 0), 0),
            ((3, 4), (3, 4), 0),
            ((0, 3), (100, 3), 0.04),
        ):
            for a, b in ((start, tip), (tip, start)):
                with self.subTest(a=a, b=b):
                    self.assertAlmostEqual(shaft_fraction(box, QPointF(*a), QPointF(*b)), expected)

    def test_tip_distance_uses_the_nearest_edge_or_corner(self):
        box = QRectF(2, 2, 4, 4)
        self.assertEqual(tip_distance(box, QPointF(3, 3)), 0)
        self.assertEqual(tip_distance(box, QPointF(1, 3)), 1)
        self.assertEqual(tip_distance(box, QPointF(9, 10)), 5)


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
        # Wait for an actual animation tick, even on a loaded Windows runner.
        self.assertTrue(QSignalSpy(view.transition.valueChanged).wait(1000))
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

    def test_selection_reveals_legal_targets_without_losing_analysis(self):
        view = self.view
        view.resize(342, 300)
        view.configure(Options(label_size=20, bar_width=72, indicator_width=18))
        board = view.board
        snap = example(board)
        view.set_snapshot(snap)
        original = self.render()
        for source in (chess.E2, chess.A1):
            with self.subTest(source=source):
                view.choose(source)
                self.assertEqual(view.selected, source)
                self.assertFalse(view.markers)
                self.assertIs(view.snapshot, snap)
                self.assertEqual(view.fraction, snap.evaluation.white_fraction)
                selected = self.render()
                view.configure(replace(view.options, candidates_visible=False))
                self.assertEqual(selected, self.render())
                view.configure(replace(view.options, candidates_visible=True))
                QTest.keyClick(view, Qt.Key.Key_Escape)
                self.assertIsNone(view.selected)
                self.assertEqual(len(view.markers), 3)
                self.assertEqual(self.render(), original)

    def test_label_placement_is_stable_when_the_board_origin_moves_one_pixel(self):
        view = self.view
        board = view.board
        for san in 'e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6'.split():
            board.push_san(san)
        view.set_position(board, True)
        view.set_snapshot(example(board, ('d2d3', 'b2b4', 'd2d4'), (20, 6, 0)))
        for pitch in (35, 42, 73):
            with self.subTest(pitch=pitch):
                view.resize(8 * pitch + 130, 8 * pitch + 28)
                initial = view.markers
                view.resize(view.width() + 2, view.height() + 2)
                self.assertEqual(view.layout_info.pitch, pitch)
                for previous, current in zip(initial, view.markers, strict=True):
                    self.assertEqual(previous.label.translated(1, 1), current.label)

    def test_short_italian_study_labels_leave_the_pieces_visible(self):
        board = chess.Board()
        for san in 'e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6'.split():
            board.push_san(san)
        snapshot = example(board, ('d2d3', 'b2b4', 'd2d4'), (20, 6, 0))
        self.view.setMinimumHeight(232)
        for pitch, flipped in itertools.product((30, 42, 73), (False, True)):
            with self.subTest(pitch=pitch, flipped=flipped):
                self.view.resize(8 * pitch + 130, 8 * pitch + 28)
                self.view.set_position(board, flipped)
                self.view.set_snapshot(snapshot)
                layout, markers = self.view.layout_info, self.view.markers
                self.assertEqual(layout.pitch, pitch)
                self.assertEqual([m.text for m in markers], ['+0.2', '+0.06', '0.0'])
                for marker in markers:
                    self.assertTrue(layout.board.contains(marker.label))
                    for square in board.piece_map():
                        inset = 0.14 * pitch
                        artwork = layout.cell(square).adjusted(inset, inset, -inset, -inset)
                        self.assertFalse(
                            marker.label.intersects(artwork),
                            f'Rank {marker.rank} obscures {chess.square_name(square)}',
                        )
                    for other in markers:
                        self.assertFalse(marker.label.contains(other.tip))
                        self.assertFalse(marker.label.contains(other.start))
                        # At 30 px the first score used to bisect the b4 arrow.
                        for step in range(1, 12):
                            point = other.start + (other.tip - other.start) * (step / 12)
                            self.assertFalse(
                                marker.label.contains(point),
                                f'Rank {marker.rank} crosses the shaft of rank {other.rank}',
                            )
                    # Compare the nearest label edge with the arrow, not its center.
                    self.assertTrue(
                        marker.label.adjusted(-2 * pitch, -2 * pitch, 2 * pitch, 2 * pitch).contains(marker.tip)
                    )
                for a, b in itertools.combinations(markers, 2):
                    self.assertFalse(a.label.intersects(b.label))

    def test_focus_preserves_score_ink_and_marks_both_axes(self):
        view = self.view
        view.resize(442, 444)
        board = chess.Board()
        for flipped, dark, scale in itertools.product((False, True), (False, True), (1, 2)):
            with self.subTest(flipped=flipped, dark=dark, scale=scale):
                view.configure(Options(dark=dark, bar_visible=False))
                view.set_position(board, flipped)
                view.set_snapshot(example(board))
                view.cursor = chess.F3
                layout = view.layout_info
                cell = layout.cell(chess.F3)
                with patch.object(view, 'hasFocus', return_value=False):
                    plain = self.render(scale)
                with patch.object(view, 'hasFocus', return_value=True):
                    focused = self.render(scale)
                box = view.markers[2].label
                score = box.adjusted(box.height(), 0, -7, 0)
                ink = []
                for y in range(round(score.top() * scale), round(score.bottom() * scale)):
                    for x in range(round(score.left() * scale), round(score.right() * scale)):
                        if min(plain.pixelColor(x, y).getRgb()[:3]) >= 200:
                            ink.append((x, y))
                self.assertGreater(len(ink), 20)
                self.assertTrue(all(plain.pixel(x, y) == focused.pixel(x, y) for x, y in ink))
                rank = QPointF(layout.board.left() - 12, cell.center().y())
                file = QPointF(cell.center().x(), layout.board.bottom() + 11)
                for point in (cell.center(), rank, file):
                    width = 52 if point == cell.center() else 16
                    x, y = (point * scale).toPoint().toTuple()
                    side = width * scale
                    region = (x - side // 2, y - side // 2, side, side)
                    self.assertNotEqual(plain.copy(*region), focused.copy(*region))

    def test_corner_move_keeps_its_rank_and_score_when_placed_first(self):
        board = chess.Board('1nbk4/r1pp2r1/pp2p1p1/7p/1qPB4/Pn1Pb1PP/3RPPBR/1N2K1N1 w - - 2 25')
        moves = ('d4c5', 'g2f3', 'g2h1')
        self.assertTrue(board.is_valid())
        self.assertTrue(all(board.parse_uci(move) in board.legal_moves for move in moves))
        snapshot = example(board, moves, (-10656, -13367, -17934))
        view, pitch = self.view, 29
        view.setMinimumSize(230, 230)
        view.configure(Options(bar_visible=False, label_size=18))
        view.resize(8 * pitch + 26, 8 * pitch + 28)
        view.set_position(board, False)
        view.set_snapshot(snapshot)
        self.assertEqual(view.layout_info.pitch, pitch)
        markers = view.markers
        self.assertEqual([m.rank for m in markers], [1, 2, 3])
        for marker, line in zip(markers, snapshot.lines, strict=True):
            self.assertEqual(marker.text, line.evaluation.text)
            cell = view.layout_info.cell(chess.Move.from_uci(line.uci).to_square)
            self.assertTrue(cell.contains(marker.tip))
            margin = 3 * pitch
            self.assertTrue(marker.label.adjusted(-margin, -margin, margin, margin).contains(marker.tip))
            for other in markers:
                self.assertFalse(marker.label.contains(other.tip))
                self.assertFalse(marker.label.contains(other.start))
        for a, b in itertools.combinations(markers, 2):
            self.assertFalse(a.label.intersects(b.label))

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

    def test_compact_promotion_scores_preserve_the_kings_in_both_orientations(self):
        view = self.view
        view.setMinimumSize(230, 230)
        view.configure(Options(bar_visible=False, label_size=20, indicator_width=18))
        board = chess.Board('7k/2PPP3/8/8/8/8/8/4K3 w - - 0 1')
        moves = ('d7d8q', 'd7d8r', 'd7d8b')
        for scores, pitch, flipped in itertools.product(
            ((140, 110, 30), (12345, 9876, -30000)), (26, 28, 30, 38, 52), (False, True)
        ):
            with self.subTest(pitch=pitch, scores=scores, flipped=flipped):
                view.resize(8 * pitch + 26, 8 * pitch + 28)
                view.set_position(board, flipped)
                view.set_snapshot(example(board, moves, scores))
                markers = view.markers
                self.assertEqual([m.text[:2] for m in markers], ['=Q', '=R', '=B'])
                for square in (chess.H8, chess.E1):
                    inset = 0.14 * pitch
                    king = view.layout_info.cell(square).adjusted(inset, inset, -inset, -inset)
                    for marker in markers:
                        self.assertFalse(marker.label.intersects(king))

    def test_three_captures_on_one_square_leave_the_pieces_clear_at_default_size(self):
        board = chess.Board('r1bqk2r/pppp1ppp/2n2n2/8/2BPP3/5N2/PP1b1PPP/RN1QK2R w KQkq - 0 8')
        snapshot = example(board, ('b1d2', 'e1d2', 'd1d2'), (140, 110, 30))
        for flipped in (False, True):
            self.view.resize(8 * 52 + 130, 8 * 52 + 28)
            self.view.set_position(board, flipped)
            self.view.set_snapshot(snapshot)
            markers = self.view.markers
            self.assertEqual(len(markers), 3)
            self.assertEqual(self.view.layout_info.pitch, 52)
            inset = 0.14 * self.view.layout_info.pitch
            for square in board.piece_map():
                cell = self.view.layout_info.cell(square).adjusted(inset, inset, -inset, -inset)
                self.assertFalse(any(marker.label.intersects(cell) for marker in markers))

    def test_long_scores_on_small_boards_protect_all_arrows_before_proximity(self):
        view = self.view
        view.setMinimumSize(230, 230)
        view.configure(Options(bar_visible=False, label_size=20, indicator_width=18))
        examples = (
            ('7k/1PPPPP2/8/1RBQ1N2/8/8/8/4K3 w - - 0 1', ('d5e5', 'd7d8b', 'b7b8q'), (12345, 9876, -30000)),
            (
                'r1bqk2r/pppp1ppp/2n2n2/8/2BPP3/5N2/PP1N1PPP/R2QK2R b KQkq - 0 8',
                ('c6d4', 'd7d5', 'f6g8'),
                (-30000, -9876, 12345),
            ),
        )
        for (fen, moves, scores), pitch, flipped in itertools.product(examples, (26, 27, 28), (False, True)):
            with self.subTest(moves=moves, pitch=pitch, flipped=flipped):
                board = chess.Board(fen)
                view.resize(8 * pitch + 26, 8 * pitch + 28)
                view.set_position(board, flipped)
                view.set_snapshot(example(board, moves, scores))
                markers = view.markers
                self.assertEqual(len(markers), 3)
                for a, b in itertools.product(markers, repeat=2):
                    self.assertFalse(a.label.contains(b.tip))
                    self.assertFalse(a.label.contains(b.start))
                    if a is not b:
                        self.assertFalse(a.label.intersects(b.label))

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

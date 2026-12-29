"""Automatic application checks with synthetic frames and no native screen capture."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import chess
import chess.engine
import cv2
from PySide6.QtCore import QPointF, QRect, QSettings, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from test_board_view import example
from test_piece_copies import coordinate_board
from test_tracker import render_svg

from analysis import Evaluation, Iteration
from auto_app import AutoWindow
from board_locator import BoardRegion
from engine import Analyzer
from piece_templates import rank_orientation
from practice_overlay import source_window
from practice_startup import GAME_KEY, GAME_LIFETIME, load_game, restore_startup
from recognition import State


class PracticeHarness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.settings = QSettings(str(self.home / 'practice.ini'), QSettings.Format.IniFormat)
        self.enterContext(patch('auto_app.QSettings', return_value=self.settings))
        self.detect = self.enterContext(patch.object(AutoWindow, 'begin_detection'))
        self.enterContext(patch.object(AutoWindow, '_capture', side_effect=AssertionError('No desktop capture')))
        self.search = self.enterContext(patch.object(Analyzer, 'start'))
        self.window = self.open_window()
        self.window.engine.setText(__file__)

    def open_window(self):
        window = AutoWindow()
        self.addCleanup(window.close)
        window.profile_path = self.home / 'theme.npz'
        return window

    def locate(self, frame, x=24):
        w = self.window
        screen = w.selected_display
        geometry = screen.geometry()
        w.detect_geometry = (geometry, geometry.width(), geometry.height(), screen.devicePixelRatio())
        region = BoardRegion(x, 28, len(frame))
        with patch.object(w, '_screenshot', return_value=frame):
            w.detection_done(region, w.locator_generation)
            w.detection_done(region, w.locator_generation)

    def observe(self, frame, count=2):
        w = self.window
        with patch.object(w, '_screenshot', return_value=frame):
            for _ in range(count):
                w.tick()

    def start(self, frame):
        w = self.window
        w.start_button.click()
        w.timer.stop()
        self.locate(frame)
        self.observe(frame)

    def picture(self, scale=1.25):
        overlay = self.window.overlay
        image = QImage(round(overlay.width()*scale), round(overlay.height()*scale),
                       QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(scale)
        image.fill(Qt.GlobalColor.transparent)
        overlay.render(image)
        return image

class PracticeTests(PracticeHarness):
    def test_ranked_overlay_pixels_bar_toggle_scaling_and_orientation(self):
        w = self.window
        board = chess.Board()
        w.new_game_button.click()
        self.start(render_svg(board))
        self.assertTrue(w.evaluation_bar.isChecked())
        self.assertEqual(w.evaluation_bar.text(), 'Evaluation bar')
        view = w.overlay
        snapshot = example(board)
        w.worker.snapshot.emit(snapshot)
        self.assertIs(view.snapshot, snapshot)
        self.assertEqual(view.moves, ['e2e4', 'd2d4', 'g1f3'])
        self.assertIn('1. e4 (+1.4)', w.status.text())
        self.assertIn('2. d4 (+1.1)', w.status.text())
        self.assertIn('3. Nf3 (+0.3)', w.status.text())
        self.assertTrue(view.bar.left() > view.board_area.right())
        with patch.object(view, 'update', wraps=view.update) as update:
            w.worker.snapshot.emit(snapshot)
            self.observe(render_svg(board))
            update.assert_not_called()
        self.assertEqual(self.search.call_count, 1)
        w.language.toggle_button.click()
        self.assertEqual(w.evaluation_bar.text(), 'Değerlendirme çubuğu')
        w.evaluation_bar.click()
        self.assertTrue(view.bar.isEmpty())
        self.assertEqual(view.geometry(), view.board_area)
        self.assertFalse(self.open_window().evaluation_bar.isChecked())
        w.evaluation_bar.click()
        self.assertIs(view.snapshot, snapshot)
        self.assertEqual(self.search.call_count, 1)
        for flipped in (False, True):
            if flipped:
                frame = cv2.resize(render_svg(board, True), (400, 400))
                self.locate(frame, x=140)
                self.observe(frame)
                w.worker.snapshot.emit(snapshot)
                self.assertTrue(view.bar.right() < view.board_area.left())
            self.assertEqual(view.black_bottom, flipped)
            self.assertEqual(view.bar.width(), 24)
            self.assertEqual(view.width(), view.board_area.width()+41)
            self.assertEqual(view.height(), view.board_area.height())
            self.assertEqual([m.text for m in view.markers], ['+1.4', '+1.1', '+0.3'])
            self.assertEqual([m.rank for m in view.markers], [1, 2, 3])
            image = self.picture()
            scale = image.devicePixelRatio()
            bar = view.layout_info.bar
            top = image.pixelColor(round(bar.center().x()*scale), round(40*scale))
            bottom = image.pixelColor(round(bar.center().x()*scale), round((bar.height()-40)*scale))
            self.assertEqual(top.lightness() > bottom.lightness(), flipped)
            for marker, color in zip(view.markers, ('#27ca78', '#ff982c', '#f4535f'), strict=True):
                self.assertLessEqual(marker.width, 4)
                self.assertLessEqual(marker.label.height(), 19)
                # Sample inside the compact rank circle, left of its glyph.
                chip = QPointF(marker.label.left()+4, marker.label.center().y()) * scale
                self.assertEqual(image.pixelColor(chip.toPoint()).name(), color)
                tip = chess.Move.from_uci(view.moves[marker.rank-1]).to_square
                self.assertTrue(view.layout_info.cell(tip).contains(marker.tip))
                self.assertTrue(view.layout_info.board.contains(marker.label))
                self.assertFalse(any(marker.label.intersects(other.label) for other in view.markers if other != marker))
        w.stop_button.click()
        self.assertIsNone(view.snapshot)
        self.assertFalse(view.markers)
        self.assertFalse(view.isVisible())
        self.assertNotIn('+1.4', w.status.text())

    def test_black_turn_ranking_is_not_the_practice_choice_and_scores_keep_white_signs(self):
        w = self.window
        board = chess.Board()
        board.push_san('e4')
        w.resync_turn.setCurrentIndex(2)
        w.castling.setText('KQkq')
        w.human_like.setChecked(True)
        self.start(render_svg(board))
        iteration = Iteration(board, 3)
        for rank, (san, score) in enumerate([('e5', 20), ('d5', -30), ('c5', 90)], 1):
            iteration.add(dict(multipv=rank, depth=7, pv=[board.parse_san(san)],
                               score=chess.engine.PovScore(chess.engine.Cp(score), chess.BLACK)))
        value = iteration.snapshot(board.parse_san('e5'), 3)
        w.worker.snapshot.emit(value)
        self.assertEqual(w.overlay.moves, ['c7c5', 'e7e5', 'd7d5'])
        self.assertEqual([m.text for m in w.overlay.markers], ['-0.9', '-0.2', '+0.3'])
        self.assertLess(w.overlay.snapshot.evaluation.white_fraction, .5)
        self.assertIn('1. c5 (-0.9)', w.status.text())
        self.assertIn('Practice choice: e5', w.status.text())
        # The legacy, strength-adjusted signal follows the ranked one.
        w.worker.variations.emit([dict(uci='e7e5', san='e5', score='-0.20')])
        self.assertIs(w.overlay.snapshot, value)
        w.worker.snapshot.emit(example(chess.Board()))
        self.assertIs(w.overlay.snapshot, value)
        self.observe(render_svg(board)*0, 1)
        self.assertIsNone(w.overlay.snapshot)
        self.assertFalse(w.overlay.isVisible())
        self.assertNotIn('-0.9', w.status.text())
        w.worker.snapshot.emit(value)
        self.assertIsNone(w.overlay.snapshot)

    def test_mate_signs_unavailable_score_shared_tips_and_no_adjacent_space(self):
        w = self.window
        board = chess.Board('7k/P7/8/8/8/8/8/1K6 w - - 0 1')
        w.resync_turn.setCurrentIndex(1)
        w.auto_orientation.setChecked(False)
        self.start(render_svg(board))
        overlay = w.overlay
        for score, text in ((Evaluation(mate=3), '+M3'), (Evaluation(mate=-3), '-M3'), (None, '—')):
            value = example(board, ('a7a8q',), (score,))
            w.worker.snapshot.emit(value)
            self.assertEqual(len(overlay.markers), 1)
            self.assertEqual(overlay.markers[0].text, '=Q ' + text)
            self.assertIn(text if score else 'No evaluation', w.status.text())
            self.assertIs(overlay.snapshot.evaluation, score)
            image = self.picture(1)
            x = round(overlay.layout_info.bar.center().x())
            sample = image.pixelColor(x, 80)
            self.assertEqual(sample.name(), {'+M3': '#fafbf8', '-M3': '#151922', '—': '#2c3845'}[text])
        w.worker.snapshot.emit(example(board, ('a7a8q', 'a7a8r', 'a7a8n'), (140, 30, 0)))
        self.assertEqual(len(overlay.markers), 3)
        for marker in overlay.markers:
            self.assertTrue(overlay.layout_info.board.contains(marker.label))
            self.assertFalse(any(marker.label.intersects(other.label) for other in overlay.markers if other != marker))
        overlay.place(overlay.board_area, w.selected_display, None, True, w.selected_display.availableGeometry())
        self.assertTrue(overlay.bar.isEmpty())
        self.assertEqual(overlay.geometry(), overlay.board_area)

    def test_changed_native_window_does_not_inherit_hidden_state(self):
        w = self.window
        w.new_game_button.click()
        frame = render_svg(chess.Board())
        with patch('auto_app.source_window', return_value=15):
            self.start(frame)
        w.stop_button.click()
        w.start_button.click()
        w.timer.stop()
        with patch('auto_app.source_window', return_value=21):
            self.locate(frame)
        self.assertIsNone(w.tracker)
        self.assertFalse(w.board_visible)
        self.assertFalse(w.overlay.moves)
        self.assertIn('original board window', w.status.text())
        self.search.assert_called_once()

    def test_side_strip_respects_work_area_window_identity_and_scaled_origin(self):
        # No native calls. The synthetic display has a negative origin and a
        # reserved strip on the left. Only the board window may host a bar.
        display = Mock()
        display.geometry.return_value = QRect(-1280, -216, 1280, 720)
        display.availableGeometry.return_value = QRect(-1228, -216, 1228, 720)
        display.devicePixelRatio.return_value = 1.5
        board = QRect(-1190, -116, 480, 480)
        overlay = self.window.overlay
        user = Mock()
        with patch('practice_overlay._window_lookup', return_value=user), \
                patch.object(QApplication, 'platformName', return_value='windows'):
            user.WindowFromPoint.return_value = 32
            user.GetAncestor.return_value = 12
            self.assertEqual(source_window(display, board.topLeft()), 12)
            point = user.WindowFromPoint.call_args.args[0]
            self.assertEqual((point.x, point.y), (-1145, -66))
            user.GetAncestor.assert_called_once_with(32, 2)
            overlay.place(board, display, 12, True, QRect())
            self.assertGreater(overlay.bar.left(), board.right())
            self.assertTrue(display.availableGeometry().contains(overlay.geometry()))
            with patch.object(overlay, 'setGeometry') as resize, patch.object(overlay, 'update') as update:
                overlay.place(board, display, 12, True, QRect())
                resize.assert_not_called()
                update.assert_not_called()
            user.GetAncestor.return_value = 26
            overlay.place(board, display, 12, True, QRect())
            self.assertTrue(overlay.bar.isEmpty())
            self.assertEqual(overlay.geometry(), board)
            user.GetAncestor.return_value = 12
            display.availableGeometry.return_value = QRect(-1240, -216, 1240, 720)
            overlay.place(board, display, 12, True, QRect())
            self.assertLess(overlay.bar.right(), board.left())
            self.assertTrue(display.availableGeometry().contains(overlay.geometry()))

    def test_one_uci_search_supplies_coherent_ranked_result_after_partial_sweep(self):
        w = self.window
        w.new_game_button.click()
        self.start(render_svg(chess.Board()))
        worker = w.worker
        worker.executable = [getattr(sys, '_base_executable', None) or sys.executable, '-I', '-S', '-B',
                             str(Path(__file__).with_name('uci_fixture.py')), 'mixed', '']
        worker.run()
        self.assertIsNotNone(w.overlay.snapshot, w.status.text())
        self.assertEqual(w.overlay.moves, ['e2e4', 'd2d4', 'c2c4'])
        self.assertEqual([m.text for m in w.overlay.markers], ['+0.9', '+0.6', '+0.4'])
        self.assertIn('3. c4 (+0.4)', w.status.text())
        self.search.assert_called_once()
        w.stop_tracking()
        self.assertIsNone(w.engine_session.engine)

    def test_opening_reply_and_continuous_bar_on_either_bottom_side(self):
        w = self.window
        w.only_bottom.setChecked(True)
        for flip in (False, True):
            with self.subTest(flip=flip):
                w.new_game_button.click()
                board = chess.Board()
                before = self.search.call_count
                self.start(render_svg(board, flip))
                view = w.overlay
                self.assertTrue(view.isVisible())
                self.assertTrue(view.pending)
                w.worker.snapshot.emit(example(board))
                self.assertEqual(bool(view.moves), not flip)
                self.assertEqual(view.snapshot.evaluation.cp, 140)
                geometry = view.geometry()
                with (
                    patch.object(view, 'show', wraps=view.show) as show,
                    patch.object(view, 'hide', wraps=view.hide) as hide,
                    patch.object(view, 'setGeometry', wraps=view.setGeometry) as resize,
                ):
                    for san, reply, cp in [('e4', 'c7c5', -24), ('c5', 'g1f3', 35), ('Nf3', 'd7d6', -40)]:
                        old = w.worker
                        previous = view.snapshot
                        board.push_san(san)
                        frame = render_svg(board, flip)
                        self.observe(frame, 1)
                        self.assertIsNone(view.snapshot)
                        self.assertFalse(view.moves)
                        self.assertTrue(view.pending)
                        self.assertTrue(view.isVisible())
                        self.assertNotIn(previous.evaluation.signed_text, w.status.text())
                        self.assertEqual(len(w.tracker.board.move_stack), len(board.move_stack)-1)
                        old.snapshot.emit(previous)
                        self.assertIsNone(view.snapshot)
                        self.observe(frame, 1)
                        self.assertEqual(w.tracker.board.move_stack, board.move_stack)
                        self.assertEqual(w.worker.position.fen(en_passant='fen'), board.fen(en_passant='fen'))
                        self.assertTrue(view.pending)
                        self.assertEqual(view.geometry(), geometry)
                        value = example(board, (reply,), (cp,))
                        w.worker.snapshot.emit(value)
                        self.observe(frame, 1)
                        self.assertIs(view.snapshot, value)
                        self.assertFalse(view.pending)
                        self.assertTrue(view.isVisible())
                        self.assertIn(value.evaluation.signed_text, w.status.text())
                        self.assertEqual(view.moves, [reply] if board.turn != flip else [])
                        self.assertEqual(bool(view.markers), bool(view.moves))
                        self.assertEqual(self.search.call_count, before + len(board.move_stack) + 1)
                    w.only_bottom.click()
                    self.assertTrue(view.moves)
                    w.only_bottom.click()
                    self.assertEqual(bool(view.moves), flip)
                    self.assertEqual(self.search.call_count, before + 4)
                    show.assert_not_called()
                    hide.assert_not_called()
                    resize.assert_not_called()
                self.assertEqual(w.history.text, '1. e4 c5 2. Nf3')
                self.observe(frame * 0, 1)
                self.assertFalse(view.isVisible())
                self.assertIsNone(view.snapshot)
                w.stop_button.click()

    def test_first_move_between_locator_samples_and_reply_during_engine_startup(self):
        w = self.window
        w.new_game_button.click()
        w.start_button.click()
        w.timer.stop()
        board = chess.Board()
        screen = w.selected_display
        rect = screen.geometry()
        w.detect_geometry = (rect, rect.width(), rect.height(), screen.devicePixelRatio())
        region = BoardRegion(24, 28, 480)
        with patch.object(w, '_screenshot', return_value=render_svg(board, True)):
            w.detection_done(region, w.locator_generation)
        self.assertIsNone(w.tracker)
        board.push_san('e4')
        frame = render_svg(board, True)
        self.locate(frame)
        self.observe(frame, 1)
        self.assertFalse(w.turn_label.text())
        self.assertFalse(w.history.text)
        self.search.assert_not_called()
        self.observe(frame, 2)
        self.assertEqual(w.history.text, '1. e4')
        self.assertEqual(w.worker.position.move_stack, board.move_stack)
        self.assertTrue(w.tracker.black_bottom)
        old = w.worker
        with patch.object(old, 'isRunning', return_value=True):
            board.push_san('c5')
            frame = render_svg(board, True)
            self.observe(frame, 2)
            self.assertTrue(w.pending_analysis)
            self.assertTrue(w.overlay.pending)
            old.snapshot.emit(example(old.position, ('c7c5',), (-42,)))
            self.assertIsNone(w.overlay.snapshot)
            self.search.assert_called_once()
        old.finished.emit()
        self.app.processEvents()
        self.observe(frame)
        self.assertEqual(w.history.text, '1. e4 c5')
        self.assertEqual(w.worker.position.move_stack, board.move_stack)
        self.assertEqual(self.search.call_count, 2)

    def test_unconfirmed_opening_tracks_a_pair_without_assigning_rights(self):
        w = self.window
        board = chess.Board()
        self.start(render_svg(board))
        for san in ('e4', 'c5'):
            board.push_san(san)
            frame = render_svg(board)
            self.observe(frame)
            self.assertEqual(w.tracker.board.move_stack, board.move_stack)
            self.assertEqual(w.tracker.board.turn, board.turn)
            self.assertFalse(w.tracker.turn_assumed)
            self.assertFalse(w.tracker.board.castling_rights)
            self.assertEqual(w.tracker.castling_options, 'KQkq')
            self.assertTrue(w.resync_turn.isHidden())
            self.assertFalse(w.castling.isHidden())
            self.assertFalse(w.history.text)
            self.search.assert_not_called()
        w.castling.setText('Qkq')
        with patch.object(w, '_screenshot', return_value=frame):
            w.resync_button.click()
        self.observe(frame)
        self.assertEqual(w.worker.position.move_stack, board.move_stack)
        self.assertEqual(w.worker.position.castling_xfen(), 'Qkq')
        self.assertEqual(w.history.text.count('1. e4 c5'), 1)
        self.search.assert_called_once()

    def test_new_game_after_first_move_catches_reply_without_rewinding(self):
        w = self.window
        board = chess.Board()
        self.start(render_svg(board))
        board.push_san('d4')
        self.observe(render_svg(board))
        self.assertTrue(w.tracker.opening_pending)
        self.assertFalse(w.history.text)
        w.new_game_button.click()
        w.timer.stop()
        # The reply arrived during the locator interval. Never show the opening again.
        board.push_san('Nf6')
        frame = render_svg(board)
        self.locate(frame)
        self.observe(frame, 1)
        self.search.assert_not_called()
        self.observe(frame, 2)
        self.assertEqual(w.worker.position.move_stack, board.move_stack)
        self.assertEqual(w.worker.position.fen(), board.fen())
        self.assertEqual(w.history.text, '1. d4 Nf6')
        self.assertFalse(w.tracker.partial_state)
        self.assertFalse(w.recovery_panel.isChecked())
        self.search.assert_called_once()

    def test_strength_change_keeps_bar_pending_and_rejects_old_score_at_same_fen(self):
        w = self.window
        w.new_game_button.click()
        board = chess.Board()
        self.start(render_svg(board))
        old = w.worker
        previous = example(board)
        old.snapshot.emit(previous)
        with (patch.object(w.overlay, 'hide', wraps=w.overlay.hide) as hide,
              patch.object(w.overlay, 'show', wraps=w.overlay.show) as show):
            w.strength.setCurrentIndex(w.strength.findData(2500))
            self.assertIsNot(w.worker, old)
            old.snapshot.emit(previous)
            self.assertTrue(w.overlay.isVisible())
            self.assertTrue(w.overlay.pending)
            self.assertIsNone(w.overlay.snapshot)
            self.assertFalse(w.overlay.moves)
            current = example(board, ('g1f3',), (35,))
            w.worker.snapshot.emit(current)
            self.assertIs(w.overlay.snapshot, current)
            hide.assert_not_called()
            show.assert_not_called()

    def test_enabling_bar_during_filtered_turn_starts_only_the_missing_search(self):
        w = self.window
        w.evaluation_bar.click()
        w.only_bottom.click()
        w.new_game_button.click()
        board = chess.Board()
        self.start(render_svg(board, True))
        self.search.assert_not_called()
        self.assertFalse(w.overlay.isVisible())
        w.evaluation_bar.click()
        self.assertTrue(w.overlay.pending)
        self.assertTrue(w.overlay.isVisible())
        value = example(board)
        w.worker.snapshot.emit(value)
        self.assertFalse(w.overlay.moves)
        w.language.toggle_button.click()
        self.assertIn('Beyaz açısından', w.status.text())
        w.evaluation_bar.click()
        self.assertFalse(w.overlay.isVisible())
        w.evaluation_bar.click()
        self.assertTrue(w.overlay.isVisible())
        self.assertIs(w.overlay.snapshot, value)
        self.search.assert_called_once()

    def test_pause_preserves_black_turn_stack_and_history_on_both_sides(self):
        w = self.window
        for flip in (False, True):
            with self.subTest(flip=flip):
                w.new_game_button.click()
                board = chess.Board()
                self.start(render_svg(board, flip))
                for move in 'Nf3 Nf6 Ng1 Ng8 Nf3'.split():
                    board.push_san(move)
                    frame = render_svg(board, flip)
                    self.observe(frame)
                self.assertTrue(w.tracker.board.is_repetition(2))
                before, history, old, generation = w.tracker.board, w.history, w.worker, w.locator_generation
                text = history.text
                calls = self.search.call_count
                w.stop_button.click()
                self.assertIsNone(w.tracker)
                self.assertFalse(w.overlay.moves)
                w.display_source.activated.emit(0)
                self.assertFalse(w.running)
                w.start_button.click()
                w.timer.stop()
                self.assertFalse(w.recovery_panel.isEnabled())
                self.assertEqual(w.move_history.toPlainText(), text)
                w.detection_done(BoardRegion(24, 28, 480), generation)
                self.assertIsNone(w.tracker)
                self.locate(frame)
                self.observe(frame, 1)
                self.assertEqual(self.search.call_count, calls)
                self.observe(frame, 1)
                self.assertIs(w.tracker.board, before)
                self.assertEqual(w.tracker.black_bottom, flip)
                self.assertIs(w.history, history)
                self.assertEqual(w.move_history.toPlainText(), text)
                self.assertEqual(w.worker.position.fen(), board.fen())
                self.assertTrue(w.worker.position.is_repetition(2))
                self.assertEqual(self.search.call_count, calls + 1)
                self.assertEqual(w.state, State.READY)
                self.assertTrue(w.recovery_panel.isEnabled())
                self.assertFalse(w.recovery_panel.isChecked())
                result = example(old.position, ('g8f6',), (-40,))
                old.snapshot.emit(result)
                self.assertFalse(w.overlay.moves)
                w.worker.snapshot.emit(result)
                self.assertTrue(w.overlay.isVisible())
                w.stop_button.click()

    def test_resume_preserves_legal_en_passant_then_recovers_one_changed_ply(self):
        w = self.window
        board = chess.Board()
        w.new_game_button.click()
        self.start(render_svg(board))
        for san in 'e4 a6 e5 d5'.split():
            board.push_san(san)
            self.observe(render_svg(board))
        self.assertTrue(board.has_legal_en_passant())
        history = w.history
        w.stop_button.click()
        self.start(cv2.resize(render_svg(board, True), (400, 400)))
        self.assertTrue(w.tracker.black_bottom)
        self.assertEqual(w.worker.position.fen(), board.fen())
        self.assertEqual(w.worker.position.move_stack, board.move_stack)
        w.stop_button.click()
        board.push_san('exd6')
        self.start(render_svg(board, True))
        self.assertEqual(w.state, State.READY)
        self.assertIs(w.history, history)
        self.assertIn('3. exd6', w.history.text)
        self.assertEqual(w.worker.position.move_stack, board.move_stack)
        self.assertEqual(w.worker.position.fen(), board.fen())
        self.assertFalse(w.recovery_panel.isChecked())

    def test_turn_exposes_only_possible_ep_and_bad_input_waits_for_edit(self):
        w = self.window
        board = chess.Board()
        for san in 'e4 a6 e5 d5'.split():
            board.push_san(san)
        frame = coordinate_board(board, True)
        self.start(frame)
        self.assertTrue(w.tracker.turn_assumed)
        self.assertTrue(w.en_passant.isHidden())
        w.resync_turn.setCurrentIndex(1)
        self.assertFalse(w.en_passant.isHidden())
        self.assertIn('d6', w.en_passant.placeholderText())
        w.en_passant.setText('d6')
        w.resync_turn.setCurrentIndex(2)
        self.assertTrue(w.en_passant.isHidden())
        self.assertFalse(w.en_passant.text())
        w.resync_turn.setCurrentIndex(1)
        w.en_passant.setText('d6')
        w.castling.setText('QK')
        with patch.object(w, '_screenshot', return_value=frame):
            w.resync_button.click()
            with patch.object(w, 'read_position') as repeated:
                w.last_resync_attempt = 0
                w.tick()
                repeated.assert_not_called()
            self.assertIn('Castling rights', w.status.text())
            self.search.assert_not_called()
            w.castling.setText('KQkq')
            w.resync_button.click()
        self.observe(frame)
        self.assertTrue(w.worker.position.has_legal_en_passant())
        self.assertFalse(w.recovery_panel.isChecked())
        self.search.assert_called_once()

    def test_ambiguous_jump_can_be_corrected_in_the_same_panel(self):
        w = self.window
        w.new_game_button.click()
        self.start(render_svg(chess.Board()))
        w.stop_button.click()
        target = chess.Board('7k/7p/8/8/8/8/2R5/1K6 b - - 0 1')
        frame = render_svg(target, True)
        self.start(frame)
        self.observe(frame, 3)
        self.assertIsNone(w.overlay.snapshot)
        w.recovery_panel.setChecked(True)
        with patch.object(w, '_screenshot', return_value=frame):
            w.resync_button.click()
        self.assertFalse(w.black_below.isHidden())
        self.assertTrue(w.fields.isHidden())
        self.assertEqual(w.tracker.board.fen(), chess.STARTING_FEN)
        w.black_below.click()
        self.observe(frame, 3)
        self.assertTrue(w.auto_orientation.isChecked())
        self.assertTrue(w.tracker.black_bottom)
        self.assertTrue(w.tracker.turn_assumed)
        self.assertTrue(w.castling.isHidden())
        self.assertTrue(w.en_passant.isHidden())
        w.resync_turn.setCurrentIndex(2)
        with patch.object(w, '_screenshot', return_value=frame):
            w.resync_button.click()
        self.observe(frame)
        self.assertEqual(w.worker.position.fen(), target.fen())
        self.assertEqual(w.state, State.READY)

    def mock_source(self):
        # Use a synthetic source identity. These tests never query a desktop window.
        self.enterContext(patch('auto_app.source_window', return_value=405))
        self.identity = self.enterContext(patch('auto_app.window_identity', return_value=[405, 104, 24]))

    def save_recording(self, moves, *, flip=False, pause=False):
        self.mock_source()
        w = self.window
        board = chess.Board()
        w.new_game_button.click()
        self.start(render_svg(board, flip))
        for san in moves.split():
            board.push_san(san)
            self.observe(render_svg(board, flip))
        self.assertEqual(w.tracker.board.move_stack, board.move_stack)
        if pause:
            w.stop_button.click()
        self.assertTrue(w.close())
        self.assertTrue(self.settings.contains(GAME_KEY))
        return board

    def reopen_recording(self):
        w = self.window = self.open_window()
        w.engine.setText(__file__)
        self.assertFalse(w.running)
        self.assertIsNone(w.tracker)
        self.assertFalse(w.history.text)
        return w

    @unittest.skipUnless(sys.platform == 'win32', 'Windows per-user game record')
    def test_automatic_start_revalidates_saved_game_and_honors_explicit_pause(self):
        self.mock_source()
        exe = self.home / 'fixture.exe'
        exe.write_bytes(b'inert input, never executed')
        w = self.window
        w.engine.setText(str(exe))
        w.new_game_button.click()
        w.show()
        w.reopen.click()
        self.app.processEvents()
        self.assertTrue(w.running)
        w.timer.stop()
        board = chess.Board()
        self.locate(render_svg(board))
        self.observe(render_svg(board))
        board.push_san('e4')
        frame = render_svg(board)
        self.observe(frame)
        self.assertTrue(w.close())
        w = self.window = self.open_window()
        w.show()
        self.app.processEvents()
        self.assertTrue(w.running)
        w.timer.stop()
        self.assertIsNone(w.tracker)
        self.locate(frame)
        self.observe(frame)
        self.assertEqual(w.worker.position.move_stack, board.move_stack)
        self.assertEqual(w.history.text, '1. e4')
        w.stop_button.click()
        self.assertTrue(w.close())
        w = self.window = self.open_window()
        w.show()
        self.app.processEvents()
        self.assertFalse(w.running)
        self.assertIsNone(w.tracker)
        self.start(frame)
        self.assertEqual(w.worker.position.move_stack, board.move_stack)
        self.assertEqual(w.history.text, '1. e4')

    @unittest.skipUnless(sys.platform == 'win32', 'Windows per-user game record')
    def test_reopen_confirmed_midgame_without_a_move_log_or_coordinate_labels(self):
        self.mock_source()
        board = chess.Board('rn1qkb1r/1p3ppp/p2pbn2/4p3/4P3/1NN1B3/PPP2PPP/R2QKB1R b Kq - 2 8')
        w = self.window
        self.start(coordinate_board(board, True))
        w.resync_turn.setCurrentIndex(2)
        w.castling.setText('Kq')
        frame = render_svg(board, True)
        with patch.object(w, '_screenshot', return_value=frame):
            w.resync_button.click()
        self.observe(frame)
        self.assertIsNone(w.history.path)
        self.assertEqual(w.worker.position.fen().split()[:4], board.fen().split()[:4])
        verified = w.worker.position.fen()
        self.assertTrue(w.close())
        w = self.reopen_recording()
        self.start(frame)
        self.assertEqual(w.worker.position.fen(), verified)
        self.assertTrue(w.tracker.black_bottom)
        self.assertTrue(w.tracker.partial_state)
        self.assertFalse(w.tracker.board.move_stack)
        self.assertFalse(w.recovery_panel.isChecked())

    @unittest.skipUnless(sys.platform == 'win32', 'Windows per-user game record')
    def test_reopen_interrupted_before_confirmation_restarts_validation(self):
        board = self.save_recording('e4 c5')
        w = self.reopen_recording()
        frame = render_svg(board)
        calls = self.search.call_count
        w.start_button.click()
        w.timer.stop()
        self.locate(frame)
        self.observe(frame, 1)
        self.assertIsNone(w.tracker)
        w.stop_button.click()
        self.assertTrue(self.settings.contains(GAME_KEY))
        w.start_button.click()
        w.timer.stop()
        self.locate(frame)
        covered = frame.copy()
        covered[68:112, 68:112] = 128
        self.observe(covered, 2)
        self.assertIsNone(w.tracker)
        self.assertFalse(w.overlay.isVisible())
        self.assertFalse(w.history.text)
        self.locate(frame)
        self.observe(frame, 1)
        self.assertEqual(self.search.call_count, calls)
        self.observe(frame, 1)
        self.assertEqual(w.worker.position.move_stack, board.move_stack)
        self.assertEqual(w.history.text, '1. e4 c5')
        self.assertEqual(self.search.call_count, calls + 1)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows per-user game record')
    def test_reopen_requires_fresh_votes_and_replays_the_same_repetition_history(self):
        board = self.save_recording('Nf3 Nf6 Ng1 Ng8 Nf3', flip=True, pause=True)
        prior = self.window.history
        requests = self.search.call_count
        w = self.reopen_recording()
        frame = render_svg(board, True)
        w.start_button.click()
        w.timer.stop()
        self.locate(frame)
        self.observe(frame, 1)
        self.assertIsNone(w.tracker)
        self.assertFalse(w.history.text)
        self.assertFalse(w.overlay.isVisible())
        self.assertEqual(self.search.call_count, requests)
        self.observe(frame, 1)
        self.assertEqual(w.state, State.READY)
        self.assertTrue(w.tracker.black_bottom)
        self.assertEqual(w.worker.position.fen(), board.fen())
        self.assertTrue(w.worker.position.is_repetition(2))
        self.assertEqual(w.worker.position.move_stack, board.move_stack)
        self.assertEqual(w.history.path, prior.path)
        self.assertEqual(w.move_history.toPlainText(), prior.text)
        self.assertFalse(w.recovery_panel.isChecked())
        self.assertEqual(self.search.call_count, requests + 1)
        board.push_san('d5')
        self.observe(render_svg(board, True))
        self.assertEqual(w.history.text, prior.text + ' d5')
        self.assertEqual(w.history.path.read_text().strip(), w.history.text)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows per-user game record')
    def test_reopen_validates_disconnected_capture_and_reply_across_a_flip(self):
        board = self.save_recording('e4 a6 e5 d5')
        self.assertTrue(board.has_legal_en_passant())
        w = self.reopen_recording()
        board.push_san('exd6')
        board.push_san('cxd6')
        self.start(cv2.resize(render_svg(board, True), (400, 400)))
        self.assertTrue(w.tracker.black_bottom)
        self.assertEqual(w.worker.position.move_stack, board.move_stack)
        self.assertEqual(w.worker.position.fen(), board.fen())
        self.assertEqual(w.history.text, '1. e4 a6 2. e5 d5 3. exd6 cxd6')
        self.assertFalse(w.recovery_panel.isChecked())

    @unittest.skipUnless(sys.platform == 'win32', 'Windows per-user game record')
    def test_reopen_rejects_unrelated_source_expired_record_or_changed_history(self):
        board = self.save_recording('e4 c5')
        token = self.settings.value(GAME_KEY)
        prior = self.window.history
        w = self.reopen_recording()
        args = (w.selected_display, self.identity.return_value, w.profile_path, w.history_directory)
        self.assertIsNone(load_game('invalid', *args))
        with patch('practice_startup.time.time', return_value=10**10 + GAME_LIFETIME):
            self.assertIsNone(load_game(token, *args))
        original = prior.path.read_bytes()
        altered = original.replace(b'c5', b'e5')
        self.assertNotEqual(original, altered)
        prior.path.write_bytes(altered)
        self.assertIsNone(load_game(token, *args))
        prior.path.write_bytes(original)
        self.assertIsNotNone(load_game(token, *args))
        self.identity.return_value = [405, 85, 10]  # same handle, another owner
        calls = self.search.call_count
        self.start(render_svg(board))
        self.assertEqual(self.search.call_count, calls)
        self.assertEqual(w.state, State.CONFIRM)
        self.assertTrue(w.tracker.turn_assumed)
        self.assertEqual(w.tracker.castling_options, 'KQkq')
        self.assertFalse(w.history.text)
        self.assertFalse(w.overlay.moves)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows per-user game record')
    def test_reopen_conflicting_trusted_pawn_marks_veto_identical_placement(self):
        self.window.trust_highlights.setChecked(True)
        board = self.save_recording('e4 c5')
        calls = self.search.call_count
        w = self.reopen_recording()
        # c6-c5 ends on the same square as c7-c5 but contradicts the saved game.
        frame = render_svg(board, lastmove=chess.Move.from_uci('c6c5'))
        self.start(frame)
        self.observe(frame)
        self.assertEqual(self.search.call_count, calls)
        self.assertFalse(w.overlay.isVisible())
        self.assertFalse(w.history.text)
        self.assertFalse(w.tracker and w.tracker.board.move_stack)
        self.assertFalse(self.settings.contains(GAME_KEY))

    @unittest.skipUnless(sys.platform == 'win32', 'Windows per-user game record')
    def test_reopen_rejects_an_unexplained_jump_in_the_same_window(self):
        self.save_recording('e4 c5 Nf3 d6')
        previous = self.window.history
        calls = self.search.call_count
        w = self.reopen_recording()
        frame = render_svg(chess.Board())
        self.start(frame)
        self.observe(frame)
        self.assertEqual(self.search.call_count, calls)
        self.assertFalse(w.history.text)
        self.assertFalse(w.tracker.board.move_stack)
        self.assertFalse(w.tracker.board.castling_rights)
        self.assertEqual(w.state, State.CONFIRM)
        self.assertFalse(w.overlay.isVisible())
        self.assertEqual(previous.path.read_text().strip(), previous.text)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows per-user game record')
    def test_new_game_discards_saved_candidate_even_with_identical_pixels(self):
        self.save_recording('Nf3 Nf6 Ng1 Ng8')
        prior = self.window.history
        w = self.reopen_recording()
        w.new_game_button.click()
        self.assertFalse(self.settings.contains(GAME_KEY))
        self.start(render_svg(chess.Board()))
        self.assertEqual(w.worker.position.fen(), chess.STARTING_FEN)
        self.assertFalse(w.worker.position.move_stack)
        self.assertFalse(w.history.text)
        self.assertEqual(prior.path.read_text().strip(), prior.text)

    def test_cold_starting_layout_is_not_proof_of_a_fresh_game(self):
        w = self.window
        frame = render_svg(chess.Board())
        self.start(frame)
        self.assertTrue(w.tracker.turn_assumed)
        self.assertEqual(w.tracker.castling_options, 'KQkq')
        self.assertFalse(w.tracker.board.castling_rights)
        self.assertEqual(w.state, State.CONFIRM)
        self.search.assert_not_called()
        w.new_game_button.click()
        w.timer.stop()
        self.locate(frame)
        self.observe(frame)
        self.assertEqual(w.worker.position.fen(), chess.STARTING_FEN)
        self.assertEqual(w.state, State.READY)
        self.search.assert_called_once()

    def test_labelled_midgame_and_partial_answers_survive_flip_and_pause(self):
        w = self.window
        board = chess.Board('rn1qkb1r/1p3ppp/p2pbn2/4p3/4P3/1NN1B3/PPP2PPP/R2QKB1R b Kq - 2 8')
        plain = render_svg(board)
        self.assertIsNone(rank_orientation(plain))
        for flip in (False, True):
            frame = coordinate_board(board, flip)
            self.assertIs(rank_orientation(frame), flip)
            incomplete = plain.copy()
            incomplete[:180] = frame[:180]
            self.assertIsNone(rank_orientation(incomplete))
        self.start(frame)
        self.assertTrue(w.tracker.black_bottom)
        self.assertTrue(w.tracker.turn_assumed)
        self.assertFalse(w.resync_turn.isHidden())
        self.assertFalse(w.castling.isHidden())
        self.assertTrue(w.en_passant.isHidden())
        w.resync_turn.setCurrentIndex(2)
        with patch.object(w, '_screenshot', return_value=frame):
            w.resync_button.click()
        self.observe(frame)
        self.assertTrue(w.resync_turn.isHidden())
        self.assertEqual(w.tracker.castling_options, 'KQkq')
        self.search.assert_not_called()
        w.stop_button.click()
        self.start(plain)
        self.assertFalse(w.tracker.black_bottom)
        self.assertFalse(w.tracker.board.turn)
        self.assertFalse(w.tracker.turn_assumed)
        self.search.assert_not_called()
        w.castling.setText('Kq')
        with patch.object(w, '_screenshot', return_value=plain):
            w.resync_button.click()
        self.observe(plain)
        self.assertEqual(w.worker.position.fen().split()[:4], board.fen().split()[:4])
        self.assertFalse(w.history.text)
        self.search.assert_called_once()

    def test_resume_obstruction_changed_game_and_explicit_reset(self):
        w = self.window
        w.new_game_button.click()
        board = chess.Board()
        self.start(render_svg(board))
        board.push_san('e4')
        self.observe(render_svg(board))
        history = w.history
        calls = self.search.call_count
        w.stop_button.click()
        w.start_tracking()
        w.timer.stop()
        self.locate(render_svg(board) * 0)
        self.assertFalse(w.board_visible)
        self.assertIsNotNone(w.paused_game)
        other = render_svg(chess.Board('7k/7p/8/8/8/8/2R5/1K6 w - - 0 1'))
        self.locate(other)
        self.observe(other, 5)
        self.assertFalse(w.overlay.moves)
        self.assertEqual(self.search.call_count, calls)
        self.assertEqual(w.tracker.board.move_stack, board.move_stack)
        self.assertEqual(history.text, '1. e4')
        w.new_game_button.click()
        w.timer.stop()
        self.assertIsNone(w.paused_game)
        self.assertIsNot(w.history, history)
        self.assertEqual(history.path.read_text().strip(), '1. e4')
        self.locate(render_svg(chess.Board()))
        self.observe(render_svg(chess.Board()))
        self.assertFalse(w.worker.position.move_stack)
        self.assertEqual(w.history.text, '')

    @unittest.skipUnless(sys.platform == 'win32', 'Windows per-user startup')
    def test_explicit_startup_checkbox_confirms_the_current_display(self):
        w = self.window
        exe = self.home / 'example.exe'
        exe.write_bytes(b'inert input, never executed')
        w.engine.setText(str(exe))
        w.show()
        self.assertFalse(w.running)
        w.reopen.click()
        self.app.processEvents()
        self.assertTrue(w.running)
        self.detect.assert_called_once()
        self.assertTrue(self.settings.contains('practice/startup'))
        w.stop_button.click()
        w.reopen.click()
        self.assertFalse(self.settings.contains('practice/startup'))
        w.reopen.click()
        self.app.processEvents()
        self.assertFalse(w.running)
        self.detect.assert_called_once()

    @unittest.skipUnless(sys.platform == 'win32', 'Windows per-user startup')
    def test_opt_in_start_both_orders_pause_and_changed_executable(self):
        w = self.window
        exe = self.home / 'fixture.exe'
        exe.write_bytes(b'inert input, never executed')
        w.engine.clear()
        w.reopen.setChecked(True)
        w.show()
        w.display_source.activated.emit(0)
        self.assertFalse(w.running)
        with patch('auto_app.QFileDialog.getOpenFileName', return_value=(str(exe), '')):
            w.browse.click()
        self.app.processEvents()
        self.assertTrue(w.running)
        self.detect.assert_called_once()
        token = self.settings.value('practice/startup')
        self.assertIsNotNone(token)
        self.assertIsNone(restore_startup(token, []))
        self.assertIsNone(restore_startup(token, [w.selected_display] * 2))
        self.assertIsNone(restore_startup('invalid', [w.selected_display]))
        w.close()
        self.settings.setValue('engine', 'ignore-this.exe')
        reopened = self.open_window()
        reopened.show()
        self.app.processEvents()
        self.assertTrue(reopened.running)
        self.assertEqual(reopened.engine_choice().path, exe.resolve())
        self.assertIsNotNone(reopened.engine_choice().expected_sha256)
        reopened.stop_button.click()
        reopened.close()
        paused = self.open_window()
        paused.show()
        self.app.processEvents()
        self.assertFalse(paused.running)
        paused.start_button.click()
        self.assertTrue(paused.running)
        paused.close()
        exe.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            paused.engine_choice().command()
        changed = self.open_window()
        changed.show()
        self.app.processEvents()
        self.assertFalse(changed.running)
        self.assertFalse(changed.startup_warning.isHidden())
        self.assertFalse(changed.engine.text())

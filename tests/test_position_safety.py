"""Invalid positions and stale searches must never reach the current display."""
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import chess
from PySide6.QtCore import QRect, QSettings
from PySide6.QtWidgets import QApplication
from test_board_view import example
from test_tracker import render

from app import Analyzer, MainWindow
from auto_app import AutoWindow
from board_locator import BoardRegion
from recognition import State
from tracker import BoardTracker


class PositionSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        settings = QSettings(str(self.path / 'test.ini'), QSettings.Format.IniFormat)
        for module in ('app', 'auto_app'):
            self.enterContext(patch(f'{module}.QSettings', return_value=settings))

    def manual(self):
        window = MainWindow()
        self.addCleanup(window.close)
        window.engine_path.setText(__file__)
        window.overlay.set_board(QRect(0, 0, 400, 400))
        self.enterContext(patch.object(Analyzer, 'start'))
        return window

    def automatic(self):
        window = AutoWindow()
        self.addCleanup(window.close)
        self.enterContext(patch.object(window, '_capture', side_effect=AssertionError('No display capture')))
        window.profile_path = self.path / 'theme.npz'
        window.new_game()
        reference = BoardTracker.learn_reference(render(chess.Board(), flipped=True), black_bottom=True)
        BoardTracker.save_profile(window.profile_path, reference, reference=True)
        window.running = window.board_visible = True
        window.read_position(render(chess.Board()))
        self.assertIsNotNone(window.tracker)
        self.assertFalse(window.tracker.learned_start)
        self.assertEqual(window.tracker.board.fen(), chess.STARTING_FEN)
        return window

    def test_fen_requires_complete_standard_fields(self):
        window = self.manual()
        for suffix in ('', ' b', ' w KK - 0 1', ' w HAha - 0 1', ' w QK - 0 1',
                       ' w KQkq - 0 0', ' w - - 0 9999999999999', ' w - - +0 1'):
            with self.subTest(suffix=suffix):
                window.fen_entry.setText(chess.STARTING_BOARD_FEN + suffix)
                with self.assertRaises(ValueError):
                    window._input_board()
        window.fen_entry.setText(chess.STARTING_FEN.replace('QK', 'Q~K'))
        with self.assertRaises(ValueError):
            window._input_board()

    def test_invalid_position_never_opens_engine(self):
        board = chess.Board()
        board.remove_piece_at(chess.E8)
        for value in (board, board.fen(), chess.STARTING_BOARD_FEN):
            with self.subTest(value=value):
                session = MagicMock()
                errors = []
                worker = Analyzer(value, 'test', 0.1, session)
                worker.failure.connect(errors.append)
                worker.run()
                session.get.assert_not_called()
                self.assertEqual(len(errors), 1)

    def test_pre_cancelled_search_does_not_spawn_a_child(self):
        session = MagicMock()
        worker = Analyzer(chess.Board(), 'test', 0.1, session)
        worker.requestInterruption()
        worker.run()
        session.get.assert_not_called()

    def test_cancelled_startup_cannot_outlive_restarted_tracking(self):
        window = self.automatic()
        window.engine.setText(__file__)
        window.last_capture_ok = True
        entered = threading.Event()
        release = threading.Event()
        engine = MagicMock()
        session = window.engine_session

        tokens = []

        def open_engine(_, *, cancelled):
            tokens.append(cancelled)
            entered.set()
            if not release.wait(5):
                raise TimeoutError()
            session.engine = engine
            return engine

        with patch.object(window, 'begin_detection'), patch.object(session, 'get', side_effect=open_engine):
            window.request_analysis()
            worker = window.worker
            self.assertIsNotNone(worker)
            try:
                self.assertTrue(entered.wait(3))
                self.assertEqual(tokens, [worker.cancelled])
                window.stop_tracking()
                window.start_tracking()
                self.assertTrue(window.running)
                self.assertTrue(worker.cancelled.is_set())
            finally:
                release.set()
                self.assertTrue(worker.wait(3000))
                self.app.processEvents()
            engine.quit.assert_called_once()
            self.assertIsNone(session.engine)
            self.assertIsNone(window.tracker)

    def test_shutdown_timeout_retains_handle_and_stop_is_retryable(self):
        window = self.automatic()
        window.start_button.setEnabled(False)
        session = window.engine_session
        session.engine = engine = MagicMock()
        engine.returncode.result.side_effect = [TimeoutError('quit pending'), 0]
        window.stop_tracking()
        self.assertIs(session.engine, engine)
        self.assertFalse(window.running)
        self.assertIsNone(window.tracker)
        self.assertTrue(window.start_button.isEnabled())
        self.assertIn('shutdown', window.status.text())
        window.stop_tracking()
        self.assertIsNone(session.engine)

    def test_low_confidence_recheck_also_invalidates_score_text(self):
        window = AutoWindow()
        self.addCleanup(window.close)
        window.running = True
        window.selected_display = screen = self.app.primaryScreen()
        geometry = screen.geometry()
        window.detect_geometry = (geometry, geometry.width(), geometry.height(), screen.devicePixelRatio())
        window.candidate_region = region = BoardRegion(0, 0, 240)
        window.candidate_count = 2
        window.language.bind(window.status.setText, '1. e4 (+0.86)')
        with patch.object(window, '_screenshot', return_value=render(chess.Board()) * 0):
            window.detection_done(region, window.locator_generation)
        self.assertEqual(window.state, State.UNAVAILABLE)
        self.assertNotIn('+0.86', window.status.text())

    def test_new_search_clears_previous_result_even_on_failure(self):
        window = self.manual()
        window.analyze()
        window.worker.success.emit('e2e4', 'e4', '+0.4')
        self.assertTrue(window.overlay.isVisible())
        window.analyze()
        window.worker.failure.emit('failed')
        self.assertIsNone(window.best_move)
        self.assertIsNone(window.overlay.uci)
        self.assertFalse(window.overlay.isVisible())

    def test_old_result_rejected_on_engine_or_limit_change(self):
        for control in ('engine', 'seconds', 'strength'):
            with self.subTest(control=control):
                window = self.manual()
                window.analyze()
                worker = window.worker
                if control == 'engine':
                    window.engine_path.clear()
                elif control == 'seconds':
                    window.seconds.setValue(2)
                else:
                    window.strength.setCurrentIndex(1)
                status = window.status_label.text()
                worker.success.emit('e2e4', 'e4', '+0.4')
                worker.failure.emit('old failure')
                self.assertIsNone(window.overlay.uci)
                self.assertEqual(status, window.status_label.text())

    def test_hidden_board_rejects_delayed_status_and_moves(self):
        window = self.automatic()
        window.last_capture_ok = True
        with patch.object(Analyzer, 'start'):
            window.request_analysis()
        window.detection_done(None, window.locator_generation)
        status = window.status.text()
        window.worker.snapshot.emit(example(window.worker.position, ('e2e4',), (20,)))
        window.worker.failure.emit('late error')
        self.assertEqual(status, window.status.text())
        self.assertIsNone(window.last_analyzed_fen)
        self.assertFalse(window.overlay.moves)
        self.assertFalse(window.last_capture_ok)
        self.assertTrue(window.pending_analysis)

    def test_failure_allows_deliberate_retry_and_stop_releases_session(self):
        window = self.automatic()
        window.last_capture_ok = True
        with patch.object(Analyzer, 'start'):
            window.request_analysis()
            first = window.worker
            first.failure.emit('simulated crash')
            self.assertFalse(window.retry_engine.isHidden())
            self.assertFalse(window.pending_analysis)
            self.assertIsNone(window.overlay.uci)
            window.retry_engine.click()
            self.assertIsNot(first, window.worker)
            first.failure.emit('late')
            self.assertNotIn('late', window.status.text())
            self.assertTrue(window.retry_engine.isHidden())
        with patch.object(window.engine_session, 'close') as close:
            window.stop_tracking()
            close.assert_called_once()
        self.assertFalse(window.timer.isActive())

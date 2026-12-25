"""Invalid positions and stale searches must never reach the current display."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import chess
from PySide6.QtCore import QRect, QSettings
from PySide6.QtWidgets import QApplication

from app import Analyzer, MainWindow
from auto_app import AutoWindow
from test_tracker import render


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
        window = AutoWindow()
        self.addCleanup(window.close)
        window.profile_path = self.path / 'theme.npz'
        window.running = window.board_visible = True
        window.read_position(render(chess.Board()))
        window.last_capture_ok = True
        with patch.object(Analyzer, 'start'):
            window.request_analysis()
        window.detection_done(None, window.locator_generation)
        status = window.status.text()
        window.worker.variations.emit([dict(uci='e2e4', san='e4', score='+0.2')])
        window.worker.failure.emit('late error')
        self.assertEqual(status, window.status.text())
        self.assertIsNone(window.last_analyzed_fen)
        self.assertFalse(window.overlay.moves)
        self.assertFalse(window.last_capture_ok)
        self.assertTrue(window.pending_analysis)

    def test_failure_allows_deliberate_retry_and_stop_releases_session(self):
        window = AutoWindow()
        self.addCleanup(window.close)
        window.profile_path = self.path / 'theme.npz'
        window.running = window.board_visible = True
        window.read_position(render(chess.Board()))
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

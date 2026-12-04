import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import chess
from PySide6.QtCore import QEvent, QPoint, QRect, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app import Analyzer, MainWindow
from auto_app import AutoWindow
from test_tracker import render


class UiRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_manual_position_edits_clear_arrows_and_ignore_old_results(self):
        window = MainWindow()
        self.addCleanup(window.close)
        window.overlay.set_board(QRect(0, 0, 400, 400))
        window.engine_path.setText(__file__)
        with patch.object(Analyzer, 'start'):
            window.analyze()
        worker = window.worker
        worker.success.emit('e2e4', 'e4', '+0.3')
        self.assertTrue(window.overlay.isVisible())

        window.uci_entry.setText('e2e4')
        window.apply_uci()
        status = window.status_label.text()
        worker.success.emit('e2e4', 'e4', '+0.3')
        worker.failure.emit('stale error')
        self.assertFalse(window.overlay.isVisible())
        self.assertIsNone(window.overlay.uci)
        self.assertEqual(window.status_label.text(), status)
        with patch.object(Analyzer, 'start'):
            window.analyze()
        self.assertEqual(window.worker.position.move_stack, [chess.Move.from_uci('e2e4')])

        window.fen_entry.setText(chess.STARTING_FEN)
        worker.success.emit('e2e4', 'e4', '+0.3')
        self.assertIsNone(window.overlay.uci)
        with patch.object(Analyzer, 'start'):
            window.analyze()
        self.assertEqual(window.worker.position.move_stack, [])

    def test_manual_close_after_picker_cancel_or_selection(self):
        for cancel in (True, False):
            with self.subTest(cancel=cancel):
                window = MainWindow()
                window.choose_area()
                picker = window.picker
                if cancel:
                    QTest.keyClick(picker, Qt.Key.Key_Escape)
                else:
                    QTest.mousePress(picker, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
                    QTest.mouseRelease(picker, Qt.MouseButton.LeftButton, pos=QPoint(150, 150))
                self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                self.assertIsNone(window.picker)
                self.assertTrue(window.close())

    def test_manual_picker_reopens_after_native_close(self):
        window = MainWindow()
        self.addCleanup(window.close)
        window.choose_area()
        window.picker.close()
        window.choose_area()
        self.assertTrue(window.picker.isVisible())
        QTest.keyClick(window.picker, Qt.Key.Key_Escape)

    def test_auto_resync_invalidates_inflight_success_and_failure(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        settings = QSettings(str(Path(directory.name) / 'settings.ini'), QSettings.Format.IniFormat)
        with patch('auto_app.QSettings', return_value=settings):
            window = AutoWindow()
        self.addCleanup(window.close)
        window.profile_path = Path(directory.name) / 'theme.npz'
        window.running = window.board_visible = True
        initial = render(chess.Board())
        window.read_position(initial)
        window.last_capture_ok = True
        with patch.object(Analyzer, 'start'):
            window.request_analysis()
        worker = window.worker
        with patch.object(window, '_screenshot', return_value=initial * 0):
            window.resync_position()
            status = window.status.text()
            results = [dict(uci='e2e4', san='e4', score='+0.2')]
            worker.variations.emit(results)
            worker.failure.emit('stale error')
            self.assertTrue(window.resync_retry)
            self.assertFalse(window.last_capture_ok)
            self.assertIsNone(window.overlay.uci)
            self.assertFalse(window.overlay.isVisible())
            self.assertEqual(window.status.text(), status)

        with patch.object(window, '_screenshot', return_value=initial):
            window.resync_position()
        self.assertFalse(window.resync_retry)
        self.assertTrue(window.pending_analysis)
        self.assertFalse(window.last_capture_ok)

        window.board_visible = False
        window.request_analysis()
        self.assertIs(window.worker, worker)
        window.board_visible = window.last_capture_ok = True
        with patch.object(Analyzer, 'start'):
            window.request_analysis()
        self.assertIsNot(window.worker, worker)
        worker.variations.emit(results)
        self.assertIsNone(window.overlay.uci)
        window.worker.variations.emit(results)
        self.assertEqual(window.overlay.uci, 'e2e4')
        self.assertTrue(window.overlay.isVisible())

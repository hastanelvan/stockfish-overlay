"""Show both real windows, run Qt events, then close without changing user settings."""
import os
import tempfile
from threading import Event
import unittest
from pathlib import Path
from unittest.mock import patch

import chess
import chess.engine
from PySide6.QtCore import QRect, QSettings
from PySide6.QtWidgets import QApplication

from app import MainWindow
from auto_app import AutoWindow
from test_tracker import render


class GuiSmokeTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get('STOCKFISH_TEST_ENGINE'), 'STOCKFISH_TEST_ENGINE not set')
    def test_close_during_analysis_reaps_engine_and_ignores_queued_results(self):
        app = QApplication.instance() or QApplication([])
        engine_path = os.environ['STOCKFISH_TEST_ENGINE']
        popen = chess.engine.SimpleEngine.popen
        engines = []
        searching = Event()

        def open_engine(*args, **kwargs):
            engine = popen(*args, **kwargs)
            engines.append(engine)
            analysis = engine.analysis

            def signal_search(*args, **kwargs):
                result = analysis(*args, **kwargs)
                searching.set()
                return result

            engine.analysis = signal_search
            return engine

        with tempfile.TemporaryDirectory() as folder:
            settings = QSettings(str(Path(folder) / 'ui.ini'), QSettings.Format.IniFormat)
            with patch('app.QSettings', return_value=settings), patch('auto_app.QSettings', return_value=settings), \
                    patch('chess.engine.SimpleEngine.popen', side_effect=open_engine):
                for kind in (MainWindow, AutoWindow):
                    with self.subTest(mode=kind.__name__):
                        searching.clear()
                        window = kind()
                        try:
                            window.seconds.setValue(1.5)
                            if kind is MainWindow:
                                window.engine_path.setText(engine_path)
                                window.overlay.set_board(QRect(0, 0, 480, 480))
                                window.analyze()
                            else:
                                window.profile_path = Path(folder) / 'theme.npz'
                                window.engine.setText(engine_path)
                                window.running = window.board_visible = True
                                image = render(chess.Board())
                                window.read_position(image)
                                window.last_capture_ok = True
                                window.request_analysis()
                                with patch.object(window, '_capture', return_value=image):
                                    window.begin_detection()
                            # A cancellation before startup intentionally opens
                            # no child. Exercise a real, active UCI search here.
                            self.assertTrue(searching.wait(timeout=8))
                            self.assertEqual(len(engines), 1)
                            self.assertTrue(window.worker.isRunning())
                            self.assertTrue(window.close())
                            self.assertFalse(window.worker.isRunning())
                            if kind is AutoWindow:
                                self.assertFalse(window.detect_worker.isRunning())
                                self.assertIsNone(window.engine_session.engine)
                            self.assertEqual(engines.pop().returncode.result(timeout=5), 0)
                            app.processEvents()
                            self.assertFalse(window.overlay.isVisible())
                            self.assertIsNone(window.overlay.uci)
                        finally:
                            window.close()

    def test_windows_open_and_close(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / 'gui.ini'), QSettings.Format.IniFormat)
            with patch('app.QSettings', return_value=settings), patch('auto_app.QSettings', return_value=settings):
                for window_type in (MainWindow, AutoWindow):
                    with self.subTest(window=window_type.__name__):
                        window = window_type()
                        try:
                            window.show()
                            app.processEvents()
                            self.assertTrue(window.isVisible())
                            self.assertFalse(window.grab().isNull())
                        finally:
                            self.assertTrue(window.close())
                            app.processEvents()

"""Show both real windows, run Qt events, then close without changing user settings."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from app import MainWindow
from auto_app import AutoWindow


class GuiSmokeTests(unittest.TestCase):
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

"""Desktop dependency and font boundaries. These tests register no fonts."""

import os
import stat
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import desktop


class DocumentImportTests(unittest.TestCase):
    def test_reader_import_stays_independent_of_widgets_and_vision(self):
        # Discovery may have already imported all of these in this interpreter.
        code = """
import sys
sys.path.insert(0, sys.argv[1])
import study_import
heavy = {'board_view', 'study_widgets', 'PySide6.QtWidgets', 'PySide6.QtSvg', 'numpy', 'cv2'}
if loaded := heavy.intersection(sys.modules):
    raise RuntimeError(sorted(loaded))
"""
        root = Path(__file__).resolve().parents[1]
        subprocess.run([sys.executable, '-I', '-B', '-c', code, str(root)], check=True, timeout=15)


@unittest.skipUnless(os.name == 'nt', 'Windows system font fallback')
class DesktopTests(unittest.TestCase):
    def setUp(self):
        app = self.enterContext(patch.object(desktop, 'QApplication'))
        self.instance = app.instance.return_value
        self.instance.platformName.return_value = 'offscreen'
        self.fonts = self.enterContext(patch.object(desktop, 'QFontDatabase'))
        self.fonts.families.return_value = []
        self.enterContext(patch.object(desktop, 'QFont'))

    def test_font_source_ignores_windir(self):
        folder = desktop._windows_font_folder()
        self.assertTrue(folder.is_absolute())
        with patch.dict(os.environ, {'WINDIR': r'C:\untrusted-demo'}):
            self.assertEqual(desktop._windows_font_folder(), folder)
            desktop.prepare_fonts()
        calls = [entry.args[0] for entry in self.fonts.addApplicationFont.call_args_list]
        expected = [
            str(folder / face)
            for face in ('segoeui.ttf', 'seguisb.ttf', 'segoeuib.ttf', 'seguisym.ttf')
            if desktop._trusted_entry(folder / face, stat.S_ISREG)
        ]
        self.assertEqual(calls, expected)

    def test_fail_closed_on_missing_or_redirected_entry(self):
        path = Mock()
        info = path.lstat.return_value
        info.st_mode = stat.S_IFREG
        info.st_file_attributes = stat.FILE_ATTRIBUTE_REPARSE_POINT
        self.assertFalse(desktop._trusted_entry(path, stat.S_ISREG))
        path.lstat.side_effect = PermissionError
        self.assertFalse(desktop._trusted_entry(path, stat.S_ISREG))
        with patch.object(desktop, '_windows_font_folder', return_value=None):
            desktop.prepare_fonts()
        self.fonts.addApplicationFont.assert_not_called()

    def test_never_override_native_or_existing_fonts(self):
        with patch.object(desktop, '_windows_font_folder') as directory:
            self.instance.platformName.return_value = 'windows'
            desktop.prepare_fonts()
            self.instance.platformName.return_value = 'offscreen'
            self.fonts.families.return_value = ['Existing']
            desktop.prepare_fonts()
            directory.assert_not_called()

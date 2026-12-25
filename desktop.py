"""Process-local Qt setup shared by the study window and offscreen rendering."""

import os
import stat
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication


def _windows_font_folder() -> Path | None:
    """Avoid environment-controlled paths, including per-user Windows directories."""
    import ctypes
    from ctypes import wintypes

    system_windows = ctypes.WinDLL('kernel32').GetSystemWindowsDirectoryW
    system_windows.argtypes = (wintypes.LPWSTR, wintypes.UINT)
    system_windows.restype = wintypes.UINT
    directory = ctypes.create_unicode_buffer(32768)
    length = system_windows(directory, len(directory))
    if 0 < length < len(directory):
        return Path(directory.value) / 'Fonts'
    return None


def _trusted_entry(path, check):
    try:
        info = path.lstat()
    except OSError:
        return False
    return check(info.st_mode) and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT


def prepare_fonts():
    """The Windows offscreen plugin can start with an empty font database."""
    app = QApplication.instance()
    if app and app.platformName() == 'offscreen' and not QFontDatabase.families() and os.name == 'nt':
        folder = _windows_font_folder()
        if not folder or not _trusted_entry(folder, stat.S_ISDIR):
            return
        for face in ('segoeui.ttf', 'seguisb.ttf', 'segoeuib.ttf', 'seguisym.ttf'):
            if _trusted_entry(folder / face, stat.S_ISREG):
                QFontDatabase.addApplicationFont(str(folder / face))
        app.setFont(QFont('Segoe UI', 10))

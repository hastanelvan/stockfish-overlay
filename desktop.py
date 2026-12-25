"""Process-local Qt setup and shared study and practice dialogs."""

import os
import stat
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QPixmap
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout


def fit_window(widget, width, height):
    """Reserve logical space for the Windows frame, title bar and borders."""
    screen = widget.screen().availableGeometry()
    widget.resize(min(width, screen.width() - 32), min(height, screen.height() - 56))


class ReferenceDialog(QDialog):
    """Ask about an unfamiliar reference without preselecting an army."""

    def __init__(self, parent, image, tr):
        super().__init__(parent)
        self.side = None
        self.setWindowTitle(tr('Verify the starting position'))
        layout = QVBoxLayout(self)
        message = QLabel(tr('Check every starting square. Which side is at the bottom of this image?'))
        message.setWordWrap(True)
        layout.addWidget(message)
        preview = QLabel()
        preview.setAccessibleName(tr('Piece theme reference image'))
        preview.setPixmap(QPixmap.fromImage(image))
        layout.addWidget(preview, 0, Qt.AlignmentFlag.AlignHCenter)
        row = QHBoxLayout()
        self.white = QPushButton(tr('White'))
        self.black = QPushButton(tr('Black'))
        self.cancel = QPushButton(tr('Cancel'))
        self.white.clicked.connect(lambda: self.choose(False))
        self.black.clicked.connect(lambda: self.choose(True))
        self.cancel.clicked.connect(self.reject)
        for button in (self.white, self.black, self.cancel):
            button.setAutoDefault(False)
            row.addWidget(button)
        self.cancel.setDefault(True)
        self.cancel.setFocus()
        layout.addLayout(row)
        self.setMinimumWidth(366)

    def choose(self, black_bottom):
        self.side = black_bottom
        self.accept()


def confirm_reference_side(parent, image):
    dialog = ReferenceDialog(parent, image, parent.language.text)
    try:
        return dialog.side if dialog.exec() == QDialog.DialogCode.Accepted else None
    finally:
        dialog.deleteLater()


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

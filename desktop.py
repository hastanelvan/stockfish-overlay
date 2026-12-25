"""Process-local Qt setup shared by the study window and offscreen rendering."""

import os
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication


def prepare_fonts():
    """The Windows offscreen plugin can start with an empty font database."""
    app = QApplication.instance()
    if app and app.platformName() == 'offscreen' and not QFontDatabase.families() and os.name == 'nt':
        folder = Path(os.environ['WINDIR']) / 'Fonts'
        for face in ('segoeui.ttf', 'seguisb.ttf', 'segoeuib.ttf', 'seguisym.ttf'):
            QFontDatabase.addApplicationFont(str(folder / face))
        app.setFont(QFont('Segoe UI', 10))

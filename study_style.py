"""Local vector assets, colors and sizing for the study workspace."""

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer


@dataclass(frozen=True)
class Colors:
    canvas: str
    panel: str
    secondary: str
    hover: str
    border: str
    text: str
    muted: str
    accent: str
    action: str
    ink: str
    danger: str


DARK = Colors(
    '#10161d',
    '#19232c',
    '#222f39',
    '#30414e',
    '#33414d',
    '#eff4f6',
    '#acbdca',
    '#87e2ba',
    '#83e3bc',
    '#102e24',
    '#ff9d9b',
)
LIGHT = Colors(
    '#eef2f0',
    '#ffffff',
    '#f2f6f4',
    '#e1ebe6',
    '#cbd8d2',
    '#152621',
    '#48645a',
    '#116749',
    '#17684e',
    '#ffffff',
    '#a52931',
)

SYMBOLS = {
    'new': 'M12 4 V20 M4 12 H20',
    'open': 'M3 18V5h6l2 3h9v3 M3 19l3-8h16l-3 8Z',
    'save': 'M4 4h13l3 3v13H4Z M8 4v6h8V4 M8 20v-6h8v6',
    'fen': 'M4 4h16v16H4Z M4 12h16 M12 4v16 M4 8h4V4 M20 16h-4v4',
    'flip': 'M4 10a8 8 0 0 1 14-3l2 3 M20 4v6h-6 M20 14A8 8 0 0 1 6 17l-2-3 M4 20v-6h6',
    'settings': 'M4 7h5 M13 7h7 M4 17h11 M19 17h1 M9 4h4v6H9Z M15 14h4v6h-4Z',
    'back': 'M15 5l-7 7 7 7',
    'forward': 'M9 5l7 7-7 7',
    'first': 'M6 5v14 M18 5l-7 7 7 7',
    'last': 'M18 5v14 M6 5l7 7-7 7',
    'play': 'M7 4l12 8-12 8Z',
    'pause': 'M8 5v14 M16 5v14',
    'copy': 'M8 8h12v13H8Z M15 5V3H4v13h1',
    'menu': 'M4 6h16 M4 12h16 M4 18h16',
    'close': 'M6 6l12 12 M18 6L6 18',
    'clock': 'M12 4a8 8 0 1 0 .01 0 M12 8v5l3 2',
    'knight': 'M5 20h14 M6 16c1-3 5-4 4-7l-4 2-2-1 4-6h4l1-2c6 3 6 10 5 14Z',
}
LOGO = Path(__file__).resolve().parent / 'assets' / 'overlay.svg'


def vector_icon(symbol: str, color: str, size=18) -> QIcon:
    if symbol == 'logo':
        renderer = QSvgRenderer(str(LOGO))
    else:
        data = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
            f'<path fill="none" stroke="{color}" stroke-width="1.9" stroke-linecap="round" '
            f'stroke-linejoin="round" d="{SYMBOLS[symbol]}"/></svg>'
        )
        renderer = QSvgRenderer(QByteArray(data.encode()))
    pixels = QPixmap(size * 3, size * 3)
    pixels.fill(Qt.GlobalColor.transparent)
    with QPainter(pixels) as painter:
        renderer.render(painter)
    pixels.setDevicePixelRatio(3)
    return QIcon(pixels)


def stylesheet(c: Colors):
    icons = LOGO.parent.as_posix()
    return f"""
        QMainWindow#study, QWidget#root, QWidget#scroller, QDialog {{
            background: {c.canvas}; color: {c.text};
        }}
        QWidget {{ font: 14px "Segoe UI"; color: {c.text}; }}
        QScrollArea {{ border: 0; background: transparent; }}
        QWidget#preference {{ background: {c.panel}; }}
        QFrame#panel {{ background: {c.panel}; border: 1px solid {c.border}; border-radius: 16px; }}
        QFrame#header {{ background: {c.panel}; border-bottom: 1px solid {c.border}; }}
        QFrame#rule {{ background: {c.border}; max-height: 1px; min-height: 1px; }}
        QLabel {{ background: transparent; border: 0; }}
        QLabel#brand {{ font-size: 19px; font-weight: 650; }}
        QLabel#title {{ font-size: 19px; font-weight: 650; }}
        QLabel#eyebrow {{ color: {c.muted}; font-size: 12px; font-weight: 650; letter-spacing: .6px; }}
        QLabel#muted {{ color: {c.muted}; font-size: 13px; }}
        QLabel#value {{ font-size: 29px; font-weight: 650; }}
        QLabel#status {{ color: {c.accent}; font-weight: 600; }}
        QLabel#warning {{ color: {c.danger}; font-weight: 600; }}
        QLabel#flag {{ background: {c.secondary}; border-radius: 6px; padding: 5px 9px;
                      color: {c.accent}; font-size: 12px; font-weight: 650; }}
        QPushButton, QToolButton, QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit, QPlainTextEdit {{
            border: 1px solid {c.border}; border-radius: 8px; background: {c.secondary};
            color: {c.text}; padding: 7px 10px; min-height: 20px;
            selection-background-color: {c.action}; selection-color: {c.ink};
        }}
        QPushButton, QToolButton {{ font-weight: 600; }}
        QPushButton:hover, QToolButton:hover, QComboBox:hover {{ background: {c.hover}; }}
        QPushButton:pressed {{ border-color: {c.accent}; }}
        QPushButton#toolbar {{ background: transparent; border-color: transparent; padding: 7px 9px; }}
        QPushButton#toolbar:hover {{ background: {c.hover}; }}
        QPushButton#action {{ border-color: {c.action}; background: {c.action}; color: {c.ink}; }}
        QPushButton#action:hover {{ border-color: {c.text}; }}
        QPushButton:focus, QToolButton:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus,
        QDoubleSpinBox:focus, QPlainTextEdit:focus, QCheckBox:focus, QTableWidget:focus {{
            border: 2px solid {c.accent};
        }}
        QPushButton:disabled {{ color: {c.muted}; background: {c.canvas}; border-color: {c.border}; }}
        QPushButton#action:disabled {{ color: {c.muted}; background: {c.secondary}; border-color: {c.border}; }}
        QPushButton#candidate {{ min-height: 63px; max-height: 63px; padding: 0; border: none; }}
        QComboBox {{ padding-right: 20px; }}
        QComboBox::drop-down {{ border: none; width: 24px; }}
        QComboBox::down-arrow, QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
            image: url("{icons}/chevron-down.svg"); width: 14px; height: 14px;
        }}
        QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
            image: url("{icons}/chevron-up.svg"); width: 14px; height: 14px;
        }}
        QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
            border: none; background: transparent; width: 26px;
        }}
        QListWidget, QComboBox QAbstractItemView, QMenu {{ background: {c.panel}; color: {c.text};
            selection-background-color: {c.hover}; selection-color: {c.text}; border: 1px solid {c.border}; }}
        QListWidget::item {{ padding: 5px 9px; }}
        QListWidget::item:selected {{ background: {c.action}; color: {c.ink}; }}
        QMenu::item {{ padding: 7px 24px; }}
        QMenu::item:selected {{ background: {c.hover}; }}
        QCheckBox {{ padding: 4px; spacing: 8px; border: 2px solid transparent; border-radius: 5px; }}
        QTableWidget {{ background: {c.panel}; color: {c.text}; border: 2px solid transparent;
                       font: 15px "Segoe UI"; border-radius: 7px; }}
        QTabWidget::pane {{ border: 1px solid {c.border}; background: {c.panel}; border-radius: 10px; }}
        QTabBar::tab {{ background: {c.secondary}; color: {c.muted}; padding: 10px 15px;
                       border: 1px solid {c.border}; border-top-left-radius: 7px; border-top-right-radius: 7px; }}
        QTabBar::tab:selected {{ background: {c.panel}; color: {c.accent}; }}
        QScrollBar:vertical {{ background: transparent; width: 9px; }}
        QScrollBar::handle:vertical {{ background: {c.border}; border-radius: 4px; min-height: 35px; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QToolTip {{ padding: 6px; background: {c.panel}; color: {c.text}; border: 1px solid {c.border}; }}
    """

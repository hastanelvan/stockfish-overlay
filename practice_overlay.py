"""Ranked analysis on a transparent, board-sized automatic practice window."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from functools import lru_cache

import chess
from PySide6.QtCore import QRect, QRectF
from PySide6.QtGui import QFontMetricsF, QPainter
from PySide6.QtWidgets import QApplication

from analysis import Snapshot
from app import Overlay
from board_layout import Layout
from board_view import font, paint_bar, paint_candidates
from preferences import Options


@lru_cache(maxsize=1)
def _window_lookup():
    user = ctypes.WinDLL('user32', winmode=0x800)
    user.WindowFromPoint.argtypes = (wintypes.POINT,)
    user.WindowFromPoint.restype = wintypes.HWND
    user.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
    user.GetAncestor.restype = wintypes.HWND
    return user


def source_window(display, point):
    """Read just the top-level window identity at a point on the selected display."""
    if QApplication.platformName() != 'windows':
        return None
    origin = display.geometry().topLeft()
    offset = (point - origin) * display.devicePixelRatio()
    native = origin + offset
    try:
        user = _window_lookup()
        window = user.WindowFromPoint(wintypes.POINT(native.x(), native.y()))
        return user.GetAncestor(window, 2) if window else None  # GA_ROOT
    except (AttributeError, OSError):
        return None


class PracticeOverlay(Overlay):
    def __init__(self):
        super().__init__(full_screen=False)
        self.snapshot: Snapshot | None = None
        self.options = Options()
        self.bar = QRect()
        self.markers = []

    @property
    def layout_info(self):
        origin = self.geometry().topLeft()
        board = QRectF(self.board_area.translated(-origin)) if self.board_area else QRectF()
        return Layout(board, QRectF(self.bar.translated(-origin)), self.black_bottom, external=True)

    def _bar_area(self, board, display, source, avoid):
        available = display.availableGeometry()
        if not isinstance(available, QRect) or not available.contains(board):
            return QRect()
        # Keep the badge and border inside the work area. Prefer the left
        # margin, moving to the right when the board abuts a window edge.
        width = self.options.bar_width
        for x in (board.left() - width - 7, board.right() + 8):
            bar = QRect(x, board.top()+1, width, board.height()-2)
            footprint = bar.adjusted(-3, -1, 3, 1)
            if not available.contains(footprint) or avoid.intersects(footprint):
                continue
            if QApplication.platformName() == 'windows':
                # Do not paint over an adjacent application in a split desktop.
                permitted = {source}
                if self.isVisible():
                    permitted.add(int(self.winId()))
                if not source or any(source_window(display, p) not in permitted for p in (
                        footprint.topLeft(), footprint.topRight(), footprint.center(),
                        footprint.bottomLeft(), footprint.bottomRight())):
                    continue
            return bar
        return QRect()

    def place(self, board, display, source, show_bar, avoid):
        bar = self._bar_area(board, display, source, avoid) if show_bar else QRect()
        if self.board_area == board and self.bar == bar:
            return
        self.board_area = QRect(board)
        self.bar = bar
        bounds = board.united(bar.adjusted(-3, -1, 3, 1)) if not bar.isEmpty() else board
        if self.geometry() != bounds:
            self.setGeometry(bounds)
        self._layout_candidates()
        self.update()

    def _layout_candidates(self):
        if not self.snapshot or not self.board_area:
            self.markers = []
            return
        view = self.layout_info
        # Use the default rank palette, independent of Study preferences.
        self.options = Options(label_size=max(10, min(15, round(view.pitch * .21))),
                               indicator_width=max(3, min(15, round(view.pitch * .13))))
        metrics = QFontMetricsF(font(self.options.label_size))
        self.markers = view.markers(self.snapshot, self.options, metrics, chess.Board(self.snapshot.fen).piece_map())

    def set_snapshot(self, snapshot):
        if self.snapshot == snapshot:
            return
        self.snapshot = snapshot
        self._layout_candidates()
        self.set_moves([line.uci for line in snapshot.lines] if snapshot else [])

    def paintEvent(self, event):
        if not self.snapshot or not self.board_area:
            return
        view = self.layout_info
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            if not view.bar.isEmpty():
                value = self.snapshot.evaluation
                paint_bar(painter, view, value.white_fraction if value else None,
                          value.signed_text if value else '—')
            paint_candidates(painter, view, self.markers, self.options)

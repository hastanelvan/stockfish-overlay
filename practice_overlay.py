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
    user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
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


def window_identity(window):
    """A window handle alone can be reused after the external window closes."""
    if not window or QApplication.platformName() != 'windows':
        return None
    try:
        process = wintypes.DWORD()
        thread = _window_lookup().GetWindowThreadProcessId(window, ctypes.byref(process))
        return [window, process.value, thread] if thread and process.value else None
    except (AttributeError, OSError):
        return None


class PracticeOverlay(Overlay):
    def __init__(self):
        super().__init__(full_screen=False)
        self.snapshot: Snapshot | None = None
        self.pending = False
        self.candidates = True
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
        width = max(24, min(30, round(board.width() / 20)))
        for x in (board.left() - width - 10, board.right() + 11):
            bar = QRect(x, board.top()+1, width, board.height()-2)
            footprint = bar.adjusted(-7, -1, 7, 1)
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
        bounds = board.united(bar.adjusted(-7, -1, 7, 1)) if not bar.isEmpty() else board
        if self.geometry() != bounds:
            self.setGeometry(bounds)
        self._layout_candidates()
        self.update()

    def _layout_candidates(self):
        if not self.snapshot or not self.candidates or not self.board_area:
            self.markers = []
            return
        view = self.layout_info
        # Use the default rank palette, independent of Study preferences.
        self.options = Options(label_size=max(10, min(12, round(view.pitch * .18))),
                               indicator_width=max(3, min(8, round(view.pitch * .07))))
        metrics = QFontMetricsF(font(self.options.label_size))
        self.markers = view.markers(self.snapshot, self.options, metrics, chess.Board(self.snapshot.fen).piece_map())

    def set_snapshot(self, snapshot, *, pending=False, candidates=True):
        if self.snapshot == snapshot and self.pending == pending and self.candidates == candidates:
            return
        self.snapshot = snapshot
        self.pending = pending
        self.candidates = candidates
        self._layout_candidates()
        self.set_moves([line.uci for line in snapshot.lines] if snapshot and candidates else [])

    def paintEvent(self, event):
        if not (self.snapshot or self.pending) or not self.board_area:
            return
        view = self.layout_info
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            if not view.bar.isEmpty():
                value = self.snapshot.evaluation if self.snapshot else None
                paint_bar(painter, view, value.white_fraction if value else None,
                          value.signed_text if value else ('…' if self.pending else '—'))
            paint_candidates(painter, view, self.markers, self.options)

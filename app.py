"""Stockfish Overlay Demo — for personal analysis / permitted training games.

Windows/Qt transparent click-through overlay + manual FEN and board area input.
Automatic recognition of the on-screen pieces is intentionally not included.
"""
from __future__ import annotations

import sys
from pathlib import Path

import chess
from PySide6.QtCore import QPoint, QPointF, QRect, QSettings, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from engine import (
    Analyzer,
    EngineCloser,
    last_capture,
)
from engine import EngineSession as EngineSession
from engine import human_move as human_move
from engine import strength_options as strength_options
from i18n import InterfaceLanguage, Message
from positions import legal_move, parse_fen
from release_info import bundled_engine, selected_engine


class StrengthChooser(QComboBox):
    def __init__(self, language):
        super().__init__()
        language.combo_item(self, 'Full strength', None)
        for elo in [1320, *range(1400, 3200, 100), 3190]:
            self.addItem(f"{elo} Elo", elo)
        language.combo_item(self, '3500 Elo (full strength if unsupported)', 3500)


class Overlay(QWidget):
    """Click-through, non-activating overlay. Manual selection uses the primary screen."""

    def __init__(self, *, full_screen=True):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.board_area: QRect | None = None
        self.uci: str | None = None
        self.moves = []
        self.black_bottom = False
        if full_screen:
            self.setGeometry(QApplication.primaryScreen().geometry())
        self.hide()

    def set_board(self, rectangle: QRect):
        self.board_area = QRect(rectangle).normalized()
        self.update()

    def set_move(self, uci: str | None):
        self.set_moves([uci] if uci else [])

    def set_moves(self, moves):
        self.moves = [m for m in moves[:3] if len(m) >= 4]
        self.uci = self.moves[0] if self.moves else None
        self.update()

    def square_center(self, square: str) -> QPoint:
        assert self.board_area is not None
        file_idx = ord(square[0]) - ord("a")
        rank_idx = int(square[1]) - 1
        if self.black_bottom:
            col, row = 7 - file_idx, rank_idx
        else:
            col, row = file_idx, 7 - rank_idx
        r = self.board_area
        return QPoint(
            round(r.left() + (col + 0.5) * r.width() / 8 - self.geometry().left()),
            round(r.top() + (row + 0.5) * r.height() / 8 - self.geometry().top()),
        )

    def paintEvent(self, event):
        if not self.board_area or not self.moves:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # Paint the best last so overlapping alternatives do not bury it.
        for rank in reversed(range(len(self.moves))):
            self.draw_arrow(painter, self.moves[rank], rank)
        painter.end()

    def draw_arrow(self, painter, uci, rank):
        p1, p2 = self.square_center(uci[:2]), self.square_center(uci[2:4])
        dx, dy = p2.x()-p1.x(), p2.y()-p1.y()
        length = (dx*dx+dy*dy)**.5
        if length < 1:
            return
        ux, uy = dx/length, dy/length
        size = min(self.board_area.width(), self.board_area.height())/8
        shaft = size * (.105 if rank == 0 else .085)
        head = min(size*.30, length*.35)
        wing = size * (.19 if rank == 0 else .16)
        start = size*.17
        # One filled silhouette avoids doubled opacity where shaft meets head.
        def point(t, offset):
            return QPointF(p1.x()+ux*t-uy*offset, p1.y()+uy*t+ux*offset)
        neck = length-head
        path = QPainterPath()
        path.moveTo(point(start, -shaft/2))
        path.lineTo(point(neck, -shaft/2))
        path.lineTo(point(neck, -wing))
        path.lineTo(point(length, 0))
        path.lineTo(point(neck, wing))
        path.lineTo(point(neck, shaft/2))
        path.lineTo(point(start, shaft/2))
        path.quadTo(point(start-shaft*.75,0),point(start,-shaft/2))
        path.closeSubpath()
        color = QColor(45, 210, 114, 155) if rank == 0 else QColor(239, 72, 83, 125 if rank == 1 else 100)
        painter.setPen(QPen(QColor(255,255,255,75), max(.7,size*.012), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(color)
        painter.drawPath(path)


class RegionPicker(QWidget):
    selected = Signal(QRect)
    cancelled = Signal()

    def __init__(self, language):
        super().__init__(None)
        self.language = language
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setGeometry(QApplication.primaryScreen().geometry())
        self.begin: QPoint | None = None
        self.end: QPoint | None = None
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.begin = event.position().toPoint()
            self.end = self.begin
            self.update()

    def mouseMoveEvent(self, event):
        if self.begin is not None:
            self.end = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.begin is not None:
            self.end = event.position().toPoint()
            r = QRect(self.begin, self.end).normalized()
            self.hide()
            if r.width() >= 120 and r.height() >= 120:
                r.translate(self.geometry().topLeft())
                self.selected.emit(r)
            else:
                self.cancelled.emit()
            self.deleteLater()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            self.cancelled.emit()
            self.deleteLater()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 65))
        painter.setPen(QColor("white"))
        painter.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        painter.drawText(24, 40, self.language.text('Drag from the top-left to the bottom-right of the board  |  Esc to cancel'))
        if self.begin is not None and self.end is not None:
            rectangle = QRect(self.begin, self.end).normalized()
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            painter.fillRect(rectangle, Qt.GlobalColor.transparent)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            painter.setPen(QPen(QColor("#4ef18a"), 3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rectangle)
        painter.end()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.language = InterfaceLanguage(QSettings('OverlayLab', 'StockfishOverlay'))
        self.language.bind(self.setWindowTitle, 'Stockfish Overlay — Training / Analysis')
        self.setMinimumWidth(540)
        self.overlay = Overlay()
        self.picker: RegionPicker | None = None
        self.worker: Analyzer | None = None
        self._closer: EngineCloser | None = None
        self._close_when_idle = False

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.addWidget(self.language.toggle_button, alignment=Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self.language.widget(QLabel, 'Transparent arrows for personal analysis and permitted practice'))

        bundled = bundled_engine()
        self.engine_path = QLineEdit(str(bundled.path) if bundled else '')
        self.language.bind(self.engine_path.setPlaceholderText, 'Example: C:\\Stockfish\\stockfish-windows-x64.exe')
        browse = self.language.widget(QPushButton, 'Browse…')
        browse.clicked.connect(self.choose_engine)
        engine_row = QHBoxLayout()
        engine_row.addWidget(self.engine_path, 1)
        engine_row.addWidget(browse)
        layout.addWidget(self.language.widget(QLabel, 'Stockfish executable:'))
        layout.addLayout(engine_row)

        self.fen_entry = QLineEdit(chess.STARTING_FEN)
        layout.addWidget(self.language.widget(QLabel, 'Position to analyze (FEN):'))
        layout.addWidget(self.fen_entry)

        self.seconds = QDoubleSpinBox()
        self.seconds.setRange(0.1, 10.0)
        self.seconds.setSingleStep(0.25)
        self.seconds.setValue(0.75)
        self.language.bind(self.seconds.setSuffix, ' seconds')
        self.strength = StrengthChooser(self.language)
        self.strength.currentIndexChanged.connect(self.strength_changed)
        self.human_like = self.language.widget(QCheckBox, 'Human-like moves')
        self.language.bind(self.human_like.setToolTip, 'Favor development, castling and recaptures when evaluations are close.')
        self.human_like.toggled.connect(self.strength_changed)
        self.flip = self.language.widget(QCheckBox, 'Black at the bottom (flip board)')
        self.flip.toggled.connect(self.orientation_changed)
        settings = QFormLayout()
        settings.addRow(self.language.widget(QLabel, 'Analysis time:'), self.seconds)
        settings.addRow(self.language.widget(QLabel, 'Engine strength:'), self.strength)
        settings.addRow(self.human_like)
        settings.addRow(self.language.widget(QLabel, 'Orientation:'), self.flip)
        layout.addLayout(settings)

        board_button = self.language.widget(QPushButton, '1. Select the board on screen')
        board_button.clicked.connect(self.choose_area)
        self.analyze_button = self.language.widget(QPushButton, '2. Analyze with Stockfish and show the arrow')
        self.analyze_button.clicked.connect(self.analyze)
        hide_button = self.language.widget(QPushButton, 'Hide / show arrow')
        hide_button.clicked.connect(self.toggle_arrow)
        layout.addWidget(board_button)
        layout.addWidget(self.analyze_button)
        layout.addWidget(hide_button)

        self.best_move = None
        self._played_board: chess.Board | None = None
        self._current_analysis: Analyzer | None = None
        self.uci_entry = QLineEdit()
        self.language.bind(self.uci_entry.setPlaceholderText, 'e.g. e2e4 (apply a move manually)')
        apply_move = self.language.widget(QPushButton, 'Apply move')
        apply_move.clicked.connect(self.apply_uci)
        self.uci_entry.returnPressed.connect(self.apply_uci)
        move_row = QHBoxLayout()
        move_row.addWidget(self.uci_entry)
        move_row.addWidget(apply_move)
        layout.addWidget(self.language.widget(QLabel, 'Optional: enter a UCI move to advance the position'))
        layout.addLayout(move_row)

        self.status_label = self.language.widget(QLabel, 'Select the board and the Stockfish executable, then analyze.')
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        notes = self.language.widget(QLabel, 'In manual mode, enter the FEN and select the board on your primary monitor.')
        notes.setWordWrap(True)
        layout.addWidget(notes)
        self.setCentralWidget(root)
        self.fen_entry.textChanged.connect(self.position_changed)
        self.engine_path.textChanged.connect(self.search_settings_changed)
        self.seconds.valueChanged.connect(self.search_settings_changed)

    def clear_result(self):
        if self._current_analysis is not None and self._current_analysis.isRunning():
            self._current_analysis.requestInterruption()
        self._current_analysis = None
        self.best_move = None
        self.overlay.set_move(None)
        self.overlay.hide()

    def search_settings_changed(self):
        if self._current_analysis or self.best_move:
            self.clear_result()
            self.language.bind(self.status_label.setText, 'Analysis settings changed. Analyze again.')

    def position_changed(self):
        self._played_board = None
        self.clear_result()
        self.language.bind(self.status_label.setText, 'Position changed. Analyze again for the current position.')

    def choose_engine(self):
        path, _ = QFileDialog.getOpenFileName(self, self.language.text('Stockfish executable'), '', self.language.text('Windows applications (*.exe);;All files (*)'))
        if path:
            self.engine_path.setText(path)

    def orientation_changed(self, checked):
        self.overlay.black_bottom = checked
        self.overlay.update()

    def strength_changed(self):
        refresh = bool(self.best_move)
        self.search_settings_changed()
        if refresh:
            self.analyze()

    def choose_area(self):
        if self.picker is not None and self.picker.isVisible():
            self.picker.activateWindow()
            return
        self.overlay.hide()
        self.picker = RegionPicker(self.language)
        self.picker.selected.connect(self.area_selected)
        self.picker.cancelled.connect(self.area_cancelled)
        self.picker.show()
        self.picker.activateWindow()

    def area_cancelled(self):
        self.picker = None
        self.language.bind(self.status_label.setText, 'Board selection canceled.')

    def area_selected(self, area: QRect):
        self.picker = None
        self.overlay.set_board(area)
        self.language.bind(self.status_label.setText, Message('Board selected: {} × {} px. Ready to analyze.', area.width(), area.height()))
        if self.overlay.uci:
            self.overlay.show()

    def toggle_arrow(self):
        if self.overlay.isVisible():
            self.overlay.hide()
        elif self.overlay.board_area is not None and self.overlay.uci:
            self.overlay.show()
        else:
            self.language.bind(self.status_label.setText, 'Select the board and analyze a move first.')

    def _input_board(self):
        if self._played_board is not None:
            return self._played_board
        return parse_fen(self.fen_entry.text())

    def analyze(self):
        if self.worker is not None and self.worker.isRunning():
            return
        if not self._release_engine():
            return
        path = self.engine_path.text().strip().strip('"')
        if not Path(path).is_file():
            QMessageBox.warning(self, self.language.text('Stockfish not found'), self.language.text('Select the Stockfish executable first.'))
            return
        if self.overlay.board_area is None:
            QMessageBox.warning(self, self.language.text('No board selected'), self.language.text('Select the chessboard on screen first.'))
            return
        try:
            board = self._input_board()
        except ValueError as exc:
            QMessageBox.warning(self, self.language.text('FEN error'), self.language.text(exc))
            return
        self.clear_result()
        self.analyze_button.setEnabled(False)
        self.strength.setEnabled(False)
        self.human_like.setEnabled(False)
        self.language.bind(self.status_label.setText, 'Stockfish is analyzing…')
        self.worker = Analyzer(board, selected_engine(path), self.seconds.value(), elo=self.strength.currentData(),
                               human_like=self.human_like.isChecked(), last_move=last_capture(board))
        self._current_analysis = self.worker
        self.worker.success.connect(self.analysis_done)
        self.worker.failure.connect(self.analysis_failed)
        self.worker.finished.connect(self.analysis_finished)
        self.worker.start()

    def analysis_finished(self):
        if self.sender() is self.worker and self._closer is None:
            self.analyze_button.setEnabled(True)
            self.strength.setEnabled(True)
            self.human_like.setEnabled(True)

    def _release_engine(self, *, closing=False):
        """Retry a one-shot worker's failed cleanup before replacement or close."""
        if self._closer is not None:
            self._close_when_idle |= closing
            return False
        if self.worker is None or self.worker.session is None or self.worker.session.engine is None:
            return True
        self.clear_result()
        self._close_when_idle = closing
        self.analyze_button.setEnabled(False)
        self.language.bind(self.status_label.setText, 'Finishing analysis…')
        self._closer = EngineCloser(self.worker.session)
        self._closer.finished.connect(self._engine_released)
        self._closer.start()
        return False

    def _engine_released(self):
        if self.sender() is not self._closer:
            return
        error = self._closer.error
        self._closer = None
        closing, self._close_when_idle = self._close_when_idle, False
        self.analyze_button.setEnabled(True)
        self.strength.setEnabled(True)
        self.human_like.setEnabled(True)
        if error is not None:
            self.language.bind(self.status_label.setText, error)
        elif closing:
            self.close()
        else:
            self.language.bind(self.status_label.setText, 'Ready')

    def analysis_done(self, uci, san, score):
        if self._current_analysis is None or self.sender() is not self._current_analysis:
            return
        self.best_move = uci
        self.overlay.set_move(uci)
        self.overlay.show()
        self.language.bind(self.status_label.setText, Message('{} | Suggested move: {} ({}) | {}', self.worker.effective_strength_text, san, uci, score))

    def analysis_failed(self, message):
        if self._current_analysis is None or self.sender() is not self._current_analysis:
            return
        self.clear_result()
        self.language.bind(self.status_label.setText, Message('Analysis error: {}', message))

    def apply_uci(self):
        try:
            board = self._input_board()
            move = legal_move(board, self.uci_entry.text())
            board.push(move)
            self.fen_entry.setText(board.fen())
            self._played_board = board
            self.uci_entry.clear()
            self.language.bind(self.status_label.setText, 'Move applied. Analyze again for the current position.')
        except ValueError as exc:
            QMessageBox.warning(self, self.language.text('Move error'), self.language.text(exc))

    def closeEvent(self, event):
        self.clear_result()
        self.overlay.close()
        if self.picker:
            self.picker.close()
        if self.worker is not None and self.worker.isRunning():
            if not self.worker.wait(1800):
                event.ignore()
                self.language.bind(self.status_label.setText, 'The engine is shutting down. Try closing again in a few seconds.')
                return
        if not self._release_engine(closing=True):
            event.ignore()
            return
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

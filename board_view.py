"""A keyboard and pointer operated study board. This widget never captures the desktop."""

from __future__ import annotations

from math import hypot

import chess
import chess.svg
from PySide6.QtCore import QByteArray, QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget

from analysis import Snapshot
from board_layout import Layout
from desktop import prepare_fonts
from positions import game_outcome
from preferences import Options


def font(size, weight=QFont.Weight.DemiBold):
    result = QFont('Segoe UI')
    result.setPixelSize(size)
    result.setWeight(weight)
    return result


class BoardView(QWidget):
    move_requested = Signal(object)
    square_focused = Signal(int)

    def __init__(self, options: Options, parent=None):
        prepare_fonts()
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(342, 300)
        self.options = options
        self.board = chess.Board()
        self.flipped = False
        self.snapshot: Snapshot | None = None
        self.selected = None
        self.cursor = chess.E2
        self._pressed = None
        self._pieces = {
            symbol: QSvgRenderer(QByteArray(chess.svg.piece(chess.Piece.from_symbol(symbol)).encode()), self)
            for symbol in 'KQRBNPkqrbnp'
        }
        self.fraction = None
        self.transition = QVariantAnimation(self)
        self.transition.setDuration(180)
        self.transition.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.transition.valueChanged.connect(self._interpolate)

    def sizeHint(self):
        return QSize(670, 610)

    @property
    def layout_info(self):
        return Layout.fit(self.width(), self.height(), self.options, self.flipped)

    @property
    def markers(self):
        # Legal targets take precedence while choosing a move. The bar and
        # side panel continue to show the current position's analysis.
        if self.selected is not None:
            return []
        return self.layout_info.markers(
            self.snapshot,
            self.options,
            QFontMetricsF(font(self.options.label_size)),
            self.board.piece_map() if self.snapshot else (),
        )

    def configure(self, options):
        self.options = options
        self.transition.stop()
        score = self.snapshot.evaluation if self.snapshot else None
        self.fraction = score.white_fraction if score else None
        self.update()

    def set_position(self, board: chess.Board, flipped: bool):
        self.board = board.copy()
        self.flipped = flipped
        self.selected = self._pressed = None
        self.cursor = (
            self.board.peek().to_square if self.board.move_stack else chess.E2 if self.board.turn else chess.E7
        )
        self.set_snapshot(None)
        self.square_focused.emit(self.cursor)

    def flip(self, flipped: bool):
        self.flipped = flipped
        self._pressed = None
        self.square_focused.emit(self.cursor)
        self.update()

    def set_snapshot(self, snapshot: Snapshot | None):
        self.transition.stop()
        # Generation checks belong to the window. Guard the widget boundary too.
        if snapshot is not None and snapshot.fen != self.board.fen():
            snapshot = None
        self.snapshot = snapshot
        score = snapshot.evaluation if snapshot else None
        if score is None:
            self.fraction = None
        elif not self.options.bar_visible or not self.isVisible():
            self.fraction = score.white_fraction
        else:
            start = 0.5 if self.fraction is None else self.fraction
            self.transition.setStartValue(start)
            self.transition.setEndValue(score.white_fraction)
            self.fraction = start
            self.transition.start()
        self.update()

    def _interpolate(self, value):
        if self.snapshot and self.snapshot.evaluation is not None:
            self.fraction = float(value)
            self.update(self.layout_info.bar.adjusted(-4, -1, 4, 1).toAlignedRect())

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = self.layout_info.at(event.position())
        else:
            self.selected = self._pressed = None
            self.square_focused.emit(self.cursor)
            self.update()

    def mouseReleaseEvent(self, event):
        source, self._pressed = self._pressed, None
        target = self.layout_info.at(event.position())
        if event.button() == Qt.MouseButton.LeftButton and source is not None and target is not None:
            if source != target:
                if self.board.color_at(source) != self.board.turn:
                    return
                self.selected = source
            self.choose(target)

    def keyPressEvent(self, event):
        key = event.key()
        offsets = {
            Qt.Key.Key_Left: (-1, 0),
            Qt.Key.Key_Right: (1, 0),
            Qt.Key.Key_Up: (0, 1),
            Qt.Key.Key_Down: (0, -1),
        }
        if key in offsets:
            dx, dy = offsets[key]
            sign = -1 if self.flipped else 1
            col = max(0, min(7, chess.square_file(self.cursor) + dx * sign))
            row = max(0, min(7, chess.square_rank(self.cursor) + dy * sign))
            self.cursor = chess.square(col, row)
            self.square_focused.emit(self.cursor)
        elif key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.choose(self.cursor)
        elif key == Qt.Key.Key_Escape:
            self.selected = None
            self.square_focused.emit(self.cursor)
        else:
            super().keyPressEvent(event)
            return
        self.update()

    def choose(self, square):
        self.cursor = square
        if game_outcome(self.board):
            # A drag selects its origin before this guard. Forced draws can
            # still have legal moves, but the finished game has no targets.
            self.selected = None
            self.square_focused.emit(square)
            self.update()
            return
        source = self.selected
        if self.board.color_at(square) == self.board.turn:
            self.selected = None if square == source else square
        elif source is not None:
            options = tuple(
                move
                for move in self.board.legal_moves
                if move.from_square == source and move.to_square == square
            )
            if options:
                self.selected = None
                self.move_requested.emit(options)
        self.square_focused.emit(self.cursor)
        self.update()

    def paintEvent(self, event):
        view = self.layout_info
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            if not view.bar.isEmpty():
                self._bar(p, view.bar)
            if event.rect().intersects(view.board.adjusted(-22, -4, 4, 24).toAlignedRect()):
                focus = self.cursor if self.hasFocus() else None
                self._squares(p, view, focus)
                if focus is not None:
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(QColor('#113836'), 4))
                    rect = view.cell(focus).adjusted(3, 3, -3, -3)
                    p.drawRoundedRect(rect, 3, 3)
                    p.setPen(QPen(QColor('#fff8c3'), 2))
                    p.drawRoundedRect(rect, 3, 3)
                # Never draw the focus outline through a rank or score.
                if self.snapshot is not None and self.options.candidates_visible:
                    self._candidates(p, view)

    def _coordinate(self, p, bounds, text, focused):
        # The two margins remain visible even when an arrow or a wide
        # label covers most of the keyboard cursor on a compact board.
        if focused:
            p.save()
            tile = QRectF(0, 0, 18, 18)
            tile.moveCenter(bounds.center())
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor('#85e0be' if self.options.dark else '#12694f'))
            p.drawRoundedRect(tile, 4, 4)
            p.setPen(QColor('#101820' if self.options.dark else '#ffffff'))
        p.drawText(bounds, Qt.AlignmentFlag.AlignCenter, text)
        if focused:
            p.restore()

    def _squares(self, p, view, focus):
        # Keep enough contrast with white artwork after fractional scaling.
        light, dark = QColor('#f0e5bf'), QColor('#789989')
        last = self.board.peek() if self.board.move_stack else None
        king = self.board.king(self.board.turn) if self.board.is_check() else None
        targets = {m.to_square for m in self.board.legal_moves if m.from_square == self.selected}
        ink = QColor('#b2bfce' if self.options.dark else '#52615f')
        p.setFont(font(max(11, min(15, round(view.pitch * 0.2)))))
        p.setPen(ink)
        for row in range(8):
            for col in range(8):
                square = view.square(col, row)
                rect = view.cell(square)
                if col == 0:
                    self._coordinate(
                        p,
                        rect.adjusted(-21, 0, -view.pitch - 3, 0),
                        str(chess.square_rank(square) + 1),
                        focus is not None and chess.square_rank(square) == chess.square_rank(focus),
                    )
                if row == 7:
                    self._coordinate(
                        p,
                        QRectF(rect.x(), rect.bottom() + 2, view.pitch, 18),
                        chess.FILE_NAMES[chess.square_file(square)],
                        focus is not None and chess.square_file(square) == chess.square_file(focus),
                    )
                p.fillRect(rect, dark if (row + col) % 2 else light)
                if square == king:
                    p.fillRect(rect, QColor('#ec756d'))
                elif square == self.selected:
                    p.fillRect(rect, QColor('#f5cc68'))
                elif last and square in (last.from_square, last.to_square):
                    p.fillRect(rect, QColor(255, 210, 72, 112))
                piece = self.board.piece_at(square)
                if piece:
                    gap = view.pitch * 0.025
                    self._pieces[piece.symbol()].render(p, rect.adjusted(gap, gap, -gap, -gap))
                if square in targets:
                    p.save()
                    color = QColor(15, 47, 44, 130)
                    p.setPen(Qt.PenStyle.NoPen)
                    if piece:
                        p.setPen(QPen(color, view.pitch * 0.065))
                        p.setBrush(Qt.BrushStyle.NoBrush)
                        radius = view.pitch * 0.45
                    else:
                        p.setBrush(color)
                        radius = view.pitch * 0.135
                    p.drawEllipse(rect.center(), radius, radius)
                    p.restore()

    def _bar(self, p, bar):
        score = self.snapshot.evaluation if self.snapshot else None
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(bar, 8, 8)
        p.setClipPath(clip)
        if score is None or self.fraction is None:
            p.fillRect(bar, QColor('#2c3845' if self.options.dark else '#dbe2df'))
            y = bar.center().y()
        else:
            p.fillRect(bar, QColor('#151922'))
            height = self.fraction * bar.height()
            y = bar.top() + height if self.flipped else bar.bottom() - height
            p.fillRect(
                QRectF(bar.left(), bar.top() if self.flipped else y, bar.width(), height), QColor('#fafbf8')
            )
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor('#718085'), 1))
        p.drawPath(clip)
        y = max(bar.top() + 15, min(y, bar.bottom() - 15))
        badge = QRectF(bar.left() - 2, round(y) - 12, bar.width() + 4, 24)
        p.setPen(QPen(QColor('#63757b'), 1))
        p.setBrush(QColor('#253138'))
        p.drawRoundedRect(badge, 6, 6)
        text = score.text if score else '—'
        for size in range(14, 7, -1):
            p.setFont(font(size))
            if p.fontMetrics().horizontalAdvance(text) + 4 <= badge.width():
                break
        p.setPen(QColor('#f8fafa'))
        p.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)

    def _candidates(self, p, view):
        p.save()
        p.setClipRect(view.board)
        labels = self.markers
        p.setOpacity(self.options.opacity / 100)
        for marker in reversed(labels):
            vec = marker.tip - marker.start
            length = hypot(vec.x(), vec.y())
            direction = vec / length
            normal = QPointF(-direction.y(), direction.x())
            width = marker.width
            head = min(length * 0.43, max(width * 1.9, view.pitch * 0.18))
            base = marker.tip - direction * head
            # Paint a single silhouette so translucent heads have no dark seams.
            polygon = QPolygonF(
                [
                    marker.start + normal * (width / 2),
                    base + normal * (width / 2),
                    base + normal * (0.65 * head),
                    marker.tip,
                    base - normal * (0.65 * head),
                    base - normal * (width / 2),
                    marker.start - normal * (width / 2),
                ]
            )
            p.setPen(
                QPen(
                    QColor('#18332f'),
                    1.4,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            p.setBrush(QColor(self.options.colors[marker.rank - 1]))
            p.drawPolygon(polygon)
        p.setOpacity(1)
        for marker in reversed(labels):
            color = QColor(self.options.colors[marker.rank - 1])
            box = marker.label
            p.setPen(QPen(color, 1.5))
            p.setBrush(QColor('#182228'))
            p.drawRoundedRect(box, box.height() / 2, box.height() / 2)
            inset = 2 if box.height() <= self.options.label_size + 8 else 3
            diameter = box.height() - 2 * inset
            chip = QRectF(box.left() + inset, box.top() + inset, diameter, diameter)
            p.setBrush(color)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(chip)
            p.setFont(font(self.options.label_size, QFont.Weight.Bold))
            p.setPen(QColor('#0a1415'))
            p.drawText(chip.adjusted(0, -inset, 0, inset), Qt.AlignmentFlag.AlignCenter, str(marker.rank))
            p.setFont(font(self.options.label_size))
            p.setPen(QColor('#ffffff'))
            p.drawText(box.adjusted(box.height(), 0, -7, 0), Qt.AlignmentFlag.AlignCenter, marker.text)
        p.restore()

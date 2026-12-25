"""Logical-pixel geometry shared by painting, hit testing and visual checks."""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot

import chess
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QFontMetricsF

from analysis import Snapshot
from preferences import Options


@dataclass(frozen=True)
class Marker:
    rank: int
    text: str
    start: QPointF
    tip: QPointF
    label: QRectF
    width: float


@dataclass(frozen=True)
class Layout:
    board: QRectF
    bar: QRectF
    flipped: bool

    @classmethod
    def fit(cls, width: int, height: int, options: Options, flipped: bool) -> Layout:
        gutter = options.bar_width + 14 if options.bar_visible else 0
        side = max(8, int(min(width - gutter - 26, height - 28)) // 8 * 8)
        left = (width - side - gutter - 26) // 2 + 21
        top = (height - side - 28) // 2 + 6
        if not options.bar_right:
            left += gutter
        bar = QRectF()
        if options.bar_visible:
            x = left + side + 14 if options.bar_right else left - 21 - gutter + 4
            bar = QRectF(x, top, options.bar_width, side)
        return cls(QRectF(left, top, side, side), bar, flipped)

    @property
    def pitch(self) -> float:
        return self.board.width() / 8

    def square(self, col: int, row: int) -> chess.Square:
        return chess.square(7 - col, row) if self.flipped else chess.square(col, 7 - row)

    def at(self, point: QPointF) -> chess.Square | None:
        col = int((point.x() - self.board.left()) // self.pitch)
        row = int((point.y() - self.board.top()) // self.pitch)
        if 0 <= col < 8 and 0 <= row < 8:
            return self.square(col, row)
        return None

    def cell(self, square: chess.Square) -> QRectF:
        col, row = chess.square_file(square), 7 - chess.square_rank(square)
        if self.flipped:
            col, row = 7 - col, 7 - row
        return QRectF(
            self.board.left() + col * self.pitch, self.board.top() + row * self.pitch, self.pitch, self.pitch
        )

    def markers(
        self, snapshot: Snapshot | None, options: Options, metrics: QFontMetricsF, occupied=()
    ) -> list[Marker]:
        if snapshot is None or not options.candidates_visible:
            return []
        lines = snapshot.lines[: options.candidate_count]
        moves = [chess.Move.from_uci(line.uci) for line in lines]
        paths = [(move.from_square, move.to_square) for move in moves]
        targets = [self.cell(square).center() for _, square in paths]
        centers = [self.cell(square).center() for square in occupied]
        arrows, shafts, protected = [], [], targets.copy()
        for i, (source, _) in enumerate(paths):
            origin, end = self.cell(source).center(), targets[i]
            delta = end - origin
            distance = hypot(delta.x(), delta.y())
            if not distance:
                continue
            direction = delta / distance
            normal = QPointF(-direction.y(), direction.x())
            # Promotions can have identical start and end coordinates.
            coincident = [j for j, path in enumerate(paths) if path == paths[i]]
            # A short and long move on one ray (e.g. d3 and d4) need
            # separate lanes even though their destinations differ.
            shared = [
                j
                for j, (other, _) in enumerate(paths)
                if other == source
                and abs(QPointF.dotProduct(targets[j] - origin, normal)) < 0.1
                and QPointF.dotProduct(targets[j] - origin, direction) > 0
            ]
            width = min(options.indicator_width, self.pitch * (0.13 if len(shared) > 1 else 0.24))
            lane = shared.index(i) - (len(shared) - 1) / 2
            shift = normal * (lane * min(self.pitch * 0.22, width * 1.7))
            start = origin + direction * (self.pitch * 0.18) + shift
            tip = end - direction * (self.pitch * 0.10) + shift
            head = min((distance - self.pitch * 0.28) * 0.43, max(width * 1.9, self.pitch * 0.18))
            base = tip - direction * head
            protected.extend((tip, start, base + normal * (0.65 * head), base - normal * (0.65 * head)))
            shafts.extend(start + (tip - start) * (j / 12) for j in range(1, 12))
            arrows.append((i, start, tip, width, direction, (len(coincident), coincident.index(i))))
        markers = []
        for i, start, tip, width, direction, group in arrows:
            value = lines[i].evaluation
            text = value.text if value is not None else '—'
            if moves[i].promotion:
                text = f'={chess.piece_symbol(moves[i].promotion).upper()} {text}'
            height = round(metrics.height() + 8)
            length = round(metrics.horizontalAdvance(text) + height + 13)
            label = self._place_label(
                targets[i], direction, protected, markers, length, height, group, shafts, centers
            )
            markers.append(Marker(i + 1, text, start, tip, label, width))
        return markers

    def _place_label(self, end, direction, targets, placed, width, height, group, shafts, centers):
        """Prefer the far edge of the destination. Avoid other ranks and arrow tips."""
        bounds = self.board.adjusted(3, 3, -3, -3)
        half = self.pitch * 0.44
        offset = max(half, height * 0.67)
        side = 1 if direction.y() >= 0 else -1
        lateral = half + width * 0.5 + 4
        adjacent = self.pitch * 0.24 + width * 0.5
        group_size, group_index = group
        candidates = []
        if group_size > 1:
            # Stack scores beside a shared promotion path. Reserve enough
            # space for the pawn, the arrowheads and the other choices.
            x = lateral if end.x() < bounds.center().x() else -lateral
            group_height = group_size * (height + 4) - 4
            top = max(bounds.top(), min(bounds.bottom() - group_height, end.y() - group_height / 2))
            candidates.append((x, top + group_index * (height + 4) + height / 2 - end.y()))
        candidates.extend(
            [
                (0, offset * side),
                (adjacent, 0),
                (-adjacent, 0),
                (lateral, 0),
                (-lateral, 0),
                (0, -offset * side),
                (half, offset),
                (-half, offset),
                (half, -offset),
                (-half, -offset),
            ]
        )
        # An edge-file underpromotion can require three labels on the same side.
        for step in range(1, 5):
            candidates.extend((0, sign * (offset + step * (height + 4))) for sign in (-1, 1))
            candidates.extend(
                (dx, dy) for dx in (lateral, -lateral) for dy in (step * (height + 4), -step * (height + 4))
            )
        # Reserve a non-overlapping fallback even for 20 px promotion
        # labels at small sizes. Only search it when nearby choices fail.
        primary = len(candidates)
        for y in range(int(bounds.top() + height / 2), int(bounds.bottom()), height + 5):
            candidates.extend(
                (x - end.x(), y - end.y())
                for x in (bounds.left() + width / 2, bounds.right() - width / 2, end.x())
            )
        best, best_cost = None, float('inf')
        for order, (dx, dy) in enumerate(candidates):
            if order == primary and best_cost < 1000:
                break
            x = max(bounds.left(), min(bounds.right() - width, end.x() + dx - width / 2))
            y = max(bounds.top(), min(bounds.bottom() - height, end.y() + dy - height / 2))
            box = QRectF(round(x), round(y), width, height)
            padded = box.adjusted(-2, -2, 2, 2)
            collisions = sum(padded.intersects(marker.label) for marker in placed)
            covered = sum(padded.contains(point) for point in targets)
            crossing = any(padded.contains(point) for point in shafts)
            margin = min(self.pitch * 0.14, max(1, (self.pitch - height) / 2 - 3))
            zone = padded.adjusted(-margin, -margin, margin, margin)
            pieces = sum(zone.contains(center) for center in centers)
            gap = (
                hypot(
                    max(0, abs(box.center().x() - end.x()) - width / 2),
                    max(0, abs(box.center().y() - end.y()) - height / 2),
                )
                / self.pitch
            )
            cost = (
                collisions * 100_000
                + covered * 1000
                + pieces * 65
                + crossing * 35
                + max(0, gap - 0.55) * 90
                + order
            )
            if cost < best_cost:
                best, best_cost = box, cost
                if not collisions and not covered and not pieces and not crossing and gap <= 0.55:
                    break
        return best

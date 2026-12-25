"""Logical-pixel geometry shared by painting, hit testing and visual checks."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil, hypot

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
        occupied = set(occupied)
        centers = [self.cell(square).center().toTuple() for square in occupied]
        runs = []
        # A short board often has enough space on an adjacent rank if
        # the score is aligned to the open files instead of an arrow tip.
        for row in range(8):
            first = 0
            for col in range(9):
                if col < 8 and self.square(col, row) not in occupied:
                    continue
                if first < col:
                    runs.append(
                        (
                            self.board.left() + first * self.pitch,
                            self.board.left() + col * self.pitch,
                            self.board.top() + (row + 0.5) * self.pitch,
                        )
                    )
                first = col + 1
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
        # Keep the requested text size. On small boards reserve just
        # enough height for the rank disc and the fixed score alphabet.
        compact = self.pitch < max(48, 2 * metrics.height())
        height = max(16, ceil(options.label_size * 1.2)) if compact else ceil(metrics.height()) + 8
        for i, start, tip, width, direction, group in arrows:
            value = lines[i].evaluation
            text = value.text if value is not None else '—'
            if moves[i].promotion:
                text = f'={chess.piece_symbol(moves[i].promotion).upper()} {text}'
            length = ceil(metrics.horizontalAdvance(text)) + height + (7 if compact else 13)
            label = self._place_label(
                targets[i], direction, protected, markers, length, height, group, shafts, centers, runs
            )
            markers.append(Marker(i + 1, text, start, tip, label, width))
        return markers

    def _place_label(self, end, direction, targets, placed, width, height, group, shafts, centers, runs):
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
        for left, right, cy in runs:
            if abs(cy - end.y()) > 2.5 * self.pitch or right - left + 0.2 * self.pitch < width:
                continue
            first, last = left + width / 2, right - width / 2
            nearest = max(first, min(end.x(), last))
            candidates.extend((x - end.x(), cy - end.y()) for x in (nearest, first, last))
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
        best, best_cost = None, (float('inf'),) * 3
        tried = set()
        radius = self.pitch * 0.38
        for order, (dx, dy) in enumerate(candidates):
            if order == primary and best_cost[:2] == (0, 0):
                break
            x = max(bounds.left(), min(bounds.right() - width, end.x() + dx - width / 2))
            y = max(bounds.top(), min(bounds.bottom() - height, end.y() + dy - height / 2))
            x = self.board.left() + round(x - self.board.left())
            y = self.board.top() + round(y - self.board.top())
            if (x, y) in tried:
                continue
            tried.add((x, y))
            box = QRectF(x, y, width, height)
            padded = box.adjusted(-2, -2, 2, 2)
            collisions = sum(padded.intersects(marker.label) for marker in placed)
            covered = sum(padded.contains(point) for point in targets)
            # Distance must never outweigh keeping other labels and
            # arrowheads clear, even on the smallest study board.
            if (collisions, covered) > best_cost[:2]:
                continue
            crossing = any(padded.contains(point) for point in shafts)
            # Account for the footprint of the drawing. Merely avoiding
            # its center still allows a label to cover half a piece.
            area = 0.0
            for cx, cy in centers:
                if x - radius < cx < x + width + radius and y - radius < cy < y + height + radius:
                    area += (min(cx + radius, x + width) - max(cx - radius, x)) * (
                        min(cy + radius, y + height) - max(cy - radius, y)
                    )
            gap = (
                hypot(
                    max(0, abs(box.center().x() - end.x()) - width / 2),
                    max(0, abs(box.center().y() - end.y()) - height / 2),
                )
                / self.pitch
            )
            penalty = (
                (132 + 540 * area / self.pitch**2 if area else 0)
                + crossing * 35
                + 14 * gap**2
                + 48 * max(0, gap - 0.7) ** 2
                + 250 * max(0, gap - 1.8) ** 2
                + order * 0.4
            )
            cost = (collisions, covered, penalty)
            if cost < best_cost:
                best, best_cost = box, cost
                if not collisions and not covered and not area and not crossing and gap <= 0.55:
                    break
        return best

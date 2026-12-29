"""Logical-pixel geometry shared by painting, hit testing and visual checks."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from itertools import chain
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


_Point = tuple[float, float]
_PIECE_COST = 195
_CENTER_COST = 450


@dataclass(frozen=True)
class _Obstacles:
    """Board coordinates shared by the three candidate searches."""

    targets: list[_Point]
    tips: list[_Point]
    shafts: list[_Point]
    centers: list[_Point]
    kings: list[_Point]
    runs: list[tuple[float, float, float]]


@dataclass(frozen=True)
class Layout:
    board: QRectF
    bar: QRectF
    flipped: bool
    external: bool = False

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

    def head_length(self, length, width):
        if self.external:
            return min(length * .38, max(width * 2.1, self.pitch * .14))
        return min(length * .43, max(width * 1.9, self.pitch * .18))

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
        # Independent logical edge rounding can differ by a pixel at mixed DPI.
        height = self.board.height() / 8
        return QRectF(self.board.left() + col * self.pitch, self.board.top() + row * height, self.pitch, height)

    def markers(
        self, snapshot: Snapshot | None, options: Options, metrics: QFontMetricsF, occupied=()
    ) -> list[Marker]:
        if snapshot is None or not options.candidates_visible:
            return []
        lines = snapshot.lines[: options.candidate_count]
        moves = [chess.Move.from_uci(line.uci) for line in lines]
        paths = [(move.from_square, move.to_square) for move in moves]
        targets = [self.cell(square).center() for _, square in paths]
        # Keep accepting an iterable of occupied squares for callers
        # without a piece map. The Study board also identifies both kings.
        kings = []
        if isinstance(occupied, Mapping):
            kings = [
                self.cell(square).center().toTuple()
                for square, piece in occupied.items()
                if piece.piece_type == chess.KING
            ]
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
            head = self.head_length(distance - self.pitch * 0.28, width)
            base = tip - direction * head
            protected.extend((tip, start, base + normal * (0.65 * head), base - normal * (0.65 * head)))
            shafts.extend(start + (tip - start) * (j / 12) for j in range(1, 12))
            arrows.append((i, start, tip, width, direction, (len(coincident), coincident.index(i))))
        # Qt point containment in the inner loop dominated the profile.
        # Convert once per layout and allocate only the winning rectangles.
        obstacles = _Obstacles(
            [p.toTuple() for p in protected],
            [tip.toTuple() for _, _, tip, _, _, _ in arrows],
            [p.toTuple() for p in shafts],
            centers,
            kings,
            runs,
        )
        # Keep the requested text size. On small boards reserve just
        # enough height for the rank disc and the fixed score alphabet.
        compact = self.external or self.pitch < max(48, 2 * metrics.height())
        height = max(16, ceil(options.label_size * 1.2)) if compact else ceil(metrics.height()) + 8
        if self.external:
            height = max(height, ceil(metrics.height()) + 3)

        def arrange(ordered):
            markers, costs = [], []
            for i, start, tip, width, direction, group in ordered:
                value = lines[i].evaluation
                text = '—' if value is None else (value.signed_text if self.external else value.text)
                if moves[i].promotion:
                    text = f'={chess.piece_symbol(moves[i].promotion).upper()} {text}'
                length = ceil(metrics.horizontalAdvance(text)) + height + (7 if compact else 13)
                label, cost = self._place_label(tip, direction, obstacles, markers, length, height, group)
                markers.append(Marker(i + 1, text, start, tip, label, width))
                costs.append(cost)
            return markers, costs

        markers, costs = arrange(arrows)
        # A later score can be boxed into a corner by an earlier one.
        # Try at most one different order for severe conflicts. Compare
        # the worst placements first and always paint in engine rank order.
        if costs and max(costs) >= (0, 0, False, _PIECE_COST + _CENTER_COST):
            hardest = costs.index(max(costs))
            if hardest:
                arrows.insert(0, arrows.pop(hardest))
                alternative, other = arrange(arrows)
                if sorted(other, reverse=True) < sorted(costs, reverse=True):
                    return sorted(alternative, key=lambda marker: marker.rank)
        return markers

    def _place_label(self, end, direction, obstacles, placed, width, height, group):
        """Keep the whole label visible close to its own arrow tip."""
        pitch = self.pitch
        ex, ey = end.toTuple()
        bounds = self.board.adjusted(3, 3, -3, -3)
        half = pitch * 0.44
        offset = max(half, height * 0.67)
        side = 1 if direction.y() >= 0 else -1
        lateral = half + width * 0.5 + 4
        adjacent = pitch * 0.24 + width * 0.5
        group_size, group_index = group
        candidates = []
        if group_size > 1:
            # Stack scores beside a shared promotion path. Reserve enough
            # space for the pawn, the arrowheads and the other choices.
            x = lateral if ex < bounds.center().x() else -lateral
            group_height = group_size * (height + 4) - 4
            top = max(bounds.top(), min(bounds.bottom() - group_height, ey - group_height / 2))
            candidates.append((x, top + group_index * (height + 4) + height / 2 - ey))
        if self.external:
            # Prefer the upper right of the tip. The collision checks below
            # still protect nearby pieces, other labels and the board edges.
            candidates.append((half, -offset))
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
        for left, right, cy in obstacles.runs:
            if abs(cy - ey) > 2.5 * pitch or right - left + 0.2 * pitch < width:
                continue
            first, last = left + width / 2, right - width / 2
            nearest = max(first, min(ex, last))
            candidates.extend((x - ex, cy - ey) for x in (nearest, first, last))
        # A diagonal gap can avoid the shaft of a neighboring arrow.
        for dx in (adjacent, -adjacent):
            for dy in (offset, -offset):
                candidates.extend(((dx, dy), (dx, dy * 2)))
        # An edge-file underpromotion can require three labels on the same side.
        for step in range(1, 5):
            candidates.extend((0, sign * (offset + step * (height + 4))) for sign in (-1, 1))
            candidates.extend(
                (dx, dy) for dx in (lateral, -lateral) for dy in (step * (height + 4), -step * (height + 4))
            )
        # Align crowded scores beside the preceding choices.
        for m in placed:
            rect = m.label
            candidates.extend(
                (x - ex, y - ey)
                for x in (ex, rect.center().x())
                for y in (rect.top() - height / 2 - 3, rect.bottom() + height / 2 + 3)
            )
            candidates.extend(
                (x - ex, y - ey)
                for y in (ey, rect.center().y())
                for x in (rect.left() - width / 2 - 3, rect.right() + width / 2 + 3)
            )
        best, best_cost = None, (float('inf'),) * 4
        tried = set()
        radius = pitch * 0.38
        left, top = self.board.left(), self.board.top()
        x_max, y_max = bounds.right() - width, bounds.bottom() - height
        neighbors = [m.label.getCoords() for m in placed]
        fallback = _crowded_offsets(bounds, pitch, obstacles, placed, ex, ey, width, height)
        for order, (dx, dy) in enumerate(chain(candidates, fallback)):
            if order == len(candidates) and best_cost < (0, 0, 0, _PIECE_COST):
                break
            x = left + round(max(left + 3, min(x_max, ex + dx - width / 2)) - left)
            y = top + round(max(top + 3, min(y_max, ey + dy - height / 2)) - top)
            if (x, y) in tried:
                continue
            tried.add((x, y))
            x0, y0, x1, y1 = x - 2, y - 2, x + width + 2, y + height + 2
            # Preserve the original padded rectangle rules. Two regions
            # must overlap, while a point on the edge counts as covered.
            collisions = 0
            for x_min, y_min, x_end, y_end in neighbors:
                if x_end > x0 and y_min < y1 and x_min < x1 and y_end > y0:
                    collisions += 1
            if collisions > best_cost[0]:
                continue
            covered = 0
            for tx, ty in obstacles.targets:
                if x0 <= tx <= x1 and y0 <= ty <= y1:
                    covered += 1
            if (collisions, covered) > best_cost[:2]:
                continue
            gap_x = max(0, x - ex, ex - x - width)
            gap_y = max(0, y - ey, ey - y - height)
            gap = hypot(gap_x, gap_y) / pitch
            distance = max(gap_x, gap_y) / pitch
            # All remaining penalties are non-negative. Discard an
            # uncompetitive position before scanning arrow paths and pieces.
            penalty = (
                14 * gap**2
                + 48 * max(0, gap - 0.7) ** 2
                + 250 * max(0, gap - 1.8) ** 2
                + (205 if distance > 2 else 0)
                + order * 0.4
            )
            if (collisions, covered, False, penalty) >= best_cost:
                continue
            crossing = False
            for sx, sy in obstacles.shafts:
                if x0 <= sx <= x1 and y0 <= sy <= y1:
                    crossing = True
                    break
            if crossing:
                penalty += 125
                if (collisions, covered, False, penalty) >= best_cost:
                    continue
            # Account for the footprint of the drawing. Merely avoiding
            # its center still allows a label to cover half a piece.
            area = 0.0
            obscured = False
            for cx, cy in obstacles.centers:
                if x - radius < cx < x + width + radius and y - radius < cy < y + height + radius:
                    obscured |= x - 1 <= cx <= x + width + 1 and y - 1 <= cy <= y + height + 1
                    area += (min(cx + radius, x + width) - max(cx - radius, x)) * (
                        min(cy + radius, y + height) - max(cy - radius, y)
                    )
            covers_king = any(
                x - radius < kx < x + width + radius and y - radius < ky < y + height + radius
                for kx, ky in obstacles.kings
            )
            if area:
                penalty += _PIECE_COST + 540 * area / pitch**2 + _CENTER_COST * obscured
            # A shorter distance cannot outweigh a collision, a covered
            # arrow endpoint or an obscured king when an alternative exists.
            cost = (collisions, covered, covers_king, penalty)
            if cost >= best_cost:
                continue
            # A score much closer to a different tip can look like a
            # recommendation for that move, especially on small boards.
            if gap > 0.5:
                for tx, ty in obstacles.tips:
                    if tx == ex and ty == ey:
                        continue
                    other = hypot(max(0, x - tx, tx - x - width), max(0, y - ty, ty - y - height))
                    if other < (gap - 0.5) * pitch:
                        cost = (collisions, covered, covers_king, penalty + 50)
                        break
            if cost < best_cost:
                best, best_cost = (x, y), cost
                if not collisions and not covered and not area and not crossing and gap <= 0.55:
                    break
        return QRectF(*best, width, height), best_cost


def _crowded_offsets(bounds, pitch, obstacles, placed, ex, ey, width, height):
    """More expensive alternatives for crowded positions and large text."""
    for y in range(int(bounds.top() + height / 2), int(bounds.bottom()), height + 5):
        yield from ((x - ex, y - ey) for x in (bounds.left() + width / 2, bounds.right() - width / 2, ex))
    # Align the label with the far end of an unobstructed stretch of rank.
    for left, right, cy in obstacles.runs:
        if abs(cy - ey) > 2.5 * pitch or right - left + 0.8 * pitch < width:
            continue
        first, last = left + width / 2, right - width / 2
        margin = max(0.10 * pitch, (first - last) / 2)
        xs = [first - margin, last + margin]
        for tx, ty in obstacles.targets:
            if abs(cy - ty) < height / 2 + 3:
                xs.extend((tx - width / 2 - 3, tx + width / 2 + 3))
        for m in placed:
            xs.extend((m.label.left() - width / 2 - 3, m.label.right() + width / 2 + 3))
        yield from ((x - ex, cy - ey) for x in xs if first - margin <= x <= last + margin)
        edge = cy + (1 if cy < ey else -1) * (pitch * 0.59 - height / 2)
        nearest = max(first - margin, min(ex, last + margin))
        yield from ((x - ex, edge - ey) for x in (nearest, first - margin, last + margin))

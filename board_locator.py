"""Locate a visible, axis-aligned two-colour 8x8 board; no screen coordinates stored."""

import hashlib
from collections import Counter
from dataclasses import dataclass
from itertools import pairwise

import cv2
import numpy as np
from PySide6.QtCore import QThread, Signal


def configure_vision():
    """Bound parallelism only in a process running this application's vision tools."""
    cv2.setNumThreads(min(4, cv2.getNumThreads()))


@dataclass(frozen=True)
class BoardRegion:
    x: int
    y: int
    size: int
    confidence: float = 0.0

    def near(self, other):
        tolerance = max(6, round(min(self.size, other.size) * 0.045))
        return max(abs(self.x - other.x), abs(self.y - other.y), abs(self.size - other.size)) <= tolerance


class BoardLocator:
    def __init__(self):
        self.ambiguous = False
        self._verified = None

    @staticmethod
    def confidence(image, region=None, minimum=128):
        if image.ndim != 3 or image.shape[2] < 3:
            return 0.0
        if region is None:
            h, w = image.shape[:2]
            if abs(h - w) > 3:
                return 0.0
            region = BoardRegion(0, 0, min(h, w))
        x, y, s = region.x, region.y, region.size
        if s < minimum or x < 0 or y < 0 or x + s > image.shape[1] or y + s > image.shape[0]:
            return 0.0
        offsets = np.array([0.12, 0.88])
        cells = np.arange(8)
        xx = x + (cells[:, None] + offsets) * s / 8
        yy = y + (cells[:, None] + offsets) * s / 8
        # Four corners per square: pieces, move highlights and coordinate labels
        # are tolerated, but an obscuring window must not be interpreted as chess.
        samples = image[yy.astype(int)[:, None, :, None], xx.astype(int)[None, :, None, :], :3].astype(float)
        tiles = np.median(samples, axis=(2, 3))
        parity = np.indices((8, 8)).sum(axis=0) % 2
        colors = np.stack([np.median(tiles[parity == i], axis=0) for i in (0, 1)])
        if np.max(np.abs(colors[0] - colors[1])) < 28:
            return 0.0
        errors = np.max(np.abs(tiles - colors[parity]), axis=2)
        # Even four cells may be a window hiding the centre of the board.
        # Unlike two move highlights, a covered 2x2 block removes the grid.
        bad = errors >= 24
        # A one-file shift can look 94% correct when the surrounding UI
        # matches one square colour. Every rank and file must itself alternate,
        # with room for two move highlights and a checked king.
        if np.any(bad.sum(axis=0) > 3) or np.any(bad.sum(axis=1) > 3):
            return 0.0
        if np.any(bad[1:, 1:] & bad[1:, :-1] & bad[:-1, 1:] & bad[:-1, :-1]):
            return 0.0
        return float(np.mean(errors < 24))

    @staticmethod
    def refine(image, region):
        # Fit the seven internal grid boundaries at native resolution. Resizing
        # the search image otherwise introduces a few pixels of cumulative drift.
        x, y, size = region.x, region.y, region.size
        pad = min(40, max(8, round(size * 0.025)))
        step = max(1, size // 120)

        def energy(crop):
            pixels = np.ascontiguousarray(crop[:, :, :3])
            diff = cv2.absdiff(pixels[:, 1:], pixels[:, :-1])
            peak = np.maximum(np.maximum(diff[:, :, 0], diff[:, :, 1]), diff[:, :, 2])
            return np.median(peak, axis=0)

        energy_x = energy(image[y + pad : y + size - pad : step, max(0, x - pad) : x + size + pad])
        energy_y = energy(
            image[max(0, y - pad) : y + size + pad, x + pad : x + size - pad : step].transpose(1, 0, 2)
        )

        def fit(energy, origin):
            base = max(0, origin - pad)
            starts = np.arange(base, origin + pad + 1)
            sides = np.arange(max(160, size - pad), size + pad + 1)
            if not len(sides):
                return origin, size
            grid = np.arange(1, 8) * sides[:, None] / 8
            indices = np.rint(starts[:, None, None] + grid).astype(int) - base - 1
            valid = (indices[:, :, 0] >= 0) & (indices[:, :, -1] < len(energy))
            scores = energy[indices.clip(0, len(energy) - 1)].mean(axis=2)
            scores[~valid] = -1
            best = np.unravel_index(scores.argmax(), scores.shape)
            return int(starts[best[0]]), int(sides[best[1]])

        xx, sx = fit(energy_x, x)
        yy, sy = fit(energy_y, y)
        refined = BoardRegion(xx, yy, round((sx + sy) / 2))
        confidence = BoardLocator.confidence(image, refined)
        return BoardRegion(refined.x, refined.y, refined.size, confidence) if confidence >= 0.88 else region

    def find(self, image, previous=None):
        self.ambiguous = False
        if image.ndim != 3 or image.shape[2] < 3 or min(image.shape[:2]) < 160:
            return None
        # Cache only a digest and geometry, never the entire display. Checking
        # just the old crop misses new competing boards elsewhere in the image.
        key = (image.shape, image.dtype, hashlib.sha256(np.ascontiguousarray(image)).digest())
        if self._verified and key == self._verified[0] and previous == self._verified[1]:
            _, region, self.ambiguous = self._verified
            return region
        region = self._scan(image, previous)
        self._verified = key, region, self.ambiguous
        return region

    def _scan(self, image, previous):
        # Verify the entire selected source. A perfect checker score at the old
        # crop cannot exclude small motion or a second board elsewhere.
        proposals = []
        if previous is not None and self.confidence(image, previous) >= 0.94:
            proposals.append(self.refine(image, previous))
        scale = min(1.0, 1440 / image.shape[1], 1200 / image.shape[0])
        small = (
            cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else image
        )
        small = np.ascontiguousarray(small[:, :, :3])
        h, w = small.shape[:2]
        pixels = small[::3, ::3, :3].reshape(-1, 3)
        bins = pixels.astype(np.int32) // 24
        codes = bins[:, 0] * 121 + bins[:, 1] * 11 + bins[:, 2]
        counts = np.bincount(codes)
        palette = counts.argsort()[::-1][:16]
        rectangles = set()
        for code in palette:
            if counts[code] < 40:
                break
            color = np.median(pixels[codes == code], axis=0)
            mask = cv2.inRange(small, np.floor(color - 17) + 1, np.ceil(color + 17) - 1)
            n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=4)
            tw, th, area = stats[:, 2], stats[:, 3], stats[:, 4]
            plausible = (
                (tw >= max(7, int(18 * scale)))
                & (tw <= min(w, h) / 8 + 3)
                & (np.abs(tw - th) <= 2)
                & (area > tw * th * 0.35)
            )
            plausible[0] = False
            for x, y, tw, th, _ in stats[plausible]:
                rectangles.add((int(x), int(y), int(round((tw + th) / 2))))
        if len(rectangles) > 1200:
            self.ambiguous = True
            return None
        # Group square sizes before voting for a complete 8x8 origin.
        sizes = Counter(s for _, _, s in rectangles)
        checked = set()
        for size, _ in sizes.most_common(12):
            tiles = [r for r in rectangles if abs(r[2] - size) <= 1]
            if len(tiles) < 10:
                continue
            size = float(np.median([r[2] for r in tiles]))
            if size in checked:
                continue
            checked.add(size)
            # Colour masks can lose one antialiased border pixel. Grid pitch is
            # the distance between tile edges, rather than the mask's width.
            steps = []
            for axis in (0, 1):
                coordinates = sorted(set(r[axis] for r in tiles))
                steps.extend(b - a for a, b in pairwise(coordinates) if abs((b - a) - size) <= 3)
            if len(steps) >= 4:
                size = float(np.median(steps))
            votes = Counter()
            for x, y, _ in tiles:
                for col in range(8):
                    left = x - col * size
                    if left < -1 or left + 8 * size > w + 1:
                        continue
                    for row in range(8):
                        top = y - row * size
                        if top < -1 or top + 8 * size > h + 1:
                            continue
                        votes[(round(left / 3), round(top / 3))] += 1
            # Fractional grid pitch can split votes for the true origin between
            # adjacent bins. Verify every origin with enough support.
            for (vx, vy), count in votes.most_common():
                if count < 10:
                    break
                # Refine voting bins using the observed square edges.
                lefts = [x - round((x - vx * 3) / size) * size for x, _, _ in tiles]
                tops = [y - round((y - vy * 3) / size) * size for _, y, _ in tiles]
                left = round(float(np.median([v for v in lefts if abs(v - vx * 3) < 3.1])))
                top = round(float(np.median([v for v in tops if abs(v - vy * 3) < 3.1])))
                side = min(w, h, round(8 * size))
                region = BoardRegion(max(0, min(left, w - side)), max(0, min(top, h - side)), side)
                score = self.confidence(small, region, minimum=56)
                if score >= 0.88:
                    actual = BoardRegion(
                        round(region.x / scale), round(region.y / scale), round(region.size / scale), score
                    )
                    if actual.size < 152 or any(actual.near(old) for old in proposals):
                        continue
                    fitted = self.refine(image, actual)
                    if fitted.size < 160 or self.confidence(image, fitted) < 0.88:
                        continue
                    if proposals and not any(fitted.near(old) for old in proposals):
                        self.ambiguous = True
                        return None
                    proposals.append(fitted)
        return max(proposals, key=lambda r: r.confidence, default=None)


class DetectionWorker(QThread):
    found = Signal(object, int)
    failed = Signal(str, int)

    def __init__(self, image, previous, generation, parent=None, *, locator=None):
        super().__init__(parent)
        self.locator = locator or BoardLocator()
        self.image = image
        self.previous = previous
        self.generation = generation

    def run(self):
        try:
            result = self.locator.find(self.image, self.previous)
            if self.locator.ambiguous:
                self.failed.emit('Multiple possible boards. Select one board.', self.generation)
            else:
                self.found.emit(result, self.generation)
        except Exception as exc:
            self.failed.emit(str(exc), self.generation)
        finally:
            self.image = None

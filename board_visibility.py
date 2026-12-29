"""Check visible grid alignment and obstructions on a two-colour study board."""

from __future__ import annotations

from enum import Enum, auto
from itertools import combinations

import cv2
import numpy as np

# Fraction of a cell left after removing coordinates, antialiasing and known dots.
# Larger patches can obscure an empty square without looking like a piece.
EMPTY_LIMIT = 0.025

# Upper-quartile multiples from the small-board and independent redraw
# trials. These are outlier thresholds, not a probability of visibility.
_LIGHT_OUTLIER = 24
_INTERIOR = 22 * 22
_REDRAW_LIMIT = 2 * _INTERIOR
# Remain below half the minimum contrast of the two board colours.
_EXPOSURE_LIMIT = 12
_ROW, _COL = np.divmod(np.arange(64), 8)
_PARITY = (_ROW + _COL) % 2


def _common_light(old, new, offset):
    """Compare only levels observable in both exposures, in signed arithmetic."""
    # For a brighter frame, floor shadows in the new frame and cap old
    # highlights. The same intersection works in reverse for a darker one.
    offset = np.asarray(offset, dtype=old.dtype)
    lower = np.maximum(0, -offset)
    upper = np.minimum(255, 255 - offset)
    return np.clip(old, lower, upper), np.clip(new - offset, lower, upper)


def _change(tiles, backdrop=0):
    """Return signed changes that cannot be explained by a square tint."""
    old, new = tiles
    diff = cv2.subtract(new, old, dtype=cv2.CV_16S)
    if backdrop:
        # An opaque stroke sees none of the change in the square behind it.
        # Bare board sees it all. Remove that whole interval of possible
        # blends, preserving localized changes in either direction.
        diff -= np.clip(diff, min(0, backdrop), max(0, backdrop))
    return diff


def _local_contrast(diff, *, resized_tint=False, same_frame=False):
    """A translucent spot can erase both light and dark details in one place."""
    # Copies of the same artwork on the same background and scale have
    # fewer sources of variation than a redraw. Their subpixel phase can
    # still differ, so require the same localization in both cases.
    if cv2.norm(diff, cv2.NORM_INF) < (24 if same_frame else 2 * 24):
        return False
    if same_frame:
        # Small file and rank labels differ between otherwise identical
        # pieces. Require contrast beyond the four corners, keeping the
        # middle of each edge where a badge can touch a piece's base.
        if max(cv2.norm(diff[4:-4], cv2.NORM_INF), cv2.norm(diff[:, 4:-4], cv2.NORM_INF)) < 24:
            return False
    # Test squared changes before the opposite signs cancel. Require
    # 90% of the change within one 9x9 region and the equivalent of
    # six pixels of stroke contrast for copies or 25 across redraws.
    windows = cv2.sqrBoxFilter(diff, cv2.CV_32F, (9, 9), normalize=False)[4:-4, 4:-4]
    peak = cv2.minMaxLoc(windows)[1]
    total = round(cv2.norm(diff, cv2.NORM_L2SQR))
    if peak < (6 if same_frame else 25) * 24**2 or 10 * peak < 9 * total:
        return False
    if resized_tint:
        # A resampled edge can darken one line and lighten the next.
        # Removing the tint can erase one of them. Reject either edge
        # pattern if it accounts for half the energy. For the opposing
        # pair the projection onto (1, -1) has energy (a - b)^2 / 2.
        for rows in (diff, diff.T):
            single = np.square(rows, dtype=np.int32).sum(axis=1)
            opposing = np.square(np.diff(rows, axis=0), dtype=np.int32).sum(axis=1)
            if 2 * single.max() >= total or opposing.max() >= total:
                # A mark can follow the same thin stroke. Require the
                # signed light in that area to corroborate the contrast.
                return _concentrated(diff)
    return True


def _concentrated(diff, *, min_peak=2 * 255):
    """Distinguish a compact spot from strokes redrawn across the whole piece."""
    if cv2.norm(diff, cv2.NORM_INF) <= 20:
        return False
    # Ignore the padded rim. Require two pixels' worth of signed change
    # concentrated in one 5x5 window and a quarter of all changed light.
    window = cv2.boxFilter(diff, cv2.CV_32F, (5, 5), normalize=False)[2:-2, 2:-2]
    minimum, maximum, _, _ = cv2.minMaxLoc(window)
    peak = max(-minimum, maximum)
    if peak < min_peak:
        return False
    total = cv2.norm(diff, cv2.NORM_L1)
    if 4 * peak >= total:
        return True
    # On a noisy redraw require a strong local shift with at least
    # triple the average absolute change. A resampled edge often has
    # matching light and dark lobes on opposite sides of the stroke.
    if peak <= 24 * 25 or peak * _INTERIOR < 3 * 25 * total or peak < 2 * min(-minimum, maximum):
        return False
    # Darkening one area and brightening another can cancel in the sum.
    # Check whether the strongest 5x5 change also accounts for at least
    # half the change in each direction, even when the total is small.
    # A rasterized line along a rook's base extends well beyond that patch.
    for axis in (0, 1):
        bands = np.convolve(diff.sum(axis=axis), np.ones(5), mode='valid')
        if np.max(np.abs(bands)) > 2 * peak:
            return False
    return True


class PieceSamples:
    """Short-lived, quantized features from one board, in image order."""

    def __init__(self, image, symbols, features):
        h, w = image.shape[:2]
        self.shape = (h, w)
        cells = [i for i, symbol in enumerate(symbols) if symbol]
        self.samples = {}
        # A badge touching the middle of an edge must not masquerade as
        # a different background and suppress comparison. Use the corners.
        offsets = np.array([0.1, 0.9])
        y = ((_ROW[:, None] + offsets) * h / 8).astype(int)
        x = ((_COL[:, None] + offsets) * w / 8).astype(int)
        samples = image[y[:, :, None], x[:, None, :], :3].reshape(64, 4, 3)
        # A rotation preserves the colours of the squares. Estimate both
        # colours independently, including the unoccupied cells.
        self.palette = np.median(np.stack((samples[_PARITY == 0], samples[_PARITY == 1])), axis=(1, 2))
        if not cells:
            return
        # A fractional rescale can blend one corner with a nearby stroke.
        backgrounds = np.median(samples[cells], axis=1)

        # Area averaging preserves total light even when the two grids
        # have different subpixel phases. Keep only a small gray interior
        # and the existing stroke estimate per piece, never a colour image.
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        tiles = cv2.resize(gray, (192, 192), interpolation=cv2.INTER_AREA)
        self.gray = tiles.reshape(8, 24, 8, 24)[_ROW[cells], 1:-1, _COL[cells], 1:-1]
        light = self.gray.sum(axis=(1, 2), dtype=np.int32)
        data = np.stack([features[i] for i in cells])
        strokes = np.rint((data[..., 0] - data[..., 1]) * 255).astype(np.uint8)
        for i, cell in enumerate(cells):
            self.samples.setdefault(symbols[cell], {})[cell] = (backgrounds[i], light[i], strokes[i], i)

    def inconsistent_copies(self):
        """Veto local damage without choosing which drawing is correct."""
        for tiles in self.samples.values():
            for (a, _, _, i), (b, _, _, j) in combinations(tiles.values(), 2):
                if cv2.norm(a, b, cv2.NORM_INF) > 4:
                    continue
                diff = cv2.absdiff(self.gray[i], self.gray[j])
                if _local_contrast(diff, same_frame=True):
                    return True
        return False

    def _exposure(self, previous):
        """Estimate a small channel shift shared by both square colours."""
        if np.array_equal(self.palette, previous.palette):
            return None
        # The larger change of each channel is less affected by clipping.
        a, b = self.palette - previous.palette
        rgb = np.where(np.abs(a) > np.abs(b), a, b)
        if np.max(np.abs(rgb)) > _EXPOSURE_LIMIT:
            return None
        old, new = _common_light(previous.palette, self.palette, rgb)
        if cv2.norm(old, new, cv2.NORM_INF) > 1:
            return None
        # Match the RGB-to-gray weights used for the piece interiors.
        return round(float(rgb @ (0.299, 0.587, 0.114)))

    def _comparable(self, previous, exposure):
        # Infer a correspondence only for comparing ink. Game orientation
        # still needs independent confirmation by the legal tracker.
        direct = reverse = 0
        for symbol, tiles in self.samples.items():
            known = previous.samples.get(symbol, {})
            for cell in tiles:
                direct += cell in known
                reverse += 63 - cell in known
        rotated = reverse >= 3 and reverse > direct
        stable_palette = exposure is not None or np.array_equal(self.palette, previous.palette)
        old_gray, new_gray = previous.gray, self.gray
        if exposure is not None:
            offsets = self.palette - previous.palette
            old_gray, new_gray = _common_light(old_gray.astype(np.int16), new_gray.astype(np.int16), exposure)
        for symbol, tiles in self.samples.items():
            known = previous.samples.get(symbol)
            if not known:
                continue
            for cell, (background, light, ink, index) in tiles.items():
                raw = background
                if exposure is not None:
                    background = background - offsets[_PARITY[cell]]
                # Prefer the same square. A unique matching glyph elsewhere
                # can also expose an obstruction after a move or view flip.
                source = known.get(63 - cell if rotated else cell)
                if source is None:
                    matches = [v for v in known.values() if cv2.norm(background, v[0], cv2.NORM_INF) <= 4]
                    if len(matches) != 1:
                        continue
                    source = matches[0]
                before, after = old_gray[source[3]], new_gray[index]
                if cv2.norm(background, source[0], cv2.NORM_INF) > 4:
                    # Same square, different background. Its total brightness
                    # cannot estimate redraw noise. Require stronger local
                    # evidence and a reliable correspondence on the board.
                    if max(direct, reverse) < 3 or direct == reverse:
                        continue
                    backdrop = round(float((raw - source[0]) @ (0.299, 0.587, 0.114))) - (exposure or 0)
                    diff = _change((before, after), backdrop)
                    # A palette switch can shift all translucent edges.
                    # Only count signed light on an otherwise stable board.
                    spot = _local_contrast(diff, resized_tint=self.shape != previous.shape)
                    if spot or (stable_palette and _concentrated(diff, min_peak=3 * 255)):
                        yield symbol, None, source[2], ink, (before, after)
                    continue
                shift = int(light - source[1]) if exposure is None else int((after - before).sum())
                yield symbol, shift, source[2], ink, (before, after)

    def patches(self, previous):
        """Yield local changes to check against an independent stroke reference."""
        if previous is None or not self.samples or not previous.samples:
            return
        exposure = self._exposure(previous)
        pairs = []
        for pair in self._comparable(previous, exposure):
            symbol, shift, old, new, _ = pair
            if shift is not None:
                pairs.append(pair)
            elif np.count_nonzero(cv2.absdiff(old, new) > 24) >= 4:
                yield symbol, old.astype(np.float32) / 255, new.astype(np.float32) / 255
        if not pairs:
            return
        # A redraw can change the thickness of light and dark pieces by
        # different amounts. Use the upper quartile across comparable tiles
        # so a large group of identical pawns cannot set the noise to zero.
        # Require a one-pixel imbalance and a clear outlier across the board.
        bias = typical = 0
        threshold = 255
        if len(pairs) >= 5:
            shifts = np.array([d for _, d, _, _, _ in pairs])
            bias = np.median(shifts)
            typical = np.quantile(np.abs(shifts - bias), 0.75)
            threshold = max(threshold, _LIGHT_OUTLIER * typical)
            # A large redraw also resamples the strokes at 512 px. Allow
            # a two-level rounding difference across the 22x22 interior.
            if self.shape == previous.shape:
                threshold = min(threshold, _REDRAW_LIMIT)
            elif typical > 1 and max(self.shape + previous.shape) > 512:
                threshold = max(threshold, _REDRAW_LIMIT)
        for symbol, imbalance, old, new, tiles in pairs:
            deviation = abs(imbalance - bias)
            diff = _change(tiles)
            spot = _local_contrast(diff)
            if not spot and deviation <= threshold:
                # A simultaneous resize and exposure change can widen
                # the board-wide spread. Bound any extra rounding allowance
                # to one gray level, and only for distributed changes.
                if (exposure is None or deviation <= 3 * _INTERIOR) and not _concentrated(diff):
                    continue
            # After a redraw, thin horizontal strokes on both rooks can
            # snap to the grid together. A shift within the same allowance
            # needs independent support from a second instance of that art.
            if (
                typical > 1
                and deviation <= _REDRAW_LIMIT
                and any(
                    other == symbol and ink is not new and abs(amount - imbalance) <= 64
                    for other, amount, _, ink, _ in pairs
                )
            ):
                continue
            # An interior spot can leave the silhouette nearly intact.
            if spot or np.count_nonzero(cv2.absdiff(old, new) > 24) >= 4:
                yield symbol, old.astype(np.float32) / 255, new.astype(np.float32) / 255


def colored_patch(image, symbols):
    """Find non-neutral paint over the built-in grayscale artwork.

    A blend of gray ink and the local tile color has channel differences
    between zero and those of the tile. A translucent mark can break this
    rule while retaining the silhouette and average brightness. Exclude
    the kings because a check halo can change the background radially.
    """
    occupied = [i for i, s in enumerate(symbols) if s and s not in ('K', 'k')]
    if not occupied:
        return False
    row, col = np.divmod(occupied, 8)
    h, w = image.shape[:2]

    def differences(steps):
        y = ((row[:, None] + steps) * h / 8).astype(int)
        x = ((col[:, None] + steps) * w / 8).astype(int)
        pixels = image[y[:, :, None], x[:, None, :], :3].astype(np.int16)
        return pixels.take([1, 2, 0], axis=-1) - pixels

    corners = differences(np.array([0.11, 0.89])).reshape(len(occupied), 4, 3)
    tile = np.median(corners, axis=1).astype(np.int16)[:, None, None, :]
    # Probe the same interior as foreground extraction, stopping short of
    # coordinates and cell seams. A badge may cover only the piece's base.
    steps = (np.arange(3, 21) + 0.5) / 24
    interior = differences(steps)
    residual = np.maximum(interior - np.maximum(tile, 0), np.minimum(tile, 0) - interior)
    # Only count complete 3x3 patches within an individual square.
    a, b, c = np.moveaxis(residual, -1, 0)
    worst = np.maximum(np.maximum(a, b), c).reshape(-1, len(steps))
    sustained = cv2.erode(worst, np.ones((3, 3), np.uint8)).reshape(a.shape)
    return bool(np.any(sustained[:, 1:-1, 1:-1] > 32))


def align_grid(image, pairs):
    """Correct one shared raster offset from contrast gradients on several pieces.

    Each pair contains the observed glyph and its nearest reference. Estimate
    displacement in the normalized 24-pixel cells using the central ink. A
    solitary changed piece or a group of conflicting offsets cannot move the grid.
    """
    observed, reference = np.stack(pairs).swapaxes(0, 1)
    ink = observed[:, 6:18, 6:18, 0] - observed[:, 6:18, 6:18, 1]
    target = reference[:, 6:18, 6:18, 0] - reference[:, 6:18, 6:18, 1]
    gy, gx = np.gradient((ink + target) * 0.5, axis=(1, 2))

    def offset(gradient):
        energy = np.mean(gradient**2, axis=(1, 2))
        return np.mean((target - ink) * gradient, axis=(1, 2)) / np.maximum(energy, 0.001)

    shifts = np.column_stack((offset(gx), offset(gy)))
    delta = np.median(shifts, axis=0)
    support = np.max(np.abs(shifts - delta), axis=1) < 0.17
    if 3 * support.sum() < 2 * len(pairs) or max(abs(delta)) > 0.7:
        return None
    dx, dy = np.where(abs(delta) > 0.24, np.sign(delta), 0).astype(int)
    if not dx and not dy:
        return None
    # Only translate by one pixel, without smoothing or warping a badge.
    # Match the feature extractor's upper bound before copying the border.
    if max(image.shape[:2]) > 512:
        image = cv2.resize(image, (512, 512), interpolation=cv2.INTER_AREA)
    h, w = image.shape[:2]
    frame = cv2.copyMakeBorder(image, 1, 1, 1, 1, cv2.BORDER_REPLICATE)
    return frame[1 + dy : 1 + dy + h, 1 + dx : 1 + dx + w]


def _paired_highlights(backgrounds, bases, changed, features):
    empty = [i for i in changed if features[i][:, :, 0].mean() <= EMPTY_LIMIT]
    if not empty:
        return True
    # A last move can recolor its empty origin and occupied destination.
    # A common alpha blend scales the difference of the original two colors
    # by (1 - alpha), even when individual channels change in opposite directions.
    if len(empty) == 1:
        origin = empty[0]
        for target in changed:
            if target == origin or features[target][:, :, 0].mean() <= 0.06:
                continue
            before = bases[origin] - bases[target]
            after = backgrounds[origin] - backgrounds[target]
            scale = np.clip((after @ before) / max(1.0, before @ before), 0.0, 1.0)
            if np.max(np.abs(after - scale * before)) < 12:
                return True
    return False


def _matching_ink(rgb, color, *, exclude=None):
    """Locate matching paint, optionally excluding the square being checked."""
    mask = cv2.inRange(rgb, tuple(c - 5 for c in color), tuple(c + 5 for c in color))
    if exclude is None:
        return mask
    row, col = exclude
    height, width = mask.shape
    mask[
        round(row * height / 8) : round((row + 1) * height / 8),
        round(col * width / 8) : round((col + 1) * width / 8),
    ] = 0
    return mask


def _has_panel(rgb, pitch, bases):
    """Find near-solid rectangles including ones covering the interior of a dark piece."""
    # Use both extrema. A genuinely flat region stays flat across a whole
    # neighborhood, unlike antialiased strokes and a check halo.
    radius = max(1, round(0.055 * pitch))
    kernel = np.ones((2 * radius + 1,) * 2, np.uint8)
    span = cv2.absdiff(cv2.dilate(rgb, kernel), cv2.erode(rgb, kernel))
    flat = cv2.inRange(span, (0, 0, 0), (3, 3, 3))
    _, _, stats, _ = cv2.connectedComponentsWithStats(flat, connectivity=4)
    height, width = rgb.shape[:2]
    ink = {}
    for x, y, w, h, area in stats[1:]:
        if min(w, h) < 2 or area < 0.95 * w * h:
            continue
        left, top = max(0, x - radius), max(0, y - radius)
        right, bottom = min(width, x + w + radius), min(height, y + h + radius)
        dx, dy = (right - left) / pitch, (bottom - top) / pitch
        if min(dx, dy) < 0.2 or dx * dy < 0.05:
            continue
        # A full empty tile is rectangular by design. Its color is checked
        # against the grid and any paired highlights in inspect_grid().
        if 0.85 <= dx <= 1.1 and 0.85 <= dy <= 1.1:
            continue
        cx, cy = x + w // 2, y + h // 2
        col, row = cx * 8 // width, cy * 8 // height
        # JPEG blocks and edge labels can split a tile into smaller flat
        # rectangles. A fragment inside its own cell with the expected
        # background color is evidence for the grid.
        if (
            left >= col * width / 8 - 2
            and right <= (col + 1) * width / 8 + 2
            and top >= row * height / 8 - 2
            and bottom <= (row + 1) * height / 8 + 2
            and np.max(np.abs(rgb[cy, cx] - bases[8 * row + col])) <= 12
        ):
            continue
        if max(dx, dy) < 0.59:
            # Rooks and blocky themes can contain small solid rectangles.
            # Look for corroborating flat paint elsewhere before rejecting.
            color = tuple(map(int, rgb[cy, cx]))
            minimum = max(2, 0.003 * pitch * pitch)
            if color not in ink:
                if len(ink) >= 32:
                    return True
                same = _matching_ink(rgb, color)
                ink[color] = cv2.countNonZero(cv2.bitwise_and(same, flat))
            if ink[color] - area >= minimum:
                continue
            # A lone rook's body can be the only flat rectangle. The
            # other pieces may have thinner strokes in the same ink.
            if max(dx, dy) < 0.46:
                same = _matching_ink(rgb, color, exclude=(row, col))
                thin = cv2.erode(same, np.ones((3, 3), np.uint8))
                if cv2.countNonZero(thin) >= 0.01 * pitch**2:
                    continue
        return True
    return False


class GridVisibility(Enum):
    CLEAR = auto()
    OBSCURED = auto()
    EXTRA_INK = auto()


def _solid_detail(rgb, labels, span, index, box, value):
    """Require a uniform core or, on a noisy board, a tightly bounded color range."""
    left, top, width, height = box
    region = np.s_[top : top + height, left : left + width]
    centers = labels[region] == index
    if span is None:
        # Each neighborhood passed the relaxed check. A gradient can
        # also pass locally, so limit the variation over the whole island.
        return np.ptp(rgb[region][centers], axis=0).max() <= 5
    if not np.all(rgb[region][centers] == value):
        return False
    return np.count_nonzero(np.all(span[region][centers] == 0, axis=1)) >= 4


def _inspect_ink(rgb, pitch, backgrounds, features):
    """Check exact paint first. A noisy image can break up the smaller fills."""
    kernel = np.ones((3, 3), np.uint8)
    span = cv2.absdiff(cv2.dilate(rgb, kernel), cv2.erode(rgb, kernel))
    flat = cv2.inRange(span, (0, 0, 0), (3, 3, 3))
    grade = _inspect_fills(rgb, pitch, backgrounds, features, flat, span)
    if grade is not GridVisibility.CLEAR:
        return grade

    # A JPEG can leave gaps inside a flat mark. Sample one pixel per 4x4
    # block to estimate how much of the board has low-amplitude noise.
    # On a clean redraw this is usually confined to the antialiased edges.
    sample = span[::4, ::4]
    exact = cv2.inRange(sample, (0, 0, 0), (0, 0, 0))
    noisy = cv2.countNonZero(flat[::4, ::4]) - cv2.countNonZero(exact)
    if 32 * noisy > sample.shape[0] * sample.shape[1]:
        relaxed = cv2.inRange(span, (0, 0, 0), (5, 5, 5))
        extra = _inspect_fills(rgb, pitch, backgrounds, features, relaxed, span=None)
        if extra is GridVisibility.EXTRA_INK:
            return GridVisibility.EXTRA_INK
    return GridVisibility.CLEAR


def _inspect_fills(rgb, pitch, backgrounds, features, flat, span):
    """Only large, strict fills can block an unrecognized or custom design."""
    _, labels, stats, _ = cv2.connectedComponentsWithStats(flat, connectivity=4)
    height, width = rgb.shape[:2]
    x, y, w, h, size = stats.T
    large = (size >= 0.02 * pitch**2) & (np.minimum(w, h) >= pitch * 0.12)
    small = (size >= max(4, 0.002 * pitch**2)) & (np.minimum(w, h) >= 2)
    candidates = np.flatnonzero((large | small) & (np.maximum(w, h) < pitch * 0.86))
    seen = {}
    details = {}
    for index in candidates:
        if not index:
            continue
        left, top, dx, dy, _ = map(int, stats[index])
        # A centroid can land outside its component. Use an actual sample
        # from the first row and skip already accounted-for fills before
        # inspecting the square. A small accent cannot excuse a large fill.
        sample = left + np.argmax(labels[top, left : left + dx] == index)
        value = rgb[top, sample]
        color = tuple(map(int, value))
        if color in seen or (not large[index] and (color in details or len(details) >= 32)):
            continue
        col, row = (left + dx // 2) * 8 // width, (top + dy // 2) * 8 // height
        cell = row * 8 + col
        if features[cell][:, :, 0].mean() <= EMPTY_LIMIT:
            continue
        if np.max(np.abs(value - backgrounds[cell])) < 12:
            continue
        if not large[index]:
            # Labels and grid seams can carry their own paint. Count only
            # interior marks and check them against the larger fills
            # once all cells have been visited. Bound the color search.
            cx, cy = (left + dx / 2) * 8 / width - col, (top + dy / 2) * 8 / height - row
            if min(cx, cy, 1 - cx, 1 - cy) < (0.20 if span is None else 0.12):
                continue
            if _solid_detail(rgb, labels, span, index, (left, top, dx, dy), value):
                details[color] = row, col
            continue
        # JPEG compression can split the same solid ink into adjacent
        # shades. Use the same tolerance as the flatness test above.
        if any(max(abs(a - b) for a, b in zip(color, key, strict=True)) <= 3 for key in seen):
            continue
        if len(seen) >= 32:
            return GridVisibility.OBSCURED
        seen[color] = row, col
    # In a sparse endgame the lone king can provide the only example of
    # one army's ink. Two colors alone are consistent with that explanation.
    if span is not None and len(seen) > 2:
        for color, cell in seen.items():
            same = _matching_ink(rgb, color, exclude=cell)
            if cv2.countNonZero(cv2.bitwise_and(same, flat)) < 0.01 * pitch**2:
                return GridVisibility.OBSCURED
    if len(details) == 32:
        return GridVisibility.EXTRA_INK
    if len(seen) >= 2:
        for color, cell in details.items():
            if any(max(abs(a - b) for a, b in zip(color, key, strict=True)) <= 5 for key in seen):
                continue
            same = _matching_ink(rgb, color, exclude=cell)
            if not cv2.countNonZero(cv2.bitwise_and(same, flat)):
                return GridVisibility.EXTRA_INK
    return GridVisibility.CLEAR


def unique_crown_ink(image):
    """Look for a connected stroke absent elsewhere on a proposed opening.

    Only a reference needs this check. Single kings and queens have no
    same-colour repeat to expose a badge in an otherwise familiar palette.
    """
    # Bound the histogram and the number of pixels even for a full DPI crop.
    rgb = image[:, :, :3]
    if max(rgb.shape[:2]) > 512:
        rgb = cv2.resize(rgb, (512, 512), interpolation=cv2.INTER_AREA)
    h, w = rgb.shape[:2]
    r, g, b = (rgb.astype(np.uint8, copy=False) // 8).astype(np.int32).transpose(2, 0, 1)
    codes = (r * 32 + g) * 32 + b
    counts = np.bincount(codes.ravel(), minlength=32**3)
    for row in (0, 7):
        for col in (3, 4):
            cell = codes[
                round(row * h / 8) : round((row + 1) * h / 8), round(col * w / 8) : round((col + 1) * w / 8)
            ]
            other = (counts > np.bincount(cell.ravel(), minlength=32**3)).reshape(32, 32, 32)
            # Allow adjacent colour bins independently in each channel.
            for axis in range(3):
                view = other.swapaxes(0, axis)
                original = view.copy()
                view[:-1] |= original[1:]
                view[1:] |= original[:-1]
            dy, dx = (round(side * 0.28) for side in cell.shape)
            center = cell[dy:-dy, dx:-dx]
            unknown = (~other.ravel()[center]).astype(np.uint8)
            _, _, stats, _ = cv2.connectedComponentsWithStats(unknown)
            if np.any(stats[1:, 4] >= 0.01 * cell.size):
                return True
    return False


def inspect_grid(image, backgrounds, features):
    """Require a plausible grid and no unsupported overlay. Input is at most 512 px."""
    colors = np.stack([np.median(backgrounds[_PARITY == i], axis=0) for i in (0, 1)])
    if np.max(np.abs(colors[0] - colors[1])) < 28:
        return GridVisibility.OBSCURED
    bases = colors[_PARITY]
    shifts = backgrounds - bases
    changed = np.flatnonzero(np.abs(shifts).max(axis=1) > 24)
    rgb = image[:, :, :3]
    pitch = min(image.shape[:2]) / 8
    if not _paired_highlights(backgrounds, bases, changed, features) or _has_panel(rgb, pitch, bases):
        return GridVisibility.OBSCURED
    return _inspect_ink(rgb, pitch, backgrounds, features)

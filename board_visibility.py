"""Check visible grid alignment and obstructions on a two-colour study board."""

from __future__ import annotations

import cv2
import numpy as np

# Fraction of a cell left after removing coordinates, antialiasing and known dots.
# Larger patches can obscure an empty square without looking like a piece.
EMPTY_LIMIT = 0.025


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
        # against the grid and any paired highlights in unobscured().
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


def _has_foreign_ink(rgb, pitch, backgrounds, features):
    """Reject a solid island of new ink inside an occupied square.

    An icon can follow the piece outline and still cover its details. Compare
    its flat interior with other squares. Ignore the cell's background and
    known marks removed during foreground extraction.
    """
    kernel = np.ones((3, 3), np.uint8)
    span = cv2.absdiff(cv2.dilate(rgb, kernel), cv2.erode(rgb, kernel))
    flat = cv2.inRange(span, (0, 0, 0), (3, 3, 3))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(flat, connectivity=4)
    height, width = rgb.shape[:2]
    x, y, w, h, size = stats.T
    candidates = np.flatnonzero(
        (size >= 0.02 * pitch**2) & (np.minimum(w, h) >= pitch * 0.12) & (np.maximum(w, h) < pitch * 0.86)
    )
    seen = {}
    for index in candidates:
        if not index:
            continue
        left, top, dx, dy, _ = map(int, stats[index])
        col, row = (left + dx // 2) * 8 // width, (top + dy // 2) * 8 // height
        cell = row * 8 + col
        if features[cell][:, :, 0].mean() <= EMPTY_LIMIT:
            continue
        # A centroid may fall in a hole or on a stroke through a badge.
        sample = left + np.argmax(labels[top, left : left + dx] == index)
        value = rgb[top, sample]
        if np.max(np.abs(value - backgrounds[cell])) < 12:
            continue
        color = tuple(map(int, value))
        # JPEG compression can split the same solid ink into adjacent
        # shades. Use the same tolerance as the flatness test above.
        if color in seen or any(max(abs(a - b) for a, b in zip(color, key, strict=True)) <= 3 for key in seen):
            continue
        if len(seen) >= 32:
            return True
        seen[color] = row, col
    # In a sparse endgame the lone king can provide the only example of
    # one army's ink. Two colors alone are consistent with that explanation.
    if len(seen) <= 2:
        return False
    for color, (row, col) in seen.items():
        same = _matching_ink(rgb, color, exclude=(row, col))
        if cv2.countNonZero(cv2.bitwise_and(same, flat)) < 0.01 * pitch**2:
            return True
    return False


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


def unobscured(image, backgrounds, features):
    """Require a plausible grid and no unsupported overlay. Input is at most 512 px."""
    parity = np.indices((8, 8)).sum(axis=0).ravel() % 2
    colors = np.stack([np.median(backgrounds[parity == i], axis=0) for i in (0, 1)])
    if np.max(np.abs(colors[0] - colors[1])) < 28:
        return False
    bases = colors[parity]
    shifts = backgrounds - bases
    changed = np.flatnonzero(np.abs(shifts).max(axis=1) > 24)
    rgb = image[:, :, :3]
    pitch = min(image.shape[:2]) / 8
    return (
        _paired_highlights(backgrounds, bases, changed, features)
        and not _has_panel(rgb, pitch, bases)
        and not _has_foreign_ink(rgb, pitch, backgrounds, features)
    )

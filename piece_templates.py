"""Screen-recognition references from the Cburnett pieces shipped in python-chess."""

from dataclasses import dataclass
from functools import lru_cache

import chess
import chess.svg
import cv2
import numpy as np
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from i18n import Message


def _digit_vector(mask):
    x, y, w, h = cv2.boundingRect(mask)
    scaled = cv2.resize(mask[y:y+h, x:x+w], (12, 18), interpolation=cv2.INTER_AREA)
    vector = scaled.ravel().astype(np.float32)
    return vector / max(1., float(np.linalg.norm(vector)))


@lru_cache(maxsize=2)
def _rank_templates(use_fonts):
    """Small, upright rank numerals in the corners of the outer file."""
    rows = []
    for digit in '12345678':
        shapes = []
        for scale in (.35, .5, .7):
            mask = np.zeros((32, 32), np.uint8)
            cv2.putText(mask, digit, (2, 22), cv2.FONT_HERSHEY_SIMPLEX, scale, 255, 1, cv2.LINE_AA)
            shapes.append(_digit_vector(cv2.threshold(mask, 80, 255, cv2.THRESH_BINARY)[1]))
        if use_fonts:
            for family in ('Arial', 'Segoe UI'):
                for size in (11, 14, 18):
                    image = QImage(32, 32, QImage.Format.Format_Grayscale8)
                    image.fill(0)
                    with QPainter(image) as painter:
                        font = QFont(family)
                        font.setPixelSize(size)
                        painter.setFont(font)
                        painter.setPen(Qt.GlobalColor.white)
                        painter.drawText(2, 22, digit)
                    pixels = np.frombuffer(image.constBits(), np.uint8).reshape(32, 32)
                    shapes.append(_digit_vector(cv2.threshold(pixels, 80, 255, cv2.THRESH_BINARY)[1]))
        rows.append(shapes)
    return np.asarray(rows)


def rank_orientation(image):
    """Accept only a consistent sequence. A single number or mark is not evidence."""
    pitch = min(image.shape[:2]) / 8
    if pitch < 36:
        return None
    size = round(.31 * pitch)
    directions = set()
    for right in (False, True):
        votes = []
        for row in range(8):
            top = round(row * image.shape[0] / 8)
            corner = image[top:top+size, -size:] if right else image[top:top+size, :size]
            background = np.median(corner.reshape(-1, 3), axis=0)
            ink = np.abs(corner - background).max(axis=2)
            mask = (ink >= max(20, ink.max() * .31)).astype(np.uint8) * 255
            _, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
            digits = []
            for index, (x, y, w, h, area) in enumerate(stats[1:], 1):
                edge = size - x - w if right else x
                if (not 0 < y < size * .4 or not 0 < edge < size * .4 or y+h >= size
                        or edge+w >= size or h < max(7, .07*pitch) or w > h or area < 10):
                    continue
                shape = _digit_vector((labels == index).astype(np.uint8) * 255)
                scores = (_rank_templates(isinstance(QGuiApplication.instance(), QGuiApplication)) @ shape).max(axis=1)
                best, second = scores.argsort()[-2:][::-1]
                if scores[best] >= .88 and scores[best] - scores[second] >= .045:
                    digits.append(int(best))
            if len(digits) == 1:
                votes.append((row, digits[0]))
        if len(votes) >= 5:
            if all(digit == row for row, digit in votes):
                directions.add(True)
            elif all(digit == 7-row for row, digit in votes):
                directions.add(False)
            else:
                return None
    return directions.pop() if len(directions) == 1 else None


@lru_cache(maxsize=2)
def template_sets(extractor, *, compact=False):
    """Build per-symbol features with the same background removal used on screen."""
    symbols = 'PNBRQKpnbrqk'
    renderers = {
        symbol: QSvgRenderer(QByteArray(chess.svg.piece(chess.Piece.from_symbol(symbol)).encode()))
        for symbol in symbols
    }
    references = {symbol: [] for symbol in symbols}
    # The sheet contains each piece on both common square colors, at several
    # rendering scales. This covers browser padding and antialiased edges.
    cell = 64
    backgrounds = (QColor('#f0d9b5'), QColor('#769656'))
    if compact:
        # Small pale interiors blend into the tile. Cover a range of
        # neutral backgrounds without learning any pixel from the input.
        backgrounds += tuple(QColor(n, n, n) for n in (192, 208, 224))
    count = len(symbols) * len(backgrounds)
    for scale in ((1.0,) if compact else (0.90, 1.0, 1.08)):
        sheet = QImage(cell * 8, cell * 8, QImage.Format.Format_RGB888)
        sheet.fill(backgrounds[0])
        with QPainter(sheet) as painter:
            for index in range(count):
                row, col = divmod(index, 8)
                x, y = col * cell, row * cell
                tile = QRectF(x, y, cell, cell)
                painter.fillRect(tile, backgrounds[index // len(symbols)])
                side = cell * scale
                pad = (cell - side) / 2
                painter.setClipRect(tile)
                renderers[symbols[index % len(symbols)]].render(painter, QRectF(x + pad, y + pad, side, side))
                painter.setClipping(False)
        pixels = np.frombuffer(sheet.constBits(), dtype=np.uint8).reshape(cell * 8, cell * 8, 3)
        if compact:
            # Half-pixel pitch models resampling on a small, fractional
            # grid. The normal extractor then treats it like the recording.
            pixels = cv2.resize(pixels, (260, 260), interpolation=cv2.INTER_AREA)
        # The internal reference sheet has no alternating board grid.
        features = extractor(pixels, reference_sheet=True)
        for index in range(count):
            references[symbols[index % len(symbols)]].append(features[index])
    return (references,)


@lru_cache(maxsize=2)
def ink_patterns(extractor, *, compact=False):
    """Full grayscale strokes, keeping each rendering separate."""
    bank = template_sets(extractor, compact=True)[0] if compact else template_sets(extractor)[0]
    return {s: np.stack([sample[..., 0] - sample[..., 1] for sample in samples]) for s, samples in bank.items()}


@dataclass(frozen=True)
class Reference:
    bank: dict
    inferred_side: bool | None
    preview: QImage | None


def read_reference_image(filename, black_bottom=None, *, profile_path=None):
    """Decode a single reference, without changing the previous profile."""
    from recognition import load_image, locate_image
    from tracker import BoardTracker, CalibrationError

    pixels = load_image(filename)
    height, width = pixels.shape[:2]

    def sample(crop):
        bank, inferred = BoardTracker.propose_reference(crop, black_bottom, profile_path=profile_path)
        preview = None
        if inferred is not None:
            # Own only a small preview of the same pixels used for calibration.
            # Reopening a mutable path after the dialog could change the input.
            h, w, _ = crop.shape
            image = QImage(crop.data, w, h, crop.strides[0], QImage.Format.Format_RGB888)
            preview = image.scaled(
                240, 240, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            ).copy()
        return Reference(bank, inferred, preview)

    if width == height and min(width, height) >= 160:
        try:
            return sample(pixels)
        except CalibrationError:
            pass  # A square screenshot can still contain a border or surrounding UI.
    return sample(locate_image(pixels).pixels)


def save_reference(profile_path, sample, *, choose_side=None):
    from tracker import BoardTracker, CalibrationError, OrientationError

    if sample.inferred_side is not None:
        if choose_side is None:
            raise OrientationError('Orientation uncertain. Choose the bottom side.')
        side = choose_side(sample.preview)
        if side is None:
            return None
        if side is not sample.inferred_side:
            raise OrientationError(
                'Check the bottom side. Custom themes require lighter White pieces. Use FEN for other sets.'
            )
    try:
        BoardTracker.save_profile(profile_path, sample.bank, reference=True)
    except OSError as exc:
        raise CalibrationError(Message('Could not save piece theme: {}', exc)) from exc
    return sample.bank


def import_reference_image(filename, black_bottom=False, profile_path=None, *, choose_side=None):
    """Learn a piece set from a separate picture of its standard starting board."""
    sample = read_reference_image(filename, black_bottom, profile_path=profile_path)
    return save_reference(profile_path, sample, choose_side=choose_side)

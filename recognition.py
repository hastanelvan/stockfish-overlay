"""Bounded recorded-image input and shared recognition states."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import numpy as np
from PySide6.QtCore import QBuffer, QIODevice, QRect
from PySide6.QtGui import QImage, QImageReader

from board_locator import BoardLocator, BoardRegion
from tracker import CalibrationError


class State(Enum):
    PAUSED = 'Analysis paused.'
    SEARCHING = 'Searching for the board.'
    VALIDATING = 'Validating board…'
    READY = 'Ready'
    UNAVAILABLE = 'Position unavailable'
    RECOVERING = 'Recovering board…'
    AMBIGUOUS = 'Recognition uncertain'
    CONFIRM = 'Manual confirmation required'


def logical_board(display: QRect, width: int, height: int, region: BoardRegion) -> QRect:
    """Map physical image edges to logical desktop edges, including negative origins."""
    if (display.isEmpty() or width <= 0 or height <= 0 or region.size <= 0
            or region.x < 0 or region.y < 0
            or region.x + region.size > width or region.y + region.size > height):
        raise CalibrationError('Invalid board geometry.')
    sx, sy = display.width() / width, display.height() / height
    x, y = round(region.x * sx), round(region.y * sy)
    return QRect(display.x() + x, display.y() + y,
                 round((region.x + region.size) * sx) - x,
                 round((region.y + region.size) * sy) - y)


def _still_png_header(data: bytes) -> bool:
    """Qt can report just the fallback image of an animated PNG."""
    if not data.startswith(b'\x89PNG\r\n\x1a\n'):
        return False
    # PNG 3 §11.3.6.1 puts acTL before the first IDAT. Skip whole chunks
    # so a comment containing the same bytes remains a valid still.
    offset = 8
    while offset + 12 <= len(data):
        size = int.from_bytes(data[offset:offset + 4], 'big')
        kind = data[offset + 4:offset + 8]
        offset += size + 12  # length, type, payload, CRC
        if offset > len(data) or kind in (b'acTL', b'fcTL', b'fdAT', b'IEND'):
            return False
        if kind == b'IDAT':
            return True
    return False


def load_image(path: str | Path) -> np.ndarray:
    """Decode a bounded local raster image. No SVG, remote URLs or animated frames."""
    path = Path(path)
    formats = {'.png': b'png', '.jpg': b'jpeg', '.jpeg': b'jpeg', '.bmp': b'bmp',
               '.webp': b'webp', '.gif': b'gif'}
    expected = formats.get(path.suffix.lower())
    if expected is None:
        raise CalibrationError('Choose a supported still image.')
    try:
        limit = 32 * 1024 * 1024
        if not path.is_file() or path.stat().st_size > limit:
            raise CalibrationError('Image unavailable or too large.')
        with path.open('rb') as file:
            data = file.read(limit + 1)
        if len(data) > limit:
            raise CalibrationError('Image unavailable or too large.')
        if expected == b'png' and not _still_png_header(data):
            raise CalibrationError('Choose a supported still image.')
        # Validate and decode one immutable input even if a recorder replaces
        # the selected file. Never fall back to a different decoder by sniffing.
        buffer = QBuffer()
        buffer.setData(data)
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        reader = QImageReader(buffer, expected)
        reader.setAutoDetectImageFormat(False)
        reader.setAutoTransform(True)
        if not reader.canRead():
            raise CalibrationError('Choose a supported still image.')
        size = reader.size()
        if (not size.isValid() or size.width() * size.height() > 24_000_000
                or min(size.width(), size.height()) < 160):
            raise CalibrationError('Image unavailable or too large.')
        if reader.imageCount() > 1:
            raise CalibrationError('Choose a supported still image.')
        image = reader.read()
    except OSError as error:
        raise CalibrationError('Image unavailable or too large.') from error
    if image.isNull():
        raise CalibrationError('Could not decode image.')
    if image.hasAlphaChannel():
        rgba = image.convertToFormat(QImage.Format.Format_RGBA8888)
        if np.any(np.frombuffer(rgba.constBits(), np.uint8)[3::4] != 255):
            raise CalibrationError('Choose an opaque image without transparency.')
    image = image.convertToFormat(QImage.Format.Format_RGB888)
    h, w = image.height(), image.width()
    rows = np.frombuffer(image.constBits(), np.uint8).reshape(h, image.bytesPerLine())
    return rows[:, :w * 3].reshape(h, w, 3).copy()


@dataclass(frozen=True)
class Crop:
    pixels: np.ndarray
    region: BoardRegion


def locate_image(pixels: np.ndarray) -> Crop:
    locator = BoardLocator()
    region = locator.find(pixels)
    if locator.ambiguous:
        raise CalibrationError('Multiple possible boards. Select one board.')
    if region is None:
        if BoardLocator.confidence(pixels) < .94:
            raise CalibrationError('No board found. Crop the image to a single board.')
        region = BoardRegion(0, 0, min(pixels.shape[:2]))
    x, y, size = region.x, region.y, region.size
    return Crop(pixels[y:y + size, x:x + size].copy(), region)

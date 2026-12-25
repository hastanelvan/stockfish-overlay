"""Screen-recognition references from the Cburnett pieces shipped in python-chess."""
from functools import lru_cache

import chess
import chess.svg
import numpy as np
from PySide6.QtCore import QByteArray, QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from i18n import Message


@lru_cache(maxsize=1)
def template_sets(extractor):
    """Build per-symbol features with the same background removal used on screen."""
    symbols = "PNBRQKpnbrqk"
    renderers = {
        symbol: QSvgRenderer(QByteArray(chess.svg.piece(chess.Piece.from_symbol(symbol)).encode()))
        for symbol in symbols
    }
    references = {symbol: [] for symbol in symbols}
    # The sheet contains each piece on both common square colors, at several
    # rendering scales. This covers browser padding and antialiased edges.
    cell = 64
    backgrounds = (QColor("#f0d9b5"), QColor("#769656"))
    for scale in (.90, 1.0, 1.08):
        sheet = QImage(cell * 8, cell * 8, QImage.Format.Format_RGB888)
        sheet.fill(backgrounds[0])
        with QPainter(sheet) as painter:
            for index in range(len(symbols) * 2):
                row, col = divmod(index, 8)
                x, y = col * cell, row * cell
                tile = QRectF(x, y, cell, cell)
                painter.fillRect(tile, backgrounds[index // len(symbols)])
                side = cell * scale
                pad = (cell - side) / 2
                painter.setClipRect(tile)
                renderers[symbols[index % len(symbols)]].render(
                    painter, QRectF(x + pad, y + pad, side, side)
                )
                painter.setClipping(False)
        pixels = np.frombuffer(sheet.constBits(), dtype=np.uint8).reshape(cell * 8, cell * 8, 3)
        # The internal reference sheet has no alternating board grid.
        features = extractor(pixels, reference_sheet=True)
        for index in range(len(symbols) * 2):
            references[symbols[index % len(symbols)]].append(features[index])
    return (references,)


def read_reference_image(filename, black_bottom=None, *, profile_path=None):
    """Decode a single reference, without changing the previous profile."""
    from recognition import load_image, locate_image
    from tracker import BoardTracker, CalibrationError

    pixels = load_image(filename)
    height, width = pixels.shape[:2]

    bank = None
    if width == height and min(width, height) >= 160:
        try:
            bank = BoardTracker.learn_reference(pixels, black_bottom, profile_path=profile_path)
        except CalibrationError:
            pass  # A square screenshot can still contain a border or surrounding UI.
    if bank is None:
        bank = BoardTracker.learn_reference(locate_image(pixels).pixels, black_bottom, profile_path=profile_path)
    return bank


def save_reference(profile_path, bank):
    from tracker import BoardTracker, CalibrationError

    try:
        BoardTracker.save_profile(profile_path, bank, reference=True)
    except OSError as exc:
        raise CalibrationError(Message('Could not save piece theme: {}', exc)) from exc


def import_reference_image(filename, black_bottom=False, profile_path=None):
    """Learn a piece set from a separate picture of its standard starting board."""
    bank = read_reference_image(filename, black_bottom, profile_path=profile_path)
    save_reference(profile_path, bank)
    return bank

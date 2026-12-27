"""Round-trip the real offscreen study board through recorded-image import."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import chess
import numpy as np
from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from board_view import BoardView
from preferences import Options
from study_import import recognize_file
from tracker import CalibrationError

# Dimensions, offset of the widget within a fictional application, device scale and codec.
SCENES = [
    (358, 320, 9, 61, 1, 'png'),
    (440, 380, 86, 39, 1.25, 'png'),
    (661, 621, 104, 23, 1.5, 'png'),
    (707, 671, 21, 1, 2, 'png'),
    (603, 620, 1, 4, 1, 'jpg'),
]
LINES = ['', 'e4', 'd4 d5 c4 e6 Nc3 Nf6', 'e4 d5 exd5 Qxd5', 'f3 e5 g4 Qh4#']


def fixture(view, board, flipped, scene, occlusion=None):
    w, h, x, y, ratio, extension = scene
    view.resize(w, h)
    view.set_position(board, flipped)
    size = (round((x + w + 120) * ratio), round((y + h + 13) * ratio))
    frame = QImage(*size, QImage.Format.Format_RGB32)
    frame.setDevicePixelRatio(ratio)
    frame.fill(QColor('#121d25'))
    with QPainter(frame) as painter:
        painter.translate(x, y)
        view.render(painter, QRect().topLeft())
        if occlusion:
            rect = view.layout_info.board.toRect()
            if occlusion == 'covered king':
                rect = view.layout_info.cell(chess.E1).toRect().adjusted(3, 3, -3, -3)
            elif occlusion == 'toast':
                rect = QRect(rect.center().x() - 110, rect.center().y() - 30, 230, 60)
            painter.fillRect(rect, QColor('#303c4b'))
    return frame, extension


def board_crop(view, board, flipped, scene):
    """Return just the painted squares using the widget geometry as ground truth."""
    frame, _ = fixture(view, board, flipped, scene)
    image = frame.convertToFormat(QImage.Format.Format_RGB888)
    pixels = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine())
    rgb = pixels[:, : image.width() * 3].reshape(image.height(), image.width(), 3)
    rect = view.layout_info.board
    x, y, scale = scene[2:5]
    left, top, side = (round(n * scale) for n in (x + rect.left(), y + rect.top(), rect.width()))
    return rgb[top : top + side, left : left + side].copy()


def evaluate(view, root, text, flipped, scene, occlusion=None):
    board = chess.Board()
    for san in text.split():
        board.push_san(san)
    image, extension = fixture(view, board, flipped, scene, occlusion)
    path = root / f'position.{extension}'
    if not image.save(str(path), quality=94):
        raise OSError('Could not write the generated image.')
    expected = board.board_fen()
    row = dict(moves=text, flipped=flipped, scene=scene, negative=occlusion, expected=expected)
    before = time.perf_counter()
    try:
        choices = recognize_file(path, root / 'absent.npz')
    except CalibrationError as error:
        row.update(status='rejected' if occlusion else 'miss', error=str(error))
    else:
        correct = [c for c in choices if c.flipped == flipped and c.board.board_fen() == expected]
        row['choices'] = len(choices)
        if occlusion:
            row['status'] = 'false accept'
        elif not correct:
            row.update(status='wrong position', actual=[c.board.board_fen() for c in choices])
        elif not correct[0].unknown_turn and correct[0].board.turn != board.turn:
            row['status'] = 'wrong turn'
        elif len(choices) > 1:
            row['status'] = 'orientation prompt'
        else:
            row['status'] = 'correct'
        row['turn_prompt'] = any(c.unknown_turn for c in correct)
    row['ms'] = round((time.perf_counter() - before) * 1000, 3)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new output path.')
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    app = QApplication([])
    if app.platformName() != 'offscreen':
        raise RuntimeError('Offscreen rendering required.')
    view = BoardView(Options())
    with TemporaryDirectory() as scratch:
        root = Path(scratch)
        cases = [
            evaluate(view, root, line, flip, scene)
            for scene in SCENES
            for flip in (False, True)
            for line in LINES
        ]
        negative = [
            evaluate(view, root, '', flip, scene, mask)
            for scene in SCENES
            for flip in (False, True)
            for mask in ('covered king', 'toast', 'full')
        ]
    view.close()
    summary = dict(
        positive=dict(Counter(row['status'] for row in cases)),
        negative=dict(Counter(row['status'] for row in negative)),
    )
    with args.output.open('x', encoding='utf-8') as report:
        json.dump(dict(summary=summary, cases=cases, negatives=negative), report, indent=2)
    print(json.dumps(summary))
    if any(row['status'] not in {'correct', 'orientation prompt', 'rejected'} for row in cases + negative):
        raise SystemExit(1)


if __name__ == '__main__':
    main()

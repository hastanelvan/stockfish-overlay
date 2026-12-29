"""Reproduce inset, pale-piece and registered-board interruption cases offscreen."""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from collections import Counter
from itertools import product
from pathlib import Path

import chess
import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tests'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from test_board_alignment import custom, shifted
from test_calibration import silver
from test_locator import inset_boards
from test_tracker import render_svg

from board_locator import BoardLocator, configure_vision
from tools.visibility_matrix import BADGES, PATCHES, cover, sequence
from tracker import BoardTracker, CalibrationError

MARKS = {**BADGES, **PATCHES}
OFFSETS = [(0.75, 0.75), (1, 0), (0, -1), (-1, 1)]


def insets():
    large, endgame = inset_boards()
    sizes = [160, 168, 176, 184, 192, 208, 216, 240, 271, 320, 401]
    screens = [(1920, 1048), (2560, 1440), (3840, 2160)]
    for side, (width, height), (x, y) in product(sizes, screens, [(832, 347), (1121, 51)]):
        frame = np.full((height, width, 3), (35, 36, 38), np.uint8)
        frame[182:710, 26:554] = large
        frame[y : y + side, x : x + side] = cv2.resize(endgame, (side, side), interpolation=cv2.INTER_AREA)
        locator = BoardLocator()
        hit = locator.find(frame)
        status = 'ok' if hit is None and locator.ambiguous else 'missed second board'
        yield dict(side=side, width=width, height=height, x=x, y=y, status=status)


def neighbours(moved):
    # Close grid pitches can corrupt the estimate for just one diagram.
    # The comparison shows a legal successor in the opposite orientation.
    rng = random.Random(65537)
    start, comparison = render_svg(chess.Board()), render_svg(moved, True)
    screens = [(1440, 900), (1920, 1080), (2560, 1440), (3840, 2160)]
    for (width, height), gap, _ in product(screens, (0, 5, 12, 40, 65, 120, 220, 300), range(3)):
        left = rng.choice([384, 401, 433, 460, 487, 503])
        right = left + rng.choice([-21, -14, -10, -6, 1, 5, 8, 15, 23])
        x, y = 80 + left + gap, rng.randint(42, 166)
        frame = np.full((height, width, 3), (35, 36, 38), np.uint8)
        frame[68 : 68 + left, 80 : 80 + left] = cv2.resize(start, (left, left), interpolation=cv2.INTER_AREA)
        frame[y : y + right, x : x + right] = cv2.resize(
            comparison, (right, right), interpolation=cv2.INTER_AREA
        )
        locator = BoardLocator()
        hit = locator.find(frame)
        status = 'ok' if hit is None and locator.ambiguous else 'missed comparison board'
        yield dict(width=width, height=height, x=x, y=y, left=left, right=right, status=status)


def pale(moved):
    for (size, shade), flip in product(((271, 230), (480, 238), (647, 246), (779, 255)), (False, True)):
        start = silver(chess.Board(), size, shade, flip)
        later = silver(moved, size, shade, flip)
        for name, patch in MARKS.items():
            try:
                status = sequence(BoardTracker, start, later, flip, patch, moved)
            except CalibrationError as error:
                status = f'calibration: {error}'
            yield dict(side=size, shade=shade, flipped=flip, mark=name, status=status)


def recovery(view, hidden, clear, moved, flip):
    for _ in range(3):
        seen = view.observe(hidden)
        if seen and seen.moves or view.board.move_stack or view.board.fen() != chess.STARTING_FEN:
            return 'committed under cover'
        if view.last_position_matches:
            return 'visible under cover'
    if view.observe(clear) is not None or view.board.move_stack:
        return 'premature'
    result = view.observe(clear)
    if not result or result.moves != ['e2e4'] or view.board.move_stack != moved.move_stack:
        return 'lost move'
    return 'ok' if view.board.fen() == moved.fen() and view.black_bottom == flip else 'incorrect recovery'


def registered(moved):
    for flip in (False, True):
        start, later = custom(chess.Board(), flip), custom(moved, flip)
        bank = BoardTracker.learn_reference(start, flip)
        for (dx, dy), (name, mark), advanced in product(OFFSETS, MARKS.items(), (False, True)):
            hidden = shifted(cover(later if advanced else start, flip, mark), dx, dy)
            try:
                view = BoardTracker(start, None, templates=bank)
                status = recovery(view, hidden, shifted(later, dx, dy), moved, flip)
            except CalibrationError as error:
                status = f'calibration: {error}'
            yield dict(flipped=flip, dx=dx, dy=dy, mark=name, advanced=advanced, status=status)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new output file.')
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    from PySide6.QtWidgets import QApplication

    configure_vision()
    app = QApplication([])
    if app.platformName() != 'offscreen':
        raise RuntimeError('Offscreen rendering required.')
    moved = chess.Board()
    moved.push_san('e4')
    cases = dict(
        insets=list(insets()),
        neighbours=list(neighbours(moved)),
        pale=list(pale(moved)),
        registered=list(registered(moved)),
    )
    summary = {group: dict(Counter(row['status'] for row in rows)) for group, rows in cases.items()}
    with args.output.open('x', encoding='utf-8') as out:
        json.dump(dict(summary=summary, cases=cases), out, indent=2)
        out.write('\n')
    print(json.dumps(summary))
    expected = dict(insets=66, neighbours=96, pale=160, registered=320)
    if summary != {name: {'ok': count} for name, count in expected.items()}:
        raise SystemExit(1)


if __name__ == '__main__':
    main()

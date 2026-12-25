"""Controlled board interruptions, with an independent legal transition after each one."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from itertools import product
from pathlib import Path

import chess
import cv2
import numpy as np

# Patches use square-relative offsets and sizes on a known board, independent
# of detector output. Test both colors of pieces and empty squares.
PATCHES = {
    'aligned empty': ('c5', 0, 0, 1, 1, (38, 46, 51)),
    'small empty': ('b4', 0.08, -0.04, 0.38, 0.32, (177, 46, 88)),
    'between files': ('d4', 0.53, 0.03, 0.9, 0.43, (47, 66, 85)),
    'title strip': ('e8', 0.12, 0.03, 2.3, 0.33, (47, 66, 85)),
    'pale panel': ('e1', -0.1, 0.14, 0.55, 0.45, (219, 214, 210)),
    'dark panel': ('h8', 0.03, -0.05, 0.45, 0.49, (30, 32, 36)),
    'black': ('d8', 0, 0, 0.64, 0.64, (0, 0, 0)),
    'white': ('a1', 0.03, 0, 0.68, 0.62, (255, 255, 255)),
    'pawn': ('e4', 0, 0, 0.65, 0.51, (80, 91, 115)),
    'notification': ('g2', 0.35, -0.11, 2.15, 0.85, (245, 245, 245)),
}
SCENES = [(271, 'walnut'), (487, 'slate'), (779, 'sage')]


def cover(image, flipped, spec):
    name, dx, dy, w, h, rgb = spec
    square = chess.parse_square(name)
    x, y = chess.square_file(square), chess.square_rank(square)
    col, row = (7 - x, y) if flipped else (x, 7 - y)
    pitch = len(image) / 8
    x1, x2 = [round((col + 0.5 + dx + d) * pitch) for d in (-w / 2, w / 2)]
    y1, y2 = [round((row + 0.5 + dy + d) * pitch) for d in (-h / 2, h / 2)]
    hidden = image.copy()
    hidden[max(0, y1) : y2, max(0, x1) : x2] = rgb
    if np.array_equal(hidden, image):
        raise RuntimeError('This patch did not change the fixture')
    return hidden


def sequence(tracker, start, moved, flipped, patch, expected):
    base = chess.Board()
    view = tracker(start, None, trust_highlights=False, remember_theme=False)
    if view.board.fen() != base.fen() or view.black_bottom != flipped:
        return 'incorrect opening'
    view.observe(start)
    failures = []
    for image, phase in [(start, 'unchanged'), (moved, 'move')]:
        hidden = cover(image, flipped, patch)
        for _ in range(3):
            seen = view.observe(hidden)
            if seen and seen.moves or view.board.move_stack:
                return 'committed under cover'
            if view.last_position_matches and phase not in failures:
                failures.append(phase)
        if phase == 'unchanged':
            view.observe(start)
            if not view.last_position_matches or view.board.fen() != base.fen():
                return 'failed to recover'
    first = view.observe(moved)
    if first and first.moves or view.board.move_stack:
        return 'premature'
    second = view.observe(moved)
    if (
        not second
        or second.moves != ['e2e4']
        or view.board.fen() != expected.fen()
        or view.black_bottom != flipped
    ):
        return 'lost move'
    return 'visible under cover' if failures else 'ok'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new output file')
    root = args.root.resolve(strict=True)
    sys.path[:0] = [str(root), str(root / 'tests')]
    from tools.vision_matrix import tile_board
    from tracker import BoardTracker, CalibrationError

    cv2.setNumThreads(min(4, cv2.getNumThreads()))
    results = []
    for (size, palette), kind, flipped in product(SCENES, ('cburnett', 'geometric'), (False, True)):
        board = chess.Board()
        start = tile_board(board, kind, flipped, palette, size)
        board.push_san('e4')
        moved = tile_board(board, kind, flipped, palette, size)
        for condition, patch in PATCHES.items():
            try:
                status = sequence(BoardTracker, start, moved, flipped, patch, board)
            except CalibrationError as error:
                status = f'calibration: {error}'
            results.append(
                dict(size=size, palette=palette, kind=kind, flipped=flipped, condition=condition, status=status)
            )
    report = dict(summary=dict(Counter(row['status'] for row in results)), patches=PATCHES, cases=results)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(report['summary'])
    if report['summary'] != {'ok': len(results)}:
        raise SystemExit(1)


if __name__ == '__main__':
    main()

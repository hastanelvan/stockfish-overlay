"""Render independent labeled offline sources. No live display or external images."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import chess
import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tests'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from test_tracker import render, render_svg

from board_locator import BoardLocator, configure_vision
from tracker import BoardTracker, CalibrationError

# Locations and pitches are deliberately separate from the application's search grid.
GEOMETRY = [
    (1024, 768, 0, 0, 240),
    (1280, 720, 113, 41, 401),
    (1920, 1080, 479, 161, 480),
    (2560, 1440, 1287, 71, 625),
    (3840, 1080, 2432, 215, 320),
    (3840, 2160, 1801, 947, 864),
]
PALETTES = {
    'walnut': ((240, 217, 181), (181, 136, 99)),
    'sage': ((213, 224, 194), (90, 132, 96)),
    'slate': ((210, 226, 242), (94, 124, 158)),
}
MOVES = ['e2e4', 'c7c5', 'g1f3', 'd7d6']


def tile_board(board, kind, flipped, theme, side):
    """Two renderers, three palettes. Color replacement uses the original empty corners."""
    original = (render_svg if kind == 'cburnett' else render)(board, flipped)
    result = original.copy()
    for before, after in zip((original[0, 0], original[0, 60]), PALETTES[theme], strict=True):
        result[np.all(original == before, axis=2)] = after
    return cv2.resize(result, (side, side), interpolation=cv2.INTER_AREA if side < 480 else cv2.INTER_LINEAR)


def run_case(kind, theme, flipped, geometry):
    w, h, x, y, size = geometry
    board = chess.Board()
    screen = np.full((h, w, 3), (36, 39, 45), np.uint8)
    screen[y:y+size, x:x+size] = tile_board(board, kind, flipped, theme, size)
    data = dict(kind=kind, theme=theme, flipped=flipped, source=geometry, correct_moves=0)
    locator = BoardLocator()
    start = time.perf_counter()
    hit = locator.find(screen)
    data['locate_ms'] = round((time.perf_counter() - start) * 1000, 2)
    if not hit:
        return dict(data, status='ambiguous geometry' if locator.ambiguous else 'no geometry')
    data['measured'] = [hit.x, hit.y, hit.size]
    data['error_px'] = max(abs(x-hit.x), abs(y-hit.y), abs(size-hit.size))

    def crop():
        return screen[hit.y:hit.y+hit.size, hit.x:hit.x+hit.size]

    try:
        tracker = BoardTracker(crop(), black_bottom=None)
        if tracker.black_bottom != flipped or tracker.board.fen() != chess.STARTING_FEN:
            return dict(data, status='incorrect initial', actual=tracker.board.fen())
        for move in MOVES:
            board.push_uci(move)
            screen[y:y+size, x:x+size] = tile_board(board, kind, flipped, theme, size)
            if tracker.observe(crop()) is not None:
                return dict(data, status='premature transition')
            seen = tracker.observe(crop())
            if seen is None or not seen.moves:
                return dict(data, status='transition rejected', expected=move)
            if seen.moves != [move] or tracker.board.fen() != board.fen():
                return dict(data, status='incorrect transition', expected=move, actual=seen.moves)
            data['correct_moves'] += 1
    except CalibrationError as error:
        return dict(data, status='calibration rejected', reason=str(error))
    return dict(data, status='ok')


def negative_cases():
    light, dark = PALETTES['walnut']
    board = tile_board(chess.Board(), 'cburnett', False, 'walnut', 480)
    empty = np.repeat(np.repeat(np.array([light, dark], np.uint8)[np.indices((8, 8)).sum(axis=0) % 2],
                               60, axis=0), 60, axis=1)
    rng = np.random.default_rng(305)
    for name, source in (
        ('featureless', np.full_like(board, 97)),
        ('noise', rng.integers(0, 255, board.shape, dtype=np.uint8)),
        ('empty pattern', empty),
        ('two boards', np.concatenate((board, np.zeros((480, 80, 3), np.uint8), board), axis=1)),
        ('missing ranks', board[100:]),
        ('covered center', cv2.rectangle(board.copy(), (85, 205), (392, 359), (19, 25, 32), -1)),
        ('covered king', cv2.rectangle(board.copy(), (250, 430), (289, 469), (70, 70, 70), -1)),
    ):
        locator = BoardLocator()
        hit = locator.find(source)
        accepted = False
        if hit:
            crop = source[hit.y:hit.y+hit.size, hit.x:hit.x+hit.size]
            try:
                BoardTracker(crop, black_bottom=None)
                accepted = True
            except CalibrationError:
                pass
        yield dict(case=name, geometry=bool(hit), accepted=accepted, ambiguous=locator.ambiguous)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    if args.output.exists():
        parser.error('Choose a new output file.')
    from PySide6.QtWidgets import QApplication
    configure_vision()
    app = QApplication([])
    if app.platformName() != 'offscreen':
        raise RuntimeError('Offscreen rendering required.')
    cases = [run_case(kind, theme, flip, geometry) for kind in ('cburnett', 'geometric')
             for theme in PALETTES for flip in (False, True) for geometry in GEOMETRY]
    negative = list(negative_cases())
    summary = dict(positive=dict(Counter(item['status'] for item in cases)),
                   expected_moves=len(cases)*len(MOVES), correct_moves=sum(c['correct_moves'] for c in cases),
                   negatives=len(negative), false_accepts=sum(c['accepted'] for c in negative))
    with args.output.open('x', encoding='utf-8') as file:
        json.dump(dict(summary=summary, moves=MOVES, cases=cases, negative=negative), file, indent=2)
    print(json.dumps(summary))
    if any(c['status'] != 'ok' for c in cases) or summary['false_accepts']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()

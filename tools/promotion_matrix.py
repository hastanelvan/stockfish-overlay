"""Exercise legal promotions with and without piece-colored occlusion on synthetic study boards."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from itertools import product
from pathlib import Path

import chess
import cv2

# Each board provides four legal choices on exactly the same destination.
POSITIONS = {
    'b2b1': '7k/8/8/8/8/3P4/1p6/4K3 b - - 0 1',
    'b2a1': '7k/8/8/8/8/3P4/1p6/R3K3 b - - 0 1',
}
SCENES = ((240, 'walnut'), (271, 'sage'), (480, 'walnut'), (625, 'sage'), (779, 'slate'))
# Radii as fractions of a square. The mark has the piece's own fill color.
RADII = (0.245, 0.335)
CUSTOM_ENDING = '8/6P1/8/1k6/8/8/8/5K2 w - - 0 1'
EDGE_SIZES = (240, 271, 320, 401, 480, 487, 512, 625, 779, 864, 1039)
EDGE_OFFSETS = {'n': -7, 'b': -4, 'r': -1, 'q': 2}
EDGE_RADII = (3, 4, 5, 6)


def position(line, white, symbol):
    initial = chess.Board(POSITIONS[line])
    if white:
        initial = initial.mirror()
        line = line.translate(str.maketrans('21', '78'))
    moved = initial.copy()
    moved.push_uci(line + symbol)
    return initial, moved


def verify(start, end, images, expected, read, error_type):
    view = read(start, not expected.turn)
    if view.board.fen() != expected.root().fen():
        return ['incorrect start']
    problems = []
    for radius, frame in images:
        try:
            diagram = read(frame, expected.turn)
        except error_type:
            pass
        else:
            problems.append(f'import under cover {radius} as {diagram.board.board_fen()}')
        for _ in range(3):
            seen = view.observe(frame)
            if view.last_position_matches or view.board.move_stack or (seen and seen.moves):
                problems.append(f'confirmed under cover {radius} as {view.board.fen()}')
                return problems
    first = view.observe(end)
    if view.board.move_stack or view.last_position_matches or (first and first.moves):
        problems.append('premature recovery')
    seen = view.observe(end)
    if not seen or seen.moves != [expected.peek().uci()] or view.board.fen() != expected.fen():
        problems.append(f'incorrect recovery {view.board.fen()}')
    try:
        diagram = read(end, expected.turn)
    except error_type as error:
        problems.append(f'clean diagram rejected {error}')
    else:
        if diagram.board.board_fen() != expected.board_fen() or diagram.board.turn != expected.turn:
            problems.append(f'incorrect clean diagram {diagram.board.fen()}')
    return problems


def run_scene(size, palette, kind, flipped):
    from tools.visibility_matrix import cover
    from tools.vision_matrix import tile_board
    from tracker import BoardTracker, CalibrationError

    def draw(board):
        return tile_board(board, kind, flipped, palette, size)

    bank = BoardTracker.learn_reference(draw(chess.Board()), flipped) if kind == 'geometric' else None

    def read(frame, turn):
        return BoardTracker(frame, flipped, turn=turn, templates=bank, trust_highlights=False, remember_theme=False)

    for line, white, symbol in product(POSITIONS, (False, True), 'qrbn'):
        before, after = position(line, white, symbol)
        clean = draw(after)
        square = chess.square_name(after.peek().to_square)
        paint = (235 if white else 12) if bank else (255 if white else 0)
        dirty = [(r, cover(clean, flipped, (square, r, (paint,) * 3))) for r in RADII]
        try:
            errors = verify(draw(before), clean, dirty, after, read, CalibrationError)
        except CalibrationError as error:
            errors = [f'start rejected {error}']
        yield dict(size=size, theme=palette, kind=kind, flipped=flipped, move=after.peek().uci(), errors=errors)


def run_edges(size, flipped):
    """Check the fine features separating the four geometric promotion pieces."""
    from tools.vision_matrix import tile_board
    from tracker import BoardTracker, CalibrationError

    palette = ('walnut', 'sage', 'slate')[size % 3]

    def draw(board, side=flipped):
        return tile_board(board, 'geometric', side, palette, size)

    bank = BoardTracker.learn_reference(draw(chess.Board(), not flipped), not flipped)

    def read(frame, turn):
        return BoardTracker(frame, flipped, turn=turn, templates=bank, trust_highlights=False, remember_theme=False)

    root = chess.Board(CUSTOM_ENDING)
    scale = size / 480
    for before, symbol in product((root, root.mirror()), EDGE_OFFSETS):
        after = before.copy()
        after.push_uci(('g7g8' if before.turn else 'g2g1') + symbol)
        clean = draw(after)
        x = 90 if flipped else 390
        y = 30 if flipped != before.turn else 450
        center = (round((x - 13) * scale), round((y + EDGE_OFFSETS[symbol]) * scale))
        paint = (236, 238, 240) if before.turn else (13, 14, 15)
        dirty = []
        for radius in EDGE_RADII:
            frame = clean.copy()
            cv2.circle(frame, center, round(radius * scale), paint, -1, cv2.LINE_AA)
            dirty.append((radius, frame))
        try:
            errors = verify(draw(before), clean, dirty, after, read, CalibrationError)
        except CalibrationError as error:
            errors = [f'start rejected {error}']
        yield dict(size=size, theme=palette, flipped=flipped, move=after.peek().uci(), errors=errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--edge-marks', action='store_true', help='Check small marks on similar custom pieces')
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new output file')
    root = args.root.resolve(strict=True)
    sys.path[:0] = [str(root), str(root / 'tests')]
    from board_locator import configure_vision

    configure_vision()
    cases = []
    if args.edge_marks:
        inputs = dict(position=CUSTOM_ENDING, radii_at_480px=EDGE_RADII, offsets=EDGE_OFFSETS)
        for size, flipped in product(EDGE_SIZES, (False, True)):
            cases.extend(run_edges(size, flipped))
    else:
        inputs = dict(positions=POSITIONS, radii=RADII)
        for scene, kind, flipped in product(SCENES, ('cburnett', 'geometric'), (False, True)):
            cases.extend(run_scene(*scene, kind, flipped))
    summary = Counter('failed' if row['errors'] else 'ok' for row in cases)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(dict(summary=summary, **inputs, cases=cases), stream, separators=(',', ':'))
        stream.write('\n')
    print(dict(summary))
    if summary['failed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()

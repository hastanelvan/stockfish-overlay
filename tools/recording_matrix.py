"""Replay synthetic games and measure small-board ambiguity on known crops.

No display capture. The corpora exercise different boundaries. The
compact trial counts refusals separately from incorrect accepted diagrams.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
from collections import Counter
from itertools import product
from pathlib import Path

import chess
import cv2
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tests'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from test_tracker import render_svg

from board_locator import configure_vision
from board_view import BoardView
from positions import game_outcome
from preferences import Options
from tools.study_matrix import board_crop
from tools.vision_matrix import PALETTES, tile_board
from tracker import BoardTracker, CalibrationError

# All 17 extra readings found during development are challenged with 32
# obstructions each. They are regression inputs and share the reference art.
CHALLENGES = {
    18313: (14, 19, 23),
    62907: (37, 43, 45, 47),
    12445: (25, 80, 81, 82, 85, 88, 90, 91, 94, 96),
}

# Selected difficult targets, frozen independently of the current classifier.
# Each gets the same 64 combinations of colour, opacity, radius and offset.
TARGETS = {
    18313: {
        1: 'c8 b1',
        17: 'h5',
        20: 'h3 c8',
        24: 'e2 b5',
        49: 'g6',
        55: 'b7',
        62: 'g2',
        73: 'g2',
        77: 'f7',
        79: 'f3 f7',
    },
    19249: {
        14: 'a6',
        20: 'c8',
        36: 'f3',
        39: 'f3',
        47: 'f3',
        69: 'h1',
        74: 'h1',
        77: 'e2',
        79: 'e2',
        84: 'h1',
        90: 'd5',
        95: 'd5',
    },
    62907: {
        6: 'c8',
        23: 'b1',
        40: 'c8',
        46: 'd3',
        48: 'd3',
        54: 'a4 h3',
        57: 'a4 b1',
        60: 'd7',
        80: 'h5',
        96: 'h5 g4',
    },
    12445: {15: 'c6 b1', 21: 'c6', 22: 'c6', 72: 'a4', 83: 'g8', 92: 'g4 a4'},
    115001: {30: 'c8 h3 b1', 35: 'e6'},
    67030: {7: 'c8', 63: 'b3 c2'},
}


def positions(seed, limit):
    rng = random.Random(seed)
    board = chess.Board()
    for ply in range(1, limit + 1):
        if game_outcome(board):
            break
        board.push(rng.choice(sorted(board.legal_moves, key=lambda move: move.uci())))
        yield ply, board


def draw(board, flipped, side, style):
    if style == 'marked':
        move = board.peek() if board.move_stack else None
        frame = render_svg(board, flipped, move)
        kernel = cv2.INTER_AREA if side < 480 else cv2.INTER_LINEAR
        return cv2.resize(frame, (side, side), interpolation=kernel)
    return tile_board(board, 'cburnett', flipped, style, side)


def replay(seed, marked):
    def frame(board, ply):
        flipped = bool(seed % 2 ^ (ply // 7) % 2)
        side = (321, 480, 627, 246, 408, 713, 433)[ply // 5 % 7]
        style = 'marked' if marked else ('walnut', 'slate', 'sage')[ply // 9 % 3]
        return flipped, draw(board, flipped, side, style)

    flipped, start = frame(chess.Board(), 0)
    tracker = BoardTracker(start, None, trust_highlights=marked, remember_theme=False)
    result = dict(seed=seed, marked=marked, moves=[], status='complete')
    if tracker.black_bottom != flipped or tracker.board.fen() != chess.STARTING_FEN:
        return dict(result, status='wrong start')
    for ply, board in positions(seed, 128):
        flipped, image = frame(board, ply)
        if ply % 23 == 0:
            tracker.interrupt()
        first, second = tracker.observe(image), tracker.observe(image)
        expected = board.peek().uci()
        if (
            first
            or not second
            or second.moves != [expected]
            or tracker.black_bottom != flipped
            or (
                tracker.board.fen(en_passant='fen') != board.fen(en_passant='fen')
                or tracker.board.move_stack != board.move_stack
            )
        ):
            return dict(
                result,
                status='mismatch',
                ply=ply,
                expected=expected,
                fen=board.fen(),
                first=first.moves if first else None,
                second=second.moves if second else None,
                actual=tracker.board.fen(),
                flipped=tracker.black_bottom,
            )
        result['moves'].append(expected)
    return result


def patches(image, square, flipped, *, expanded=False):
    col, row = chess.square_file(square), 7 - chess.square_rank(square)
    if flipped:
        col, row = 7 - col, 7 - row
    pitch = image.shape[0] / 8
    for (dx, dy), radius, rgb in product(
        ((0, 0), (-0.16, -0.12), (0.15, 0.14), (0, -0.19)),
        (0.16, 0.255),
        ((0, 0, 0), (255, 255, 255), (36, 39, 47), (0, 175, 0) if expanded else (233, 100, 80)),
    ):
        x = round((col + 0.5 + dx) * pitch - 0.5)
        y = round((row + 0.5 + dy) * pitch - 0.5)
        frame = image.copy()
        r = round(radius * pitch)
        cv2.circle(frame, (x, y), r, rgb, -1, cv2.LINE_AA)
        details = dict(center=[x, y], radius=r, rgb=rgb, opacity=1.0)
        yield frame, details
        if expanded:
            yield cv2.addWeighted(image, 0.55, frame, 0.45, 0), dict(details, opacity=0.45)


def check_transition(board, prior, patch, flipped, *, automatic=False):
    """Replay twice after starting with one known clear diagram."""
    try:
        tracker = BoardTracker(
            prior,
            flipped,
            turn=board.turn,
            castling=board.castling_xfen(),
            en_passant=board.fen(en_passant='fen').split()[3],
            trust_highlights=False,
            remember_theme=False,
        )
    except CalibrationError:
        return 'prior unclear'
    if automatic:
        tracker.set_orientation(flipped, automatic=True)
    if (
        tracker.board.fen(en_passant='fen').split()[:4] != board.fen(en_passant='fen').split()[:4]
        or tracker.ep_options
        or tracker.turn_assumed
    ):
        return 'wrong start'
    before = tracker.board.fen(en_passant='fen')
    for _ in range(2):
        result = tracker.observe(patch)
        if (
            tracker.last_position_matches
            or tracker.black_bottom != flipped
            or (result and result.moves)
            or tracker.board.fen(en_passant='fen') != before
            or tracker.board.move_stack
        ):
            return 'retained or advanced'
    return 'suspended'


def interrupted(case, board, image, flipped, read):
    # Only a patch surviving the still check needs an additional temporal test.
    # A rejected still counts once, never as a successful transition test.
    before = board.copy()
    before.pop()
    prior = draw(before, flipped, case['size'], case['style'])
    larger = draw(before, flipped, 480, case['style'])
    reversed_board = draw(before, not flipped, 480, case['style'])
    for name in TARGETS[case['seed']][case['ply']].split():
        square = chess.parse_square(name)
        probes = []
        for patch, details in patches(image, square, flipped, expanded=True):
            status = read(patch, board, flipped)
            item = dict(details, status=status)
            if status == 'correct':
                item['same'] = check_transition(board, image, patch, flipped)
                item['move'] = check_transition(before, prior, patch, flipped)
                item['resize'] = check_transition(before, larger, patch, flipped)
                item['reverse'] = check_transition(before, reversed_board, patch, not flipped, automatic=True)
            probes.append(item)
        yield dict(case, square=name, piece=board.piece_at(square).symbol(), patches=probes)


def compact_cases(*, interruptions=False):
    # Compare the 64 classified symbols directly with the source position.
    # Turn, hidden rights, orientation inference and location are out of scope.
    sizes = [n for n in range(192, 321) if n % 8]
    chooser = random.Random(45981)
    tracker = BoardTracker(render_svg(chess.Board()), False, trust_highlights=False, remember_theme=False)

    def read(image, board, flipped):
        try:
            symbols, _ = tracker._classify(tracker.features(image), image)
        except CalibrationError:
            return 'declined'
        expected = tuple(
            board.piece_at(chess.square(file, rank)) for rank in reversed(range(8)) for file in range(8)
        )
        if flipped:
            expected = expected[::-1]
        return 'correct' if symbols == tuple(p.symbol() if p else None for p in expected) else 'incorrect'

    for seed in TARGETS:
        for ply, board in positions(seed, 96):
            side = chooser.choice(sizes)
            flipped = bool(chooser.getrandbits(1))
            style = chooser.choice(['marked', *PALETTES])
            if interruptions and ply not in TARGETS[seed]:
                continue
            image = draw(board, flipped, side, style)
            case = dict(
                seed=seed,
                ply=ply,
                size=side,
                flipped=flipped,
                style=style,
                fen=board.fen(),
                status=read(image, board, flipped),
                image_sha256=hashlib.sha256(image.tobytes()).hexdigest(),
            )
            if interruptions:
                yield from interrupted(case, board, image, flipped, read)
                continue
            if ply in CHALLENGES.get(seed, ()):
                (square,) = board.pieces(chess.QUEEN, chess.BLACK)
                case['square'] = chess.square_name(square)
                case['patches'] = [
                    dict(details, status=read(patch, board, flipped))
                    for patch, details in patches(image, square, flipped)
                ]
            yield case


def redraw_status(before, board, start, image, flip, rotated):
    """A new drawing can change stroke thickness as well as position."""
    try:
        view = BoardTracker(
            start,
            flip,
            turn=before.turn,
            castling=before.castling_xfen(),
            en_passant=before.fen(en_passant='fen').split()[3],
            remember_theme=False,
            trust_highlights=False,
        )
    except CalibrationError:
        return 'unclear start'
    if view.board.board_fen() != before.board_fen():
        return 'wrong start'
    view.set_orientation(flip, automatic=True)
    try:
        single = BoardTracker(image, rotated, turn=board.turn, trust_highlights=False, remember_theme=False)
    except CalibrationError:
        return 'unclear next'
    if single.board.board_fen() != board.board_fen():
        return 'wrong next'
    if view.observe(image) or view.board.move_stack or view.last_position_matches:
        return 'premature'
    result = view.observe(image)
    if not view.board.move_stack and not view.last_position_matches and not (result and result.moves):
        return 'suspended'
    if (
        not result
        or result.moves != [board.peek().uci()]
        or view.board.move_stack != [board.peek()]
        or view.black_bottom != rotated
        or not view.last_position_matches
        or view.board.fen(en_passant='fen').split()[:4] != board.fen(en_passant='fen').split()[:4]
    ):
        return 'wrong transition'
    return 'ok'


def redraw_cases():
    # Fixed sample sizes. These are independently drawn direct crops, with
    # known starting state. No screen capture, location search or JPEG codec.
    view = BoardView(Options())
    try:
        for random_seed, games, limit in (
            (821653, (3479, 6602, 1199, 111), 48),
            (468251, (21974, 72140, 8937, 327), 48),
            (85412093, (3179, 90345, 7397, 68107, 4018, 43164), 64),
        ):
            rng = random.Random(random_seed)

            def scene(chooser=rng):
                height = chooser.randrange(340, 741)
                width = height + chooser.randrange(30, 100)
                scale = chooser.choice((1, 1.25, 1.5, 1.75, 2))
                return (width, height, 21, 8, scale, 'png'), bool(chooser.getrandbits(1))

            for seed in games:
                for ply, board in positions(seed, limit):
                    before = board.copy()
                    move = before.pop()
                    first, flip = scene()
                    second, rotated = scene()
                    start = board_crop(view, before, flip, first)
                    image = board_crop(view, board, rotated, second)
                    yield dict(
                        seed=seed,
                        ply=ply,
                        move=move.uci(),
                        first=first,
                        second=second,
                        flipped=[flip, rotated],
                        sides=[len(start), len(image)],
                        status=redraw_status(before, board, start, image, flip, rotated),
                    )
    finally:
        view.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        '--compact', action='store_true', help='Measure individual compact frames and obstructions'
    )
    modes.add_argument('--interruptions', action='store_true', help='Probe small marks and tracker suspension')
    modes.add_argument(
        '--redraw', action='store_true', help='Repaint the Study board at changing device scales'
    )
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new output file.')
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    app = QApplication([])
    if app.platformName() != 'offscreen':
        raise RuntimeError('Offscreen rendering required.')
    configure_vision()
    if args.redraw:
        cases = list(redraw_cases())
        summary = Counter(c['status'] for c in cases)
        failed = len(cases) != 768 or bool(set(summary) - {'ok', 'unclear start', 'unclear next', 'suspended'})
        incomplete = summary['ok'] != 768
    elif args.interruptions:
        cases = list(compact_cases(interruptions=True))
        patches = [p for case in cases for p in case['patches']]
        summary = dict(
            targets=len(cases),
            clean=Counter(c['status'] for c in cases),
            covered=Counter(p['status'] for p in patches),
            same=Counter(p['same'] for p in patches if 'same' in p),
            move=Counter(p['move'] for p in patches if 'move' in p),
            resize=Counter(p['resize'] for p in patches if 'resize' in p),
            reverse=Counter(p['reverse'] for p in patches if 'reverse' in p),
        )
        failed = (
            len(cases) != 54
            or len(patches) != 3456
            or summary['clean']['incorrect']
            or summary['covered']['incorrect']
            or any(
                set(summary[k]) - {'suspended', 'prior unclear'} for k in ('same', 'move', 'resize', 'reverse')
            )
        )
        incomplete = bool(summary['covered']['correct'] or summary['clean']['declined'])
    elif args.compact:
        cases = list(compact_cases())
        marks = Counter(m['status'] for case in cases for m in case.get('patches', ()))
        clean = Counter(c['status'] for c in cases)
        summary = dict(clean=clean, covered=marks)
        failed = len(cases) != 544 or clean['incorrect'] or marks != {'declined': 544}
        incomplete = bool(clean['declined'])
    else:
        cases = [replay(seed, marked) for seed, marked in product((541, 602, 891, 3744), (True, False))]
        summary = dict(
            sequences=len(cases),
            correct_plies=sum(len(c['moves']) for c in cases),
            outcomes=Counter(c['status'] for c in cases),
        )
        failed = summary['correct_plies'] != 1024 or any(c['status'] != 'complete' for c in cases)
        incomplete = False
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(dict(summary=summary, cases=cases), stream, indent=2)
    print(json.dumps(summary))
    # Keep an incorrect acceptance (1) distinct from incomplete coverage
    # of deliberately difficult, below-typical-resolution input (2).
    if failed:
        raise SystemExit(1)
    if incomplete:
        raise SystemExit(2)


if __name__ == '__main__':
    main()

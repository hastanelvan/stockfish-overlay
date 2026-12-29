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


MARK_OFFSETS = ((0, 0), (-0.16, -0.12), (0.15, 0.14), (0, -0.19))
MARK_COLORS = ((0, 0, 0), (255, 255, 255), (36, 39, 47))


def draw_patch(image, square, flipped, offset, radius, rgb):
    col, row = chess.square_file(square), 7 - chess.square_rank(square)
    if flipped:
        col, row = 7 - col, 7 - row
    pitch = image.shape[0] / 8
    dx, dy = offset
    x = round((col + 0.5 + dx) * pitch - 0.5)
    y = round((row + 0.5 + dy) * pitch - 0.5)
    frame = image.copy()
    r = round(radius * pitch)
    cv2.circle(frame, (x, y), r, rgb, -1, cv2.LINE_AA)
    return frame, dict(center=[x, y], radius=r, rgb=rgb, opacity=1.0)


def patches(image, square, flipped, *, expanded=False):
    colors = (*MARK_COLORS, (0, 175, 0) if expanded else (233, 100, 80))
    for offset, radius, rgb in product(MARK_OFFSETS, (0.16, 0.255), colors):
        frame, details = draw_patch(image, square, flipped, offset, radius, rgb)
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


def redraw_status(before, board, start, image, flip, rotated, *, covered=False):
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
    original = view.board.fen(en_passant='fen')
    if original.split()[:4] != before.fen(en_passant='fen').split()[:4] or view.turn_assumed or view.ep_options:
        return 'wrong start'
    view.set_orientation(flip, automatic=True)
    if not covered:
        try:
            single = BoardTracker(image, rotated, turn=board.turn, trust_highlights=False, remember_theme=False)
        except CalibrationError:
            return 'unclear next'
        if single.board.board_fen() != board.board_fen():
            return 'wrong next'
    if (
        view.observe(image)
        or view.board.move_stack
        or view.last_position_matches
        or view.black_bottom != flip
        or view.board.fen(en_passant='fen') != original
    ):
        return 'premature'
    result = view.observe(image)
    if not view.board.move_stack and not view.last_position_matches and not (result and result.moves):
        if view.board.fen(en_passant='fen') != original or view.black_bottom != flip:
            return 'wrong transition'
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
    return 'missed patch' if covered else 'ok'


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


# The initial two groups reproduce the development and comparison trials.
# Freeze a separate set of games before measuring small per-channel shifts.
EXPOSURE_GROUPS = (
    ('uniform', 620497, (5669, 9971, 34741, 97171), (601, 29989, 69841, 99767)),
    ('paired', 152906, (1601, 7919, 52201, 71263), (1559, 37259, 202901, 360019)),
    ('channels', 423817, (1009, 36877, 67447, 82787), (8867, 34487, 53641, 104729)),
)


def exposure_scene(chooser):
    height = chooser.randint(370, 735)
    width = height + chooser.randrange(33, 86)
    scale = chooser.choice((1, 1.25, 1.5, 1.75, 2))
    return width, height, 21, 8, scale, 'png'


def exposure_game(view, group, renderer, seed, chooser):
    for ply, board in positions(seed, 48):
        prior = board.copy()
        move = prior.pop()
        flip = bool(chooser.getrandbits(1))
        rotated = not flip if ply % 4 else flip
        shift = chooser.choice((-10, -8, -6, -5, -4, -2, -1, 1, 2, 4, 5, 6, 8, 10))
        if renderer == 'tiles':
            style = chooser.choice(('slate', 'walnut') if group == 'uniform' else ('slate', 'walnut', 'sage'))
            first = chooser.choice((320, 480, 520))
            second = chooser.choice((196, 213, 244, 260, 300, 360))
            start = draw(prior, flip, first, style)
            image = draw(board, rotated, second, style)
        else:
            style = renderer
            first, second = exposure_scene(chooser), exposure_scene(chooser)
            start = board_crop(view, prior, flip, first)
            image = board_crop(view, board, rotated, second)

        # Cover a stationary piece. The held square cannot depend on what
        # the tracker accepted. Vary the offset, ink and direction of clipping.
        unchanged = [s for s in chess.SQUARES if board.piece_at(s) and board.piece_at(s) == prior.piece_at(s)]
        square = chooser.choice(unchanged)
        # Four offsets x three colours at 0.16 cell radius and 45% opacity.
        offset, ink = chooser.choice(tuple(product(MARK_OFFSETS, MARK_COLORS)))
        mark, details = draw_patch(image, square, rotated, offset, 0.16, ink)
        patch = cv2.addWeighted(image, 0.55, mark, 0.45, 0)
        details['opacity'] = 0.45
        initial = 0 if group == 'uniform' else (-shift, -shift // 2, 0)[ply % 3]
        rgb = [initial + shift] * 3
        if group == 'channels':
            rgb[chooser.randrange(3)] += chooser.choice((-2, 2))
        old = cv2.add(start, (initial, initial, initial, 0))
        clean = cv2.add(image, (*rgb, 0))
        covered = cv2.add(patch, (*rgb, 0))
        digest = hashlib.sha256()
        for frame in (old, clean, covered):
            digest.update(frame.tobytes())

        yield dict(
            group=group,
            seed=seed,
            ply=ply,
            move=move.uci(),
            style=style,
            first=first,
            second=second,
            views=[flip, rotated],
            sides=[len(old), len(clean)],
            origin=initial,
            rgb=rgb,
            square=chess.square_name(square),
            piece=board.piece_at(square).symbol(),
            patch=details,
            input_sha256=digest.hexdigest(),
            clean=redraw_status(prior, board, old, clean, flip, rotated),
            covered=redraw_status(prior, board, old, covered, flip, rotated, covered=True),
        )


def exposure_cases():
    view = BoardView(Options())
    try:
        for group, rng, tiles, study in EXPOSURE_GROUPS:
            for renderer, games in (('tiles', tiles), ('study', study)):
                chooser = random.Random(rng)
                for seed in games:
                    yield from exposure_game(view, group, renderer, seed, chooser)
    finally:
        view.close()


# Use different games from the exposure and ordinary redraw trials. The
# covered square and palette are chosen before any image is classified.
PALETTE_GAMES = {
    'highlight': (29119, 57527),
    'theme': (71447, 92681),
    'theme-resize': (131071, 15485863),
}


def palette_cases():
    themes = tuple(PALETTES)
    for group, seeds in PALETTE_GAMES.items():
        for seed in seeds:
            for ply, board in positions(seed, 48):
                old = board.copy()
                move = old.pop()
                # When the preceding destination is still occupied, cover
                # that glyph as the last-move highlight disappears.
                square = old.peek().to_square if old.move_stack else None
                if square is None or old.piece_at(square) != board.piece_at(square):
                    square = next(
                        s for s in chess.SQUARES if old.piece_at(s) and old.piece_at(s) == board.piece_at(s)
                    )
                piece = board.piece_at(square)
                index = (ply + seed) % len(themes)
                start_theme = 'marked' if group == 'highlight' else themes[index - 1]
                end_theme = themes[index]
                side = (347, 415, 578, 640)[ply % 4] if group == 'theme-resize' else 480
                flip, view = bool(ply % 2), bool((ply // 2) % 2)
                start = draw(old, flip, 480, start_theme)
                clean = draw(board, view, side, end_theme)
                offset = MARK_OFFSETS[(ply // 4) % len(MARK_OFFSETS)]
                color = 235 if piece.color else 30
                over, brush = draw_patch(clean, square, view, offset, 0.16, (color, color, color))
                covered = cv2.addWeighted(clean, 0.5, over, 0.5, 0)
                brush['opacity'] = 0.5
                fingerprint = hashlib.sha256()
                for frame in (start, clean, covered):
                    fingerprint.update(frame.tobytes())
                yield dict(
                    group=group,
                    seed=seed,
                    ply=ply,
                    move=move.uci(),
                    views=[flip, view],
                    themes=[start_theme, end_theme],
                    sides=[480, side],
                    square=chess.square_name(square),
                    piece=piece.symbol(),
                    patch=brush,
                    input_sha256=fingerprint.hexdigest(),
                    clean=redraw_status(old, board, start, clean, flip, view),
                    covered=redraw_status(old, board, start, covered, flip, view, covered=True),
                )


# Independent of the circles and games used to design the matching-piece
# check. Record the expected games separately from the drawing stream.
OBLIQUE_GAMES = {
    'static': (701623, 811359, 815603, 510548),
    'tile': (282195, 629736, 782179, 456026),
    'study': (185897, 210574, 438401, 720646),
}


def oblique_patch(image, square, flipped, kind, rng):
    col, row = chess.square_file(square), 7 - chess.square_rank(square)
    if flipped:
        col, row = 7 - col, 7 - row
    pitch = len(image) / 8
    center = [round(pitch * (n + 0.5 + rng.uniform(-0.12, 0.12)) - 0.5) for n in (col, row)]
    angle = rng.choice((23, 44, 67, -31, -59))
    width, height = round(pitch * 0.47), round(pitch * 0.15)
    color = rng.choice(((17, 17, 17), (239, 239, 239), (105, 105, 105), (41, 89, 191)))
    opacity = rng.choice((0.35, 0.55, 0.8))
    brush = image.copy()
    if kind == 'ellipse':
        cv2.ellipse(brush, center, (width // 2, height), angle, 0, 360, color, -1, cv2.LINE_AA)
    else:
        points = cv2.boxPoints((center, (width, height), angle)).round().astype('int32')
        cv2.fillConvexPoly(brush, points, color, cv2.LINE_AA)
    overlay = cv2.addWeighted(image, 1 - opacity, brush, opacity, 0)
    if cv2.norm(image, overlay, cv2.NORM_INF) == 0:
        raise ValueError('Overlay left all pixels unchanged.')
    return overlay, dict(kind=kind, rgb=color, alpha=opacity, angle=angle, center=center, size=(width, height))


def oblique_cases():
    rng = random.Random(5422026)

    def tile():
        return rng.choice((280, 320, 347, 413, 480, 540, 621)), rng.choice(tuple(PALETTES))

    view = BoardView(Options())
    try:
        for group in ('static', 'tile', 'study'):
            for _ in range(4):
                seed = rng.randrange(10000, 999999)
                for ply, board in positions(seed, 24):
                    before = board.copy()
                    move = before.pop()
                    flip = bool(rng.getrandbits(1))
                    rotated = flip if group == 'static' else bool(rng.getrandbits(1))
                    if group == 'study':
                        first, second = exposure_scene(rng), exposure_scene(rng)
                        start = board_crop(view, before, flip, first)
                        clean = board_crop(view, board, rotated, second)
                    else:
                        first = tile()
                        second = first if group == 'static' else tile()
                        start = draw(before, flip, *first)
                        clean = draw(board, rotated, *second)
                    square = rng.choice(
                        [
                            s
                            for s in chess.SQUARES
                            if board.piece_at(s) and board.piece_at(s) == before.piece_at(s)
                        ]
                    )
                    kind = 'ellipse' if ply % 2 else 'stripe'
                    covered, patch = oblique_patch(clean, square, rotated, kind, rng)
                    digest = hashlib.sha256()
                    for image in (start, clean, covered):
                        digest.update(image.tobytes())
                    yield dict(
                        group=group,
                        seed=seed,
                        ply=ply,
                        first=first,
                        second=second,
                        views=[flip, rotated],
                        move=move.uci(),
                        square=chess.square_name(square),
                        piece=board.piece_at(square).symbol(),
                        patch=patch,
                        input_sha256=digest.hexdigest(),
                        clean=redraw_status(before, board, start, clean, flip, rotated),
                        covered=redraw_status(before, board, start, covered, flip, rotated, covered=True),
                    )
    finally:
        view.close()


def oblique_result(cases):
    summary, failed, incomplete = paired_result(cases, OBLIQUE_GAMES, plies=24)
    if len({r['input_sha256'] for r in cases}) != len(cases) or any(
        r['patch']['kind'] != ('ellipse' if r['ply'] % 2 else 'stripe') for r in cases
    ):
        failed = True
    return summary, failed, incomplete


def exposure_result(cases):
    return paired_result(cases, {group: (*tiles, *study) for group, _, tiles, study in EXPOSURE_GROUPS})


def paired_result(cases, games, *, plies=48):
    summary = {}
    failed = {c['group'] for c in cases} != set(games)
    incomplete = False
    for group, seeds in games.items():
        rows = [c for c in cases if c['group'] == group]
        clean = Counter(c['clean'] for c in rows)
        covered = Counter(c['covered'] for c in rows)
        # A refusal of both frames is a safety stop. Only a successful
        # clean control lets us attribute the suspension to the patch.
        paired = Counter(c['covered'] for c in rows if c['clean'] == 'ok')
        summary[group] = dict(clean=clean, covered=covered, covered_when_clean_ok=paired)
        expected = {(seed, ply) for seed in seeds for ply in range(1, plies + 1)}
        if (
            len(rows) != len(expected)
            or {(r['seed'], r['ply']) for r in rows} != expected
            or set(clean) - {'ok', 'unclear start', 'unclear next', 'suspended'}
            or set(covered) - {'suspended', 'missed patch', 'unclear start'}
            or any((c['clean'] == 'unclear start') != (c['covered'] == 'unclear start') for c in rows)
        ):
            failed = True
        if clean['ok'] != len(rows) or covered['suspended'] != len(rows):
            incomplete = True
    return summary, failed, incomplete


def pawn_routes(white, file):
    """Two legal recordings can have the same pieces but opposite turns."""
    base = chess.Board()
    if not white:
        base.push_san('Nf3')
    one, two, reply = ('3', '4', 'Nf6') if white else ('6', '5', 'Nc3')
    direct = base.copy()
    direct.push_san(file + two)
    lifted = base.copy()
    lifted.remove_piece_at(direct.peek().from_square)
    short = direct.copy()
    short.push_san(reply)
    first = base.copy()
    first.push_san(file + one)
    second = first.copy()
    second.push_san(reply)
    long = second.copy()
    long.push_san(file + two)
    if short.board_fen() != long.board_fen() or short.turn == long.turn:
        raise RuntimeError('Invalid paired recording fixture.')
    return base, short, long, dict(direct=direct, lifted=lifted, first=first, second=second)


def sequence_cases():
    """Give each tracker one glimpse, a gap, then identical final pixels twice."""
    for white, file, flipped, trusted in product(chess.COLORS, chess.FILE_NAMES, (False, True), (False, True)):
        base, short, long, glimpses = pawn_routes(white, file)
        opening = render_svg(chess.Board(), flipped=not flipped)
        prior = render_svg(base, flipped=not flipped) if base.move_stack else None
        final = render_svg(short, flipped=flipped)
        for kind, middle in glimpses.items():
            conflict = kind in ('first', 'second')
            expected = long if conflict else short
            mark = middle.peek() if trusted and kind != 'lifted' else None
            image = render_svg(middle, flipped=chess.FILE_NAMES.index(file) % 2 == 0, lastmove=mark)
            sequence = hashlib.sha256()
            tracker = BoardTracker(opening, None, trust_highlights=trusted, remember_theme=False)
            sequence.update(opening.tobytes())
            if prior is not None:
                sequence.update(prior.tobytes() * 2)
                if tracker.observe(prior) or not tracker.observe(prior):
                    raise RuntimeError('Missing or premature setup vote.')
            if tracker.board.move_stack != base.move_stack or tracker.board.fen() != base.fen():
                raise RuntimeError('Wrong verified starting position.')
            sequence.update(image.tobytes())
            sequence.update(final.tobytes() * 2)
            glimpse = tracker.observe(image)
            tracker.interrupt()
            first = tracker.observe(final)
            early = bool(
                glimpse or first or tracker.last_position_matches or tracker.board.move_stack != base.move_stack
            )
            second = tracker.observe(final)
            seen = tracker.board
            if early:
                status = 'premature'
            elif conflict:
                stopped = (
                    second
                    and second.needs_confirmation
                    and not second.moves
                    and not tracker.last_position_matches
                    and tracker.black_bottom == (not flipped)
                    and seen.fen() == base.fen()
                    and seen.move_stack == base.move_stack
                )
                status = 'suspended' if stopped else 'missed conflict'
            else:
                correct = (
                    second
                    and not second.needs_confirmation
                    and second.moves == [move.uci() for move in short.move_stack[-2:]]
                    and tracker.last_position_matches
                    and tracker.black_bottom == flipped
                    and seen.fen() == short.fen()
                    and seen.move_stack == short.move_stack
                )
                status = 'confirmed' if correct else 'missed control'
            yield dict(
                kind=kind,
                white=white,
                file=file,
                flipped=flipped,
                trusted=trusted,
                input_sha256=sequence.hexdigest(),
                final_sha256=hashlib.sha256(final.tobytes()).hexdigest(),
                expected=expected.fen(),
                visible=tracker.last_position_matches,
                retained=seen.fen(),
                moves=second.moves if second else [],
                status=status,
            )


def sequence_result(cases):
    keys = {(c['kind'], c['white'], c['file'], c['flipped'], c['trusted']) for c in cases}
    expected = set(
        product(
            ('direct', 'lifted', 'first', 'second'),
            chess.COLORS,
            chess.FILE_NAMES,
            (False, True),
            (False, True),
        )
    )
    counts = Counter(c['status'] for c in cases)
    valid = all(
        c['status'] == ('confirmed' if c['kind'] in ('direct', 'lifted') else 'suspended') for c in cases
    )
    return counts, not (valid and keys == expected and len(cases) == len(expected)), False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        '--compact', action='store_true', help='Measure individual compact frames and obstructions'
    )
    modes.add_argument('--interruptions', action='store_true', help='Probe small marks and tracker suspension')
    modes.add_argument('--exposure', action='store_true', help='Combine brightness, rotation, resize and marks')
    modes.add_argument('--palette', action='store_true', help='Test changes of square colors and highlights')
    modes.add_argument(
        '--oblique', action='store_true', help='Pair clear moves with angled stripes and ellipses'
    )
    modes.add_argument(
        '--sequences', action='store_true', help='Test interrupted records with identical final pixels'
    )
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
    if args.sequences:
        cases = list(sequence_cases())
        summary, failed, incomplete = sequence_result(cases)
    elif args.exposure:
        cases = list(exposure_cases())
        summary, failed, incomplete = exposure_result(cases)
    elif args.palette:
        cases = list(palette_cases())
        summary, failed, incomplete = paired_result(cases, PALETTE_GAMES)
    elif args.oblique:
        cases = list(oblique_cases())
        summary, failed, incomplete = oblique_result(cases)
    elif args.redraw:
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

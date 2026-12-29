"""Measure score label geometry on synthetic lines and the included Italian game."""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import os
import random
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

import chess.pgn
from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import QApplication

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import board_layout
from analysis import Evaluation, Line, Snapshot
from board_layout import Layout
from board_view import font
from desktop import prepare_fonts
from preferences import Options

GAME = Path(__file__).resolve().parents[1] / 'examples' / 'italian-game.pgn'
SEED = 411
GAME_SEED = 26122026
SIZES = (10, 13, 20)
PITCHES = (26, 30, 42, 52, 73)
WIDE_PITCHES = (26, 27, 28, 30, 34, 38, 42, 52, 73)


def positions():
    yield chess.Board('7k/2PPP3/8/8/8/8/8/4K3 w - - 0 1'), ('d7d8q', 'd7d8r', 'd7d8b')
    yield chess.Board('7k/1PPPPP2/8/1RBQ1N2/8/8/8/4K3 w - - 0 1'), ('d5e5', 'd7d8b', 'b7b8q')
    yield chess.Board(), ('d2d3', 'b2b4', 'd2d4')
    rng = random.Random(SEED)
    with GAME.open(encoding='utf-8') as source:
        while game := chess.pgn.read_game(source):
            if game.errors:
                raise ValueError('The example must parse without errors.')
            board = game.board()
            for move in game.mainline_moves():
                board.push(move)
                choices = sorted(m.uci() for m in board.legal_moves)
                if len(choices) >= 3:
                    yield board.copy(), rng.sample(choices, 3)


def shaft_fraction(box, start, tip):
    """Fraction of the arrow centerline strictly inside the score rectangle."""
    if start == tip:
        return 0.0
    first, last = 0.0, 1.0
    # Clip the parameter interval along each axis. A tangent does not
    # cross the interior, and diagonal and reversed paths need no samples.
    for a, b, low, high in (
        (start.x(), tip.x(), box.left(), box.right()),
        (start.y(), tip.y(), box.top(), box.bottom()),
    ):
        if a == b:
            if not low < a < high:
                return 0.0
            continue
        enter, leave = sorted(((low - a) / (b - a), (high - a) / (b - a)))
        first, last = max(first, enter), min(last, leave)
    return max(0.0, last - first)


def tip_distance(box, tip):
    """Euclidean distance from the tip to the closest point on the label."""
    return math.hypot(
        max(0, box.left() - tip.x(), tip.x() - box.right()),
        max(0, box.top() - tip.y(), tip.y() - box.bottom()),
    )


def measure(board, moves, size, pitch, flipped, wide):
    # Use illustrative scores to keep text width stable and avoid launching an engine.
    rows = []
    scores = (140, 110, 30) if board.turn else (-140, -110, 0)
    if wide:
        scores = (12345, 9876, -30000) if board.turn else (-30000, -9876, 12345)
    for uci, score in zip(moves, scores, strict=True):
        san = board.san(board.parse_uci(uci))
        rows.append(Line(uci, san, Evaluation(cp=score), (san,), 14))
    snapshot = Snapshot(board.fen(), tuple(rows), rows[0])
    options = Options(bar_visible=False, indicator_width=18 if size == 20 else 9, label_size=size)
    geometry = Layout.fit(8 * pitch + 26, 8 * pitch + 28, options, flipped)
    metrics = QFontMetricsF(font(size))
    before = time.perf_counter()
    labels = geometry.markers(snapshot, options, metrics, board.piece_map())
    elapsed = (time.perf_counter() - before) * 1000
    # This central rectangle approximates piece artwork independently of the layout cost.
    inset = 0.14 * pitch
    zones = [geometry.cell(q).adjusted(inset, inset, -inset, -inset) for q in board.piece_map()]
    kings = [geometry.cell(q).adjusted(inset, inset, -inset, -inset) for q in chess.scan_forward(board.kings)]
    touched = centers = far = cut = endpoints = overlaps = 0
    own_crossings = other_crossings = half_other = nearer_other = 0
    king_contacts = 0
    area = 0.0
    for index, marker in enumerate(labels):
        box = marker.label
        text_fits = box.width() - box.height() - 7 >= metrics.horizontalAdvance(marker.text)
        cut += not text_fits or not geometry.board.contains(box)
        margin = 2 * pitch
        far += not box.adjusted(-margin, -margin, margin, margin).contains(marker.tip)
        centers += any(box.contains(zone.center()) for zone in zones)
        touched += any(box.intersects(zone) for zone in zones)
        king_contacts += any(box.intersects(zone) for zone in kings)
        for zone in zones:
            intersection = zone.intersected(box)
            if not intersection.isEmpty():
                area += intersection.width() * intersection.height() / pitch**2
        endpoints += sum(box.contains(other.tip) or box.contains(other.start) for other in labels)
        overlaps += sum(box.intersects(other.label) for other in labels[index + 1 :])
        own = tip_distance(box, marker.tip)
        nearest = min(tip_distance(box, other.tip) for other in labels)
        nearer_other += own - nearest > 0.5 * pitch
        for other in labels:
            fraction = shaft_fraction(box, other.start, other.tip)
            if other is marker:
                own_crossings += fraction > 0
            else:
                other_crossings += fraction > 0
                half_other += fraction >= 0.5
    return dict(
        fen=board.fen(),
        moves=moves,
        size=size,
        pitch=pitch,
        flipped=flipped,
        ms=round(elapsed, 5),
        labels=len(labels),
        lost=abs(len(rows) - len(labels)),
        touched=touched,
        centers=centers,
        king_contacts=king_contacts,
        own_crossings=own_crossings,
        other_crossings=other_crossings,
        half_other=half_other,
        nearer_other=nearer_other,
        area=round(area, 4),
        far=far,
        endpoints=endpoints,
        overlaps=overlaps,
        cut=cut,
    )


def random_positions():
    """Exercise other legal games, concentrating some choices on one origin."""
    rng = random.Random(GAME_SEED)
    board = chess.Board()
    for i in range(3600):
        legal = list(board.legal_moves)
        if len(legal) < 3 or board.is_game_over() or board.ply() > 115:
            board = chess.Board()
            legal = list(board.legal_moves)
        choices = [move for move in legal if move.promotion]
        if len(choices) < 3:
            choices = legal
            if i % 4 == 0:
                origin, count = Counter(m.from_square for m in legal).most_common(1)[0]
                if count >= 3:
                    choices = [move for move in legal if move.from_square == origin]
        moves = rng.sample([m.uci() for m in choices], 3)
        size = rng.choice([20, rng.randint(10, 20), 13])
        pitch = rng.choice([rng.randrange(26, 39), rng.randrange(36, 76)])
        yield measure(board, moves, size, pitch, bool(i % 2), bool((i // 2) % 2))
        board.push(rng.choice(legal))


def totals(rows):
    fields = (
        'labels',
        'lost',
        'touched',
        'centers',
        'king_contacts',
        'own_crossings',
        'other_crossings',
        'half_other',
        'nearer_other',
        'area',
        'far',
        'endpoints',
        'overlaps',
        'cut',
    )
    timings = sorted(row['ms'] for row in rows)
    return dict(
        cases=len(rows),
        **{name: round(sum(row[name] for row in rows), 3) for name in fields},
        median_ms=round(statistics.median(timings), 4),
        p95_ms=timings[int(len(rows) * 0.95)],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--wide', action='store_true', help='Stress long scores and small squares.')
    mode.add_argument('--randomized', action='store_true', help='Use a seeded sample of legal games.')
    args = parser.parse_args()
    pitches = WIDE_PITCHES if args.wide else PITCHES
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    app = QApplication([])
    if app.platformName() != 'offscreen':
        raise RuntimeError('Offscreen renderer required.')
    prepare_fonts()
    cases = (
        list(random_positions())
        if args.randomized
        else [
            measure(board, moves, size, pitch, flipped, args.wide)
            for board, moves in positions()
            for size, pitch, flipped in itertools.product(SIZES, pitches, (False, True))
        ]
    )
    summary = totals(cases)
    report = dict(
        seed=GAME_SEED if args.randomized else SEED,
        randomized=args.randomized,
        wide=None if args.randomized else args.wide,
        layout_sha256=hashlib.sha256(Path(board_layout.__file__).read_bytes()).hexdigest(),
        game_sha256=None if args.randomized else hashlib.sha256(GAME.read_bytes()).hexdigest(),
        summary=summary,
        by_size={
            n: totals([row for row in cases if row['size'] == n])
            for n in sorted({row['size'] for row in cases})
        },
        by_pitch={
            n: totals([row for row in cases if row['pitch'] == n])
            for n in sorted({row['pitch'] for row in cases})
        },
    )
    with args.output.open('x', encoding='utf-8') as output:
        json.dump(dict(**report, cases=cases), output, ensure_ascii=False)
    print(json.dumps(summary))
    if any(summary[key] for key in ('lost', 'endpoints', 'cut', 'overlaps', 'king_contacts')):
        raise SystemExit('A label was missing, clipped, covering a king or obstructing another indicator.')


if __name__ == '__main__':
    main()

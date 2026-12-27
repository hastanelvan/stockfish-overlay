"""Check how automatic practice consumes locator crops between timer ticks.

The source, clock, engine delivery and screen geometry are synthetic. Never
capture a desktop or launch an engine. No GUI event loop is required.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from contextlib import ExitStack, contextmanager
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import chess
from PySide6.QtCore import QRect, QSettings
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from auto_app import AutoWindow
from board_locator import BoardRegion, configure_vision
from engine import Analyzer
from recognition import State
from study_files import open_study
from tools.recording_matrix import pawn_routes, render_svg

DIMENSIONS = (chess.COLORS, chess.FILE_NAMES, (False, True), (False, True), ('periodic', 'moved'))
CONTROLS = ('direct', 'lifted')
CONFLICTS = ('first', 'second')


class RecordedWindow(AutoWindow):
    def begin_detection(self):
        # The test supplies both the region proposals and the follow-up crop.
        pass

    def _capture(self, whole=False):
        raise RuntimeError('Desktop access is forbidden.')

    def _screenshot(self):
        self.digest.update(self.frame)
        self.captures += 1
        return self.frame

    def locate(self, image, x, *, twice=False):
        self.frame = image
        region = BoardRegion(x, 0, 480)
        before = self.captures
        for _ in range(2 if twice else 1):
            self.detection_done(region, self.locator_generation)
        if self.captures != before + 1:
            raise RuntimeError('Expected one fresh crop after the locator agreed.')

    def timer_read(self, image):
        self.frame = image
        before = self.captures
        self.tick()
        if self.captures != before + 1:
            raise RuntimeError('Unexpected capture count during tracking.')


def check_record(window, requests, setup, glimpse, final, *, base, short, long, trusted, flipped, mode, kind):
    window.stop_tracking()
    window.trust_highlights.setChecked(trusted)
    window.digest = hashlib.sha256()
    window.captures = 0
    window.start_tracking()
    window.timer.stop()
    window.locate(setup[0], 0, twice=True)
    for frame in setup:
        window.timer_read(frame)
        window.timer_read(frame)
    if not window.last_capture_ok or window.worker.position.fen() != base.fen():
        raise RuntimeError('Failed to establish the verified initial position.')
    before = window.history.text
    requests.clear()
    move = next(iter(base.legal_moves))
    answer = [dict(uci=move.uci(), san=base.san(move), score='+0.4')]
    prior_worker = window.worker
    prior_worker.variations.emit(answer)
    if window.overlay.moves != [move.uci()]:
        raise RuntimeError('No active suggestion to test invalidation.')
    moved = mode == 'moved'
    window.locate(glimpse, 64 if moved else 0, twice=moved)
    prior_worker.variations.emit(answer)
    stale = bool(window.last_capture_ok or window.overlay.moves or '+0.4' in window.status.text())
    window.suspend_tracking()
    window.locate(final, 96, twice=True)
    window.timer_read(final)
    early = bool(requests or window.last_capture_ok or window.tracker.board.move_stack != base.move_stack)
    window.timer_read(final)
    window.timer_read(final)
    held = kind in CONFLICTS
    actual = window.tracker.board
    expected = base if held else short
    saved = window.history.path
    history = saved.read_text(encoding='utf8').strip() if saved else ''
    correct = (
        actual.fen(en_passant='fen') == expected.fen(en_passant='fen')
        and actual.move_stack == expected.move_stack
        and window.state == (State.CONFIRM if held else State.READY)
        and window.last_capture_ok == (not held)
        and window.tracker.black_bottom == (not flipped if held else flipped)
        and requests == ([] if held else [short.fen()])
        and window.history.text == history == (before if held else short.root().variation_san(short.move_stack))
        and not window.overlay.moves
    )
    return dict(
        kind=kind,
        input_sha256=window.digest.hexdigest(),
        captures=window.captures,
        stale=stale,
        premature=early,
        expected_source=(long if held else short).fen(),
        retained=actual.fen(),
        state=window.state.name,
        history=history,
        requests=requests.copy(),
        correct_final=correct,
    )


@contextmanager
def recording(home):
    requests = []
    geometry = QRect(0, 0, 1280, 800)
    settings = QSettings(str(home / 'practice.ini'), QSettings.Format.IniFormat)
    with ExitStack() as stack:
        stack.enter_context(patch('auto_app.time', SimpleNamespace(monotonic=lambda: 1000.0)))
        stack.enter_context(patch('auto_app.QSettings', return_value=settings))
        stack.enter_context(
            patch.object(Analyzer, 'start', lambda worker: requests.append(worker.position.fen()))
        )
        window = RecordedWindow()
        stack.callback(window.close)
        stack.enter_context(patch.object(window.overlay, 'show', lambda: None))
        window.profile_path = home / 'reference.npz'
        window.engine.setText(str(Path(__file__).resolve()))
        window.only_bottom.setChecked(False)
        window.auto_orientation.setChecked(True)
        window.selected_display = SimpleNamespace(geometry=lambda: geometry, devicePixelRatio=lambda: 1.0)
        window.detect_geometry = (geometry, geometry.width(), geometry.height(), 1.0)
        yield window, requests


def cases(home):
    with recording(home) as (window, requests):
        for white, file, flipped, trusted, mode in product(*DIMENSIONS):
            base, short, long, views = pawn_routes(white, file)
            setup = [render_svg(chess.Board(), flipped=not flipped)]
            if base.move_stack:
                setup.append(render_svg(base, flipped=not flipped))
            final = render_svg(short, flipped=flipped)
            for kind, board in views.items():
                mark = board.peek() if trusted and kind != 'lifted' else None
                image = render_svg(board, flipped=chess.FILE_NAMES.index(file) % 2 == 0, lastmove=mark)
                data = check_record(
                    window,
                    requests,
                    setup,
                    image,
                    final,
                    base=base,
                    short=short,
                    long=long,
                    trusted=trusted,
                    flipped=flipped,
                    mode=mode,
                    kind=kind,
                )
                yield dict(white=white, file=file, flipped=flipped, trusted=trusted, mode=mode, **data)


def evaluate(rows):
    keys = {(c['white'], c['file'], c['flipped'], c['trusted'], c['mode'], c['kind']) for c in rows}
    expected = set(product(*DIMENSIONS, CONTROLS + CONFLICTS))
    if keys != expected or len(rows) != len(expected):
        raise ValueError('Missing, duplicated or unknown practice inputs.')
    counts = Counter()
    for row in rows:
        if row['stale']:
            counts['stale'] += 1
        if row['premature']:
            counts['premature'] += 1
        if row['correct_final']:
            counts['suspended' if row['kind'] in CONFLICTS else 'confirmed'] += 1
        else:
            counts['incorrect_final'] += 1
    return dict(counts), bool(counts['stale'] or counts['premature'] or counts['incorrect_final'])


# Both kings have a clear path in both directions after Qd7. The extra
# h3 gives Black the move without attacking a castling square.
DEVELOPMENT = 'e4 e5 Nf3 Nc6 Bc4 Bc5 d3 d6 Nc3 Nf6 Be3 Be6 Qd2 Qd7 h3'.split()
CASTLES = {'K': 'e1g1', 'Q': 'e1c1', 'k': 'e8g8', 'q': 'e8c8'}
RIGHTS = tuple(''.join(c for i, c in enumerate(CASTLES) if mask & (1 << i)) or '-' for mask in range(16))


def rook_route(rights):
    """Interleave legal rook returns with knight detours. Every route ends at home."""
    if rights not in RIGHTS:
        raise ValueError('Unexpected castling rights.')
    board = chess.Board()
    black_ranks = str.maketrans('13', '86')
    for side, free, close, keep, lose in (
        ('K', 'Nf3', 'Ng1', ('Nc3', 'Nb1'), ('Rg1', 'Rh1')),
        ('Q', 'Nc3', 'Nb1', ('Nf3', 'Ng1'), ('Rb1', 'Ra1')),
    ):
        for white, black in zip(
            (free, *(keep if side in rights else lose), close),
            (free, *(keep if side.lower() in rights else lose), close),
            strict=True,
        ):
            board.push_san(white)
            board.push_san(black.translate(black_ranks))
    if board.board_fen() != chess.STARTING_BOARD_FEN or board.castling_xfen() != rights or board.is_game_over():
        raise RuntimeError('Invalid recorded opening.')
    return board


def castle_moves(board):
    return sorted(move.uci() for move in board.generate_castling_moves())


def expected_castles(rights, white):
    return sorted(move for c, move in CASTLES.items() if c.isupper() == white and c in rights)


def record_rights(window, requests, rights, flipped, cold):
    """Require an explicit correction and inspect the saved game on both turns."""
    source = rook_route(rights)
    window.stop_tracking()
    requests.clear()
    window.trust_highlights.setChecked(cold)
    window.digest = hashlib.sha256()
    window.captures = 0
    window.start_tracking()
    window.timer.stop()

    def feed(board):
        image = render_svg(board, flipped=flipped)
        for _ in range(2):
            if window.correction_blocked:
                # A blocked correction must not gather more input or
                # autonomously resubmit the previous answer.
                before = window.captures
                window.frame = image
                window.tick()
                if window.captures != before:
                    raise RuntimeError('A blocked read consumed another image.')
            else:
                window.timer_read(image)

    if cold:
        marked = render_svg(source, flipped=flipped, lastmove=source.peek())
        window.locate(marked, 0, twice=True)
    else:
        before = chess.Board()
        window.locate(render_svg(before, flipped=flipped), 0, twice=True)
        feed(before)
        for move in source.move_stack:
            before.push(move)
            feed(before)
            if window.tracker.board.fen() != before.fen() or window.worker.position.fen() != before.fen():
                raise RuntimeError(f'Lost the recorded game at {before.fen()}.')
        requests.clear()
        source.push_san('Nc3')
        window.locate(render_svg(source, flipped=flipped), 0)
        for move in ('Nc6', 'Nb1', 'Nb8'):
            source.push_san(move)
        feed(source)

    def paused():
        return (
            window.state == State.CONFIRM
            and not window.last_capture_ok
            and not requests
            and not window.overlay.moves
        )

    held = paused()
    saved = window.history.text
    window.frame = render_svg(source, flipped=flipped)
    if flipped:
        window.resync_turn.setCurrentIndex(1)
    window.resync_position()
    feed(source)
    held = held and paused() and window.history.text == saved
    requests.clear()
    window.castling.setText(rights)
    window.resync_position()
    feed(source)
    resumed = (
        window.last_capture_ok
        and window.state == State.READY
        and len(requests) == 1
        and window.tracker.black_bottom == flipped
        and window.worker.position.castling_xfen() == rights
    )
    turns = []
    for move in DEVELOPMENT:
        source.push_san(move)
        feed(source)
        if move not in ('Qd7', 'h3'):
            continue
        expected = expected_castles(rights, source.turn)
        if castle_moves(source) != expected:
            raise RuntimeError('The test continuation cannot exercise all rights.')
        reopened = open_study(window.history.path)
        reopened.select(len(reopened.games) - 1)
        reopened.end()
        current = window.tracker.board
        worker = window.worker.position
        positions = (current, worker, reopened.board)
        turns.append(
            dict(
                white=source.turn,
                expected=expected,
                tracker=castle_moves(current),
                search=castle_moves(worker),
                history=castle_moves(reopened.board),
                matches=all(board.fen().split()[:4] == source.fen().split()[:4] for board in positions)
                and window.last_capture_ok
                and window.state == State.READY
                and bool(requests)
                and requests[-1] == worker.fen(),
            )
        )
    return dict(
        rights=rights,
        flipped=flipped,
        cold=cold,
        held=held,
        resumed=resumed,
        captures=window.captures,
        input_sha256=window.digest.hexdigest(),
        turns=turns,
    )


def rights_cases(home):
    with recording(home) as (window, requests):
        for rights, flipped, cold in product(RIGHTS, (False, True), (False, True)):
            yield record_rights(window, requests, rights, flipped, cold)


def rights_result(rows):
    cases = set(product(RIGHTS, (False, True), (False, True)))
    if len(cases) != len(rows) or cases != {(r['rights'], r['flipped'], r['cold']) for r in rows}:
        raise ValueError('Incomplete or duplicated castling coverage.')
    counts = Counter()
    for row in rows:
        if not row['held']:
            counts['premature'] += 1
        if not row['resumed']:
            counts['not_resumed'] += 1
        if [t['white'] for t in row['turns']] != [True, False]:
            raise ValueError('Both sides must be checked.')
        for t in row['turns']:
            expected = expected_castles(row['rights'], t['white'])
            correct = t['matches'] and all(
                t[k] == expected for k in ('expected', 'tracker', 'search', 'history')
            )
            counts['verified' if correct else 'incorrect'] += 1
    return dict(counts), counts['verified'] != 2 * len(cases) or bool(
        counts['premature'] or counts['not_resumed']
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument(
        '--castling', action='store_true', help='Check all 16 rights combinations after rook returns.'
    )
    args = parser.parse_args()
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    app = QApplication([])
    if app.platformName() != 'offscreen':
        raise RuntimeError('Requires headless Qt.')
    configure_vision()
    with args.output.open('x', encoding='utf8') as stream, TemporaryDirectory() as home:
        collect, assess = (rights_cases, rights_result) if args.castling else (cases, evaluate)
        rows = list(collect(Path(home)))
        counts, failed = assess(rows)
        print(json.dumps(dict(summary=counts, cases=rows), indent=2), file=stream)
    print(json.dumps(counts))
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())

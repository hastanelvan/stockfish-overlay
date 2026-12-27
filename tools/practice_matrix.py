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
from contextlib import ExitStack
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


def cases(home):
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    app = QApplication([])
    if app.platformName() != 'offscreen':
        raise RuntimeError('Requires headless Qt.')
    configure_vision()
    with args.output.open('x', encoding='utf8') as stream, TemporaryDirectory() as home:
        rows = list(cases(Path(home)))
        counts, failed = evaluate(rows)
        print(json.dumps(dict(summary=counts, cases=rows), indent=2), file=stream)
    print(json.dumps(counts))
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())

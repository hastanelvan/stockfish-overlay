"""Exercise an isolated automatic window using only generated frames and a verified UCI executable."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tests'))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import chess
import cv2
import numpy as np
import psutil
from PySide6.QtCore import QEventLoop, QSettings, QTimer
from PySide6.QtWidgets import QApplication
from test_tracker import render_svg

from auto_app import AutoWindow
from board_locator import configure_vision
from tools.benchmark import machine, resources
from tools.stability_clock import StabilityClock, engine_child


class SyntheticWindow(AutoWindow):
    def _capture(self, whole=False):
        if whole:
            return self.canvas.copy()
        area = self.overlay.board_area
        return self.canvas[area.y():area.y()+area.height(), area.x():area.x()+area.width()].copy()

    def show_board(self, board, flip, moved=False):
        self.canvas.fill(40)
        if board is not None:
            x, y, size = (30, 70, 400) if moved else (100, 40, 480)
            pixels = render_svg(board, flip)
            self.canvas[y:y+size, x:x+size] = cv2.resize(pixels, (size, size))


def check(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def pump(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def wait_for(condition, label, timeout=15):
    end = time.monotonic() + timeout
    while not condition():
        check(time.monotonic() < end, f'Timed out during {label}')
        pump(30)


def check_position(window, board, flip):
    def ready():
        return (window.last_analyzed_fen == board.fen() and window.last_capture_ok
                and window.tracker is not None and window.tracker.black_bottom == flip
                and window.overlay.isVisible())

    wait_for(ready, board.fen())
    check(window.tracker.board.move_stack == board.move_stack, 'Move stack mismatch')
    check(1 <= len(window.overlay.moves) <= 3, 'Missing candidates')
    for uci in window.overlay.moves:
        check(chess.Move.from_uci(uci) in board.legal_moves, 'Illegal candidate')


def play(window, index):
    flip = bool(index % 2)
    board = chess.Board()
    window.show_board(board, flip)
    window.start_tracking()
    check_position(window, board, flip)
    engine = window.engine_session.engine
    for san in ('e4', 'c5', 'Nf3'):
        board.push_san(san)
        window.show_board(board, flip)
        check_position(window, board, flip)
    history = window.history.text
    check(history == '1. e4 c5 2. Nf3', 'Unexpected history')
    window.show_board(None, flip)
    wait_for(lambda: not window.board_visible, 'obstruction')
    check(not window.overlay.moves and not window.last_analyzed_fen, 'Stale analysis on occlusion')
    window.show_board(board, not flip, moved=True)
    check_position(window, board, not flip)
    check(window.history.text == history, 'History changed on recovery')
    check(window.history.path.read_text(encoding='utf-8').strip() == history, 'Saved history mismatch')
    check(window.engine_session.engine is engine, 'Unexpected replacement engine')
    return engine


def run(args, *, versions=None):
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    configure_vision()
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    check(app.platformName() == 'offscreen', 'Offscreen platform required')
    home = args.output.resolve()
    home.mkdir()
    log = (home / 'measurements.jsonl').open('x', encoding='utf-8', buffering=1)
    start = time.monotonic()
    clock = StabilityClock()
    heartbeat = QTimer()
    heartbeat.timeout.connect(clock.sample)
    heartbeat.start(clock.SAMPLE_MS)

    def record(action, *, observed_child=None, **fields):
        # The count and the resource sample must describe the same observation.
        children = None if observed_child is None else (observed_child,)
        item = dict(action=action, utc=datetime.now(UTC).isoformat(),
                    elapsed=round(time.monotonic() - start, 3), host=resources(observed_children=children),
                    parent_cpu_s=round(time.process_time(), 4), continuity=clock.summary(), **fields)
        if observed_child is not None:
            item['child_pid_matched'] = True
        print(json.dumps(item), file=log, flush=True)

    record('start', environment=machine(versions=versions), commit=args.commit,
           inventory=getattr(args, 'inventory', None),
           seconds=args.seconds, interval=args.interval, opencv_threads=cv2.getNumThreads(),
           engine_sha256=hashlib.sha256(args.engine.read_bytes()).hexdigest())
    errors = []

    def failure(cls, exc, tb):
        errors.append(str(exc))
        sys.__excepthook__(cls, exc, tb)

    sys.excepthook = failure
    settings = QSettings(str(home / 'isolated.ini'), QSettings.Format.IniFormat)
    with patch('auto_app.QSettings', return_value=settings):
        window = SyntheticWindow()
    window.profile_path = home / 'theme.npz'
    window.engine.setText(str(args.engine))
    window.seconds.setValue(.1)
    geometry = window.selected_display.geometry()
    check(min(geometry.width(), geometry.height()) >= 600, 'Expected a 600 px or larger offscreen platform')
    window.canvas = np.empty((geometry.height(), geometry.width(), 3), np.uint8)
    window.show()
    cycles = 0
    try:
        while time.monotonic() - start < args.seconds:
            tick = time.monotonic()
            engine = play(window, cycles)
            # Leave automatic capture and periodic localization running between moves.
            remaining = min(tick + args.interval, start + args.seconds) - time.monotonic()
            if remaining > 0:
                pump(round(remaining * 1000))
            clock.verify()
            check(not errors, f'Unhandled Qt errors {errors!r}')
            check(window.engine_session.engine is engine, 'Engine changed while idle')
            check(window.last_capture_ok and window.overlay.moves, 'Lost verified board')
            child = engine_child(psutil.Process(), engine)
            cpu = child.cpu_times()
            record('active', cycle=cycles + 1, observed_child=child, engine_rss=child.memory_info().rss,
                   engine_cpu_s=cpu.user + cpu.system, engine_threads=child.num_threads())
            window.stop_tracking()
            wait_for(lambda: window.engine_session.engine is None and not window.detect_worker,
                     'engine retirement')
            check(engine.returncode.result(timeout=3) == 0, 'Engine exit error')
            app.processEvents()
            check(not psutil.Process().children(), 'Remaining owned child at stop')
            cycles += 1
            record('stopped', cycle=cycles)
    except BaseException as exc:
        clock.sample()
        record('failed', cycle=cycles + 1, error=str(exc))
        raise
    finally:
        if not window.close():
            wait_for(window.close, 'window shutdown')
        app.processEvents()
        heartbeat.stop()
        clock.sample()
        record('closed', cycles=cycles, errors=errors)
        log.close()
    clock.verify()
    check(not errors, 'Unhandled errors')
    check(not psutil.Process().children(), 'Remaining child at shutdown')
    print(f'Completed {cycles} cycles in {time.monotonic()-start:.3f} s')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--seconds', type=int, required=True)
    parser.add_argument('--interval', type=int, default=60)
    options = parser.parse_args()
    if not options.engine.is_file() or options.output.exists() or min(options.seconds, options.interval) <= 0:
        parser.error('Supply a verified engine, a new directory and positive durations.')
    run(options)

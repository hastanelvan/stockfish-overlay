"""Run with a verified, extracted review build's embedded python.exe only.

The process never opens a native display or reads user preferences. The
optional measurement interpreter path supplies the pinned psutil wheel.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path


def require(value, reason):
    if not value:
        raise RuntimeError(reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--instrument', type=Path, required=True)
    parser.add_argument('--seconds', type=int, required=True)
    parser.add_argument('--interval', type=int, default=120)
    run(parser.parse_args())


def run(args):
    require(0 < args.seconds <= 172800 and 1 <= args.interval <= 1800, 'Invalid timing')
    require(sys.flags.isolated and sys.flags.no_site, 'Run with the private runtime')
    from desktop_start import APP, RUNTIME, initialize

    require(APP.parent == Path(sys.executable).resolve().parent.parent, 'Unexpected application location')
    initialize(True)
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication

    from preferences import Options
    from release_info import VERSION
    from study_app import StudyWindow
    from study_engine import Phase
    from study_files import open_study, save_study

    # Do not add the measurement tooling to the application distribution.
    sys.path.append(str(args.instrument.resolve(strict=True)))
    try:
        import psutil
    finally:
        sys.path.pop()
    require(psutil.__version__ == '7.2.2', 'Use the reviewed psutil measurement wheel')
    # Load only the adjacent test helper. The isolated runtime omits the script directory.
    sys.path.append(str(Path(__file__).resolve().parent))
    try:
        from stability_clock import StabilityClock, engine_child
    finally:
        sys.path.pop()
    parent = psutil.Process()
    home = args.evidence.resolve()
    require(not home.is_relative_to(RUNTIME.parent), 'Keep measurements outside the software')
    home.mkdir()
    output = home / 'measurements.jsonl'

    def pump(seconds):
        event = QEventLoop()
        QTimer.singleShot(max(1, round(seconds * 1000)), event.quit)
        event.exec()

    def wait(test, label):
        deadline = time.monotonic() + 40
        while not test():
            require(time.monotonic() < deadline, f'Timeout waiting for {label}')
            pump(0.025)

    def resources(p):
        cpu = p.cpu_times()
        mem = p.memory_info()
        return dict(
            rss=mem.rss,
            peak=mem.peak_wset,
            private=mem.private,
            handles=p.num_handles(),
            threads=p.num_threads(),
            cpu_s=round(cpu.user + cpu.system, 5),
        )

    def log(phase, *, observed_child=None, **extra):
        children = parent.children() if observed_child is None else (observed_child,)
        row = dict(
            phase=phase,
            utc=datetime.now(UTC).isoformat(),
            elapsed=round(time.monotonic() - start, 3),
            host=resources(parent),
            children=len(children),
            continuity=clock.summary(),
            **extra,
        )
        if observed_child is not None:
            row.update(child_pid_matched=True, engine=resources(observed_child))
        with output.open('a', encoding='utf-8') as file:
            print(json.dumps(row, sort_keys=True), file=file)

    def ready():
        wait(lambda: window.engine.phase in (Phase.READY, Phase.ERROR), 'evaluation')
        require(window.engine.phase == Phase.READY, str(window.engine.error))
        result = window.engine.snapshot
        require(result.fen == window.study.board.fen(), 'Stale position')
        require(result.evaluation and result.evaluation.text == window.ui.value.text(), 'Wrong score')
        require(len(result.lines) == len(window.ui.board.markers) == 3, 'Missing lines')
        for line in result.lines:
            require(window.study.board.parse_uci(line.uci) in window.study.board.legal_moves, 'Invalid line')
        require(not window.grab().isNull(), 'Offscreen rendering failed')
        return result, engine_child(parent, window.engine.session.engine)

    qt = QApplication([])
    require(qt.platformName() == 'offscreen', 'Unexpected Qt platform')
    qt.setQuitOnLastWindowClosed(False)
    qt.setApplicationName('Stockfish Overlay isolated verification')
    Options(depth=9, time_ms=1200, hash_mb=16).save(home / 'study-settings.json')
    study = open_study(APP / 'examples/italian-game.pgn')
    window = StudyWindow(data_dir=home, study=study)
    require(window.binary and window.binary.expected_sha256, 'Missing pinned Stockfish')
    window.show()
    start = time.monotonic()
    clock = StabilityClock()
    heartbeat = QTimer()
    heartbeat.timeout.connect(clock.sample)
    heartbeat.start(clock.SAMPLE_MS)
    cycles = 0
    log(
        'start',
        version=VERSION,
        commit=(APP.parent / 'REVISION').read_text(encoding='ascii').strip(),
        seconds=args.seconds,
        interval=args.interval,
        psutil=psutil.__version__,
        inventory=hashlib.sha256((APP.parent / 'SHA256SUMS').read_bytes()).hexdigest(),
    )
    try:
        while time.monotonic() - start < args.seconds:
            cycles += 1
            scheduled = start + min(args.seconds, cycles * args.interval)
            began = time.monotonic()
            if window.paused:
                window.toggle_analysis()
            window.go_first()
            window.jump(6 + cycles % 5)
            first, _ = ready()
            process = window.engine.session.engine
            window.flip()
            require(window.engine.snapshot is first, 'Flipping started a new analysis')
            window.go_previous()
            require(window.engine.snapshot is None and not window.ui.board.markers, 'Stale markers')
            window.go_next()
            window.go_next()
            latest, engine = ready()
            require(latest.fen != first.fen and window.engine.session.engine is process, 'Session mismatch')
            save_study(window.study, home / 'roundtrip.sfo')
            restored = open_study(home / 'roundtrip.sfo')
            require(
                restored.fen == window.study.fen and restored.flipped == window.study.flipped,
                'Roundtrip mismatch',
            )
            log(
                'ready',
                cycle=cycles,
                observed_child=engine,
                depth=latest.lines[0].depth,
                flipped=restored.flipped,
                elapsed_cycle_s=round(time.monotonic() - began, 4),
            )
            window.toggle_analysis()
            wait(lambda: window.engine.idle and not parent.children(), 'retirement')
            require(
                window.engine.phase == Phase.PAUSED and process.returncode.result(timeout=2) == 0,
                'Engine retirement error',
            )
            require(window.engine.snapshot is None and not window.ui.board.markers, 'Paused with markers')
            log('paused', cycle=cycles)
            while (remaining := scheduled - time.monotonic()) > 0:
                pump(remaining)
            clock.verify()
    except BaseException as error:
        clock.sample()
        log('error', cycle=cycles, error=str(error))
        raise
    finally:
        window.close()
        wait(lambda: window.engine.idle and not parent.children() and not window.isVisible(), 'close')
        heartbeat.stop()
        clock.sample()
        log('closed', cycles=cycles)
    clock.verify()
    log('complete', cycles=cycles)
    print('Completed', cycles, 'cycles in', round(time.monotonic() - start, 3), 's')


if __name__ == '__main__':
    main()

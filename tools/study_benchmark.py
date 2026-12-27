"""Windows offscreen study benchmark. Use a trusted checkout and optional local build.

Source mode runs the same interpreter as this driver. Bundle mode uses the private
interpreter entry point. Neither mode opens a Windows desktop or captures the screen.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require(success, message):
    if not success:
        raise RuntimeError(message)


def history_timings(samples):
    """Use a deterministic long legal game. Never replace a missing sample with a shorter game."""
    import chess

    from positions import game_outcome, validate_position, validate_transition
    from tools.benchmark import measure

    rng = random.Random(1472)
    board = chess.Board()
    results = {}
    for target in (16, 80, 150, 300, 500, 1000, 2048):
        while len(board.move_stack) < target:
            require(not game_outcome(board), 'Unexpected forced result in timing fixture')
            moves = list(board.legal_moves)
            quiet = [m for m in moves if not board.is_zeroing(m)]
            pawn = [
                m for m in moves if board.piece_type_at(m.from_square) == chess.PAWN and not board.is_capture(m)
            ]
            pool = pawn if board.halfmove_clock > 115 and pawn else quiet
            board.push(rng.choice(pool or moves))
        previous = board.copy()
        previous.pop()
        validate_position(previous)
        results[str(target)] = {
            'fen': board.fen(en_passant='fen'),
            'full': measure(lambda: validate_position(board), samples),
            'next': measure(lambda p=previous: validate_transition(board, p), samples),
            'back': measure(lambda p=previous: validate_transition(p, board), samples),
            'same': measure(lambda: validate_transition(board, board), samples),
        }
    return results


def sample(home, instrument, start, interval, bundled):
    def ms():
        return round((time.perf_counter_ns() - start) / 1e6, 3)

    require(sys.flags.isolated, 'Expected isolated interpreter')
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    if bundled:
        from desktop_start import initialize

        initialize(True)
    else:
        sys.path.insert(0, str(ROOT))

    import chess
    from PySide6.QtCore import QEventLoop, QTimer, qVersion
    from PySide6.QtWidgets import QApplication

    from engine import EngineBinary
    from release_info import ENGINE_DIGEST, VERSION
    from study_app import StudyWindow
    from study_engine import Phase

    qt = QApplication([])
    require(qt.platformName() == 'offscreen', 'Expected the offscreen plugin')
    qt.setQuitOnLastWindowClosed(False)
    binary = None if bundled else EngineBinary(Path(os.environ['STOCKFISH_TEST_ENGINE']), ENGINE_DIGEST)
    window = StudyWindow(data_dir=home, binary=binary)
    require(window.binary and window.binary.expected_sha256 == ENGINE_DIGEST, 'Engine pin missing')

    def pump(duration):
        loop = QEventLoop()
        QTimer.singleShot(duration, loop.quit)
        loop.exec()

    def wait(predicate):
        deadline = time.monotonic() + 30
        while not predicate():
            require(time.monotonic() < deadline, 'Timed out waiting for study window')
            pump(5)

    def memory(process):
        usage = process.memory_info()
        cpu = process.cpu_times()
        return dict(
            rss=usage.rss,
            private=usage.private,
            peak=usage.peak_wset,
            threads=process.num_threads(),
            handles=process.num_handles(),
            cpu_s=round(cpu.user + cpu.system, 6),
        )

    try:
        window.show()
        qt.processEvents()
        require(not window.grab().isNull(), 'The first offscreen frame was empty')
        frame = ms()
        wait(lambda: window.engine.phase in (Phase.READY, Phase.ERROR))
        require(window.engine.phase == Phase.READY, str(window.engine.error))
        ready = ms()
        engine = window.engine.session.engine
        identity = engine.id['name']
        result = window.engine.snapshot
        require(
            result and result.evaluation and result.evaluation.text == window.ui.value.text(),
            'The score and board disagree',
        )
        require(result.fen == chess.STARTING_FEN and len(result.lines) == 3, 'Unexpected starting analysis')
        require(len(window.ui.board.markers) == 3, 'The board did not display three choices')

        # Add only the reviewed measurement wheel, after the startup samples.
        sys.path.append(str(instrument))
        try:
            import psutil
        finally:
            sys.path.pop()
        require(psutil.__version__ == '7.2.2', 'Review the measurement version')
        parent = psutil.Process()
        children = parent.children()
        require(
            len(children) == 1 and children[0].pid == engine.transport.get_pid(), 'Unexpected child ownership'
        )
        child = children[0]
        pump(350)
        before = dict(app=memory(parent), engine=memory(child))
        t0 = time.perf_counter_ns()
        pump(interval)
        elapsed = (time.perf_counter_ns() - t0) / 1e9
        after = dict(app=memory(parent), engine=memory(child))
        require(
            window.engine.phase == Phase.READY and window.engine.snapshot is result,
            'Unexpected new work during idle measurement',
        )
    finally:
        closing = ms()
        window.close()
        wait(lambda: window.engine.idle and not window.isVisible())
    done = ms()
    code = engine.returncode.result(timeout=1)
    require(code == 0 and not parent.children(), 'Child process still present or abnormal exit')
    return dict(
        python=sys.version,
        qt=qVersion(),
        version=VERSION,
        chess=chess.__version__,
        engine=identity,
        engine_digest=ENGINE_DIGEST,
        first_frame_ms=frame,
        first_result_ms=ready,
        close_ms=round(done - closing, 3),
        engine_exit=code,
        idle_seconds=round(elapsed, 6),
        before=before,
        after=after,
        settings=dict(
            time_ms=window.options.time_ms,
            depth=window.options.depth,
            threads=window.options.threads,
            hash_mb=window.options.hash_mb,
        ),
    )


def run_sample_process(command, home, environment, log, idle_ms):
    from tools import windows_job

    # A hidden console can still add conhost.exe to the sample's children.
    # Detach before launch and keep all three standard streams redirected.
    # Reserve the full setup and shutdown budget outside the requested idle time.
    return windows_job.run(
        command,
        cwd=home,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.DETACHED_PROCESS,
        timeout=90 + idle_ms / 1000,
    )


def driver():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--bundle', type=Path, help='Trusted local build with review.json')
    parser.add_argument('--samples', type=int, default=6)
    parser.add_argument('--idle-ms', type=int, default=5000)
    args = parser.parse_args()
    if sys.platform != 'win32' or not 3 <= args.samples <= 24 or not 1000 <= args.idle_ms <= 60_000:
        parser.error('Use Windows, 3 to 24 samples and 1000 to 60000 idle milliseconds.')
    sys.path.insert(0, str(ROOT))
    import psutil

    from release_info import ENGINE_DIGEST
    from tools.benchmark import machine, summary
    from tools.package_inputs import digest, new_folder
    from tools.windows_msi import read_build
    from tools.windows_runtime import MODULES

    require(psutil.__version__ == '7.2.2', 'Use the reviewed measurement dependency')
    instrument = Path(psutil.__file__).resolve().parents[1]
    if args.bundle:
        payload, receipt, files = read_build(args.bundle.resolve(strict=True))
        python = payload / 'runtime/python.exe'
        require(receipt['engine'] == ENGINE_DIGEST, 'Unexpected engine')
        require(not args.output.resolve().is_relative_to(payload), 'Keep evidence outside the application')
        identity = dict(mode='embedded', revision=receipt['revision'], inventory=receipt['inventory'])
    else:
        python = Path(sys.executable)
        require(digest(Path(os.environ['STOCKFISH_TEST_ENGINE'])) == ENGINE_DIGEST, 'Unexpected engine')
        identity = dict(mode='source')
    work = new_folder(args.output)
    modules = {name: digest(ROOT / (name + '.py')) for name in MODULES}
    result = dict(
        driver=machine(),
        instrument=psutil.__version__,
        source_sha256=modules,
        target=identity,
        workload='Offscreen study at the initial position, default resources, fresh user data',
        raw=[],
    )
    environment = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in (
            'SYSTEMROOT',
            'WINDIR',
            'SYSTEMDRIVE',
            'COMSPEC',
            'STOCKFISH_TEST_ENGINE',
            'PROGRAMDATA',
            'LOCALAPPDATA',
            'APPDATA',
            'USERPROFILE',
            'PROCESSOR_ARCHITECTURE',
            'NUMBER_OF_PROCESSORS',
        )
    }
    environment.update(PATH=str(Path(os.environ['SystemRoot']) / 'System32'), QT_QPA_PLATFORM='offscreen')
    for i in range(args.samples):
        home = new_folder(work / f'sample-{i}')
        environment.update(TEMP=str(home), TMP=str(home))
        script = Path(__file__).resolve()
        command = [
            python,
            '-I',
            '-B',
            '-X',
            'utf8',
            script,
            '--child',
            home,
            instrument,
            str(args.idle_ms),
            'embedded' if args.bundle else 'source',
        ]
        with (home / 'run.log').open('xb') as log:
            started = time.perf_counter_ns()
            process = run_sample_process([*command, str(started)], home, environment, log, args.idle_ms)
            wall = (time.perf_counter_ns() - started) / 1e6
        require(process.returncode == 0, f'See sample-{i}/run.log for exit {process.returncode}')
        row = json.loads((home / 'sample.json').read_text(encoding='utf-8'))
        row['wall_ms'] = round(wall, 3)
        result['raw'].append(row)
        print(i, row['first_frame_ms'], row['first_result_ms'], row['close_ms'], flush=True)
    if args.bundle:
        require(read_build(args.bundle.resolve(strict=True))[1:] == (receipt, files), 'Runtime changed')
    require(modules == {name: digest(ROOT / (name + '.py')) for name in MODULES}, 'Source changed during run')
    result['warm'] = {
        field: summary([row[field] for row in result['raw'][1:]])
        for field in ('first_frame_ms', 'first_result_ms', 'close_ms')
    }
    result['cpu_s_per_idle_s'] = {
        role: round(
            sum(row['after'][role]['cpu_s'] - row['before'][role]['cpu_s'] for row in result['raw'])
            / sum(row['idle_seconds'] for row in result['raw']),
            6,
        )
        for role in ('app', 'engine')
    }
    if not args.bundle:
        result['source_history_ms'] = history_timings(9)
    with (work / 'measurements.json').open('x', encoding='utf-8') as output:
        json.dump(result, output, indent=2, sort_keys=True)
    print('warm', result['warm'])
    print('idle CPU seconds per wall second', result['cpu_s_per_idle_s'])


if __name__ == '__main__':
    if sys.argv[1:2] == ['--child']:
        _, _, home, instrument, interval, mode, start = sys.argv
        folder = Path(home).resolve(strict=True)
        data = sample(
            folder, Path(instrument).resolve(strict=True), int(start), int(interval), mode == 'embedded'
        )
        with (folder / 'sample.json').open('x', encoding='utf-8') as stream:
            json.dump(data, stream)
    else:
        driver()

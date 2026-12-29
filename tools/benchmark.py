"""Measured offline workloads. Run from a checkout, with optional psutil on PYTHONPATH."""
from __future__ import annotations

import argparse
import cProfile
import importlib.metadata
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch


def summary(samples):
    ordered = sorted(samples)
    return {
        'median_ms': round(statistics.median(samples), 3),
        'p95_ms': round(ordered[(95 * len(samples) - 1) // 100], 3),
        'raw_ms': [round(value, 5) for value in samples],
    }


def measure(fn, count):
    samples = []
    cpu_start = time.process_time()
    for _ in range(count):
        start = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - start) * 1000)
    return {**summary(samples), 'parent_cpu_s': round(time.process_time() - cpu_start, 5)}


def machine(*, versions=None):
    packages = ['chess', 'numpy', 'PySide6-Essentials', 'shiboken6', 'opencv-python-headless']
    cpu = platform.processor()
    if sys.platform == 'win32':
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as key:
            cpu = winreg.QueryValueEx(key, 'ProcessorNameString')[0].strip()
    return {
        'os': platform.platform(), 'python': sys.version, 'bits': sys.maxsize.bit_length() + 1,
        'cpu': cpu, 'logical_cpus': os.cpu_count(),
        'packages': versions if versions is not None else {p: importlib.metadata.version(p) for p in packages},
    }


def resources(*, observed_children=None):
    try:
        import psutil
    except ImportError:
        return None
    p = psutil.Process()
    mem = p.memory_info()
    return {
        'rss': mem.rss, 'peak_rss': getattr(mem, 'peak_wset', None),
        'private': getattr(mem, 'private', None),
        'threads': p.num_threads(),
        'children': len(p.children() if observed_children is None else observed_children),
        'handles': p.num_handles() if sys.platform == 'win32' else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--samples', type=int, default=12)
    parser.add_argument('--label', required=True)
    parser.add_argument('--profile', type=Path)
    args = parser.parse_args()
    if args.samples < 3 or args.output.exists():
        parser.error('Use at least three samples and a new output file.')
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    root = args.root.resolve()
    sys.path[:0] = [str(root), str(root / 'tests')]
    report = {'label': args.label, 'environment': machine(), 'samples': args.samples}
    n = args.samples

    # First process and later processes are kept separate. OS file caches are not purged.
    code = """from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings
from unittest.mock import patch
import sys
import auto_app
if hasattr(auto_app, 'configure_vision'):
    auto_app.configure_vision()
app = QApplication([])
with patch.object(auto_app,'QSettings',return_value=QSettings(sys.argv[1],QSettings.Format.IniFormat)):
    w=auto_app.AutoWindow()
    w.show()
    app.processEvents()
    w.close()
"""
    with tempfile.TemporaryDirectory() as directory:
        def launch():
            subprocess.run([sys.executable, '-B', '-c', code, str(Path(directory) / 'window.ini')],
                           cwd=root, timeout=30, check=True)
        report['first_auto_process'] = measure(launch, 1)
        report['repeat_auto_process'] = measure(launch, min(n, 5))

    import chess
    import cv2
    import numpy as np
    from PySide6.QtCore import QEventLoop, QSettings, QTimer
    from PySide6.QtWidgets import QApplication

    import board_locator
    from app import Analyzer, EngineSession
    from auto_app import AutoWindow
    if hasattr(board_locator, 'configure_vision'):
        board_locator.configure_vision()
    from test_tracker import render_svg

    from board_locator import BoardLocator
    from tracker import BoardTracker

    app = QApplication.instance() or QApplication([])
    report['opencv_threads'] = cv2.getNumThreads()
    report['startup_resources'] = resources()
    board = chess.Board()
    start_image = render_svg(board)
    board.push_san('e4')
    image = render_svg(board)
    screen = np.full((1080, 1920, 3), 40, dtype=np.uint8)
    screen[160:640, 480:960] = image
    locator = BoardLocator()
    found = locator.find(screen)
    if not found or (found.x, found.y, found.size) != (480, 160, 480):
        raise RuntimeError(f'Geometry mismatch {found}')
    tracker = BoardTracker(start_image)
    tracker.observe(start_image)

    def transition():
        fresh = BoardTracker(start_image)
        fresh.observe(image)
        seen = fresh.observe(image)
        if not seen or seen.moves != ['e2e4'] or fresh.board.fen() != board.fen():
            raise RuntimeError('Transition mismatch')

    transition()
    workloads = {
        'find_1080p': lambda: BoardLocator().find(screen),
        'relocate_1080p': lambda: locator.find(screen, found),
        'features_480': lambda: BoardTracker.features(image),
        'initialize_480': lambda: BoardTracker(start_image),
        'confirm_e4_including_init': transition,
        'repeat_480': lambda: tracker.observe(start_image),
        'valid_fen': lambda: chess.Board(chess.STARTING_FEN).is_valid(),
    }
    for name, action in workloads.items():
        report[name] = measure(action, n * (20 if name in ('repeat_480', 'valid_fen') else 1))

    if args.profile:
        profiler = cProfile.Profile()
        for action in workloads.values():
            profiler.runcall(action)
        profiler.dump_stats(str(args.profile))

    def idle():
        loop = QEventLoop()
        QTimer.singleShot(1000, loop.quit)
        loop.exec()

    with tempfile.TemporaryDirectory() as folder:
        settings = QSettings(str(Path(folder) / 'isolated.ini'), QSettings.Format.IniFormat)
        with patch('auto_app.QSettings', return_value=settings):
            window = AutoWindow()
        try:
            window.show()
            app.processEvents()
            report['idle_window'] = measure(idle, 3)
            report['idle_resources'] = resources()
        finally:
            window.close()
            app.processEvents()

    engine = os.environ.get('STOCKFISH_TEST_ENGINE')
    if engine:
        session = EngineSession()
        try:
            report['uci_start'] = measure(lambda: session.get(engine), 1)
            report['engine'] = session.engine.id.get('name')
            report['uci_resources'] = resources()

            def analyse():
                messages, errors = [], []
                worker = Analyzer(board, engine, 0.1, session, multipv=3)
                worker.variations.connect(messages.append)
                worker.failure.connect(errors.append)
                worker.run()
                if errors or len(messages) != 1 or len(messages[0]) != 3:
                    raise RuntimeError(f'UCI failure {errors} {messages}')

            report['multipv3_100ms'] = measure(analyse, n)
            child = session.engine
        finally:
            session.close()
        report['uci_exit'] = child.returncode.result(timeout=5)
    report['end_resources'] = resources()
    with args.output.open('x', encoding='utf-8') as out:
        json.dump(report, out, indent=2)
    for key, value in report.items():
        if isinstance(value, dict) and 'median_ms' in value:
            print(f"{key:32} {value['median_ms']:10.3f} ms median, {value['p95_ms']:10.3f} ms p95")


if __name__ == '__main__':
    main()

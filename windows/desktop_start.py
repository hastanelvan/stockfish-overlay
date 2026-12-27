"""Entry point for the closed search path in the portable Windows runtime."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
RUNTIME = APP.parent / 'runtime'
SITE = RUNTIME / 'Lib/site-packages'
QT = SITE / 'PySide6'
DLL_DIRS = []


def initialize(diagnostic: bool):
    if not sys.flags.isolated or not sys.flags.no_site or Path(sys.executable).resolve().parent != RUNTIME:
        raise RuntimeError('Use the private isolated Python runtime.')
    for key in tuple(os.environ):
        if key.upper().startswith(('OPENCV_', 'QML_', 'QML2_', 'QT_PLUGIN_', 'QT_QPA_', 'QT_STYLE_')):
            os.environ.pop(key, None)
    os.environ['QT_QPA_PLATFORM'] = 'offscreen' if diagnostic else 'windows'
    os.environ['QT_PLUGIN_PATH'] = str(QT / 'plugins')
    for path in (SITE / 'shiboken6', QT):
        DLL_DIRS.append(os.add_dll_directory(path))
    from PySide6.QtCore import QCoreApplication

    QCoreApplication.setLibraryPaths([str(QT / 'plugins')])


def check_loaded_libraries():
    """Query the loader after the diagnostic workload, without loading missing DLLs."""
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32')
    module_for = kernel.GetModuleHandleW
    module_for.argtypes = (wintypes.LPCWSTR,)
    module_for.restype = wintypes.HMODULE
    filename = kernel.GetModuleFileNameW
    filename.argtypes = (wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD)
    filename.restype = wintypes.DWORD
    system = kernel.GetSystemDirectoryW
    system.argtypes = (wintypes.LPWSTR, wintypes.UINT)
    system.restype = wintypes.UINT

    def verify(name, folder):
        module = module_for(name)
        path = ctypes.create_unicode_buffer(32768)
        count = filename(module, path, len(path)) if module else 0
        if not 0 < count < len(path) or Path(path.value).resolve() != folder / name:
            raise RuntimeError(f'Missing or unexpected runtime library: {name}')

    directory = ctypes.create_unicode_buffer(32768)
    if not 0 < system(directory, len(directory)) < len(directory):
        raise RuntimeError('Cannot verify the Windows system directory.')
    verify('bcrypt.dll', Path(directory.value).resolve())
    for name in (
        '_ssl.pyd',
        '_hashlib.pyd',
        'libcrypto-3.dll',
        'libssl-3.dll',
        '_lzma.pyd',
        '_bz2.pyd',
        '_zstd.pyd',
    ):
        if module_for(name) or (RUNTIME / name).exists():
            raise RuntimeError(f'Unexpected optional runtime library: {name}')
    names = (
        'concrt140.dll',
        'msvcp140.dll',
        'msvcp140_1.dll',
        'msvcp140_2.dll',
        'vcruntime140.dll',
        'vcruntime140_1.dll',
    )
    for name in names:
        verify(name, RUNTIME)
    return len(names)


def self_test():
    """Use only private temp data, software rendering and the included recording."""
    import json
    import tempfile
    import time

    import chess
    import cv2
    import numpy
    from PySide6.QtCore import qVersion
    from PySide6.QtWidgets import QApplication

    import app as manual
    import auto_app as tracking
    import content_digest
    from board_view import BoardView
    from piece_templates import read_reference_image
    from preferences import Options
    from release_info import VERSION, bundled_engine
    from study_app import StudyWindow
    from study_engine import Phase
    from study_files import open_study, save_study
    from study_import import recognize_file
    from tracker import BoardTracker

    qt = QApplication([])
    if content_digest.provider() != 'Windows CNG':
        raise RuntimeError('Unexpected SHA-256 provider for this Windows package.')
    if qt.platformName() != 'offscreen' or not manual.MainWindow or not tracking.AutoWindow:
        raise RuntimeError('Offscreen UI unavailable.')
    qt.setQuitOnLastWindowClosed(False)

    def wait(until):
        deadline = time.monotonic() + 20
        while not until():
            if time.monotonic() >= deadline:
                raise TimeoutError('Study self-test timed out.')
            qt.processEvents()
            time.sleep(0.01)

    engine = bundled_engine()
    if engine is None:
        raise RuntimeError('No bundled engine.')
    with tempfile.TemporaryDirectory(prefix='stockfish-overlay-check-') as folder:
        home = Path(folder)
        game = open_study(APP / 'examples/italian-game.pgn')
        game.seek(8)
        save_study(game, home / 'game.sfo')
        if open_study(home / 'game.sfo').fen != game.fen:
            raise RuntimeError('Session verification failed.')
        options = Options(depth=10, time_ms=1000)
        options.save(home / 'study-settings.json')
        image = home / 'start.png'
        view = BoardView(options)
        view.set_position(chess.Board(), True)
        view.resize(612, 567)
        if not view.grab().save(str(image)):
            raise RuntimeError('Image output unavailable.')
        view.close()
        profile = home / 'theme.npz'
        choices = recognize_file(image, profile)
        if len(choices) != 1 or choices[0].board.fen() != chess.STARTING_FEN or not choices[0].flipped:
            raise RuntimeError('Synthetic image recognition failed.')
        reference = read_reference_image(image, black_bottom=True)
        BoardTracker.save_profile(profile, reference.bank, reference=True)
        loaded = BoardTracker.load_profile(profile, reference_only=True)
        if (
            loaded is None
            or loaded.keys() != reference.bank.keys()
            or any(
                not numpy.array_equal(loaded[key], numpy.asarray(value, dtype=numpy.float32))
                for key, value in reference.bank.items()
            )
        ):
            raise RuntimeError('Calibration profile verification failed.')
        if recognize_file(image, profile) != choices:
            raise RuntimeError('Reading the saved reference changed the position.')
        window = StudyWindow(data_dir=home, study=game)
        child = None
        try:
            window.show()
            wait(lambda: window.engine.phase in (Phase.READY, Phase.ERROR))
            if window.engine.phase == Phase.ERROR:
                raise RuntimeError(str(window.engine.error))
            snapshot = window.engine.snapshot
            child = window.engine.session.engine
            if (
                len(window.ui.board.markers) != 3
                or snapshot.fen != game.board.fen()
                or snapshot.evaluation is None
                or snapshot.evaluation.text != window.ui.value.text()
                or window.grab().isNull()
            ):
                raise RuntimeError('Offline study display mismatch.')
            result = dict(
                version=VERSION,
                python=sys.version.split()[0],
                qt=qVersion(),
                chess=chess.__version__,
                numpy=numpy.__version__,
                vision=cv2.__version__,
                engine=child.id.get('name'),
                sha256_provider=content_digest.provider(),
                candidates=len(snapshot.lines),
                depth=snapshot.lines[0].depth,
                image='black-bottom',
                profile='round-trip',
                game='italian-game.pgn',
            )
        finally:
            window.close()
            wait(lambda: window.engine.idle and not window.isVisible())
        result['child_exit'] = child.returncode.result(timeout=3)
        if result['child_exit'] != 0:
            raise RuntimeError('Engine shutdown failed.')
        result['app_local_crt'] = check_loaded_libraries()
        if sys.stdout is not None:
            print(json.dumps(result, sort_keys=True))
    return 0


def main():
    args = tuple(sys.argv[1:])
    if args not in ((), ('--self-test',), ('--tracking',), ('--manual',)):
        return 87
    diagnostic = args == ('--self-test',)
    initialize(diagnostic)
    del sys.argv[1:]
    if diagnostic:
        return self_test()
    if args == ('--tracking',):
        from auto_app import main as run
    elif args == ('--manual',):
        from app import main as run
    else:
        from study_app import main as run
    return run()


if __name__ == '__main__':
    raise SystemExit(main())

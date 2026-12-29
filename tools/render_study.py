"""Render actual offscreen widgets using the included PGN and an explicitly supplied engine."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from dataclasses import asdict, replace
from pathlib import Path

import chess

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTabWidget

from desktop import ReferenceDialog
from engine import EngineBinary
from preferences import Options
from release_info import ENGINE_DIGEST, VERSION
from study_app import StudyWindow
from study_engine import Phase
from study_files import open_study
from study_import import PositionChoice
from study_widgets import LineDialog, PositionDialog, SettingsDialog

ROOT = Path(__file__).resolve().parents[1]


def wait(predicate, deadline=12):
    stop = time.monotonic() + deadline
    while not predicate():
        if time.monotonic() > stop:
            raise RuntimeError('Qt rendering or engine timeout')
        # qWait can hold the Python interpreter lock while the search worker
        # reads the executable. Yield that lock between Qt event passes.
        QApplication.processEvents()
        time.sleep(0.01)


def run(engine, output):
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    app = QApplication([])
    if app.platformName() != 'offscreen':
        raise RuntimeError('The offscreen plugin is required.')
    app.setQuitOnLastWindowClosed(False)
    output.mkdir()
    opt = Options(time_ms=2500, depth=16)
    opt.save(output / 'study-settings.json')
    study = open_study(ROOT / 'examples' / 'italian-game.pgn')
    study.seek(8)
    binary = EngineBinary(engine, ENGINE_DIGEST)
    window = StudyWindow(data_dir=output, binary=binary, study=study)
    window.resize(1150, 806)

    def grab(widget, name):
        widget.show()
        QTest.qWait(245)
        app.processEvents()
        target = output / f'{name}.png'
        if not widget.grab().save(str(target)):
            raise OSError(f'Could not save {target.name}')
        print(name, widget.width(), widget.height(), widget.devicePixelRatioF())

    try:
        window.show()
        wait(lambda: window.engine.phase in (Phase.READY, Phase.ERROR))
        if window.engine.phase != Phase.READY:
            raise RuntimeError(window.engine.error)
        grab(window, 'study')
        record = dict(
            version=VERSION,
            fen=study.fen,
            engine=window.engine.session.engine.id['name'],
            sha256=hashlib.sha256(engine.read_bytes()).hexdigest(),
            settings=asdict(opt),
            candidates=[asdict(line) for line in window.engine.snapshot.lines],
        )
        (output / 'render.json').write_text(json.dumps(record, indent=2), encoding='utf-8')
        inspector = LineDialog(window, study, opt, window.engine.snapshot.lines, 0)
        inspector.moves.setCurrentRow(min(5, inspector.moves.count() - 1))
        grab(inspector, 'line')
        inspector.close()
        window.language.toggle_button.click()
        window.options = replace(window.options, dark=False, bar_right=True, alternative_colors=True)
        window._appearance()
        window.flip()
        grab(window, 'study-tr')
        window.resize(777, 555)
        grab(window, 'compact-tr')
        window.resize(960, 458)
        grab(window, 'short-tr')
        dialog = SettingsDialog(window, window.options, binary, binary)
        grab(dialog, 'preferences')
        tabs = dialog.findChild(QTabWidget)
        tabs.setCurrentIndex(tabs.count() - 1)
        grab(dialog, 'reference')
        dialog.close()
        sys.path.insert(0, str(ROOT / 'tests'))
        from test_tracker import render

        pixels = render(chess.Board(), True)
        image = QImage(pixels.data, 480, 480, 480 * 3, QImage.Format.Format_RGB888)
        side = ReferenceDialog(window, image.scaled(240, 240), window.text)
        grab(side, 'reference-side')
        side.close()
        editor = PositionDialog(
            window, window.options, [PositionChoice(study.board, True, True)], from_image=True
        )
        grab(editor, 'position')
        editor.close()
        editor = PositionDialog(
            window, window.options, [PositionChoice(chess.Board(), True, learned_start=True)], from_image=True
        )
        grab(editor, 'unfamiliar')
        editor.close()
        window.language.toggle_button.click()
        window.resize(960, 680)
        window.new_study()
        window.binary = None
        window.request_analysis()
        grab(window, 'first-use')
    finally:
        window.study.dirty = False
        window.close()
        wait(lambda: not window.isVisible() and window.engine.idle)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--engine', required=True, type=Path)
    args = parser.parse_args()
    run(args.engine.resolve(), args.output.resolve())

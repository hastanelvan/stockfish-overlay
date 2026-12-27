"""Offline Stockfish study application. No desktop capture, accounts or online services."""

from __future__ import annotations

import sys
from dataclasses import replace
from functools import partial
from html import escape
from pathlib import Path

import chess
from PySide6.QtCore import QStandardPaths, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMainWindow, QMenu, QMessageBox

from desktop import confirm_reference_side, fit_window, prepare_fonts
from i18n import InterfaceLanguage, Message, message_value
from preferences import Options
from release_info import VERSION, bundled_engine
from study import Study
from study_engine import Phase, StudyEngine
from study_files import save_study
from study_import import DocumentReader, PositionChoice
from study_style import stylesheet, vector_icon
from study_widgets import LineDialog, PositionDialog, SettingsDialog, choose_engine
from study_workspace import Workspace


class StudyWindow(QMainWindow):
    def __init__(self, *, data_dir=None, binary=None, study=None):
        super().__init__()
        prepare_fonts()
        if data_dir is None:
            base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
            data_dir = Path(base) / 'OverlayLab' / 'StockfishOverlay'
        self.data_dir = Path(data_dir)
        self.settings_path = self.data_dir / 'study-settings.json'
        warning = None
        try:
            self.options = Options.load(self.settings_path)
        except (ValueError, OSError):
            self.options = Options()
            warning = 'Settings could not be read. Defaults are in use.'
        self.language = InterfaceLanguage(initial=self.options.language)
        self.study = study or Study()
        self.bundled = bundled_engine()
        self.binary = binary or self.bundled
        self.engine = StudyEngine(self)
        self.paused = False
        self.suspended = False
        self.reader = None
        self._close_after_reader = False
        self.closing = False
        self.notice = None
        self.setObjectName('study')
        self.setWindowIcon(vector_icon('logo', '', 64))
        self.ui = Workspace(self.options, self.language)
        self.setCentralWidget(self.ui)
        self.setMinimumSize(770, 440)
        self.resize(1150, 806)
        self._connect()
        self._appearance()
        self.refresh(rebuild=True)
        if warning:
            self.notify(warning)

    def _connect(self):
        ui = self.ui
        self.shortcuts = []
        for control, action, key in (
            (ui.new, self.new_study, 'Ctrl+N'),
            (ui.open, self.open_dialog, 'Ctrl+O'),
            (ui.save, self.save_dialog, 'Ctrl+S'),
            (ui.fen, self.edit_fen, 'Ctrl+I'),
            (ui.settings, self.settings, 'Ctrl+,'),
            (ui.copy, self.copy_fen, 'Ctrl+Shift+C'),
            (ui.flip, self.flip, 'Ctrl+F'),
            (ui.first, self.go_first, 'Alt+Home'),
            (ui.previous, self.go_previous, 'Alt+Left'),
            (ui.next, self.go_next, 'Alt+Right'),
            (ui.last, self.go_last, 'Alt+End'),
            (ui.analyze, self.toggle_analysis, 'Ctrl+Space'),
            (ui.history_open, self.open_history, 'Ctrl+H'),
            (ui.play, self.play_entry, ''),
            (ui.inspect, self.inspect_line, 'Ctrl+L'),
        ):
            control.clicked.connect(action)
            if key:
                shortcut = QShortcut(QKeySequence(key), self)
                shortcut.activated.connect(control.click)
                self.shortcuts.append(shortcut)
        self.language.toggle_button.clicked.connect(self.language_changed)
        ui.entry.returnPressed.connect(self.play_entry)
        ui.board.move_requested.connect(self.play_selection)
        ui.movelist.selected_ply.connect(self.jump)
        ui.example.clicked.connect(self.open_example)
        ui.variations.activated.connect(self.select_variation)
        ui.games.activated.connect(self.select_game)
        for i, button in enumerate(ui.candidates):
            button.clicked.connect(self.play_candidate)
            shortcut = QShortcut(QKeySequence(f'Alt+{i + 1}'), self)
            shortcut.activated.connect(partial(self.inspect_line, i))
            self.shortcuts.append(shortcut)
        self.engine.changed.connect(self.analysis_changed)
        self.engine.drained.connect(self._try_close)

    def text(self, value):
        return self.language.text(value)

    def notify(self, value, *, error=True):
        self.notice = (message_value(value), error) if value else None
        self.ui.notice.setVisible(bool(value))
        self.ui.notice.setText(self.text(value) if value else '')
        self.ui.notice.setToolTip(f'<span>{escape(self.ui.notice.text())}</span>' if value else '')
        color = self.ui.colors.danger if error else self.ui.colors.accent
        self.ui.notice.setStyleSheet(f'color: {color};')

    def _appearance(self):
        self.ui.appearance(self.options)
        self.setStyleSheet(stylesheet(self.ui.colors))
        self.ui.show_study(self.study, rebuild=True)
        self.ui.show_analysis(self.engine)
        self.update_title()
        if self.notice:
            message, error = self.notice
            self.notify(message, error=error)

    def update_title(self):
        changed = ' *' if self.study.dirty else ''
        self.setWindowTitle(f'Stockfish Overlay  ·  {self.text("Offline study")}{changed}  ·  {VERSION}')

    def refresh(self, *, rebuild=False):
        self.notify(None)
        self.suspended = False
        self.ui.entry.clear()
        self.ui.board.set_position(self.study.board, self.study.flipped)
        self.ui.show_study(self.study, rebuild=rebuild)
        self.update_title()
        self.request_analysis()

    def request_analysis(self):
        if not self.closing:
            self.engine.request(
                None if self.suspended else self.study.board, self.binary, self.options, paused=self.paused
            )

    def analysis_changed(self):
        self.ui.show_analysis(self.engine)
        if self.engine.phase == Phase.ERROR and self.closing:
            self.closing = False
            self.ui.setEnabled(self.reader is None)
            self.notify(self.engine.error)

    def toggle_analysis(self):
        if self.engine.phase in (Phase.TERMINAL, Phase.STOPPING) or self.reader is not None:
            return
        if self.suspended:
            self.suspended = False
        elif self.binary is None:
            self.binary = choose_engine(self, self.text)
            if self.binary is None:
                return
            self.paused = False
        else:
            self.paused = self.engine.phase in (Phase.WORKING, Phase.READY)
        self.notify(None)
        self.request_analysis()

    def language_changed(self):
        self.options = replace(self.options, language=self.language.code)
        self._appearance()
        self.save_options()

    def settings(self):
        dialog = SettingsDialog(self, self.options, self.binary, self.bundled)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            updated = dialog.values()
            changed = updated.search_limits != self.options.search_limits or dialog.binary != self.binary
            self.options, self.binary = updated, dialog.binary
            reference = dialog.reference
            recalibrate = reference is not None and dialog.recalibrate.isChecked()
        finally:
            dialog.deleteLater()
        self._appearance()
        self.save_options()
        if changed:
            self.request_analysis()
        if reference is not None and self.reader is None and not self.closing:
            self.start_reader(reference, reference=True, recalibrate=recalibrate)

    def save_options(self):
        try:
            self.options.save(self.settings_path)
        except OSError as error:
            self.notify(Message('Could not save settings: {}', error))

    def flip(self):
        self.study.flipped = not self.study.flipped
        self.ui.board.flip(self.study.flipped)

    def play_entry(self):
        self.play(self.ui.entry.text())

    def play_selection(self, moves):
        if len(moves) == 1:
            self.play(moves[0].uci())
            return
        menu = QMenu(self)
        menu.setTitle(self.text('Promotion'))
        for move in moves:
            action = menu.addAction(self.text(chess.piece_name(move.promotion).capitalize()))
            action.setData(move.uci())
        rect = self.ui.board.layout_info.cell(moves[0].to_square)
        selected = menu.exec(self.ui.board.mapToGlobal(rect.center().toPoint()))
        if selected:
            self.play(selected.data())
        menu.deleteLater()

    def play_candidate(self):
        button = self.sender()
        result = self.engine.snapshot
        if result and button.line is not None and button.line in result.lines:
            self.play(button.line.uci)

    def inspect_line(self, index=0):
        result = self.engine.snapshot
        if not result or not 0 <= index < len(result.lines) or self.closing:
            return
        dialog = LineDialog(self, self.study, self.options, result.lines, int(index))
        self.engine.changed.connect(dialog.reject)
        try:
            dialog.exec()
        finally:
            self.engine.changed.disconnect(dialog.reject)
            dialog.deleteLater()

    def play(self, token):
        before = self.study.index
        try:
            self.study.play(token)
        except ValueError as error:
            self.notify(error)
            return
        forked = before != self.study.index
        self.refresh(rebuild=forked)
        if forked:
            self.notify(
                'Continuation opened as a separate game. The recorded result is preserved.', error=False
            )

    def go_first(self):
        self.study.begin()
        self.refresh()

    def go_previous(self):
        if self.study.previous():
            self.refresh()

    def go_next(self):
        if self.study.next():
            self.refresh()

    def go_last(self):
        self.study.end()
        self.refresh()

    def jump(self, ply):
        if ply != self.study.cursor:
            try:
                self.study.seek(ply)
            except ValueError as error:
                self.notify(error)
            else:
                self.refresh()

    def select_game(self, index):
        self.study.select(index)
        self.refresh()

    def select_variation(self, index):
        self.study.next(index)
        self.refresh()

    def copy_fen(self):
        QApplication.clipboard().setText(self.study.fen)
        self.notify('FEN copied.', error=False)

    def may_replace(self):
        if not self.study.dirty:
            return True
        dialog = QMessageBox(self)
        dialog.setWindowTitle(self.text('Unsaved study'))
        dialog.setText(self.text('Save changes before leaving this study?'))
        save = dialog.addButton(self.text('Save'), QMessageBox.ButtonRole.AcceptRole)
        discard = dialog.addButton(self.text('Discard'), QMessageBox.ButtonRole.DestructiveRole)
        cancel = dialog.addButton(self.text('Cancel'), QMessageBox.ButtonRole.RejectRole)
        dialog.setDefaultButton(save)
        dialog.setEscapeButton(cancel)
        dialog.exec()
        choice = dialog.clickedButton()
        dialog.deleteLater()
        if choice is save:
            self.save_dialog()
            return not self.study.dirty
        return choice is discard

    def adopt(self, study, *, approved=False):
        if not approved and not self.may_replace():
            return False
        self.study = study
        self.refresh(rebuild=True)
        return True

    def new_study(self):
        self.adopt(Study())

    def edit_fen(self):
        self.confirm_position([PositionChoice(self.study.board, self.study.flipped)])

    def confirm_position(self, positions, *, from_image=False):
        editor = PositionDialog(self, self.options, positions, from_image=from_image)
        try:
            if editor.exec() != QDialog.DialogCode.Accepted or editor.result_board is None:
                return False
            study = Study.from_board(editor.result_board)
            study.flipped = editor.flipped
            study.dirty = True
            return self.adopt(study, approved=from_image)
        finally:
            editor.deleteLater()

    def open_dialog(self):
        types = self.text('Studies and images (*.sfo *.pgn *.fen *.txt *.png *.jpg *.jpeg *.bmp *.webp *.gif)')
        path, _ = QFileDialog.getOpenFileName(self, self.text('Open study, game or image'), '', types)
        if path:
            self.open_path(Path(path))

    def open_history(self):
        path, _ = QFileDialog.getOpenFileName(
            self, self.text('Open history'), str(self.data_dir / 'games'), self.text('Game histories (*.txt)')
        )
        if path:
            self.open_path(Path(path))

    def open_example(self):
        self.open_path(Path(__file__).resolve().parent / 'examples' / 'italian-game.pgn')

    def open_path(self, path):
        if self.reader is not None or self.closing:
            return
        # Ask before reading. Saving to the very file being opened must
        # load the new bytes. Keep a discarded study intact until success.
        if not self.may_replace():
            return
        self.suspended = True
        self.request_analysis()
        self.start_reader(path)

    def start_reader(self, path, *, reference=False, recalibrate=False):
        self.notify('Reading document…', error=False)
        self.ui.setEnabled(False)
        self.reader = DocumentReader(
            Path(path), self.data_dir / 'piece-theme.npz', reference=reference, recalibrate=recalibrate
        )
        self.reader.finished.connect(self.document_ready)
        self.reader.start()

    def document_ready(self):
        reader = self.reader
        if self.sender() is not reader or reader is None:
            return
        self.reader = None
        if self._close_after_reader:
            # Never enter the unsaved-changes dialog while a completed
            # import could re-enter it via a nested Qt event loop.
            self._close_after_reader = False
            self.ui.setEnabled(True)
            self.notify(None)
            self.close()
            return
        self.ui.setEnabled(True)
        self.notify(None)
        if reader.error is not None:
            self.notify(Message('Could not open the file: {}', reader.error))
            return
        if reader.reference:
            from piece_templates import save_reference

            try:
                if (
                    reader.reference_sample is not None
                    and save_reference(
                        reader.profile,
                        reader.reference_sample,
                        choose_side=partial(confirm_reference_side, self),
                    )
                    is not None
                ):
                    self.notify('Piece reference saved. Open an image to use it.', error=False)
            except ValueError as error:
                self.notify(message_value(error))
            return
        if reader.study is not None:
            replaced = self.adopt(reader.study, approved=True)
            if replaced and reader.choices:
                self.notify(
                    'Starting layout detected. Assuming a new game. Use FEN to correct rights or clocks.',
                    error=False,
                )
        else:
            replaced = self.confirm_position(reader.choices, from_image=True)
        if not replaced:
            self.suspended = False
            self.request_analysis()

    def save_dialog(self):
        formats = {
            self.text('Saved study (*.sfo)'): '.sfo',
            self.text('Portable game notation (*.pgn)'): '.pgn',
            self.text('Current position (*.fen)'): '.fen',
        }
        path, chosen = QFileDialog.getSaveFileName(
            self, self.text('Save or export'), 'Study', ';;'.join(formats)
        )
        if not path:
            return
        target = Path(path)
        if not target.suffix:
            target = target.with_suffix(formats.get(chosen, '.sfo'))
            if target.exists():
                # The native overwrite prompt was for the unextended path.
                self.notify('Choose a new filename or select the existing file explicitly.')
                return
        try:
            save_study(self.study, target)
        except (OSError, ValueError) as error:
            self.notify(Message('Could not save the file: {}', error))
            return
        self.update_title()
        if self.study.dirty:
            self.notify('FEN exported. Save the study to keep the moves.', error=False)
        else:
            self.notify(Message('Saved {}', target.name), error=False)

    def _try_close(self):
        if self.closing and self.reader is None and self.engine.idle:
            QTimer.singleShot(0, self.close)

    def closeEvent(self, event):
        if self.reader is not None:
            self._close_after_reader = True
            self.reader.requestInterruption()
            self.notify('Finishing import…', error=False)
            event.ignore()
            return
        if not self.closing:
            if not self.may_replace():
                event.ignore()
                return
            self.closing = True
            self.ui.setEnabled(False)
            self.notify('Finishing analysis…', error=False)
            self.engine.shutdown()
        if not self.engine.idle:
            event.ignore()
            return
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName('Stockfish Overlay')
    app.setApplicationVersion(VERSION)
    window = StudyWindow()
    fit_window(window, window.width(), window.height())
    window.show()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())

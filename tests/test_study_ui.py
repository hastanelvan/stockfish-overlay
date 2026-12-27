"""Headless document and analysis flows. Qt inputs target this window only."""

import os
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, patch

import chess
import cv2
from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
from test_board_view import example
from test_tracker import render, render_svg

from engine import Analyzer, EngineBinary
from preferences import Options
from study import Study
from study_app import StudyWindow
from study_engine import Phase
from study_files import open_study, save_study
from study_import import DocumentReader, PositionChoice
from study_widgets import LineDialog, PositionDialog, SettingsDialog

EXAMPLE = Path(__file__).resolve().parents[1] / 'examples' / 'italian-game.pgn'


class StudyUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.window = StudyWindow(data_dir=self.home)
        self.ui = self.window.ui
        self.addCleanup(self.close)
        self.window.show()
        self.app.processEvents()

    def close(self):
        self.window.study.dirty = False
        self.window.close()
        self.wait(lambda: self.window.engine.idle and not self.window.isVisible())

    def wait(self, predicate, timeout=12):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.app.processEvents()
            if predicate():
                return
            time.sleep(0.01)
        self.fail((self.window.engine.phase, self.ui.notice.text(), self.ui.analysis_hint.text()))

    def test_entry_pointer_history_and_read_only_example(self):
        window, ui = self.window, self.ui
        self.assertEqual(window.engine.phase, Phase.MISSING)
        self.assertTrue(ui.example.isVisible())
        ui.example.click()
        self.wait(lambda: window.reader is None)
        self.assertTrue(ui.games.isVisible())
        self.assertEqual(len(window.study.games), 2)
        self.assertEqual(ui.movelist.rowCount(), 9)
        ui.movelist.cellClicked.emit(3, 2)
        self.assertEqual(window.study.cursor, 8)
        self.assertEqual(ui.movelist.item(3, 2).text(), 'Nf6')
        self.assertEqual(ui.movelist.item(3, 2).background().color().name(), ui.colors.action)
        ui.previous.click()
        ui.previous.click()
        self.assertTrue(ui.variations.isVisible())
        ui.variations.activated.emit(1)
        self.assertEqual(window.study.board.peek().uci(), 'd2d3')
        ui.first.click()
        self.assertEqual(window.study.cursor, 0)
        ui.last.click()
        self.assertEqual(window.study.cursor, 12)
        self.assertFalse(window.study.dirty)
        ui.games.activated.emit(1)
        self.assertEqual(window.study.index, 1)
        self.assertEqual(window.study.cursor, 0)
        ui.next.click()
        self.assertEqual(window.study.board.peek().uci(), 'd2d4')
        ui.entry.setText('d2d5')
        ui.play.click()
        self.assertEqual(window.study.cursor, 1)
        self.assertIn('illegal', ui.notice.text())
        ui.entry.setText('Nf6')
        QTest.keyClick(ui.entry, Qt.Key.Key_Return)
        self.assertTrue(window.study.dirty)
        self.assertFalse(ui.notice.isVisible())
        self.assertEqual(window.study.board.peek().uci(), 'g8f6')
        self.assertEqual(open_study(EXAMPLE).games[1][0][0].move.uci(), 'd7d5')

    def test_presentation_and_language_preserve_engine_snapshot(self):
        window, ui, engine = self.window, self.ui, self.window.engine
        window.binary = EngineBinary(self.home / 'test.exe')
        with patch.object(Analyzer, 'start') as start:
            window.request_analysis()
            self.wait(lambda: engine.worker is not None)
            worker = engine.worker
            snapshot = example(window.study.board)
            worker.snapshot.emit(snapshot)
            worker.finished.emit()
            self.assertIs(ui.board.snapshot, snapshot)
            self.assertEqual(ui.value.text(), '+1.4')
            self.assertTrue(all(c.isVisible() and c.height() >= 60 for c in ui.candidates))
            self.assertEqual([choice.score for choice in ui.candidates], ['+1.4', '+1.1', '+0.3'])
            self.assertEqual([choice.line for choice in ui.candidates], list(snapshot.lines))
            ui.flip.click()
            self.assertTrue(ui.board.flipped)
            window.language.toggle_button.click()
            self.assertEqual(ui.history_title.text(), 'HAMLELER')
            self.assertIn('Beyaz', ui.board.accessibleName())
            self.assertIn('Beyaz', ui.perspective.text())
            self.assertIn('Derinlik', ui.status.text())
            self.assertEqual(Options.load(window.settings_path).language, 'tr')
            self.assertIs(ui.board.snapshot, snapshot)
            start.assert_called_once()
            ui.candidates[1].click()
            self.assertEqual(window.study.board.peek().uci(), 'd2d4')
            self.assertIsNone(ui.board.snapshot)
            self.assertFalse(ui.board.markers)
            self.assertEqual(ui.value.text(), '—')
            self.assertTrue(all(c.isHidden() for c in ui.candidates))
            ui.analyze.click()
            self.assertEqual(engine.phase, Phase.PAUSED)

    def test_idle_peer_exit_clears_open_lines_and_all_scores_and_allows_retry(self):
        window, ui, engine = self.window, self.ui, self.window.engine
        marker = self.home / 'started'
        window.binary = [
            getattr(sys, '_base_executable', None) or sys.executable,
            '-I',
            '-S',
            '-B',
            str(Path(__file__).with_name('uci_fixture.py')),
            'normal',
            str(marker),
        ]
        window.request_analysis()
        self.wait(lambda: engine.worker is None and engine.phase == Phase.READY)
        peer = engine.session.engine
        self.assertEqual(peer.transport.get_pid(), int(marker.read_text(encoding='ascii')))
        self.assertEqual(ui.value.text(), '+0.9')
        self.assertTrue(ui.candidates[0].isVisible())
        original = window.study.session()
        # Drop just this test peer while inspecting the completed search.
        # Bound the modal loop even when the disconnect signal goes missing.
        timer = QTimer(window)
        expired = []

        def dismiss():
            expired.append(True)
            for dialog in window.findChildren(LineDialog):
                dialog.reject()

        timer.setSingleShot(True)
        timer.timeout.connect(dismiss)
        timer.start(3500)
        QTimer.singleShot(0, peer.close)
        try:
            window.inspect_line()
        finally:
            timer.stop()
        self.assertTrue(peer.returncode.done())
        self.assertFalse(expired)
        self.assertEqual(engine.phase, Phase.ERROR)
        self.assertIsNone(engine.snapshot)
        self.assertIsNone(ui.board.snapshot)
        self.assertFalse(ui.board.markers)
        self.assertTrue(all(c.isHidden() and c.line is None for c in ui.candidates))
        self.assertTrue(ui.inspect.isHidden())
        self.assertEqual(ui.value.text(), '—')
        self.assertIn('unexpectedly', ui.analysis_hint.text())
        window.language.toggle_button.click()
        self.assertIn('beklenmedik', ui.analysis_hint.text())
        self.assertEqual(window.study.session(), original)
        ui.analyze.click()
        self.wait(lambda: engine.worker is None and engine.phase == Phase.READY)
        self.assertIsNot(engine.session.engine, peer)
        self.assertEqual(ui.value.text(), '+0.9')
        self.assertTrue(ui.candidates[0].isVisible())

    def test_no_shell_or_clipboard_side_effect_of_a_session(self):
        window = self.window
        self.ui.entry.setText('e4')
        self.ui.play.click()
        with patch.object(QApplication, 'clipboard') as clipboard:
            self.ui.copy.click()
            clipboard.return_value.setText.assert_called_once_with(window.study.fen)
            self.assertIn('e3', window.study.fen)
        record = self.home / 'deneme.sfo'
        with patch('study_app.QFileDialog.getSaveFileName', return_value=(str(record), '')):
            window.save_dialog()
        self.assertTrue(record.is_file())
        self.assertFalse(window.study.dirty)
        self.ui.new.click()
        self.assertEqual(window.study.cursor, 0)
        with patch('study_app.QFileDialog.getOpenFileName', return_value=(str(record), '')):
            self.ui.open.click()
            self.wait(lambda: window.reader is None)
        self.assertEqual(window.study.cursor, 1)
        self.assertIsNone(window.binary)
        self.assertTrue(window.engine.idle)

    def test_failed_document_suspends_previous_analysis_until_resume(self):
        window, ui = self.window, self.ui
        window.play('d4')
        before = window.study.session()
        path = self.home / 'bad.pgn'
        path.write_text('1. e4 corrupted e5 *', encoding='utf-8')
        with patch.object(window, 'may_replace', return_value=True) as approve:
            window.open_path(path)
        approve.assert_called_once()
        self.assertFalse(ui.isEnabled())
        self.wait(lambda: window.reader is None)
        self.assertEqual(window.study.session(), before)
        self.assertTrue(window.study.dirty)
        self.assertTrue(ui.isEnabled())
        self.assertEqual(window.engine.phase, Phase.UNAVAILABLE)
        self.assertIsNone(ui.board.snapshot)
        self.assertTrue(ui.notice.isVisible())
        ui.analyze.click()
        self.assertEqual(window.engine.phase, Phase.MISSING)
        self.assertFalse(ui.notice.isVisible())

    def test_save_before_reading_same_document_and_cancel_before_read(self):
        window = self.window
        path = self.home / 'reopen.sfo'
        window.play('d4')
        save_study(window.study, path)
        window.play('d5')
        with patch.object(window, 'may_replace', return_value=False):
            window.open_path(path)
            self.assertIsNone(window.reader)
            self.assertTrue(window.study.dirty)
            self.assertFalse(window.suspended)

        def save():
            self.assertIsNone(window.reader)
            save_study(window.study, path)
            return True

        with patch.object(window, 'may_replace', side_effect=save) as consent:
            window.open_path(path)
            self.wait(lambda: window.reader is None)
            consent.assert_called_once()
        self.assertEqual(window.study.cursor, 2)
        self.assertFalse(window.study.dirty)
        self.assertEqual(window.study.session(), open_study(path).session())

    def test_close_mid_import_never_adopts_abandoned_document_or_reenters_prompt(self):
        window = self.window
        window.play('e4')
        before = window.study.session()
        with (
            patch.object(DocumentReader, 'start'),
            patch.object(window, 'may_replace', return_value=True) as consent,
        ):
            window.open_path(EXAMPLE)
            reader = window.reader
            self.assertFalse(window.close())
            self.assertFalse(window.close())
            consent.assert_called_once()
            reader.study = open_study(EXAMPLE)
            with patch.object(window.engine, 'shutdown', return_value=False):
                window.engine.session.engine = MagicMock()
                reader.finished.emit()
                self.assertEqual(consent.call_count, 2)
                window.engine._set_error('delayed failure')
                window.engine.session.engine = None
        self.assertTrue(window.isVisible())
        self.assertFalse(window.closing)
        self.assertEqual(window.study.session(), before)
        self.assertEqual(window.ui.notice.text(), 'delayed failure')

    def test_import_actual_offscreen_board_at_large_device_scale(self):
        from tools.study_matrix import fixture

        board = chess.Board()
        board.push_san('e4')
        pixel, _ = fixture(self.ui.board, board, True, (707, 671, 21, 1, 2, 'png'))
        path = self.home / 'büyük.png'
        self.assertTrue(pixel.save(str(path)))
        reader = DocumentReader(path, self.home / 'theme.npz')
        reader.run()
        self.assertIsNone(reader.error)
        self.assertEqual(len(reader.choices), 1)
        choice = reader.choices[0]
        self.assertTrue(choice.flipped)
        self.assertTrue(choice.unknown_turn)
        self.assertEqual(choice.board.board_fen(), board.board_fen())

    def test_reference_image_and_untrusted_turn_need_no_live_capture(self):
        window = self.window
        path = self.home / 'başlangıç.png'
        image = render_svg(chess.Board(), flipped=True)
        path.write_bytes(cv2.imencode('.png', cv2.cvtColor(image, cv2.COLOR_RGB2BGR))[1].tobytes())
        window.open_path(path)
        self.wait(lambda: window.reader is None)
        self.assertTrue(window.study.flipped)
        self.assertEqual(window.study.fen, chess.STARTING_FEN)
        self.assertFalse((self.home / 'piece-theme.npz').exists())
        image = render(chess.Board(), flipped=True)
        path.write_bytes(cv2.imencode('.png', cv2.cvtColor(image, cv2.COLOR_RGB2BGR))[1].tobytes())
        with patch.object(window, 'confirm_position', return_value=False) as confirm:
            window.open_path(path)
            self.wait(lambda: window.reader is None)
            proposed = confirm.call_args.args[0][0]
            self.assertTrue(proposed.flipped)
            self.assertTrue(proposed.learned_start)
            self.assertEqual(proposed.board.fen(), chess.STARTING_FEN)
        self.assertFalse((self.home / 'piece-theme.npz').exists())
        board = chess.Board()
        board.push_san('e4')
        image = render_svg(board, False, board.peek())
        path.write_bytes(cv2.imencode('.png', cv2.cvtColor(image, cv2.COLOR_RGB2BGR))[1].tobytes())
        with patch.object(window, 'confirm_position', return_value=False) as confirm:
            window.open_path(path)
            self.wait(lambda: window.reader is None)
            self.assertTrue(confirm.call_args.args[0][0].unknown_turn)
            self.assertEqual(window.study.fen, chess.STARTING_FEN)
            self.assertTrue(window.study.flipped)

    def test_recorded_png_keyboard_selection_preserves_the_only_legal_reply(self):
        board = chess.Board('5r2/8/8/2kpP3/4K3/r7/8/8 w - d6 0 1')
        path = self.home / 'Geçerken alma.png'
        image = render_svg(board, flipped=True)
        path.write_bytes(cv2.imencode('.png', cv2.cvtColor(image, cv2.COLOR_RGB2BGR))[1].tobytes())
        reader = DocumentReader(path, self.home / 'theme.npz')
        reader.run()
        self.assertIsNone(reader.error)
        self.assertIsNone(reader.study)
        self.assertEqual(len(reader.choices), 2)

        def choose(editor):
            editor.show()
            self.app.processEvents()
            editor.orientation.setCurrentIndex(1)
            self.assertEqual(editor.preview.board.board_fen(), board.board_fen())
            self.assertFalse(editor.ok.isEnabled())
            self.assertIsNone(editor.result_board)
            QTest.keyClick(editor.en_passant, Qt.Key.Key_End)
            self.assertTrue(editor.ok.isEnabled())
            self.assertEqual(editor.result_board.ep_square, chess.D6)
            QTest.keyClick(editor.ok, Qt.Key.Key_Space)
            return editor.result()

        with patch.object(PositionDialog, 'exec', new=choose):
            self.assertTrue(self.window.confirm_position(reader.choices, from_image=True))
        self.assertEqual(self.window.study.fen, board.fen(en_passant='fen'))
        self.assertTrue(self.window.study.flipped)
        self.assertEqual([move.uci() for move in self.window.study.board.legal_moves], ['e5d6'])

    def test_image_requires_the_only_en_passant_escape_before_assuming_mate(self):
        prior = chess.Board('5r2/3p4/8/2k1P3/4K3/r7/8/8 b - - 0 1')
        prior.push_san('d5')
        for real, language in ((prior, 'en'), (prior.mirror(), 'tr')):
            self.assertEqual(real.legal_moves.count(), 1)
            self.assertTrue(real.has_legal_en_passant())
            missing = real.copy(stack=False)
            target = chess.square_name(missing.ep_square)
            missing.ep_square = None
            self.assertTrue(missing.is_checkmate())
            for flip in (False, True):
                options = replace(self.window.options, language=language)
                editor = PositionDialog(self.window, options, [PositionChoice(missing, flip)], from_image=True)
                self.addCleanup(editor.close)
                self.assertFalse(editor.ok.isEnabled())
                self.assertIsNone(editor.result_board)
                self.assertFalse(editor.en_passant.isHidden())
                self.assertEqual(
                    editor.en_passant.accessibleName(),
                    'En passant target' if language == 'en' else 'Geçerken alma karesi',
                )
                self.assertEqual(editor.en_passant.count(), 3)
                editor.en_passant.setCurrentIndex(editor.en_passant.findData(target))
                self.assertTrue(editor.ok.isEnabled())
                self.assertIn(editor.en_passant.accessibleName(), editor.en_passant.currentText())
                self.assertIn(target, editor.en_passant.currentText())
                self.assertEqual(editor.result_board.fen(), real.fen())
                self.assertEqual(editor.fen.toPlainText(), real.fen())
                self.assertEqual(editor.flipped, flip)
                editor.en_passant.setCurrentIndex(0)
                self.assertFalse(editor.ok.isEnabled())
                self.assertIsNone(editor.result_board)
                editor.en_passant.setCurrentIndex(editor.en_passant.findData('-'))
                self.assertTrue(editor.ok.isEnabled())
                self.assertTrue(editor.result_board.is_checkmate())
                editor.fen.setPlainText('invalid')
                self.assertTrue(editor.en_passant.isHidden())
                editor.fen.setPlainText(missing.fen())
                self.assertFalse(editor.ok.isEnabled())
                editor.fen.setPlainText(real.fen())
                self.assertEqual(editor.en_passant.currentData(), target)
                self.assertEqual(editor.result_board.fen(), real.fen())
                self.assertIsNone(missing.ep_square)

    def test_en_passant_confirmation_depends_on_turn_orientation_and_document_source(self):
        board = chess.Board('7k/8/8/2pPp3/8/8/8/K7 w - - 0 1')
        choices = [PositionChoice(board, False, True), PositionChoice(board.mirror(), True, True)]
        editor = PositionDialog(self.window, self.window.options, choices, from_image=True)
        self.addCleanup(editor.close)
        for index, targets in ((0, ['c6', 'e6']), (1, ['c3', 'e3'])):
            editor.orientation.setCurrentIndex(index)
            self.assertTrue(editor.en_passant.isHidden())
            editor.side.setCurrentIndex(index + 1)
            self.assertFalse(editor.ok.isEnabled())
            self.assertEqual([editor.en_passant.itemData(i) for i in (2, 3)], targets)
            editor.en_passant.setCurrentIndex(3)
            self.assertTrue(editor.result_board.has_legal_en_passant())
            self.assertEqual(editor.result_board.ep_square, chess.parse_square(targets[1]))
            editor.side.setCurrentIndex(2 - index)
            self.assertTrue(editor.en_passant.isHidden())
            self.assertIsNone(editor.result_board.ep_square)
            editor.side.setCurrentIndex(index + 1)
            self.assertFalse(editor.ok.isEnabled())
            editor.en_passant.setCurrentIndex(1)
            self.assertTrue(editor.ok.isEnabled())
        exact = PositionDialog(self.window, self.window.options, [PositionChoice(board, False)])
        self.addCleanup(exact.close)
        self.assertTrue(exact.en_passant.isHidden())
        self.assertTrue(exact.ok.isEnabled())
        self.assertEqual(exact.result_board.fen(), board.fen())

    def test_incompatible_hidden_double_push_is_cleared_when_an_image_turn_changes(self):
        board = chess.Board('7k/8/8/p1pP4/4pP2/8/8/K7 w - a6 0 1')
        for original in (board, board.mirror()):
            editor = PositionDialog(
                self.window, self.window.options, [PositionChoice(original, False)], from_image=True
            )
            self.addCleanup(editor.close)
            self.assertTrue(editor.en_passant.isHidden())
            self.assertEqual(editor.result_board.ep_square, original.ep_square)
            editor.side.setCurrentIndex(2 if original.turn else 1)
            self.assertEqual(editor.fen.toPlainText().split()[3], '-')
            self.assertFalse(editor.en_passant.isHidden())
            self.assertFalse(editor.ok.isEnabled())
            option = 'f3' if original.turn else 'f6'
            editor.en_passant.setCurrentIndex(editor.en_passant.findData(option))
            self.assertEqual(editor.result_board.ep_square, chess.parse_square(option))
            self.assertTrue(editor.result_board.has_legal_en_passant())
            self.assertNotEqual(original.ep_square, editor.result_board.ep_square)

    def test_fen_dialog_requires_confirmed_side_and_orientation(self):
        board = chess.Board('7k/7p/8/8/8/8/2R5/1K6 w - - 0 1')
        choices = [PositionChoice(board, True, True), PositionChoice(board, False, True)]
        dialog = PositionDialog(self.window, self.window.options, choices, from_image=True)
        self.addCleanup(dialog.close)
        self.assertFalse(dialog.ok.isEnabled())
        dialog.orientation.setCurrentIndex(1)
        self.assertFalse(dialog.ok.isEnabled())
        dialog.side.setCurrentIndex(2)
        self.assertTrue(dialog.ok.isEnabled())
        self.assertFalse(dialog.result_board.turn)
        self.assertFalse(dialog.flipped)
        dialog.fen.setPlainText('broken')
        self.assertFalse(dialog.ok.isEnabled())
        self.assertIsNone(dialog.result_board)
        dialog.fen.setPlainText(chess.STARTING_FEN)
        self.assertTrue(dialog.ok.isEnabled())
        self.assertEqual(dialog.side.currentIndex(), 1)
        self.assertEqual(dialog.result_board.fen(), chess.STARTING_FEN)

    def test_invalid_fen_and_unselected_orientation_never_show_an_old_board(self):
        board = chess.Board()
        board.push_san('e4')
        choices = [PositionChoice(board, True, True), PositionChoice(board, False, True)]
        for lang in ('en', 'tr'):
            with self.subTest(language=lang):
                options = replace(self.window.options, language=lang)
                editor = PositionDialog(self.window, options, choices, from_image=True)
                self.addCleanup(editor.close)
                editor.show()
                self.app.processEvents()
                self.assertFalse(editor.preview.isVisible())
                self.assertFalse(editor.ok.isEnabled())
                editor.orientation.setCurrentIndex(1)
                self.assertTrue(editor.preview.isVisible())
                self.assertEqual(editor.preview.board.board_fen(), board.board_fen())
                self.assertFalse(editor.ok.isEnabled())
                editor.side.setCurrentIndex(2)
                self.assertTrue(editor.ok.isEnabled())
                self.assertEqual(editor.preview.accessibleName(), board.fen(en_passant='fen'))
                editor.fen.setPlainText('1')
                self.assertFalse(editor.preview.isVisible())
                self.assertFalse(editor.ok.isEnabled())
                self.assertIsNone(editor.result_board)
                self.assertTrue(editor.warning.text())
                editor.fen.setPlainText(chess.STARTING_FEN)
                self.assertTrue(editor.preview.isVisible())
                self.assertTrue(editor.ok.isEnabled())
                self.assertEqual(editor.preview.board.fen(), chess.STARTING_FEN)
                editor.side.setCurrentIndex(0)
                self.assertFalse(editor.ok.isEnabled())
                self.assertFalse(editor.preview.isVisible())
                editor.close()

    def test_en_passant_picker_fits_with_orientation_or_reference_confirmation(self):
        screen = MagicMock()
        screen.availableGeometry.return_value = QRect(-802, 100, 802, 496)
        uncertain = chess.Board('7k/8/8/2pPp3/8/8/8/K7 w - - 0 1')
        for lang in ('en', 'tr'):
            options = replace(self.window.options, language=lang)
            for learned in (False, True):
                with (
                    self.subTest(lang=lang, learned=learned),
                    patch.object(PositionDialog, 'screen', return_value=screen),
                ):
                    if learned:
                        choices = [PositionChoice(chess.Board(), False, learned_start=True)]
                    else:
                        choices = [PositionChoice(uncertain, True), PositionChoice(uncertain, False)]
                    dialog = PositionDialog(self.window, options, choices, from_image=True)
                    self.addCleanup(dialog.close)
                    if learned:
                        dialog.fen.setPlainText(uncertain.fen())
                    else:
                        dialog.orientation.setCurrentIndex(1)
                    dialog.show()
                    self.app.processEvents()
                    self.assertEqual(dialog.orientation.isVisible(), not learned)
                    self.assertEqual(dialog.verified.isVisible(), learned)
                    self.assertTrue(dialog.en_passant.isVisible())
                    self.assertFalse(dialog.ok.isEnabled())
                    self.assertLessEqual(dialog.width(), 770)
                    self.assertLessEqual(dialog.height(), 440)
                    self.assertGreaterEqual(dialog.fen.height(), 48)
                    for widget in (dialog.ok, dialog.en_passant, dialog.fen):
                        self.assertTrue(
                            dialog.rect().contains(widget.mapTo(dialog, widget.rect().bottomRight()))
                        )
                    dialog.close()

    def test_dialogs_reserve_frame_space_on_a_short_display(self):
        # Mirror the main window's logical minimum of 770 by 440 plus frame margins.
        screen = MagicMock()
        screen.availableGeometry.return_value = QRect(-802, 100, 802, 496)
        board = chess.Board()
        for lang in ('en', 'tr'):
            options = replace(self.window.options, language=lang)
            for cls, args, extra in (
                (LineDialog, (self.window.study, options, example(board).lines, 0), {}),
                (
                    PositionDialog,
                    (options, [PositionChoice(board, False, learned_start=True)]),
                    {'from_image': True},
                ),
                (SettingsDialog, (options, None, None), {}),
            ):
                with (
                    self.subTest(dialog=cls.__name__, lang=lang),
                    patch.object(cls, 'screen', return_value=screen),
                ):
                    dialog = cls(self.window, *args, **extra)
                    self.addCleanup(dialog.close)
                    dialog.show()
                    self.app.processEvents()
                    self.assertLessEqual(dialog.width(), 770)
                    self.assertLessEqual(dialog.height(), 440)
                    if cls is PositionDialog:
                        self.assertTrue(
                            dialog.rect().contains(dialog.ok.mapTo(dialog, dialog.ok.rect().bottomRight()))
                        )
                        self.assertTrue(dialog.verified.isVisible())
                        self.assertGreaterEqual(dialog.fen.height(), 48)
                    dialog.close()

    def test_sparse_image_does_not_pick_one_of_two_valid_orientations(self):
        board = chess.Board('7k/7p/8/8/8/8/2R5/1K6 w - - 0 1')
        source = self.home / 'endgame.png'
        frame = render_svg(board)
        source.write_bytes(cv2.imencode('.png', cv2.cvtColor(frame, cv2.COLOR_RGB2BGR))[1].tobytes())
        reader = DocumentReader(source, self.home / 'none.npz')
        reader.run()
        self.assertIsNone(reader.error)
        self.assertIsNone(reader.study)
        self.assertEqual({choice.flipped for choice in reader.choices}, {True, False})
        self.assertEqual(reader.choices[0].board.board_fen(), board.board_fen())
        self.assertNotEqual(reader.choices[1].board.board_fen(), board.board_fen())
        self.assertTrue(all(choice.unknown_turn for choice in reader.choices))

    def test_settings_dialog_all_options_and_invalid_saved_settings(self):
        options = self.window.options
        bundled = EngineBinary(Path('bundled.exe'))
        dialog = SettingsDialog(self.window, options, None, bundled)
        self.addCleanup(dialog.close)
        dialog.use_bundled()
        self.assertEqual(dialog.binary, bundled)
        dialog.controls['time_ms'].setValue(1.15)
        dialog.controls['bar_visible'].setChecked(False)
        dialog.controls['candidate_count'].setValue(2)
        self.assertEqual(dialog.values(), replace(options, time_ms=1150, bar_visible=False, candidate_count=2))
        self.window.settings_path.write_text('{"engine":"untrusted.exe"}', encoding='utf-8')
        other = StudyWindow(data_dir=self.home)
        self.addCleanup(other.close)
        self.assertEqual(other.options, Options())
        self.assertIsNone(other.binary)
        self.assertIn('Defaults', other.ui.notice.text())

    def select_reference(self, path, *, apply=True, relearn=False):
        window = self.window
        dialog = SettingsDialog(window, window.options, window.binary, window.bundled)
        with patch('study_widgets.QFileDialog.getOpenFileName', return_value=(str(path), '')):
            dialog.reference_button.click()
        self.assertEqual(dialog.reference, path)
        self.assertEqual(dialog.reference_name.text(), path.name)
        self.assertFalse(dialog.recalibrate.isChecked())
        self.assertFalse(dialog.recalibrate.isHidden())
        dialog.recalibrate.setChecked(relearn)
        choice = QDialog.DialogCode.Accepted if apply else QDialog.DialogCode.Rejected
        with (
            patch('study_app.SettingsDialog', return_value=dialog),
            patch.object(dialog, 'exec', return_value=choice),
        ):
            window.settings()

    def test_reference_settings_are_offline_transactional_and_preserve_analysis(self):
        window = self.window
        window.play('d4')
        before = window.study.session()
        serial = window.engine.serial
        profile = self.home / 'piece-theme.npz'
        path = self.home / 'açılış.png'
        for flipped in (True, False):
            pixels = render(chess.Board(), flipped)
            path.write_bytes(cv2.imencode('.png', cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR))[1].tobytes())
            self.select_reference(path, apply=False)
            self.assertIsNone(window.reader)
            if flipped:
                self.assertFalse(profile.exists())
            with patch('study_app.confirm_reference_side', return_value=flipped) as choose:
                self.select_reference(path)
                self.assertIsNotNone(window.reader)
                self.wait(lambda: window.reader is None)
                self.assertEqual(choose.call_count, int(flipped))
            self.assertTrue(profile.exists())
            self.assertNotIn(path.name, window.settings_path.read_text(encoding='utf-8'))
            self.assertEqual(window.study.session(), before)
            self.assertTrue(window.study.dirty)
            self.assertEqual(window.engine.serial, serial)
            doc = DocumentReader(path, profile)
            doc.run()
            self.assertIsNone(doc.error)
            self.assertEqual(doc.study.fen, chess.STARTING_FEN)
            self.assertEqual(doc.study.flipped, flipped)
        saved = profile.read_bytes()
        with patch('study_app.confirm_reference_side', return_value=None) as choose:
            self.select_reference(path, relearn=True)
            self.wait(lambda: window.reader is None)
        choose.assert_called_once()
        self.assertEqual(profile.read_bytes(), saved)
        pixels = render(window.study.board)
        path.write_bytes(cv2.imencode('.png', cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR))[1].tobytes())
        self.select_reference(path)
        self.wait(lambda: window.reader is None)
        self.assertEqual(profile.read_bytes(), saved)
        self.assertIn('reference', self.ui.notice.text().lower())
        self.assertEqual(window.study.session(), before)
        self.assertEqual(window.engine.serial, serial)
        self.assertFalse(window.suspended)
        self.assertTrue(self.ui.isEnabled())

    def test_reference_save_failure_does_not_replace_a_document(self):
        window = self.window
        window.play('e4')
        before = window.study.session()
        path = self.home / 'start.png'
        path.write_bytes(
            cv2.imencode('.png', cv2.cvtColor(render(chess.Board()), cv2.COLOR_RGB2BGR))[1].tobytes()
        )
        with (
            patch('tracker.BoardTracker.save_profile', side_effect=PermissionError('read-only profile')),
            patch('study_app.confirm_reference_side', return_value=False),
        ):
            self.select_reference(path)
            self.wait(lambda: window.reader is None)
        self.assertIn('read-only profile', self.ui.notice.text())
        self.assertEqual(window.study.session(), before)
        self.assertFalse((self.home / 'piece-theme.npz').exists())
        self.assertFalse(window.suspended)
        self.assertTrue(self.ui.isEnabled())

    def test_cancelled_or_conflicting_side_cannot_calibrate_from_study(self):
        window = self.window
        before = window.study.session()
        path = self.home / 'opening.png'
        path.write_bytes(
            cv2.imencode('.png', cv2.cvtColor(render(chess.Board()), cv2.COLOR_RGB2BGR))[1].tobytes()
        )
        for side in (None, True):
            with patch('study_app.confirm_reference_side', return_value=side) as choose:
                self.select_reference(path)
                self.wait(lambda: window.reader is None)
            choose.assert_called_once()
            self.assertEqual(window.study.session(), before)
            self.assertFalse((self.home / 'piece-theme.npz').exists())
            self.assertFalse(window.suspended)
            self.assertTrue(self.ui.isEnabled())
        self.assertIn('lighter', self.ui.notice.text())

    def test_close_while_reading_reference_discards_uncommitted_samples(self):
        window = self.window
        with patch.object(DocumentReader, 'start'), patch('tracker.BoardTracker.save_profile') as persist:
            self.select_reference(self.home / 'start.png')
            reader = window.reader
            self.assertFalse(window.close())
            reader.reference_sample = {'test': []}
            reader.finished.emit()
            self.app.processEvents()
            persist.assert_not_called()
            self.assertIsNone(window.reader)
            self.assertFalse(window.isVisible())

    def test_labels_settings_and_small_window(self):
        window = self.window
        ui = self.ui
        window.resize(770, 550)
        self.app.processEvents()
        self.assertTrue(ui._compact)
        self.assertEqual(ui.save.text(), '')
        self.assertTrue(ui.save.accessibleName())
        self.assertTrue(ui.flip.accessibleName())
        self.assertGreaterEqual(ui.board.layout_info.pitch, 30)
        before = window.engine.serial
        dialog = MagicMock()
        dialog.exec.return_value = QDialog.DialogCode.Accepted
        dialog.binary = None
        dialog.reference = None
        dialog.values.return_value = replace(window.options, bar_right=True, dark=False)
        with patch('study_app.SettingsDialog', return_value=dialog):
            ui.settings.click()
        self.assertTrue(ui.board.options.bar_right)
        self.assertFalse(ui.board.options.dark)
        self.assertEqual(before, window.engine.serial)
        self.assertEqual(Options.load(window.settings_path), window.options)

    def test_long_plain_annotations_and_title_do_not_expand_compact_layout(self):
        window, ui = self.window, self.ui
        study = Study()
        study.game.headers['Event'] = '<b>Title</b>'
        study.game.comment = 'a' * 4000
        study.game.nags.update((1, 13))
        window.resize(770, 458)
        self.assertTrue(window.adopt(study))
        for _ in range(2):
            self.app.processEvents()
            self.assertEqual(ui.game_title.textFormat(), Qt.TextFormat.PlainText)
            self.assertNotIn('<b>', ui.game_title.toolTip())
            self.assertIn('&lt;b&gt;', ui.game_title.toolTip())
            self.assertLessEqual(window.height(), 458)
            self.assertLessEqual(ui.scroll.widget().width(), ui.scroll.viewport().width())
            self.assertEqual(ui.comment.toPlainText(), '! $13 ' + study.game.comment)
            self.assertGreater(ui.comment.verticalScrollBar().maximum(), 0)
            self.assertTrue(ui.analyze.isVisible())
            window.language.toggle_button.click()

    def test_accessible_selection_and_targets_follow_keyboard_and_language(self):
        board = self.ui.board
        initial = board.accessibleName()
        QTest.keyClick(board, Qt.Key.Key_Space)
        self.assertIn('Selected e2', board.accessibleName())
        self.assertIn('e3, e4', board.accessibleName())
        QTest.keyClick(board, Qt.Key.Key_Escape)
        self.assertEqual(board.accessibleName(), initial)
        self.window.language.toggle_button.click()
        QTest.keyClick(board, Qt.Key.Key_Space)
        self.assertIn('Seçili kare e2', board.accessibleName())
        QTest.mouseClick(board, Qt.MouseButton.RightButton)
        self.assertNotIn('Seçili', board.accessibleName())

    def test_rewind_resets_keyboard_activation_even_when_black_moves_first(self):
        table = self.ui.movelist
        for white in (True, False):
            position = chess.Board()
            if not white:
                position.push_san('e4')
            study = Study.from_board(position.copy(stack=False))
            for token in (['e4'] if white else []) + ['e5', 'Nf3', 'Nc6']:
                study.play(token)
            self.window.study = study
            self.window.refresh(rebuild=True)
            table.setFocus()
            self.app.processEvents()
            self.assertEqual(table.currentItem().data(Qt.ItemDataRole.UserRole), study.cursor)
            QTest.keyClick(table, Qt.Key.Key_Home, Qt.KeyboardModifier.AltModifier)
            self.app.processEvents()
            self.assertEqual(study.cursor, 0)
            self.assertEqual(table.currentItem().data(Qt.ItemDataRole.UserRole), 1)
            self.assertEqual(table.currentColumn(), 1 if white else 2)
            QTest.keyClick(table, Qt.Key.Key_Return)
            self.assertEqual(study.cursor, 1)
            self.assertEqual(study.board.peek().uci(), 'e2e4' if white else 'e7e5')
        self.window.study = Study()
        self.window.refresh(rebuild=True)
        self.assertIsNone(table.currentItem())

    def test_unknown_evaluation_is_spoken_and_visible_as_unavailable(self):
        window = self.window
        root = example(window.study.board)
        line = replace(root.lines[0], evaluation=None)
        for language, missing in [('en', 'No evaluation'), ('tr', 'Değerlendirme yok')]:
            if window.options.language != language:
                window.language.toggle_button.click()
            window.engine.snapshot = replace(root, lines=(line,), recommended=line)
            window.engine.phase = Phase.READY
            window.analysis_changed()
            self.assertEqual(self.ui.value.text(), '—')
            self.assertEqual(self.ui.candidates[0].score, '—')
            self.assertIn(missing, self.ui.value.accessibleName())
            self.assertIn(missing, self.ui.candidates[0].accessibleName())
            viewer = LineDialog(window, window.study, window.options, (line,), 0)
            self.addCleanup(viewer.close)
            self.assertIn(missing, viewer.ranks.itemData(0, Qt.ItemDataRole.AccessibleTextRole))

    def test_accessible_orientation_and_line_choice_in_both_languages(self):
        board = self.ui.board
        for language, white, black, choice in (
            ('en', 'White at the bottom', 'Black at the bottom', 'Choose a candidate move'),
            ('tr', 'Beyaz altta', 'Siyah taşlar altta', 'Aday hamle seç'),
        ):
            with self.subTest(language=language):
                if self.window.options.language != language:
                    self.window.language.toggle_button.click()
                self.assertIn(white, board.accessibleName())
                self.ui.flip.click()
                self.assertIn(black, board.accessibleName())
                self.assertNotIn(white, board.accessibleName())
                self.ui.flip.click()
                self.assertIn(white, board.accessibleName())
                self.assertEqual(board.cursor, chess.E2)
                viewer = LineDialog(
                    self.window, self.window.study, self.window.options, example(board.board).lines, 0
                )
                self.addCleanup(viewer.close)
                self.assertEqual(viewer.ranks.accessibleName(), choice)

    def test_drag_on_a_finished_board_only_moves_the_accessible_cursor(self):
        board = self.ui.board
        moves = []
        board.move_requested.connect(moves.append)
        for flipped in (False, True):
            for placement, terminal in (('K7', True), ('R5K1', False)):
                position = chess.Board(f'7k/8/8/8/8/8/8/{placement} w - - 0 1')
                self.assertTrue(position.is_legal(chess.Move(chess.A1, chess.A2)))
                board.set_position(position, flipped)
                moves.clear()
                with patch.object(self.window, 'play'):
                    QTest.mousePress(
                        board,
                        Qt.MouseButton.LeftButton,
                        pos=board.layout_info.cell(chess.A1).center().toPoint(),
                    )
                    QTest.mouseRelease(
                        board,
                        Qt.MouseButton.LeftButton,
                        pos=board.layout_info.cell(chess.A2).center().toPoint(),
                    )
                self.assertIsNone(board.selected)
                if terminal:
                    self.assertFalse(moves)
                    self.assertEqual(board.cursor, chess.A2)
                    self.assertIn('a2', board.accessibleName())
                    self.assertNotIn('Selected', board.accessibleName())
                    self.assertNotIn('Targets', board.accessibleName())
                else:
                    self.assertEqual([m[0].uci() for m in moves], ['a1a2'])

    def test_inspector_replays_only_the_selected_line_and_does_not_edit(self):
        window = self.window
        board = window.study.board
        before = window.study.session()
        root = example(board)
        lines = (replace(root.lines[0], pv=('e4', 'e5', 'Nf3', 'Nc6')), *root.lines[1:])
        viewer = LineDialog(window, window.study, window.options, lines, 0)
        self.addCleanup(viewer.close)
        self.assertEqual(viewer.preview.board.peek().uci(), 'e2e4')
        viewer.moves.setCurrentRow(4)
        self.assertEqual(viewer.preview.board.peek().uci(), 'b8c6')
        self.assertEqual(viewer.moves.item(4).text(), '2...  Nc6')
        viewer.moves.setCurrentRow(0)
        self.assertEqual(viewer.preview.board.fen(), board.fen())
        viewer.ranks.setCurrentIndex(2)
        self.assertEqual(viewer.preview.board.peek().uci(), 'g1f3')
        self.assertEqual(viewer.moves.count(), 2)
        self.assertIsNone(viewer.preview.snapshot)
        window.engine.snapshot = replace(root, lines=lines)
        window.engine.phase = Phase.READY
        window.analysis_changed()
        self.app.processEvents()
        self.assertTrue(self.ui.inspect.isVisible())
        self.assertTrue(all(not b.grab().isNull() for b in self.ui.candidates))
        with patch.object(LineDialog, 'exec', return_value=0) as shown:
            self.ui.inspect.click()
            shown.assert_called_once()
            window.inspect_line(99)
            shown.assert_called_once()
        self.assertEqual(window.study.session(), before)
        self.assertTrue(window.engine.idle)

    def test_unsaved_dialog_actions_and_fen_import(self):
        window = self.window
        window.play('c4')

        def choose(caption):
            def click():
                box = self.app.activeModalWidget()
                if isinstance(box, QMessageBox):
                    for button in box.buttons():
                        if button.text() == caption:
                            button.click()
                            return
                    box.reject()

            QTimer.singleShot(0, click)

        choose('Cancel')
        self.assertFalse(window.may_replace())
        choose('Discard')
        self.assertTrue(window.may_replace())
        choose('Save')
        with patch('study_app.QFileDialog.getSaveFileName', return_value=(str(self.home / 'saved.sfo'), '')):
            self.assertTrue(window.may_replace())
        self.assertFalse(window.study.dirty)
        editor = MagicMock()
        editor.exec.return_value = QDialog.DialogCode.Accepted
        editor.result_board = chess.Board('7k/P7/8/8/8/8/8/7K w - - 0 1')
        editor.flipped = True
        with patch('study_app.PositionDialog', return_value=editor):
            self.ui.fen.click()
        self.assertTrue(window.study.flipped)
        self.assertTrue(window.study.dirty)
        self.assertEqual(window.study.fen, editor.result_board.fen())
        moves = [m for m in window.study.board.legal_moves if m.promotion]
        with patch('study_app.QMenu') as menu:
            menu.return_value.exec.return_value.data.return_value = 'a7a8n'
            window.play_selection(moves)
            self.assertEqual(menu.return_value.addAction.call_count, 4)
        self.assertEqual(window.study.board.peek().uci(), 'a7a8n')
        self.assertEqual(window.engine.phase, Phase.TERMINAL)
        self.assertEqual(self.ui.value.text(), '1/2-1/2')
        self.assertFalse(self.ui.inspect.isVisible())
        self.assertFalse(self.ui.play.isEnabled())

    def test_cancelled_replacement_and_save_as_fen_cannot_discard_changes(self):
        window, ui = self.window, self.ui
        window.play('e4')
        before = window.study.session()
        with patch.object(window, 'may_replace', return_value=False):
            self.assertFalse(window.adopt(Study()))
            self.assertFalse(window.close())
            self.assertTrue(window.isVisible())
        self.assertEqual(window.study.session(), before)
        with patch('study_app.QFileDialog.getSaveFileName', return_value=(str(self.home / 'out.fen'), '')):
            ui.save.click()
        self.assertTrue(window.study.dirty)
        self.assertIn('Save the study', ui.notice.text())
        path = self.home / 'out.sfo'
        path.write_text('original', encoding='utf-8')
        with patch('study_app.QFileDialog.getSaveFileName', return_value=(str(path.with_suffix('')), '')):
            ui.save.click()
        self.assertEqual(path.read_text(), 'original')
        self.assertTrue(window.study.dirty)

    @unittest.skipUnless(os.environ.get('STOCKFISH_TEST_ENGINE'), 'STOCKFISH_TEST_ENGINE not set')
    def test_visible_offscreen_window_rapid_navigation_and_child_retirement(self):
        window, ui = self.window, self.ui
        window.binary = EngineBinary(Path(os.environ['STOCKFISH_TEST_ENGINE']))
        window.options = replace(window.options, time_ms=110, candidate_count=2)
        window._appearance()
        window.ui.example.click()
        self.wait(lambda: window.reader is None and window.engine.phase == Phase.READY)
        child = window.engine.session.engine
        for ply in (4, 8, 2, 16, 12, 5, 8):
            window.jump(ply)
            self.assertFalse(ui.board.markers)
            self.assertTrue(all(c.line is None for c in ui.candidates))
        self.wait(lambda: window.engine.phase == Phase.READY)
        self.assertIs(child, window.engine.session.engine)
        self.assertEqual(window.study.cursor, 8)
        self.assertEqual(ui.board.snapshot.fen, window.study.board.fen())
        self.assertEqual(len(ui.board.markers), 2)
        self.assertEqual(ui.board.snapshot.evaluation.text, ui.value.text())
        self.assertEqual(ui.value.text(), ui.candidates[0].score)
        self.assertTrue(ui.candidates[2].isHidden())
        self.assertFalse(window.close())
        self.wait(lambda: not window.isVisible())
        self.assertEqual(child.returncode.result(timeout=2), 0)

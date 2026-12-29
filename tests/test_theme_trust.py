"""A picture with the opening occupancy does not identify a new piece set."""

import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import chess
import cv2
import numpy as np
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_board_view import example
from test_tracker import render, render_svg

from auto_app import AutoWindow
from desktop import ReferenceDialog, confirm_reference_side
from engine import Analyzer
from i18n import translate
from piece_templates import import_reference_image, save_reference
from preferences import Options
from recognition import State
from study_import import DocumentReader
from study_widgets import PositionDialog
from tracker import BoardTracker, CalibrationError


def exchanged():
    """Both armies can legally exchange both pairs of rooks and knights."""
    board = chess.Board()
    for san in (
        'Na3 Na6 Rb1 Rb8 Nb5 Nb4 Nd4 Nd5 Nb3 Nb6 Na1 Na8 Nh3 Nh6 Rg1 Rg8 Ng5 Ng4 Ne4 Ne5 Ng3 Ng6 Nh1 Nh8'
    ).split():
        board.push_san(san)
    return board


class ThemeTrustTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.cache = self.home / 'theme.npz'
        self.board = exchanged()
        self.assertEqual(self.board.fen(), 'nrbqkbrn/pppppppp/8/8/8/8/PPPPPPPP/NRBQKBRN w - - 24 13')
        self.picture = render(self.board)
        self.file = self.png('position.png', self.picture)
        settings = QSettings(str(self.home / 'local.ini'), QSettings.Format.IniFormat)
        with patch('auto_app.QSettings', return_value=settings):
            self.window = AutoWindow()
        self.addCleanup(self.window.close)
        self.window.profile_path = self.cache
        self.window.new_game()
        self.window.running = self.window.board_visible = True
        self.enterContext(patch.object(self.window, 'begin_detection'))
        self.enterContext(patch.object(self.window, '_capture', side_effect=AssertionError('No capture')))
        self.start = self.enterContext(patch.object(Analyzer, 'start'))

    def png(self, name, pixels):
        path = self.home / name
        h, w, _ = pixels.shape
        self.assertTrue(QImage(pixels.data, w, h, w * 3, QImage.Format.Format_RGB888).save(str(path)))
        return path

    def read(self):
        doc = DocumentReader(self.file, self.cache)
        doc.run()
        self.assertIsNone(doc.error)
        self.assertIsNone(doc.study, 'A custom set must not turn this position into a new game')
        self.assertEqual(len(doc.choices), 1)
        return doc.choices[0]

    def test_repeated_reads_cannot_certify_an_inferred_opening(self):
        self.assertTrue(self.read().learned_start)
        for _ in range(2):
            self.window.read_position(self.picture)
            self.window.request_analysis()
            self.assertIsNone(self.window.tracker)
            self.assertEqual(self.window.state, State.CONFIRM)
            self.assertFalse(self.window.reference_needed.isHidden())
            self.assertFalse(self.window.last_capture_ok)
            self.assertFalse(self.window.overlay.moves)
            self.assertFalse(self.window.history.text)
            self.assertFalse(self.cache.exists())
            self.assertTrue(self.read().learned_start)
        self.start.assert_not_called()
        with patch('auto_app.QFileDialog.getOpenFileName', return_value=('', '')):
            self.window.choose_reference()
        self.assertEqual(self.window.state, State.CONFIRM)
        self.assertIsNone(self.window.tracker)
        self.assertFalse(self.cache.exists())

    def test_legacy_inferred_cache_never_certifies_a_study_or_tracker(self):
        BoardTracker(self.picture, None, profile_path=self.cache)
        prior = self.cache.read_bytes()
        self.assertIsNotNone(BoardTracker.load_profile(self.cache))
        self.assertTrue(self.read().learned_start)
        self.window.read_position(self.picture)
        self.assertIsNone(self.window.tracker)
        self.assertEqual(self.cache.read_bytes(), prior)
        # The first development marker did not require independent
        # orientation evidence for an unfamiliar imported reference.
        with zipfile.ZipFile(self.cache, 'a') as saved:
            saved.comment = b'Stockfish Overlay: user-supplied standard reference v1'
        self.assertTrue(self.read().learned_start)
        self.window.read_position(self.picture)
        self.assertIsNone(self.window.tracker)

    def test_repeated_prompt_preserves_keyboard_focus_and_generation(self):
        self.window.show()
        self.window.read_position(self.picture)
        self.app.processEvents()
        button = self.window.reference_needed
        button.setFocus()
        self.app.processEvents()
        self.assertTrue(button.hasFocus())
        generation = self.window.generation
        self.window.read_position(self.picture)
        self.app.processEvents()
        self.assertTrue(button.hasFocus())
        self.assertEqual(self.window.generation, generation)
        self.window.stop_tracking()
        self.assertTrue(button.isHidden())

    def test_explicit_opposite_reference_replaces_an_inferred_cache(self):
        BoardTracker(self.picture, None, profile_path=self.cache)
        opening = self.png('başlangıç.png', render(chess.Board(), flipped=True))
        with (
            patch('auto_app.QFileDialog.getOpenFileName', return_value=(str(opening), '')),
            patch('auto_app.confirm_reference_side', return_value=True) as choose,
        ):
            self.window.choose_reference()
        choose.assert_called_once()
        self.window.read_position(self.picture)
        self.assertTrue(self.window.reference_needed.isHidden())
        self.assertEqual(self.window.tracker.board.board_fen(), self.board.board_fen())
        self.assertTrue(self.window.tracker.turn_assumed)
        self.assertFalse(self.window.tracker.board.castling_rights)
        choice = self.read()
        self.assertFalse(choice.learned_start)
        self.assertTrue(choice.unknown_turn)
        self.assertEqual(choice.board.board_fen(), self.board.board_fen())

    def test_disguised_custom_promotions_are_neither_offered_nor_recorded(self):
        root = chess.Board('8/6P1/8/1k6/8/8/8/5K2 w - - 0 1')
        for flipped in (False, True):
            reference = self.png('opening.png', render(chess.Board(), not flipped))
            import_reference_image(reference, None, self.cache, choose_side=lambda _, side=not flipped: side)
            for before in (root, root.mirror()):
                for suffix, offset in (('n', -7), ('b', -4), ('r', -1)):
                    with self.subTest(flipped=flipped, white=before.turn, piece=suffix):
                        after = before.copy()
                        after.push_uci(('g7g8' if before.turn else 'g2g1') + suffix)
                        clean = render(after, flipped)
                        x, y = 90 if flipped else 390, 30 if flipped != before.turn else 450
                        dirty = clean.copy()
                        color = (236, 238, 240) if before.turn else (13, 14, 15)
                        cv2.circle(dirty, (x - 13, y + offset), 5, color, -1, cv2.LINE_AA)
                        tracker = BoardTracker(render(before, flipped), flipped, turn=before.turn,
                                               profile_path=self.cache, remember_theme=False)
                        for _ in range(3):
                            tracker.observe(dirty)
                            self.assertFalse(tracker.last_position_matches)
                            self.assertEqual(tracker.board.fen(), before.fen())
                        reader = DocumentReader(self.png('marked.png', dirty), self.cache)
                        reader.run()
                        self.assertTrue(reader.error)
                        self.assertFalse(reader.choices)
                        self.assertIsNone(reader.study)
                        self.assertIsNone(tracker.observe(clean))
                        self.assertEqual(tracker.observe(clean).moves, [after.peek().uci()])
                        self.assertEqual(tracker.board.fen(), after.fen())
                        original = DocumentReader(self.png('clear.png', clean), self.cache)
                        original.run()
                        self.assertIsNone(original.error)
                        choices = [c.board.board_fen() for c in original.choices if c.flipped == flipped]
                        self.assertEqual(choices, [after.board_fen()])

    def test_an_unverified_orientation_or_theme_cannot_name_a_failed_square(self):
        reference = self.png('opening.png', render(chess.Board()))
        bank = import_reference_image(reference, None, self.cache, choose_side=lambda _: False)
        position = chess.Board('6B1/8/8/1k6/8/8/8/5K2 b - - 0 1')
        for flipped in (False, True):
            frame = render(position, flipped)
            x, y = (90, 450) if flipped else (390, 30)
            cv2.circle(frame, (x - 13, y - 4), 5, (236, 238, 240), -1, cv2.LINE_AA)
            with self.subTest(flipped=flipped, mode='automatic'):
                reader = DocumentReader(self.png('marked.png', frame), self.cache)
                reader.run()
                self.assertEqual(reader.choices, [])
                self.assertIsNone(reader.study)
                self.assertEqual(reader.error, 'Some pieces are unclear. Check for obstructions and the piece set.')
                self.assertIn('taş takımını', translate(reader.error, 'tr'))
            with self.subTest(flipped=flipped, mode='multiple themes'):
                with self.assertRaisesRegex(CalibrationError, 'Some pieces are unclear'):
                    BoardTracker(frame, flipped, profile_path=self.cache, remember_theme=False)
            with self.subTest(flipped=flipped, mode='known'):
                with self.assertRaisesRegex(CalibrationError, '^g8:'):
                    BoardTracker(frame, flipped, templates=bank, remember_theme=False)

    def test_a_dot_cannot_change_a_draw_to_an_analyzed_rook_ending(self):
        reference = self.png('reference.png', render(chess.Board(), True))
        import_reference_image(reference, None, self.cache, choose_side=lambda _: True)
        window = self.window
        window.auto_orientation.setChecked(False)
        window.resync_turn.setCurrentIndex(1)
        board = chess.Board('8/6P1/8/1k6/8/8/8/5K2 w - - 0 1')
        start = render(board)
        window.read_position(start)
        with patch.object(window, '_screenshot', return_value=start):
            window.tick()
            window.tick()
        self.assertTrue(window.last_capture_ok)
        requests = self.start.call_count
        board.push_uci('g7g8b')
        clean = render(board)
        dirty = clean.copy()
        cv2.circle(dirty, (377, 26), 5, (236, 238, 240), -1, cv2.LINE_AA)
        with patch.object(window, '_screenshot', return_value=dirty):
            for _ in range(4):
                window.tick()
        self.assertFalse(window.last_capture_ok)
        self.assertFalse(window.overlay.moves)
        self.assertFalse(window.history.text)
        self.assertIsNone(window.history.path)
        self.assertEqual(window.tracker.board.fen(), board.root().fen())
        with patch.object(window, '_screenshot', return_value=clean):
            window.tick()
            self.assertFalse(window.history.text)
            window.tick()
        self.assertEqual(window.tracker.board.fen(), board.fen())
        self.assertTrue(window.tracker.board.is_insufficient_material())
        self.assertTrue(window.history.text.endswith('1. g8=B'))
        self.assertNotIn('g8=R', window.history.path.read_text(encoding='utf-8'))
        self.assertEqual(self.start.call_count, requests)

    def test_dark_white_reference_must_not_invert_the_game(self):
        for flipped in (False, True):
            with self.subTest(flipped=flipped):
                image = render(chess.Board(), flipped)
                light = np.all(image == 235, axis=2)
                dark = np.all(image == 12, axis=2)
                image[light] = (23, 24, 25)
                image[dark] = (227, 228, 229)
                opening = self.png('inverted.png', image)
                with (
                    patch('auto_app.QFileDialog.getOpenFileName', return_value=(str(opening), '')),
                    patch('auto_app.confirm_reference_side', return_value=flipped) as choose,
                ):
                    self.window.choose_reference()
                self.assertFalse(self.cache.exists())
                choose.assert_called_once()
                self.assertIn('lighter', self.window.status.text())
                self.window.read_position(image)
                self.assertEqual(self.window.state, State.CONFIRM)
                self.assertIsNone(self.window.tracker)
                self.start.assert_not_called()

    def test_return_does_not_default_to_an_army_in_the_reference_dialog(self):
        preview = QImage(str(self.file))
        self.assertFalse(preview.isNull())
        opened = []

        def press_return():
            for dialog in self.window.findChildren(ReferenceDialog):
                if dialog.isVisible():
                    opened.append(dialog)
                    QTest.keyClick(dialog, Qt.Key.Key_Return)
                    if dialog.isVisible():
                        dialog.reject()

        QTimer.singleShot(0, press_return)
        self.assertIsNone(confirm_reference_side(self.window, preview))
        self.assertEqual(len(opened), 1)
        self.assertIsNone(opened[0].side)

    def test_recognized_nonopening_cannot_be_saved_as_a_new_reference(self):
        for draw in (render_svg, render):
            for flipped in (True, False):
                with self.subTest(draw=draw.__name__, flipped=flipped):
                    opening = self.png('opening.png', draw(chess.Board(), flipped))
                    import_reference_image(opening, flipped, self.cache)
                    prior = self.cache.read_bytes()
                    exchanged_photo = self.png('exchanged.png', draw(self.board, flipped))
                    with self.assertRaises(CalibrationError):
                        import_reference_image(exchanged_photo, flipped, self.cache)
                    self.assertEqual(self.cache.read_bytes(), prior)
                    reader = DocumentReader(exchanged_photo, self.cache, reference=True)
                    reader.run()
                    self.assertIsNotNone(reader.error)
                    self.assertIsNone(reader.reference_sample)
                    self.assertEqual(self.cache.read_bytes(), prior)

    def test_reference_cancel_preserves_cache_and_approval_describes_original_bytes(self):
        opening = self.png('opening.png', render(chess.Board()))
        self.cache.write_bytes(b'prior')
        with self.assertRaisesRegex(CalibrationError, 'Orientation uncertain'):
            import_reference_image(opening, None, self.cache)
        with (
            patch('auto_app.QFileDialog.getOpenFileName', return_value=(str(opening), '')),
            patch('auto_app.confirm_reference_side', return_value=None) as choose,
        ):
            self.window.choose_reference()
        self.assertEqual(self.cache.read_bytes(), b'prior')
        self.assertIsNone(self.window.tracker)
        preview = choose.call_args.args[1]
        self.assertEqual(preview.size().width(), 240)
        self.assertFalse(preview.isNull())
        for button, expected in [('cancel', None), ('white', False), ('black', True)]:
            dialog = ReferenceDialog(self.window, preview, self.window.language.text)
            self.addCleanup(dialog.close)
            self.assertIsNone(dialog.side)
            self.assertTrue(dialog.cancel.isDefault())
            self.assertFalse(dialog.white.isDefault())
            self.assertFalse(dialog.black.isDefault())
            getattr(dialog, button).click()
            self.assertIs(dialog.side, expected)

        def swap_photo(image):
            self.assertEqual(image, preview)
            opening.write_bytes(self.file.read_bytes())
            return False

        import_reference_image(opening, None, self.cache, choose_side=swap_photo)
        self.assertEqual(self.read().board.board_fen(), self.board.board_fen())
        with patch('auto_app.confirm_reference_side', side_effect=AssertionError('Recognized theme')):
            self.window.read_position(self.picture)
            self.assertEqual(self.window.tracker.board.board_fen(), self.board.board_fen())

    def test_incorrect_first_reference_can_be_corrected_only_with_new_confirmation(self):
        import_reference_image(self.file, False, self.cache)
        prior = self.cache.read_bytes()
        good = self.png('starting-board.png', render(chess.Board(), True))
        reader = DocumentReader(good, self.cache, reference=True)
        reader.run()
        self.assertIsNotNone(reader.error)
        self.assertIsNone(reader.reference_sample)
        retry = DocumentReader(good, self.cache, reference=True, recalibrate=True)
        retry.run()
        self.assertIsNone(retry.error)
        self.assertTrue(retry.reference_sample.inferred_side)
        self.assertIsNone(save_reference(self.cache, retry.reference_sample, choose_side=lambda image: None))
        self.assertEqual(self.cache.read_bytes(), prior)
        save_reference(self.cache, retry.reference_sample, choose_side=lambda image: True)
        self.assertEqual(self.read().board.board_fen(), self.board.board_fen())

    def test_new_theme_must_not_erase_previous_history_or_current_reference(self):
        start = render_svg(chess.Board())
        import_reference_image(self.png('reference.png', start), False, self.cache)
        saved = self.cache.read_bytes()
        self.window.read_position(start)
        tracker = self.window.tracker
        tracker.board.push_san('e4')
        self.window.record_moves(1)
        history = self.window.history.path
        self.window.last_capture_ok = True
        self.window.request_analysis()
        self.assertEqual(self.start.call_count, 1)
        old = self.window.worker
        old.snapshot.emit(example(old.position, ('e7e5',), (20,)))
        self.assertTrue(self.window.overlay.moves)
        with patch.object(self.window, '_screenshot', return_value=self.picture):
            self.window.resync_position()
            self.window.tick()
        self.assertIs(self.window.tracker, tracker)
        self.assertEqual(self.window.state, State.CONFIRM)
        self.assertFalse(self.window.last_capture_ok)
        old.snapshot.emit(example(old.position, ('e7e5',), (20,)))
        self.assertFalse(self.window.overlay.moves)
        self.assertEqual(self.window.history.text, '1. e4')
        self.assertEqual(history.read_text().strip(), '1. e4')
        self.assertEqual(self.cache.read_bytes(), saved)
        self.assertEqual(self.start.call_count, 1)
        self.assertTrue(self.read().learned_start)

    def test_inferred_opening_requires_explicit_verification_after_edits(self):
        dialog = PositionDialog(None, Options(), [self.read()], from_image=True)
        self.addCleanup(dialog.close)
        self.assertFalse(dialog.ok.isEnabled())
        self.assertIsNone(dialog.result_board)
        dialog.verified.click()
        self.assertTrue(dialog.ok.isEnabled())
        dialog.fen.setPlainText(self.board.fen())
        self.assertFalse(dialog.ok.isEnabled())
        self.assertIsNone(dialog.result_board)
        dialog.verified.click()
        self.assertTrue(dialog.ok.isEnabled())
        self.assertEqual(dialog.result_board.fen(), self.board.fen())

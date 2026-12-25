"""A picture with the opening occupancy does not identify a new piece set."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chess
from PySide6.QtCore import QSettings
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from test_tracker import render, render_svg

from auto_app import AutoWindow
from engine import Analyzer
from piece_templates import import_reference_image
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
        with patch('auto_app.QFileDialog.getOpenFileName', return_value=(str(opening), '')):
            self.window.choose_reference()
        self.window.read_position(self.picture)
        self.assertTrue(self.window.reference_needed.isHidden())
        self.assertEqual(self.window.tracker.board.board_fen(), self.board.board_fen())
        self.assertTrue(self.window.tracker.turn_assumed)
        self.assertFalse(self.window.tracker.board.castling_rights)
        choice = self.read()
        self.assertFalse(choice.learned_start)
        self.assertTrue(choice.unknown_turn)
        self.assertEqual(choice.board.board_fen(), self.board.board_fen())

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
                    self.assertIsNone(reader.reference_bank)
                    self.assertEqual(self.cache.read_bytes(), prior)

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
        old.variations.emit([dict(uci='e7e5', san='e5', score='+0.2')])
        self.assertTrue(self.window.overlay.moves)
        with patch.object(self.window, '_screenshot', return_value=self.picture):
            self.window.resync_position()
            self.window.tick()
        self.assertIs(self.window.tracker, tracker)
        self.assertEqual(self.window.state, State.CONFIRM)
        self.assertFalse(self.window.last_capture_ok)
        old.variations.emit([dict(uci='e7e5', san='e5', score='+0.2')])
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

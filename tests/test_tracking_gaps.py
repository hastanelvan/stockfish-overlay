"""Practice must re-establish visual continuity after missed timers or prolonged capture."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import chess
import cv2
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from test_board_view import example
from test_tracker import render, render_svg

from auto_app import AutoWindow
from board_locator import BoardRegion
from engine import Analyzer
from recognition import State
from study_files import open_study
from tracker import BoardTracker


class TrackingGapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.now = 1000.0
        self.enterContext(patch('auto_app.time', SimpleNamespace(monotonic=lambda: self.now)))
        settings = QSettings(str(self.home / 'private.ini'), QSettings.Format.IniFormat)
        self.enterContext(patch('auto_app.QSettings', return_value=settings))
        self.starts = self.enterContext(patch.object(Analyzer, 'start'))
        window = self.window = AutoWindow()
        self.addCleanup(window.close)
        self.enterContext(patch.object(window, '_capture', side_effect=AssertionError('No display capture')))
        self.enterContext(patch.object(window, 'begin_detection'))
        self.shows = self.enterContext(patch.object(window.overlay, 'show'))
        window.profile_path = self.home / 'theme.npz'
        window.engine.setText(__file__)
        window.new_game()
        window.start_tracking()
        window.timer.stop()
        self.board = chess.Board()
        window.board_visible = True
        window.read_position(render_svg(self.board))
        self.sample(2)
        self.assertEqual(window.worker.position.fen(), self.board.fen())

    def sample(self, count=1, *, capture_delay=0.0):
        image = render_svg(self.board)

        def capture():
            self.now += capture_delay
            return image

        with patch.object(self.window, '_screenshot', side_effect=capture):
            for _ in range(count):
                self.now += 0.1
                self.window.tick()

    def offer_region(self, lastmove=None):
        window = self.window
        screen = window.selected_display
        geometry = screen.geometry()
        window.detect_geometry = (geometry, geometry.width(), geometry.height(), screen.devicePixelRatio())
        region = BoardRegion(0, 0, 480)
        with patch.object(window, '_screenshot', return_value=render_svg(self.board, lastmove=lastmove)):
            window.detection_done(region, window.locator_generation)
            self.assertFalse(window.board_visible)
            window.detection_done(region, window.locator_generation)

    def relocalize(self):
        window = self.window
        self.offer_region()
        self.assertTrue(window.board_visible)
        self.assertFalse(window.last_capture_ok)

    def locate(self, image, x=0, *, repeat=1):
        window = self.window
        region = BoardRegion(x, 0, 480)
        with patch.object(window, '_screenshot', return_value=image) as capture:
            for _ in range(repeat):
                window.detection_done(region, window.locator_generation)
        capture.assert_called_once_with()

    def prepare_periodic_check(self):
        self.relocalize()
        self.sample(2)
        window = self.window
        window.worker.snapshot.emit(example(window.worker.position, ('e2e4',), (40,)))
        self.assertEqual(window.overlay.moves, ['e2e4'])
        self.assertIn('+0.4', window.status.text())

    def test_periodic_crop_clears_stale_analysis_without_confirming_a_move(self):
        self.prepare_periodic_check()
        window = self.window
        worker = window.worker
        generation = window.generation
        self.locate(render_svg(self.board))
        self.assertEqual(window.generation, generation)
        self.assertEqual(window.overlay.moves, ['e2e4'])
        self.assertIs(window.worker, worker)
        self.board.push_san('e3')
        self.locate(render_svg(self.board, lastmove=self.board.peek()))
        self.assertFalse(window.last_capture_ok)
        self.assertEqual(window.state, State.VALIDATING)
        self.assertFalse(window.overlay.moves)
        self.assertNotIn('+0.4', window.status.text())
        worker.snapshot.emit(example(worker.position, ('g1f3',), (20,)))
        self.assertFalse(window.overlay.moves)
        self.assertNotIn('+0.2', window.status.text())
        self.assertFalse(window.history.text)
        self.assertFalse(window.tracker.board.move_stack)
        # More locator callbacks must not supply either of the two timer
        # votes, and a matching preview cannot erase a genuine first vote.
        self.locate(render_svg(self.board))
        self.sample()
        self.locate(render_svg(self.board))
        self.assertFalse(window.history.text)
        self.assertFalse(window.last_capture_ok)
        self.sample()
        self.assertEqual(window.history.text, '1. e3')
        self.assertEqual(window.worker.position.fen(), self.board.fen())

    def test_periodic_clear_crop_cannot_shorten_recovery_after_obstruction(self):
        self.prepare_periodic_check()
        window = self.window
        starts = self.starts.call_count
        self.locate(self.covered_bishop())
        self.assertFalse(window.last_capture_ok)
        self.assertFalse(window.overlay.moves)
        self.locate(render_svg(self.board))
        self.sample()
        self.locate(render_svg(self.board))
        self.assertFalse(window.last_capture_ok)
        self.assertEqual(self.starts.call_count, starts)
        self.sample()
        self.assertTrue(window.last_capture_ok)
        self.assertEqual(self.starts.call_count, starts + 1)

    def test_preview_alone_never_confirms_orientation(self):
        self.prepare_periodic_check()
        window = self.window
        flipped = render_svg(self.board, flipped=True)
        for _ in range(3):
            self.locate(flipped)
        self.assertFalse(window.last_capture_ok)
        self.assertFalse(window.tracker.black_bottom)
        self.assertFalse(window.overlay.moves)
        with patch.object(window, '_screenshot', return_value=flipped):
            window.tick()
            self.assertFalse(window.tracker.black_bottom)
            window.tick()
        self.assertTrue(window.tracker.black_bottom)
        self.assertTrue(window.last_capture_ok)
        self.assertFalse(window.history.text)

    def check_intermediate_crop(self, relocated):
        # The end diagram alone is also compatible with 1.e4 a6, White to move.
        self.prepare_periodic_check()
        window = self.window
        requests = self.starts.call_count
        self.board.push_san('e3')
        self.locate(
            render_svg(self.board, lastmove=self.board.peek()),
            64 if relocated else 0,
            repeat=2 if relocated else 1,
        )
        window.suspend_tracking()
        self.board.push_san('a6')
        self.board.push_san('e4')
        self.assertFalse(self.board.turn)
        frame = render_svg(self.board, flipped=True)
        self.locate(frame, 96, repeat=2)
        with patch.object(window, '_screenshot', return_value=frame):
            for _ in range(3):
                window.tick()
        self.assertEqual(window.state, State.CONFIRM)
        self.assertFalse(window.last_capture_ok)
        self.assertEqual(window.tracker.board.fen(), chess.STARTING_FEN)
        self.assertFalse(window.history.text)
        self.assertFalse(window.overlay.moves)
        self.assertEqual(self.starts.call_count, requests)

    def test_periodic_check_keeps_a_contradictory_intermediate_board(self):
        self.check_intermediate_crop(False)

    def test_relocated_crop_keeps_a_contradictory_intermediate_board(self):
        self.check_intermediate_crop(True)

    def test_repeated_forward_preview_does_not_certify_an_old_castling_state(self):
        self.relocalize()
        self.sample(2)
        for move in 'Nf3 Nf6 Ng1 Ng8'.split():
            self.board.push_san(move)
            self.sample(2)
        window = self.window
        verified = self.board.copy()
        saved = window.history.path.read_bytes()
        count = self.starts.call_count
        self.board.push_san('Nf3')
        self.locate(render_svg(self.board))
        for move in 'Nf6 Rg1 Ng8 Rh1 Nf6 Ng1 Ng8'.split():
            self.board.push_san(move)
        self.sample(3)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertEqual(self.starts.call_count, count)
        self.assertFalse(window.last_capture_ok)
        self.assertFalse(window.overlay.moves)
        self.assertEqual(window.tracker.board.fen(), verified.fen())
        self.assertEqual(window.history.path.read_bytes(), saved)
        with patch.object(window, '_screenshot', return_value=render_svg(self.board)):
            window.resync_position()
        self.sample(2)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertEqual(self.starts.call_count, count)
        window.resync_turn.setCurrentIndex(1)
        window.castling.setText(self.board.castling_xfen())
        with patch.object(window, '_screenshot', return_value=render_svg(self.board)):
            window.resync_position()
        self.sample(2)
        self.assertEqual(window.state, State.READY)
        self.assertEqual(window.worker.position.castling_xfen(), 'Qkq')
        self.assertEqual(self.starts.call_count, count + 1)

    def reach_opening_without_short_castling(self):
        for move in 'Nf3 Nf6 Rg1 Ng8 Rh1 Nf6 Ng1 Ng8'.split():
            self.board.push_san(move)
            self.sample(2)
        self.assertEqual(self.board.board_fen(), chess.STARTING_BOARD_FEN)
        self.assertEqual(self.board.castling_xfen(), 'Qkq')
        self.assertEqual(self.window.tracker.board.fen(), self.board.fen())

    def test_blank_reset_after_a_conflict_cannot_grant_castling_in_history_or_analysis(self):
        self.relocalize()
        self.sample(2)
        self.reach_opening_without_short_castling()
        window = self.window
        saved = window.history.path.read_bytes()
        requests = self.starts.call_count
        verified = self.board.copy()
        self.board.push_san('Nc3')
        self.locate(render_svg(self.board))
        for move in 'Nc6 Nb1 Nb8'.split():
            self.board.push_san(move)
        self.sample(3)
        self.assertEqual(window.state, State.CONFIRM)
        with patch.object(window, '_screenshot', return_value=render_svg(self.board)):
            window.resync_position()
        self.sample(3)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertIn('castling rights', window.status.text())
        window.language.toggle_button.click()
        self.assertIn('rok hak', window.status.text())
        self.assertTrue(window.recovery_panel.isChecked())
        self.assertFalse(window.last_capture_ok)
        self.assertFalse(window.resync_retry)
        self.assertFalse(window.overlay.moves)
        self.assertEqual(self.starts.call_count, requests)
        self.assertEqual(window.tracker.board.fen(), verified.fen())
        self.assertEqual(window.tracker.board.move_stack, verified.move_stack)
        self.assertEqual(window.history.path.read_bytes(), saved)
        window.resync_turn.setCurrentIndex(1)
        window.castling.setText('Qkq')
        with patch.object(window, '_screenshot', return_value=render_svg(self.board)):
            window.resync_button.click()
        self.sample(2)
        self.assertEqual(window.state, State.READY)
        self.assertEqual(window.worker.position.castling_xfen(), 'Qkq')
        self.assertFalse(window.worker.position.move_stack)
        for move in 'e4 e5 Nf3 Nc6 Bc4 Bc5'.split():
            self.board.push_san(move)
            self.sample(2)
        study = open_study(window.history.path)
        study.select(len(study.games) - 1)
        study.end()
        for position in (window.tracker.board, window.worker.position, study.board):
            self.assertEqual(position.fen().split()[:4], self.board.fen().split()[:4])
            self.assertNotIn(chess.Move.from_uci('e1g1'), position.legal_moves)

    def test_a_turn_only_edit_cannot_restore_rights_even_after_a_theme_change(self):
        self.reach_opening_without_short_castling()
        window = self.window
        requests = self.starts.call_count
        reference = BoardTracker.learn_reference(render(chess.Board()))
        BoardTracker.save_profile(window.profile_path, reference, reference=True)
        for draw in (render_svg, render):
            with self.subTest(draw=draw.__name__):
                window.resync_turn.setCurrentIndex(1)
                image = draw(self.board)
                with patch.object(window, '_screenshot', return_value=image):
                    window.resync_position()
                self.assertEqual(window.state, State.CONFIRM)
                self.assertIn('castling rights', window.status.text())
                self.assertEqual(window.tracker.board.fen(), self.board.fen())
                self.assertFalse(window.resync_retry)
                self.assertEqual(self.starts.call_count, requests)

    def offer_marked_opening(self):
        window = self.window
        window.stop_tracking()
        window.new_game_button.click()
        window.trust_highlights.setChecked(True)
        window.start_tracking()
        window.timer.stop()
        self.board = chess.Board()
        for move in 'Nf3 Nf6 Rg1 Ng8 Rh1 Nf6 Ng1 Ng8'.split():
            self.board.push_san(move)
        self.offer_region(lastmove=self.board.peek())
        self.assertEqual(window.state, State.CONFIRM)
        self.assertIn('castling rights', window.status.text())
        self.assertIsNone(window.tracker)

    def test_fading_startup_marks_cannot_answer_the_castling_question(self):
        window = self.window
        requests = self.starts.call_count
        self.offer_marked_opening()
        window.suspend_tracking()
        self.relocalize()
        for turn in (0, 1):
            window.resync_turn.setCurrentIndex(turn)
            with patch.object(window, '_screenshot', return_value=render_svg(self.board)):
                window.resync_button.click()
            self.sample(3)
            self.assertEqual(window.state, State.CONFIRM)
            self.assertIn('castling rights', window.status.text())
            self.assertIsNone(window.tracker)
            self.assertFalse(window.resync_retry)
            self.assertEqual(self.starts.call_count, requests)
        window.resync_turn.setCurrentIndex(1)
        window.castling.setText('Qkq')
        with patch.object(window, '_screenshot', return_value=render_svg(self.board)):
            window.resync_button.click()
        self.sample(2)
        self.assertEqual(window.worker.position.castling_xfen(), 'Qkq')
        self.assertEqual(self.starts.call_count, requests + 1)

    def test_a_new_session_does_not_inherit_an_unanswered_opening_question(self):
        self.offer_marked_opening()
        window = self.window
        window.stop_tracking()
        window.new_game_button.click()
        window.start_tracking()
        window.timer.stop()
        self.board = chess.Board()
        self.relocalize()
        self.sample(2)
        self.assertEqual(window.state, State.READY)
        self.assertEqual(window.worker.position.fen(), chess.STARTING_FEN)

    def test_a_different_diagram_does_not_need_the_old_opening_answer(self):
        self.offer_marked_opening()
        window = self.window
        self.board.push_san('e4')
        window.resync_turn.setCurrentIndex(2)
        with patch.object(window, '_screenshot', return_value=render_svg(self.board)):
            window.resync_button.click()
        self.sample(2)
        self.assertFalse(window.opening_rights_pending)
        self.assertEqual(window.tracker.board.board_fen(), self.board.board_fen())
        self.assertEqual(window.state, State.CONFIRM)
        self.assertEqual(window.tracker.castling_options, 'KQkq')
        self.assertFalse(window.overlay.moves)
        window.castling.setText('-')
        with patch.object(window, '_screenshot', return_value=render_svg(self.board)):
            window.resync_button.click()
        self.sample(2)
        self.assertEqual(window.state, State.READY)
        self.assertEqual(window.worker.position.board_fen(), self.board.board_fen())
        self.assertFalse(window.worker.position.castling_rights)

    def prepare_ep_position(self):
        self.relocalize()
        self.sample(2)
        window = self.window
        for san in 'e4 a6 e5 d5'.split():
            self.board.push_san(san)
            self.sample(2)
        self.assertTrue(window.tracker.board.has_legal_en_passant())

    def covered_bishop(self):
        original = render_svg(self.board)
        ink = original.copy()
        cv2.ellipse(ink, (319, 454), (11, 8), 33, 0, 360, (237, 237, 237), -1, cv2.LINE_AA)
        return cv2.addWeighted(original, 0.51, ink, 0.49, 0)

    def prepare_ep_retry(self):
        self.prepare_ep_position()
        window = self.window
        marked = self.covered_bishop()
        window.resync_turn.setCurrentIndex(1)
        window.castling.setText('KQkq')
        window.en_passant.setText('d6')
        with patch.object(window, '_screenshot', return_value=marked):
            window.resync_position()
            window.tick()
        self.assertIsNotNone(window.retry_target)
        self.assertTrue(window.resync_retry)
        self.assertEqual(window.last_resync_attempt, self.now)

    def test_failed_manual_reread_does_not_display_ready(self):
        self.prepare_ep_retry()
        self.assertFalse(self.window.last_capture_ok)
        self.assertNotEqual(self.window.state, State.READY)

    def test_reimported_reference_cannot_erase_evidence_of_a_covered_bishop(self):
        self.prepare_ep_position()
        window = self.window
        count = self.starts.call_count
        self.board.push_san('Nf3')
        path = self.home / 'reference.png'
        reference = cv2.cvtColor(render_svg(chess.Board()), cv2.COLOR_RGB2BGR)
        ok, encoded = cv2.imencode('.png', reference)
        self.assertTrue(ok)
        path.write_bytes(encoded.tobytes())
        with patch.object(window, '_screenshot', return_value=self.covered_bishop()):
            for _ in range(3):
                window.tick()
            self.assertFalse(window.last_capture_ok)
            with (
                patch('auto_app.QFileDialog.getOpenFileName', return_value=(str(path), '')),
                patch('auto_app.confirm_reference_side', side_effect=AssertionError('unexpected prompt')),
            ):
                window.choose_reference()
            self.assertTrue(window.profile_path.is_file())
            for _ in range(4):
                window.tick()
            self.assertFalse(window.last_capture_ok)
            self.assertEqual(window.history.text, '1. e4 a6 2. e5 d5')
            self.assertEqual(self.starts.call_count, count)
        self.sample(3)
        self.assertTrue(window.last_capture_ok)
        self.assertEqual(window.history.text, '1. e4 a6 2. e5 d5 3. Nf3')
        self.assertEqual(self.starts.call_count, count + 1)

    def test_saved_reference_keeps_pending_retry_suspended_until_clear(self):
        self.prepare_ep_retry()
        window = self.window
        tracker = window.tracker
        tracker.save_profile(window.profile_path, tracker.templates, reference=True)
        reloaded = tracker.load_profile(window.profile_path, reference_only=True)
        self.assertIsNotNone(reloaded)
        self.assertIsNot(reloaded, tracker.templates)
        tracker.change_templates(reloaded)
        starts = self.starts.call_count
        self.now += 0.6
        with patch.object(window, '_screenshot', return_value=self.covered_bishop()):
            for _ in range(4):
                window.tick()
        self.assertTrue(window.resync_retry)
        self.assertFalse(window.last_capture_ok)
        self.assertEqual(self.starts.call_count, starts)
        self.now += 0.6
        self.sample(4)
        self.assertTrue(window.last_capture_ok)
        self.assertTrue(window.worker.position.has_legal_en_passant())
        self.assertEqual(self.starts.call_count, starts + 1)

    def check_retry_veto(self, periodic, *, edit=False):
        self.prepare_ep_retry()
        window = self.window
        requests = self.starts.call_count
        self.board.push_san('Nf3')
        if edit:
            window.castling.setText('-')
            self.now += 0.6
        if periodic:
            self.now += 0.1
            self.locate(render_svg(self.board))
        else:
            self.sample()
        for san in 'Nf6 Ng1 Ng8'.split():
            self.board.push_san(san)
        self.assertEqual(self.board.board_fen(), window.tracker.board.board_fen())
        self.assertFalse(self.board.has_legal_en_passant())
        self.now += 0.6
        self.sample(4)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertFalse(window.resync_retry)
        self.assertFalse(window.last_capture_ok)
        self.assertFalse(window.en_passant.text())
        self.assertIsNone(window.resync_turn.currentData())
        self.assertEqual(self.starts.call_count, requests)
        self.assertEqual(window.history.text, '1. e4 a6 2. e5 d5')
        # The position itself is recognizable again. A blank manual
        # reread must not certify the old stack, turn or expired d6.
        with patch.object(window, '_screenshot', return_value=render_svg(self.board)):
            window.resync_position()
        self.sample(3)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertTrue(window.tracker.turn_assumed)
        self.assertFalse(window.tracker.board.move_stack)
        self.assertIsNone(window.tracker.board.ep_square)
        self.assertFalse(window.tracker.board.castling_rights)
        self.assertEqual(self.starts.call_count, requests)
        window.resync_turn.setCurrentIndex(1)
        window.castling.setText('KQkq')
        window.en_passant.setText('-')
        with patch.object(window, '_screenshot', return_value=render_svg(self.board)):
            window.resync_position()
        self.sample(3)
        self.assertEqual(window.state, State.READY)
        self.assertEqual(window.worker.position.fen().split()[:4], self.board.fen().split()[:4])
        self.assertEqual(self.starts.call_count, requests + 1)

    def test_edited_retry_cannot_restore_previous_rights_on_a_blank_read(self):
        self.check_retry_veto(False, edit=True)

    def test_throttled_retry_cannot_reuse_en_passant_after_a_knight_cycle(self):
        self.check_retry_veto(False)

    def test_periodic_retry_cannot_reuse_en_passant_after_a_knight_cycle(self):
        self.check_retry_veto(True)

    def test_identical_retry_crop_can_resume_after_the_retry_interval(self):
        self.prepare_ep_retry()
        window = self.window
        requests = self.starts.call_count
        self.sample()
        self.locate(render_svg(self.board))
        self.assertTrue(window.resync_retry)
        self.assertEqual(self.starts.call_count, requests)
        self.now += 0.6
        self.sample(4)
        self.assertEqual(window.state, State.READY)
        self.assertTrue(window.worker.position.has_legal_en_passant())
        self.assertEqual(self.starts.call_count, requests + 1)

    def test_first_read_conflict_survives_relocation_until_manual_confirmation(self):
        window = self.window
        window.stop_tracking()
        window.new_game_button.click()
        window.trust_highlights.setChecked(True)
        window.resync_turn.setCurrentIndex(1)
        window.en_passant.setText('-')
        window.start_tracking()
        window.timer.stop()
        requests = self.starts.call_count
        for san in 'e4 a6 e5 d5'.split():
            self.board.push_san(san)
        self.offer_region(lastmove=self.board.peek())
        self.assertIsNone(window.tracker)
        window.suspend_tracking()
        self.relocalize()
        self.sample(8)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertIsNone(window.tracker)
        self.assertFalse(window.en_passant.text())
        self.assertIsNone(window.resync_turn.currentData())
        self.assertEqual(self.starts.call_count, requests)
        window.language.toggle_button.click()
        self.assertIn('son hamle', window.status.text())
        self.assertTrue(window.resync_button.isEnabled())
        window.en_passant.setText('d6')
        window.castling.setText(self.board.castling_xfen())
        with patch.object(window, '_screenshot', return_value=render_svg(self.board)):
            window.resync_button.click()
        self.sample(2)
        self.assertEqual(window.state, State.READY)
        self.assertTrue(window.tracker.board.has_legal_en_passant())
        self.assertEqual(self.starts.call_count, requests + 1)

    def lose_first_capture_with_answers(self):
        window = self.window
        window.stop_tracking()
        window.new_game_button.click()
        window.resync_turn.setCurrentIndex(2)
        window.castling.setText('-')
        window.start_tracking()
        window.timer.stop()
        self.assertIs(window.resync_turn.currentData(), chess.BLACK)
        # The detector returned a board twice, but it vanished before reading.
        with patch('auto_app.BoardLocator.confidence', return_value=0.0):
            self.offer_region()
        self.assertIsNone(window.tracker)
        self.assertFalse(window.board_visible)
        self.assertIsNone(window.resync_turn.currentData())
        self.assertFalse(window.castling.text())
        self.board.push_san('e4')
        self.board.push_san('e5')

    def test_unusable_first_capture_does_not_override_a_declared_opening(self):
        self.lose_first_capture_with_answers()
        calls = self.starts.call_count
        self.relocalize()
        self.sample(4)
        self.assertEqual(self.starts.call_count, calls + 1)
        self.assertEqual(self.window.worker.position.fen(), self.board.fen())
        self.assertEqual(self.window.worker.position.move_stack, self.board.move_stack)

    def test_unusable_first_capture_cannot_leave_settings_for_a_different_board(self):
        self.lose_first_capture_with_answers()
        window = self.window
        # Outside the two-ply opening window, no initial answers may transfer.
        self.board.push_san('Nf3')
        self.board.push_san('Nc6')
        calls = self.starts.call_count
        self.relocalize()
        self.sample(4)
        self.assertEqual(self.starts.call_count, calls)
        self.assertEqual(window.state, State.CONFIRM)

    def test_rewind_after_missed_timers_cannot_append_a_plausible_return_move(self):
        window = self.window
        for san in ('Nf3', 'Nf6', 'Ng1'):
            self.board.push_san(san)
            self.sample(2)
        before = window.tracker.board.copy()
        self.assertEqual(window.history.text, '1. Nf3 Nf6 2. Ng1')
        self.now += 1453.734
        self.board = chess.Board()
        self.sample(2)
        self.assertEqual(window.history.text, '1. Nf3 Nf6 2. Ng1')
        self.assertFalse(window.board_visible)
        self.relocalize()
        self.sample(3)
        self.assertEqual(window.history.path.read_text(encoding='utf8').strip(), '1. Nf3 Nf6 2. Ng1')
        self.assertEqual(window.tracker.board.move_stack, before.move_stack)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertFalse(window.last_capture_ok)
        self.assertEqual(self.starts.call_count, 4)

    def test_votes_must_be_fresh_even_if_capture_itself_was_delayed(self):
        self.board.push_san('e4')
        self.sample()
        window = self.window
        self.assertEqual(window.tracker.streak, 1)
        self.sample(capture_delay=30)
        self.assertEqual(window.history.text, '')
        self.assertEqual(window.tracker.streak, 0)
        self.assertEqual(window.state, State.UNAVAILABLE)
        self.relocalize()
        self.sample()
        self.assertEqual(window.history.text, '')
        self.assertFalse(window.last_capture_ok)
        self.sample()
        self.assertEqual(window.history.text, '1. e4')
        self.assertTrue(window.last_capture_ok)
        self.assertEqual(window.worker.position.fen(), self.board.fen())

    def test_queued_engine_result_delivered_before_resumed_tick_never_shows(self):
        window = self.window
        old = window.worker
        self.now += 60
        old.snapshot.emit(example(old.position, ('e2e4',), (40,)))
        self.assertFalse(window.overlay.moves)
        self.shows.assert_not_called()
        self.assertIsNone(window.last_analyzed_fen)
        self.assertFalse(window.board_visible)
        old.failure.emit('late failure')
        self.assertNotIn('late failure', window.status.text())
        self.relocalize()
        self.sample(2)
        self.assertIsNot(window.worker, old)
        self.assertTrue(window.last_capture_ok)
        self.assertEqual(self.starts.call_count, 2)

    def test_queued_locator_cannot_supply_first_vote_or_keep_old_engine_after_gap(self):
        window = self.window
        old_generation = window.locator_generation
        self.now += 60
        window.detection_done(BoardRegion(0, 0, 480), old_generation)
        self.assertNotEqual(window.locator_generation, old_generation)
        self.assertEqual(window.candidate_count, 0)
        self.assertFalse(window.last_capture_ok)
        self.relocalize()
        window.detection_failed('old detection', old_generation)
        self.sample(2)
        self.assertTrue(window.last_capture_ok)
        self.assertNotIn('old detection', window.status.text())

    def test_settings_after_a_gap_do_not_launch_against_an_old_frame(self):
        self.now += 60
        self.window.seconds.setValue(2)
        self.assertEqual(self.starts.call_count, 1)
        self.assertFalse(self.window.last_capture_ok)

    def test_resumed_read_keeps_user_rights_until_fresh_frames_arrive(self):
        window = self.window
        window.castling.setText('-')
        self.now += 1453.734
        window.resync_position()
        self.assertTrue(window.resync_retry)
        self.assertFalse(window.board_visible)
        self.assertEqual(window.castling.text(), '-')
        self.relocalize()
        self.sample(3)
        self.assertFalse(window.resync_retry)
        self.assertEqual(window.tracker.board.castling_rights, 0)
        self.assertEqual(window.worker.position.castling_rights, 0)

    def test_gap_during_a_correction_cannot_reset_to_an_unseen_position(self):
        window = self.window
        original = window.tracker.board.fen()
        requests = self.starts.call_count
        window.resync_turn.setCurrentIndex(2)
        window.castling.setText('-')
        window.en_passant.setText('-')
        self.now += 60
        window.resync_position()
        self.assertTrue(window.resync_retry)
        self.board.push_san('e4')
        self.board.push_san('e5')
        self.relocalize()
        self.sample(6)
        self.assertEqual(window.tracker.board.fen(), original)
        self.assertFalse(window.resync_retry)
        self.assertIsNone(window.resync_turn.currentData())
        self.assertFalse(window.castling.text())
        self.assertFalse(window.en_passant.text())
        self.assertFalse(window.last_capture_ok)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertEqual(self.starts.call_count, requests)

    def test_delayed_observation_cannot_restore_previous_overlay(self):
        window = self.window
        window.worker.snapshot.emit(example(window.worker.position, ('e2e4',), (40,)))
        self.assertEqual(self.shows.call_count, 1)
        observe = window.tracker.observe

        def pause(image):
            seen = observe(image)
            self.now += 60
            self.board.push_san('e4')
            return seen

        with patch.object(window.tracker, 'observe', side_effect=pause):
            self.sample()
        self.assertEqual(self.shows.call_count, 1)
        self.assertFalse(window.overlay.moves)
        self.assertNotIn('+0.4', window.status.text())
        self.assertEqual(window.state, State.UNAVAILABLE)

    def test_verified_move_before_a_delivery_pause_stays_in_sync_with_history(self):
        self.board.push_san('e4')
        self.sample()
        window = self.window
        observe = window.tracker.observe

        def pause(image):
            seen = observe(image)
            self.assertEqual(seen.moves, ['e2e4'])
            self.now += 60
            return seen

        with patch.object(window.tracker, 'observe', side_effect=pause):
            self.sample()
        self.assertEqual(window.state, State.UNAVAILABLE)
        self.assertFalse(window.last_capture_ok)
        self.assertEqual(window.history.text, '1. e4')
        self.assertEqual(window.tracker.board.move_stack, self.board.move_stack)
        self.assertEqual(self.starts.call_count, 1)
        self.relocalize()
        self.sample(2)
        self.assertEqual(window.history.text, '1. e4')
        self.assertEqual(self.starts.call_count, 2)

    def test_failed_close_cannot_keep_a_ready_position_or_live_controls(self):
        window = self.window
        child = MagicMock()
        child.returncode.result.side_effect = [TimeoutError('closing'), 0]
        window.engine_session.engine = child
        self.assertFalse(window.close())
        self.assertFalse(window.running)
        self.assertEqual(window.state, State.PAUSED)
        self.assertFalse(window.last_capture_ok)
        self.assertFalse(window.board_visible)
        self.assertFalse(window.stop_button.isEnabled())
        self.assertTrue(window.start_button.isEnabled())
        self.assertIs(window.engine_session.engine, child)
        self.assertTrue(window.close())
        self.assertIsNone(window.engine_session.engine)

    def knight_cycles(self, count):
        for move in ('Nf3', 'Nf6', 'Ng1', 'Ng8') * count:
            self.board.push_san(move)
            self.sample(2)
        self.assertEqual(self.window.tracker.board.fen(), self.board.fen())

    def test_blank_read_keeps_a_fivefold_draw_when_history_reopens(self):
        self.knight_cycles(3)
        window = self.window
        saved = window.history.path.read_bytes()
        window.recovery_panel.setChecked(True)
        self.assertTrue(window.resync_button.isEnabled())
        with patch.object(window, '_screenshot', return_value=render_svg(self.board)) as capture:
            window.resync_button.click()
        capture.assert_called_once_with()
        self.assertFalse(window.last_capture_ok)
        self.sample(2)
        self.assertTrue(window.last_capture_ok)
        self.assertEqual(window.history.path.read_bytes(), saved)
        self.knight_cycles(1)
        self.assertTrue(window.tracker.board.is_fivefold_repetition())
        reopened = open_study(window.history.path)
        reopened.select(len(reopened.games) - 1)
        reopened.end()
        self.assertEqual(reopened.fen, self.board.fen())
        self.assertTrue(reopened.board.is_fivefold_repetition())
        self.assertEqual(reopened.board.move_stack, self.board.move_stack)
        self.assertEqual(len(reopened.games), 1)

    def test_delayed_blank_read_only_resumes_the_verified_game(self):
        self.knight_cycles(1)
        window = self.window
        self.now += 60
        window.resync_position()
        self.assertTrue(window.resync_retry)
        self.assertFalse(window.last_capture_ok)
        self.assertIsNone(window.history.last_position)
        self.relocalize()
        self.sample(3)
        self.assertFalse(window.resync_retry)
        self.assertTrue(window.last_capture_ok)
        self.board.push_san('d4')
        self.sample(2)
        self.assertEqual(window.history.text, '1. Nf3 Nf6 2. Ng1 Ng8 3. d4')

    def failed_then_blank(self, rights, *, missing):
        self.knight_cycles(1)
        window = self.window
        saved = window.history.path.read_bytes()
        window.castling.setText(rights)
        if missing:
            with patch.object(window, '_screenshot', side_effect=ValueError('Simulated frame loss.')):
                window.resync_position()
        else:
            with patch.object(window, '_screenshot', return_value=render_svg(self.board)):
                window.resync_position()
        self.assertTrue(window.resync_retry)
        self.assertFalse(window.last_capture_ok)
        self.assertIsNone(window.history.last_position)
        self.assertEqual(window.history.path.read_bytes(), saved)
        window.castling.clear()
        with patch.object(window, '_screenshot', return_value=render_svg(self.board)):
            window.resync_position()
        self.sample(2)
        self.assertTrue(window.last_capture_ok)
        self.assertEqual(window.tracker.board.move_stack, self.board.move_stack)
        self.board.push_san('e4')
        self.sample(2)
        self.assertEqual(window.history.text, '1. Nf3 Nf6 2. Ng1 Ng8 3. e4')

    def test_a_failed_capture_does_not_commit_explicit_rights(self):
        self.failed_then_blank('KQkq', missing=True)

    def test_rejected_rights_do_not_commit_a_reset(self):
        self.failed_then_blank('QK', missing=False)

    def test_invalid_rights_report_syntax_instead_of_uncertain_orientation(self):
        window = self.window
        before = self.starts.call_count
        window.castling.setText('QK')
        with patch.object(window, '_screenshot', return_value=render_svg(self.board)):
            window.resync_position()
        self.assertIn('Castling rights', window.status.text())
        window.language.toggle_button.click()
        self.assertIn('Rok hakları', window.status.text())
        self.assertFalse(window.last_capture_ok)
        self.assertEqual(self.starts.call_count, before)

    def test_explicit_identical_rights_start_a_fresh_game_even_after_a_blank_read(self):
        self.knight_cycles(1)
        window = self.window
        window.castling.setText('KQkq')
        with patch.object(window, '_screenshot', return_value=render_svg(self.board)):
            window.resync_position()
            window.resync_position()
        self.sample(2)
        self.assertTrue(window.last_capture_ok)
        self.assertFalse(window.tracker.board.move_stack)
        self.board = chess.Board()
        self.board.push_san('d4')
        self.sample(2)
        self.assertEqual(window.history.text, f'1. Nf3 Nf6 2. Ng1 Ng8\n\nFEN: {chess.STARTING_FEN}\n1. d4')
        reopened = open_study(window.history.path)
        self.assertEqual(len(reopened.games), 2)
        reopened.select(1)
        reopened.end()
        self.assertEqual(reopened.board.move_stack, self.board.move_stack)
        self.assertFalse(reopened.board.is_repetition(2))

    def test_short_jitter_preserves_a_continuous_repetition(self):
        for san in ('Nf3', 'Nf6', 'Ng1', 'Ng8'):
            self.board.push_san(san)
            self.now += 0.35
            self.sample(2)
        self.assertEqual(self.window.history.text, '1. Nf3 Nf6 2. Ng1 Ng8')
        self.assertEqual(self.window.tracker.board.move_stack, self.board.move_stack)

    def test_retirement_failure_during_restart_keeps_retry_available_across_moves(self):
        window = self.window
        stale = window.worker
        child = MagicMock()
        child.returncode.result.side_effect = [TimeoutError('closing'), TimeoutError('still closing'), 0]
        window.engine_session.engine = child
        with patch.object(stale, 'isRunning', return_value=True):
            window.stop_tracking()
            window.start_tracking()
            window.timer.stop()
        self.assertTrue(window.running and window.retiring_session)
        window.board_visible = True
        window.read_position(render_svg(self.board))
        self.sample(2)
        stale.finished.emit()
        self.assertFalse(window.retry_engine.isHidden())
        self.now += 60
        self.sample()
        self.relocalize()
        self.sample(2)
        self.assertIn('shutdown', window.status.text())
        self.assertFalse(window.retry_engine.isHidden())
        self.board.push_san('e4')
        self.sample(2)
        window.search_changed()
        self.assertFalse(window.retry_engine.isHidden())
        self.assertNotIn('Preparing', window.status.text())
        self.assertEqual(self.starts.call_count, 1)
        self.assertIs(window.engine_session.engine, child)
        self.assertEqual(window.history.text, '1. e4')
        window.retry_engine.click()
        self.assertIs(window.engine_session.engine, child)
        self.assertFalse(window.retry_engine.isHidden())
        self.assertEqual(self.starts.call_count, 1)
        window.retry_engine.click()
        self.assertTrue(window.retry_engine.isHidden())
        self.assertFalse(window.retiring_session)
        self.assertIsNone(window.engine_session.engine)
        self.assertEqual(self.starts.call_count, 2)
        self.assertEqual(window.worker.position.fen(), self.board.fen())

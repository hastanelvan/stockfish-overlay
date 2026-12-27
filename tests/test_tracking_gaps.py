"""Practice must re-establish visual continuity after missed timers or prolonged capture."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import chess
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from test_tracker import render_svg

from auto_app import AutoWindow
from board_locator import BoardRegion
from engine import Analyzer
from recognition import State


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

    def test_first_read_conflict_survives_relocation_until_manual_confirmation(self):
        window = self.window
        window.stop_tracking()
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
        with patch.object(window, '_screenshot', return_value=render_svg(self.board)):
            window.resync_button.click()
        self.sample(2)
        self.assertEqual(window.state, State.READY)
        self.assertTrue(window.tracker.board.has_legal_en_passant())
        self.assertEqual(self.starts.call_count, requests + 1)

    def test_unusable_first_capture_cannot_leave_settings_for_a_different_board(self):
        window = self.window
        window.stop_tracking()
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
        old.variations.emit([dict(uci='e2e4', san='e4', score='+0.4')])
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
        window.worker.variations.emit([dict(uci='e2e4', san='e4', score='+0.4')])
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

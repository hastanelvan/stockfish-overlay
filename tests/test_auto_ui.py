import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import chess
import cv2
import numpy as np
from PySide6.QtCore import QEventLoop, QSettings, QTimer
from PySide6.QtWidgets import QApplication
from test_tracker import render, render_svg

from auto_app import AutoWindow
from engine import Analyzer
from recognition import State


class ScreenWindow(AutoWindow):
    def _capture(self, whole=False):
        if whole:
            return self.pixels.copy()
        area = self.overlay.board_area
        return self.pixels[area.y():area.y()+area.height(),
                           area.x():area.x()+area.width()].copy()


class PracticeFlowTests(unittest.TestCase):
    def test_sicilian_from_display_selection_through_real_workers_and_resume(self):
        app = QApplication.instance() or QApplication([])
        home = Path(self.enterContext(TemporaryDirectory()))
        settings = QSettings(str(home / 'test.ini'), QSettings.Format.IniFormat)
        with patch('auto_app.QSettings', return_value=settings):
            window = ScreenWindow()
        self.addCleanup(window.close)
        window.profile_path = home / 'theme.npz'
        window.engine.setText(__file__)
        command = [getattr(sys, '_base_executable', None) or sys.executable, '-I', '-S', '-B',
                   str(Path(__file__).with_name('uci_fixture.py')), 'sicilian_cutoff', '']
        self.enterContext(patch.object(window, 'engine_choice', return_value=command))
        loop = QEventLoop()
        deadline = QTimer()
        deadline.setSingleShot(True)
        deadline.timeout.connect(loop.quit)

        def make_worker(*args, **kwargs):
            worker = Analyzer(*args, **kwargs)
            worker.finished.connect(loop.quit)
            return worker

        create = self.enterContext(patch('auto_app.Analyzer', side_effect=make_worker))
        board = chess.Board()
        for token in 'e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6'.split():
            board.push_san(token)
        geometry = app.primaryScreen().geometry()
        window.pixels = np.full((geometry.height(), geometry.width(), 3), 40, np.uint8)
        window.pixels[60:540, 120:600] = render_svg(board, flipped=True, lastmove=board.peek())
        window.trust_highlights.setChecked(True)
        window.castling.setText('KQkq')
        for run in (1, 2):
            if run == 1:
                window.display_source.activated.emit(0)
            else:
                window.start_button.click()
            deadline.start(8000)
            loop.exec()
            self.assertTrue(deadline.isActive(), window.status.text())
            deadline.stop()
            self.assertEqual(create.call_count, run)
            self.assertEqual(window.state, State.READY)
            self.assertTrue(window.tracker.black_bottom)
            self.assertEqual(window.worker.position.fen().split()[:4], board.fen().split()[:4])
            self.assertTrue(window.overlay.isVisible(), window.status.text())
            self.assertEqual(window.overlay.moves, ['c1g5', 'd4b3', 'h2h3'])
            self.assertEqual(window.overlay.snapshot.evaluation.cp, 28)
            self.assertEqual([line.evaluation.cp for line in window.overlay.snapshot.lines], [28, 23, 21])
            self.assertEqual([m.text for m in window.overlay.markers], ['+0.3', '+0.2', '+0.2'])
            self.assertIn('1. Bg5 (+0.3)', window.status.text())
            self.assertFalse(window.overlay.bar.isEmpty())
            self.assertFalse(window.recovery_panel.isChecked())
            window.stop_button.click()
            self.assertIsNone(window.engine_session.engine)
            self.assertFalse(window.overlay.isVisible())


@unittest.skipUnless(os.environ.get('STOCKFISH_TEST_ENGINE'), 'STOCKFISH_TEST_ENGINE not set')
class AutoFlowTests(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.profile_path = Path(directory.name) / 'theme.npz'
        settings = QSettings(str(self.profile_path.with_suffix('.ini')), QSettings.Format.IniFormat)
        with patch('auto_app.QSettings', return_value=settings):
            self.window = ScreenWindow()
        self.window.profile_path = self.profile_path
        self.window.engine.setText(os.environ['STOCKFISH_TEST_ENGINE'])
        self.window.seconds.setValue(.15)
        self.addCleanup(self.close_window)

    def close_window(self):
        self.window.close()
        self.app.processEvents()

    def display(self, image, x=140, y=90, size=480):
        geometry = self.app.primaryScreen().geometry()
        screen = np.full((geometry.height(), geometry.width(), 3), 40, dtype=np.uint8)
        screen[y:y+size, x:x+size] = cv2.resize(image, (size, size))
        self.window.pixels = screen

    def until(self, condition, timeout=15):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.app.processEvents()
            if condition():
                return
            time.sleep(.01)
        self.fail(self.window.status.text())

    def test_start_follow_resize_and_resume(self):
        window = self.window
        board = chess.Board()
        self.display(render(board))
        window.new_game()
        window.start_tracking()
        self.until(lambda: window.state == State.CONFIRM)
        self.assertIsNone(window.tracker)
        self.assertIsNone(window.worker)
        self.assertFalse(window.overlay.moves)
        self.assertFalse(self.profile_path.exists())
        reference = self.profile_path.with_suffix('.png')
        png = cv2.imencode('.png', cv2.cvtColor(render(board, flipped=True), cv2.COLOR_RGB2BGR))
        self.assertTrue(png[0])
        reference.write_bytes(png[1].tobytes())
        with patch('auto_app.QFileDialog.getOpenFileName', return_value=(str(reference), '')), \
                patch('auto_app.confirm_reference_side', return_value=True):
            window.choose_reference()
        self.assertTrue(self.profile_path.is_file())
        self.until(lambda: window.tracker is not None and len(window.overlay.moves) == 3)
        self.assertEqual(window.move_history.toPlainText(), '')
        self.assertEqual(window.move_history.placeholderText(), 'No confirmed moves yet.')
        board.push_uci('e2e4')
        self.display(render(board))
        self.until(lambda: window.last_analyzed_fen == board.fen())
        self.assertEqual(window.worker.position.move_stack, board.move_stack)
        tracker, worker, generation = window.tracker, window.worker, window.generation
        arrows = list(window.overlay.moves)
        window.language.toggle_button.click()
        self.assertEqual(window.move_history.toPlainText(), '1. e4')
        self.assertIn('Tam güç', window.status.text())
        self.assertIn('Siyah', window.turn_label.text())
        self.assertIs(window.tracker, tracker)
        self.assertIs(window.worker, worker)
        self.assertEqual(window.generation, generation)
        self.assertEqual(window.overlay.moves, arrows)
        self.assertTrue(window.timer.isActive())
        window.pixels[:] = 40
        self.until(lambda: not window.board_visible)
        self.assertEqual(window.move_history.toPlainText(), '1. e4')
        self.assertFalse(window.overlay.isVisible())
        board.push_uci('e7e5')
        self.display(render(board), 50, 180, 400)
        self.until(lambda: window.board_visible and window.overlay.board_area.width() == 400
                   and window.last_analyzed_fen == board.fen() and window.overlay.isVisible())
        self.assertEqual(window.tracker.board.fen(), board.fen())
        self.assertEqual(window.move_history.toPlainText(), '1. e4 e5')
        window.only_bottom.setChecked(True)
        for move in ('g1f3', 'b8c6'):
            board.push_uci(move)
        self.display(render(board), 50, 180, 400)
        self.until(lambda: window.move_history.toPlainText() == '1. e4 e5 2. Nf3 Nc6')
        saved = window.history.path
        window.stop_tracking()
        self.assertEqual(window.move_history.toPlainText(), '1. e4 e5 2. Nf3 Nc6')
        window.start_tracking()
        self.assertEqual(window.move_history.toPlainText(), '1. e4 e5 2. Nf3 Nc6')
        self.assertFalse(window.overlay.moves)
        self.until(lambda: window.last_analyzed_fen == board.fen())
        self.assertEqual(window.worker.position.move_stack, board.move_stack)
        self.assertEqual(saved.read_text(encoding='utf-8').strip(), '1. e4 e5 2. Nf3 Nc6')
        # With the arrow filter on, the same Stockfish still evaluates both turns.
        engine = window.engine_session.engine
        self.assertIsNotNone(engine)
        for move in ('Bb5', 'a6', 'O-O', 'Nf6'):
            board.push_san(move)
            self.display(render(board), 50, 180, 400)
            self.until(lambda: window.last_analyzed_fen == board.fen())
            self.assertIs(window.engine_session.engine, engine)
            self.assertEqual(window.worker.position.move_stack, board.move_stack)
            self.assertTrue(window.overlay.isVisible())
            self.assertFalse(window.overlay.bar.isEmpty())
            self.assertEqual(window.overlay.snapshot.fen, board.fen())
            self.assertIsNotNone(window.overlay.snapshot.evaluation)
            self.assertEqual(len(window.overlay.moves), 3 if board.turn else 0)

    def test_midgame_strength_change_and_jump(self):
        window = self.window
        board = chess.Board()
        for move in ('e2e4', 'c7c5', 'g1f3', 'd7d6', 'd2d4', 'c5d4', 'f3d4'):
            board.push_uci(move)
        window.black_bottom.setChecked(True)
        self.assertFalse(window.trust_highlights.isChecked())
        # This renderer highlights the actual last move, including both cells.
        window.trust_highlights.setChecked(True)
        window.castling.setText(board.castling_xfen())
        self.display(render_svg(board, flipped=True, lastmove=board.peek()))
        window.strength.setCurrentIndex(window.strength.findData(2500))
        window.start_tracking()
        self.until(lambda: window.worker is not None)
        first_search = window.worker
        self.assertEqual(first_search.elo, 2500)
        self.assertFalse(window.trust_highlights.isEnabled())
        window.strength.setCurrentIndex(window.strength.findData(3500))
        window.human_like.setChecked(True)
        self.until(lambda: window.last_analyzed_fen and window.worker is not first_search)
        self.assertEqual(window.worker.elo, 3500)
        self.assertTrue(window.worker.human_like)
        self.assertIn(window.worker.effective_strength_text, window.status.text())
        self.assertEqual(window.tracker.board.turn, chess.BLACK)
        self.assertEqual(window.tracker.board.board_fen(), board.board_fen())
        self.assertTrue(all(chess.Move.from_uci(m) in board.legal_moves for m in window.overlay.moves))

        board.push_uci('g8f6')
        self.display(render_svg(board, flipped=True, lastmove=board.peek()))
        self.until(lambda: window.tracker.board.board_fen() == board.board_fen() and
                   window.last_analyzed_fen == window.tracker.board.fen())
        history = window.move_history.toPlainText()
        self.assertEqual(history.splitlines()[-1], '1...Nf6')
        endgame = chess.Board('7k/7p/8/8/8/8/2R5/1K6 w - - 0 1')
        self.display(render_svg(endgame, flipped=True))
        # A visible jump cannot authorize overwriting a verified game. Verify
        # the uncertainty path and then explicitly confirm each turn.
        self.until(lambda: window.state == State.CONFIRM)
        self.assertIsNone(window.last_analyzed_fen)
        self.assertFalse(window.overlay.moves)
        self.assertEqual(window.tracker.board.board_fen(), board.board_fen())
        self.assertEqual(window.move_history.toPlainText(), history)
        window.resync_position()
        self.assertTrue(window.tracker.turn_assumed)
        self.assertEqual(window.tracker.board.fen(), endgame.fen())
        self.until(lambda: window.state == State.CONFIRM)
        self.assertIsNone(window.last_analyzed_fen)
        self.assertFalse(window.overlay.moves)
        window.resync_turn.setCurrentIndex(1)
        window.resync_position()
        self.until(lambda: window.last_analyzed_fen == endgame.fen())
        self.assertFalse(window.tracker.turn_assumed)
        self.assertEqual(window.move_history.toPlainText(), history)
        window.resync_turn.setCurrentIndex(2)
        window.resync_position()
        endgame.turn = chess.BLACK
        self.until(lambda: window.last_analyzed_fen == endgame.fen())
        self.assertFalse(window.tracker.turn_assumed)

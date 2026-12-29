import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

import chess
from PySide6.QtCore import QEvent, QPoint, QRect, QSettings, Qt, QThread, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_board_view import example
from test_tracker import render

from app import Analyzer, MainWindow
from auto_app import AutoWindow
from tracker import BoardTracker, CalibrationError


class UiRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.enterContext(patch('app.QSettings', return_value=None))

    def test_manual_position_edits_clear_arrows_and_ignore_old_results(self):
        window = MainWindow()
        self.addCleanup(window.close)
        window.overlay.set_board(QRect(0, 0, 400, 400))
        window.engine_path.setText(__file__)
        with patch.object(Analyzer, 'start'):
            window.analyze()
        worker = window.worker
        worker.success.emit('e2e4', 'e4', '+0.3')
        self.assertTrue(window.overlay.isVisible())

        window.uci_entry.setText('e2e4')
        window.apply_uci()
        status = window.status_label.text()
        worker.success.emit('e2e4', 'e4', '+0.3')
        worker.failure.emit('stale error')
        self.assertFalse(window.overlay.isVisible())
        self.assertIsNone(window.overlay.uci)
        self.assertEqual(window.status_label.text(), status)
        with patch.object(Analyzer, 'start'):
            window.analyze()
        self.assertEqual(window.worker.position.move_stack, [chess.Move.from_uci('e2e4')])

        window.fen_entry.setText(chess.STARTING_FEN)
        worker.success.emit('e2e4', 'e4', '+0.3')
        self.assertIsNone(window.overlay.uci)
        with patch.object(Analyzer, 'start'):
            window.analyze()
        self.assertEqual(window.worker.position.move_stack, [])

    def test_manual_close_after_picker_cancel_or_selection(self):
        for cancel in (True, False):
            with self.subTest(cancel=cancel):
                window = MainWindow()
                window.choose_area()
                picker = window.picker
                if cancel:
                    QTest.keyClick(picker, Qt.Key.Key_Escape)
                else:
                    QTest.mousePress(picker, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
                    QTest.mouseRelease(picker, Qt.MouseButton.LeftButton, pos=QPoint(150, 150))
                self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                self.assertIsNone(window.picker)
                self.assertTrue(window.close())

    def test_manual_picker_reopens_after_native_close(self):
        window = MainWindow()
        self.addCleanup(window.close)
        window.choose_area()
        window.picker.close()
        window.choose_area()
        self.assertTrue(window.picker.isVisible())
        QTest.keyClick(window.picker, Qt.Key.Key_Escape)

    def test_auto_resync_invalidates_inflight_success_and_failure(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        settings = QSettings(str(Path(directory.name) / 'settings.ini'), QSettings.Format.IniFormat)
        with patch('auto_app.QSettings', return_value=settings):
            window = AutoWindow()
        self.addCleanup(window.close)
        window.profile_path = Path(directory.name) / 'theme.npz'
        window.new_game()
        window.running = window.board_visible = True
        initial = render(chess.Board())
        BoardTracker.save_profile(window.profile_path, BoardTracker.learn_reference(initial), reference=True)
        window.read_position(initial)
        window.last_capture_ok = True
        with patch.object(Analyzer, 'start'):
            window.request_analysis()
        worker = window.worker
        with patch.object(window, '_screenshot', return_value=initial * 0):
            window.resync_position()
            status = window.status.text()
            results = example(worker.position, ('e2e4',), (20,))
            worker.snapshot.emit(results)
            worker.failure.emit('stale error')
            self.assertTrue(window.resync_retry)
            self.assertFalse(window.last_capture_ok)
            self.assertIsNone(window.overlay.uci)
            self.assertFalse(window.overlay.isVisible())
            self.assertEqual(window.status.text(), status)

        with patch.object(window, '_screenshot', return_value=initial):
            window.resync_position()
        self.assertFalse(window.resync_retry)
        self.assertTrue(window.pending_analysis)
        self.assertFalse(window.last_capture_ok)

        window.board_visible = False
        window.request_analysis()
        self.assertIs(window.worker, worker)
        window.board_visible = window.last_capture_ok = True
        with patch.object(Analyzer, 'start'):
            window.request_analysis()
        self.assertIsNot(window.worker, worker)
        worker.snapshot.emit(results)
        self.assertIsNone(window.overlay.uci)
        window.worker.snapshot.emit(results)
        self.assertEqual(window.overlay.uci, 'e2e4')
        self.assertTrue(window.overlay.isVisible())

    def test_rereads_cannot_bridge_a_reset_without_observed_moves(self):
        for manual, late_edit in ((True, False), (True, True), (False, False)):
            with self.subTest(manual=manual, late_edit=late_edit), TemporaryDirectory() as directory:
                settings = QSettings(str(Path(directory) / 'ui.ini'), QSettings.Format.IniFormat)
                with patch('auto_app.QSettings', return_value=settings):
                    window = AutoWindow()
                try:
                    window.profile_path = Path(directory) / 'theme.npz'
                    window.new_game()
                    window.running = window.board_visible = True
                    bank = BoardTracker.learn_reference(render(chess.Board()))
                    BoardTracker.save_profile(window.profile_path, bank, reference=True)
                    window.read_position(render(chess.Board()))
                    board = window.tracker.board
                    board.push_san('Nf3')
                    board.push_san('Nf6')
                    window.record_moves(2)
                    image = render(board)
                    if manual:
                        # Request the reset during an interruption, then retry on return.
                        window.board_visible = False
                        if not late_edit:
                            window.castling.setText('KQkq')
                        window.resync_position()
                        self.assertTrue(window.resync_retry)
                        window.board_visible = True
                    else:
                        # Another board was read, but no moves on it were recorded.
                        window.read_position(render(chess.Board()))
                    if not manual or late_edit:
                        window.castling.setText('KQkq')
                    with patch.object(window, '_screenshot', return_value=image):
                        if manual:
                            with patch.object(window, 'begin_detection'):
                                window.tick()
                            if late_edit:
                                # Editing after submission must not itself reset
                                # the clock or authorize play from the old game.
                                self.assertTrue(window.correction_blocked)
                                self.assertFalse(window.last_capture_ok)
                                self.assertEqual(window.tracker.board.fullmove_number, 2)
                                self.assertIsNone(window.history.last_position)
                                self.assertEqual(window.history.path.read_text().strip(), '1. Nf3 Nf6')
                                window.castling.setText('KQkq')
                                window.resync_position()
                        else:
                            window.read_position(image)
                    self.assertFalse(window.resync_retry)
                    self.assertFalse(window.correction_blocked)
                    self.assertEqual(window.tracker.board.fullmove_number, 1)
                    header = window.tracker.board.fen()
                    window.tracker.board.push_san('d4')
                    window.record_moves(1)
                    self.assertEqual(window.history.path.read_text().strip(),
                                     f'1. Nf3 Nf6\n\nFEN: {header}\n1. d4')
                finally:
                    window.close()

    def test_capture_failure_at_tracking_start_can_retry(self):
        with TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / 'ui.ini'), QSettings.Format.IniFormat)
            with patch('auto_app.QSettings', return_value=settings):
                window = AutoWindow()
            try:
                window.engine.setText(__file__)
                with patch.object(window, '_capture', side_effect=CalibrationError('capture unavailable')):
                    window.start_tracking()
                self.assertTrue(window.timer.isActive())
                self.assertFalse(window.board_visible)
                self.assertIn('capture unavailable', window.status.text())
                self.assertIsNone(window.detect_worker)
            finally:
                window.close()

    def test_close_queued_while_hiding_arrows_does_not_revive_detection(self):
        with TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / 'ui.ini'), QSettings.Format.IniFormat)
            with patch('auto_app.QSettings', return_value=settings):
                window = AutoWindow()
            try:
                window.running = window.board_visible = True
                window.overlay.show()
                QTimer.singleShot(0, window.close)
                window.begin_detection()
                self.app.processEvents()
                self.assertFalse(window.running)
                self.assertFalse(window.overlay.isVisible())
                self.assertFalse(window.detect_worker and window.detect_worker.isRunning())
            finally:
                window.close()

    def test_only_the_current_detector_can_release_its_slot(self):
        with TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / 'ui.ini'), QSettings.Format.IniFormat)
            with patch('auto_app.QSettings', return_value=settings):
                window = AutoWindow()
            current, previous = QThread(window), QThread(window)
            destroyed = []
            current.destroyed.connect(lambda: destroyed.append(True))
            try:
                for thread in (previous, current):
                    thread.finished.connect(window.detection_finished)
                window.detect_worker = current
                # A delayed notification must never release a replacement.
                previous.finished.emit()
                self.assertIs(window.detect_worker, current)
                self.assertEqual(destroyed, [])
                # Stopping tracking or changing generation does not prevent
                # the owner from releasing its completed worker.
                window.running = False
                window.locator_generation += 1
                current.finished.emit()
                self.assertIsNone(window.detect_worker)
                self.assertEqual(destroyed, [])
                self.app.sendPostedEvents(current, QEvent.Type.DeferredDelete)
                self.assertEqual(destroyed, [True])
            finally:
                window.close()

    def test_completed_detector_is_released_after_stop_before_queued_delivery(self):
        with TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / 'ui.ini'), QSettings.Format.IniFormat)
            with patch('auto_app.QSettings', return_value=settings):
                window = AutoWindow()
            try:
                for _ in range(3):
                    window.running = True
                    with patch.object(window, '_capture', return_value=render(chess.Board())):
                        window.begin_detection()
                    worker = window.detect_worker
                    destroyed = []
                    worker.destroyed.connect(lambda _object=None, seen=destroyed: seen.append(True))
                    self.assertTrue(worker.wait(5000))
                    window.stop_tracking()
                    self.assertIsNone(worker.image)
                    self.app.processEvents()
                    self.assertIsNone(window.detect_worker)
                    self.assertFalse(window.board_visible)
                    self.assertIsNone(window.candidate_region)
                    if not destroyed:
                        self.app.sendPostedEvents(worker, QEvent.Type.DeferredDelete)
                    self.assertEqual(destroyed, [True])
            finally:
                window.close()

    def test_slow_detector_defers_close_until_worker_finishes(self):
        release = Event()

        class SlowDetector(QThread):
            def run(self):
                release.wait(timeout=5)

        with TemporaryDirectory() as directory:
            settings = QSettings(str(Path(directory) / 'ui.ini'), QSettings.Format.IniFormat)
            with patch('auto_app.QSettings', return_value=settings):
                window = AutoWindow()
            detector = SlowDetector(window)
            window.detect_worker = detector
            detector.start()
            try:
                self.assertFalse(window.close())
                self.assertTrue(detector.isRunning())
                self.assertIs(window.detect_worker, detector)
                release.set()
                self.assertTrue(detector.wait(5000))
                self.assertTrue(window.close())
            finally:
                release.set()
                detector.wait(5000)
                window.close()

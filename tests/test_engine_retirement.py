"""No external program, real screen or global input required."""

import time
import unittest
from unittest.mock import MagicMock, patch

import chess
import chess.engine
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication

from analysis import Iteration
from app import MainWindow
from engine import Analyzer


class ManualRetirementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.enterContext(patch('app.QSettings', return_value=None))
        self.child = MagicMock()
        self.child.options = {}
        self.child.analysis.side_effect = chess.engine.EngineError('failed search')
        self.child.quit.side_effect = TimeoutError('unresponsive')
        self.child.returncode.done.return_value = False
        self.child.returncode.result.side_effect = [TimeoutError('still closing'), 0]
        self.start = self.enterContext(patch('chess.engine.SimpleEngine.popen', return_value=self.child))

    def wait_for(self, predicate):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            self.app.processEvents()
            if predicate():
                return
            time.sleep(0.005)
        self.fail('Timed out waiting for the offscreen worker')

    def manual(self):
        window = MainWindow()
        self.addCleanup(window.close)
        window.engine_path.setText(__file__)
        window.overlay.set_board(QRect(0, 0, 400, 400))
        with patch.object(Analyzer, 'start'):
            window.analyze()
        worker = window.worker
        # Use an inert list command and a mocked child. No executable is opened.
        worker.executable = ['fixture']
        worker.run()
        worker.finished.emit()
        self.start.assert_called_once()
        return window, worker

    def test_manual_session_retained_after_the_exit_wait_times_out(self):
        worker = Analyzer(chess.Board(), ['fixture'], 0.1)
        errors = []
        worker.failure.connect(errors.append)
        worker.run()
        self.assertEqual(len(errors), 2)
        self.assertIsNotNone(worker.session)
        self.assertIs(worker.session.engine, self.child)
        self.assertTrue(worker.session.closing)
        worker.session.close()
        self.assertIsNone(worker.session.engine)
        self.assertEqual(self.child.returncode.result.call_count, 2)

    def test_analyze_retries_cleanup_before_permitting_replacement(self):
        window, worker = self.manual()
        with patch.object(Analyzer, 'start') as launch:
            window.analyze()
            self.assertIs(window.worker, worker)
            self.wait_for(lambda: window.analyze_button.isEnabled())
            self.assertIsNone(worker.session.engine)
            self.start.assert_called_once()
            launch.assert_not_called()
            window.analyze()
            launch.assert_called_once()
            self.assertIsNot(window.worker, worker)

    def test_close_waits_for_owned_child_and_a_retry_can_fail(self):
        self.child.returncode.result.side_effect = [TimeoutError('exit 1'), TimeoutError('exit 2'), 0]
        window, worker = self.manual()
        window.show()
        self.assertFalse(window.close())
        self.wait_for(lambda: 'exit 2' in window.status_label.text())
        self.assertIs(window.worker, worker)
        self.assertIs(worker.session.engine, self.child)
        self.assertTrue(window.isVisible())
        self.assertFalse(window.close())
        self.wait_for(lambda: not window.isVisible())
        self.assertIsNone(worker.session.engine)
        self.assertEqual(self.child.returncode.result.call_count, 3)
        self.start.assert_called_once()

    def test_interruption_during_snapshot_drops_every_presentation_signal(self):
        first = chess.Move.from_uci('e2e4')
        self.child.analysis.side_effect = None
        search = self.child.analysis.return_value.__enter__.return_value
        search.__iter__.return_value = iter([dict(pv=[first])])
        search.wait.return_value = chess.engine.BestMove(first, None)
        session = MagicMock()
        session.get.return_value = self.child
        worker = Analyzer(chess.Board(), ['fixture'], 0.1, session)
        events = []
        worker.snapshot.connect(lambda *_: events.append('snapshot'))
        worker.variations.connect(lambda *_: events.append('variations'))
        worker.success.connect(lambda *_: events.append('success'))
        worker.failure.connect(lambda *_: events.append('failure'))
        original = Iteration.snapshot

        def cancel(*args):
            worker.requestInterruption()
            return original(*args)

        with patch.object(Iteration, 'snapshot', cancel):
            worker.run()
        self.assertTrue(worker.cancelled.is_set())
        self.assertEqual(events, [])

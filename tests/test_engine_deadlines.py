"""Deterministic UCI scheduling tests. No sleep, subprocesses or desktop input."""

import unittest
from threading import Event
from unittest.mock import MagicMock, patch

import chess
import chess.engine

from engine import Analyzer


class Clock:
    now = 100.0
    early = 0.0

    def advance(self, duration):
        self.now += duration

    def event(self):
        clock = self

        class SimulatedEvent(Event):
            def wait(self, timeout):
                if not self.is_set():
                    # A Windows timed wait can expire on the previous clock tick.
                    clock.advance(timeout - clock.early if timeout > clock.early else timeout)
                return self.is_set()

        return SimulatedEvent()


class DeadlineTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.session = MagicMock()
        self.peer = self.session.get.return_value
        self.peer.options = {}
        self.peer.timeout = 5.0
        self.search = self.peer.analysis.return_value.__enter__.return_value
        self.search.multipv = []
        self.search.wait.return_value = chess.engine.BestMove(chess.Move.from_uci('e2e4'), None)
        self.output, self.errors, self.stops = [], [], []
        self.peer.close.side_effect = lambda: self.stops.append(('close', self.clock.now))

    def run_search(self, *, reply_after=0.0, watchdog_after=None, stop_time=0.0):
        clock = self.clock

        class Watchdog:
            def __init__(self, target, args, name):
                self.run = lambda: target(*args)

            def start(self):
                if watchdog_after is not None:
                    clock.advance(watchdog_after)
                    self.run()

            def join(self):
                if watchdog_after is None:
                    # The worker received bestmove before the watchdog got a turn.
                    self.run()

        def stop():
            self.stops.append(('stop', clock.now))
            clock.advance(stop_time)

        def reply():
            clock.advance(reply_after)
            return self.search.wait.return_value

        self.search.stop.side_effect = stop
        self.search.wait.side_effect = reply
        with (
            patch('engine.monotonic', lambda: clock.now, create=True),
            patch('engine.Event', clock.event),
            patch('engine.Thread', Watchdog),
        ):
            worker = Analyzer(chess.Board(), 'test-engine.exe', 0.1, self.session)
            worker.snapshot.connect(self.output.append)
            worker.variations.connect(self.output.append)
            worker.success.connect(lambda *args: self.output.append(args))
            worker.failure.connect(self.errors.append)
            worker.run()

    def assert_timeout(self):
        self.assertEqual(self.errors, ['Engine response timed out.'])
        self.assertFalse(self.output)
        self.session.close.assert_called_once_with()

    def test_late_reply_rejected_even_before_watchdog_runs(self):
        self.run_search(reply_after=2.35)
        self.assert_timeout()

    def test_in_time_reply_accepted_without_interrupting_reusable_engine(self):
        self.run_search(reply_after=2.0)
        self.assertFalse(self.errors)
        self.assertEqual(len(self.output), 3)
        self.assertFalse(self.stops)
        self.session.close.assert_not_called()

    def test_watchdog_delay_and_stop_share_the_original_budget(self):
        self.run_search(watchdog_after=1.5, stop_time=0.5)
        self.assert_timeout()
        self.assertEqual([action for action, t in self.stops], ['stop', 'close'])
        self.assertAlmostEqual(self.stops[0][1], 102.1)
        self.assertAlmostEqual(self.stops[1][1], 102.75)

    def test_no_extra_wait_if_both_deadlines_already_elapsed(self):
        self.run_search(watchdog_after=3.0)
        self.assert_timeout()
        self.assertEqual(self.stops, [('stop', 103.0), ('close', 103.0)])

    def test_early_timer_tick_does_not_shorten_search_or_stop_grace(self):
        self.clock.early = 0.008
        self.run_search(watchdog_after=0.0)
        self.assert_timeout()
        self.assertEqual([action for action, t in self.stops], ['stop', 'close'])
        self.assertAlmostEqual(self.stops[0][1], 102.1)
        self.assertAlmostEqual(self.stops[1][1], 102.75)

    def test_short_engine_timeout_bounds_response_grace(self):
        self.peer.timeout = 1.0
        self.run_search(reply_after=1.2)
        self.assert_timeout()

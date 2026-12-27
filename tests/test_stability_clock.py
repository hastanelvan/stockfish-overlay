"""Gaps and unexpected children must invalidate stability measurements."""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tools import portable_stability
from tools.benchmark import resources
from tools.package_inputs import digest
from tools.stability_clock import EventPump, StabilityClock, engine_child
from tools.windows_integrity import seal


class PortableEnduranceTests(unittest.TestCase):
    def setUp(self):
        self.portable = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.revision = '2' * 40
        self.module = self.portable / 'app/engine.py'
        self.module.parent.mkdir()
        self.module.write_bytes(b'# placeholder, never imported\n')
        (self.portable / 'REVISION').write_bytes((self.revision + '\n').encode())
        seal(self.portable)
        self.inventory = digest(self.portable / 'SHA256SUMS')

    def test_review_identity_and_all_members_must_match(self):
        files = portable_stability.verify(self.portable, self.revision, self.inventory)
        self.assertEqual(files['app/engine.py'], digest(self.module))
        for revision, inventory in (
            (self.revision[:7], self.inventory),
            ('a' * 40, self.inventory),
            (self.revision, 'f' * 64),
            (self.revision, self.inventory + '\n'),
        ):
            with self.subTest(revision=revision, inventory=inventory), self.assertRaises(ValueError):
                portable_stability.verify(self.portable, revision, inventory)
        self.module.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            portable_stability.verify(self.portable, self.revision, self.inventory)

    def test_checkout_modules_and_development_wheels_are_rejected(self):
        files = portable_stability.verify(self.portable, self.revision, self.inventory)
        modules = {
            name: SimpleNamespace(__file__=self.portable / 'runtime' / name / '__init__.py')
            for name in ('chess', 'numpy', 'cv2', 'PySide6', 'shiboken6')
        }
        modules['engine'] = SimpleNamespace(__file__=self.module)
        with patch.dict(sys.modules, modules):
            portable_stability.check_imports(self.portable, files)
            for name in modules:
                other = SimpleNamespace(__file__=self.portable.parent / (name + '.py'))
                with (
                    patch.dict(sys.modules, {name: other}),
                    self.subTest(name=name),
                    self.assertRaisesRegex(RuntimeError, 'Wrong'),
                ):
                    portable_stability.check_imports(self.portable, files)


class EngineObservationTests(unittest.TestCase):
    def test_resource_count_uses_the_same_roster_as_identity_verification(self):
        parent, engine = Mock(), Mock()
        engine.transport.get_pid.return_value = 120
        child = Mock(pid=120)
        parent.memory_info.return_value = SimpleNamespace(rss=100, private=60)
        parent.children.side_effect = [[child], [child, Mock(pid=212)]]
        with patch.dict(sys.modules, psutil=Mock(Process=Mock(return_value=parent))):
            observed = engine_child(parent, engine)
            snapshot = resources(observed_children=(observed,))
            self.assertEqual(snapshot['children'], 1)
            self.assertEqual((snapshot['rss'], snapshot['private']), (100, 60))
            parent.memory_info.assert_called_once_with()
            parent.children.assert_called_once_with()
            parent.memory_info.return_value = SimpleNamespace(rss=110)
            subsequent = resources()
            self.assertEqual(subsequent['children'], 2)
            self.assertIsNone(subsequent['private'])

    def test_only_the_verified_child_is_returned_for_measurement(self):
        engine = Mock()
        engine.transport.get_pid.return_value = 120
        parent = Mock()
        owned = Mock(pid=120)
        parent.children.side_effect = [[owned], [Mock(pid=212)]]
        self.assertIs(engine_child(parent, engine), owned)
        parent.children.assert_called_once_with()
        engine.transport.get_pid.assert_called_once_with()

    def test_missing_other_or_additional_child_rejects_the_sample(self):
        engine = Mock()
        engine.transport.get_pid.return_value = 120
        parent = Mock()
        for pids in ([], [212], [120, 212], [212, 120]):
            with self.subTest(pids=pids):
                parent.children.return_value = [Mock(pid=pid) for pid in pids]
                with self.assertRaisesRegex(RuntimeError, 'Unexpected child ownership'):
                    engine_child(parent, engine)


class EventPumpTests(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication

        self.app = QApplication.instance() or QApplication([])
        self.events = EventPump()

    def test_repeated_waits_reuse_timer_without_late_callback(self):
        from PySide6.QtCore import QTimer

        timer = self.events.timer
        fired = []
        timer.timeout.connect(lambda: fired.append(len(fired)))
        for i in range(8):
            self.events.wait_for(lambda prior=i: len(fired) > prior, 'timer', poll_ms=1)
            self.assertIs(self.events.timer, timer)
            self.assertFalse(timer.isActive())
            self.assertEqual(self.events.loop.findChildren(QTimer), [timer])
        self.assertEqual(fired, list(range(8)))

    def test_interrupted_wait_cancels_its_timer_and_rejects_recursion(self):
        from PySide6.QtCore import QTimer

        errors = []

        def interrupt():
            try:
                self.events.wait_ms(1)
            except RuntimeError as error:
                errors.append(str(error))
            self.events.loop.quit()

        QTimer.singleShot(0, interrupt)
        with self.assertRaisesRegex(RuntimeError, 'interrupted'):
            self.events.wait_ms(5000)
        self.assertFalse(self.events.timer.isActive())
        self.assertEqual(errors, ['Nested verification wait'])
        self.events.wait_ms(1)

    def test_unsatisfied_deadline_does_not_enter_event_loop(self):
        with self.assertRaisesRegex(RuntimeError, 'Timed out during retirement'):
            self.events.wait_for(lambda: False, 'retirement', timeout=0)
        self.assertFalse(self.events.timer.isActive())

    def test_ready_observation_after_deadline_is_not_success(self):
        with (
            patch('tools.stability_clock.time.monotonic', side_effect=[0, 1.99, 2.01]),
            patch.object(self.events, 'wait_ms') as wait,
            self.assertRaisesRegex(RuntimeError, 'Timed out during result'),
        ):
            self.events.wait_for(Mock(side_effect=[False, True]), 'result', timeout=2)
        wait.assert_called_once_with(10)


class StabilityClockTests(unittest.TestCase):
    def test_regular_observations_cover_the_interval(self):
        source = Mock(side_effect=[4.1, 6.2, 8.3, 9.4])
        clock = StabilityClock(source)
        clock.sample()
        clock.sample()
        clock.verify()
        self.assertEqual(clock.summary(), {'observations': 3, 'largest_gap_s': 2.1, 'limit_s': 15})

    def test_gap_between_cycles_cannot_be_erased_by_later_heartbeats(self):
        # The older portable run woke after its wall-clock target and exited 0.
        for interruption in (15.01, 1453.734, 88944.021):
            with self.subTest(interruption=interruption):
                clock = StabilityClock(
                    Mock(side_effect=[0, 2, 2 + interruption, 4 + interruption, 6 + interruption])
                )
                clock.sample()
                clock.sample()
                clock.sample()
                with self.assertRaisesRegex(RuntimeError, 'Unobserved'):
                    clock.verify()
                self.assertEqual(clock.summary()['largest_gap_s'], interruption)

    def test_interruption_during_last_wait_is_measured_before_success(self):
        clock = StabilityClock(Mock(side_effect=[1, 2, 200]))
        clock.sample()
        with self.assertRaisesRegex(RuntimeError, 'Unobserved'):
            clock.verify()

    def test_exact_limit_is_allowed_but_rounding_cannot_mask_an_overrun(self):
        clock = StabilityClock(Mock(side_effect=[0, 15, 30.00001]))
        clock.verify()
        with self.assertRaises(RuntimeError):
            clock.verify()

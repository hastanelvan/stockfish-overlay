"""Gaps and unexpected children must invalidate stability measurements."""

import sys
import unittest
from unittest.mock import Mock, patch

from tools.benchmark import resources
from tools.stability_clock import StabilityClock, engine_child


class EngineObservationTests(unittest.TestCase):
    def test_resource_count_uses_the_same_roster_as_identity_verification(self):
        parent, engine = Mock(), Mock()
        engine.transport.get_pid.return_value = 120
        child = Mock(pid=120)
        parent.children.side_effect = [[child], [child, Mock(pid=212)]]
        with patch.dict(sys.modules, psutil=Mock(Process=Mock(return_value=parent))):
            observed = engine_child(parent, engine)
            self.assertEqual(resources(observed_children=(observed,))['children'], 1)
            parent.children.assert_called_once_with()
            self.assertEqual(resources()['children'], 2)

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

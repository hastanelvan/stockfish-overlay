"""A long interruption must invalidate stability results, even during an idle phase."""

import unittest
from unittest.mock import Mock

from tools.stability_clock import StabilityClock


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

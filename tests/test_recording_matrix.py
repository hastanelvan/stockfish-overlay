"""A safety stop and a detected patch represent different evidence."""

import unittest
from unittest.mock import patch

from tools.recording_matrix import exposure_result


class ExposureOutcomeTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('tools.recording_matrix.EXPOSURE_GROUPS', (('uniform', 0, (47,), (71,)),)))
        self.rows = [
            dict(group='uniform', seed=seed, ply=ply, clean='ok', covered='suspended')
            for seed in (47, 71)
            for ply in range(1, 49)
        ]

    def test_count_only_clear_controls_as_patch_detection_evidence(self):
        summary, failed, incomplete = exposure_result(self.rows)
        self.assertFalse(failed or incomplete)
        self.assertEqual(summary['uniform']['covered_when_clean_ok'], {'suspended': 96})
        self.rows[0].update(clean='unclear start', covered='unclear start')
        self.rows[1].update(clean='unclear next')
        self.rows[2].update(clean='suspended')
        self.rows[3].update(covered='missed patch')
        summary, failed, incomplete = exposure_result(self.rows)
        self.assertTrue(incomplete)
        self.assertFalse(failed)
        self.assertEqual(
            summary['uniform']['covered'],
            {'suspended': 94, 'unclear start': 1, 'missed patch': 1},
        )
        self.assertEqual(
            summary['uniform']['covered_when_clean_ok'],
            {'suspended': 92, 'missed patch': 1},
        )

    def test_incorrect_early_or_missing_evidence_is_a_failure(self):
        for issue in (
            dict(clean='wrong next'),
            dict(clean='premature'),
            dict(covered='wrong transition'),
            dict(covered='premature'),
            dict(covered='unclear start'),
            dict(clean='unclear start'),
            dict(covered='ok'),
            dict(ply=2),
        ):
            with self.subTest(issue=issue):
                _, failed, _ = exposure_result([self.rows[0] | issue, *self.rows[1:]])
                self.assertTrue(failed)
        for rows in (self.rows[:-1], [*self.rows, self.rows[0] | dict(group='other')]):
            _, failed, _ = exposure_result(rows)
            self.assertTrue(failed)

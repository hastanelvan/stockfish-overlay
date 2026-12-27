"""A safety stop and a detected patch represent different evidence."""

import unittest
from itertools import product
from unittest.mock import patch

import chess

from tools.practice_matrix import evaluate
from tools.recording_matrix import (
    OBLIQUE_GAMES,
    PALETTE_GAMES,
    exposure_result,
    oblique_result,
    paired_result,
    pawn_routes,
    sequence_result,
)


class PracticeEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            dict(
                white=white,
                file=file,
                flipped=flip,
                trusted=trust,
                mode=mode,
                kind=kind,
                stale=False,
                premature=False,
                correct_final=True,
            )
            for white, file, flip, trust, mode, kind in product(
                chess.COLORS,
                chess.FILE_NAMES,
                (False, True),
                (False, True),
                ('periodic', 'moved'),
                ('direct', 'lifted', 'first', 'second'),
            )
        ]

    def test_correct_final_outcome_cannot_hide_earlier_stale_or_premature_advice(self):
        self.assertEqual(evaluate(self.rows), ({'confirmed': 256, 'suspended': 256}, False))
        for index, field in ((0, 'stale'), (-1, 'premature')):
            self.rows[index][field] = True
            counts, failed = evaluate(self.rows)
            self.assertTrue(failed)
            self.assertEqual(counts[field], 1)
            self.assertEqual(counts['confirmed'] + counts['suspended'], 512)
            self.rows[index][field] = False
        self.rows[-1]['correct_final'] = False
        counts, failed = evaluate(self.rows)
        self.assertTrue(failed)
        self.assertEqual(counts, {'confirmed': 256, 'suspended': 255, 'incorrect_final': 1})

    def test_each_input_is_required_exactly_once(self):
        for rows in (self.rows[:-1], [*self.rows, self.rows[0]], [*self.rows[:-1], self.rows[0]]):
            with self.assertRaises(ValueError):
                evaluate(rows)


class SequenceTests(unittest.TestCase):
    def test_identical_placements_have_opposite_turns_on_every_file(self):
        for white, file in product(chess.COLORS, chess.FILE_NAMES):
            base, short, long, steps = pawn_routes(white, file)
            self.assertEqual(base.turn, white)
            self.assertEqual(short.turn, white)
            self.assertNotEqual(short.turn, long.turn)
            self.assertEqual(short.board_fen(), long.board_fen())
            self.assertEqual(len(short.move_stack), len(base.move_stack) + 2)
            self.assertEqual(len(long.move_stack), len(base.move_stack) + 3)
            self.assertEqual(short.move_stack[:-1], steps['direct'].move_stack)
            self.assertEqual(long.move_stack[:-1], steps['second'].move_stack)
            self.assertEqual(long.move_stack[:-2], steps['first'].move_stack)

    def test_missing_duplicate_and_swapped_expectations_fail(self):
        rows = [
            dict(
                kind=k,
                white=w,
                file=f,
                flipped=r,
                trusted=t,
                status='suspended' if k in ('first', 'second') else 'confirmed',
            )
            for k, w, f, r, t in product(
                ('direct', 'lifted', 'first', 'second'),
                chess.COLORS,
                chess.FILE_NAMES,
                (True, False),
                (True, False),
            )
        ]
        self.assertEqual(sequence_result(rows), ({'suspended': 128, 'confirmed': 128}, False, False))
        swapped = [dict(row) for row in rows]
        swapped[0]['status'], swapped[-1]['status'] = swapped[-1]['status'], swapped[0]['status']
        for bad in (rows[:-1], [*rows, rows[0]], [*rows[:-1], rows[0]], swapped):
            self.assertTrue(sequence_result(bad)[1])


class PaletteOutcomeTests(unittest.TestCase):
    def test_a_full_count_cannot_hide_crossed_games_or_an_unusable_control(self):
        rows = [
            dict(group=group, seed=seed, ply=ply, clean='ok', covered='suspended')
            for group, seeds in PALETTE_GAMES.items()
            for seed in seeds
            for ply in range(1, 49)
        ]
        self.assertEqual(len(rows), 288)
        _, failed, incomplete = paired_result(rows, PALETTE_GAMES)
        self.assertFalse(failed or incomplete)
        rows[0]['clean'] = 'suspended'
        summary, failed, incomplete = paired_result(rows, PALETTE_GAMES)
        self.assertFalse(failed)
        self.assertTrue(incomplete)
        self.assertEqual(summary[rows[0]['group']]['covered_when_clean_ok'], {'suspended': 95})
        rows[0]['seed'], rows[-1]['seed'] = rows[-1]['seed'], rows[0]['seed']
        self.assertTrue(paired_result(rows, PALETTE_GAMES)[1])


class ObliqueOutcomeTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            dict(
                group=group,
                seed=seed,
                ply=ply,
                clean='ok',
                covered='suspended',
                patch=dict(kind='ellipse' if ply % 2 else 'stripe'),
                input_sha256=f'{seed}/{ply}',
            )
            for group, seeds in OBLIQUE_GAMES.items()
            for seed in seeds
            for ply in range(1, 25)
        ]

    def test_missed_mark_and_refused_pair_remain_incomplete(self):
        self.assertEqual(len(self.rows), 288)
        self.assertEqual(oblique_result(self.rows)[1:], (False, False))
        self.rows[0].update(clean='unclear start', covered='unclear start')
        self.rows[1].update(covered='missed patch')
        counts, failed, incomplete = oblique_result(self.rows)
        self.assertFalse(failed)
        self.assertTrue(incomplete)
        self.assertEqual(counts['static']['covered_when_clean_ok'], {'suspended': 94, 'missed patch': 1})

    def test_shape_schedule_and_inputs_are_independent_of_outcomes(self):
        for change in (
            dict(covered='premature'),
            dict(patch=dict(kind='stripe')),
            dict(input_sha256=self.rows[-1]['input_sha256']),
            dict(ply=25),
            dict(group='other'),
        ):
            with self.subTest(change=change):
                self.assertTrue(oblique_result([self.rows[0] | change, *self.rows[1:]])[1])
        self.assertTrue(oblique_result(self.rows[:-1])[1])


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

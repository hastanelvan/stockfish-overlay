"""Keep the vector scoring kernel consistent with independent piece comparisons."""

import unittest

import numpy as np

from tracker import BoardTracker, CalibrationError


class ScoringTests(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(12307)
        self.tracker = BoardTracker.__new__(BoardTracker)

    def samples(self, n):
        data = self.rng.random((n, 24, 24, 2), dtype=np.float32)
        data[..., 1] *= data[..., 0]
        data.setflags(write=False)
        return data

    def test_distances_match_scalar_for_uneven_banks_and_cached_features(self):
        observed = [*self.samples(9), np.zeros((24, 24, 2), dtype=np.float32)]
        for counts in ((1, 8, 3), (7, 1, 5)):
            bank = {k: self.samples(n) for k, n in zip('Qqp', counts, strict=True)}
            self.tracker._set_templates(bank)
            result = self.tracker.costs(observed)
            self.assertEqual(result.keys(), bank.keys())
            for symbol, templates in bank.items():
                scalar = [min(BoardTracker.distance(x, t) for t in templates) for x in observed]
                np.testing.assert_allclose(result[symbol], scalar, rtol=0, atol=5e-7)
            self.assertIs(self.tracker.costs(observed), result)

    def test_vectors_preserve_channel_order_and_round_only_after_weighting(self):
        # The decision margins are small. Rounding the weights before the
        # multiply changes individual entries even for ordinary piece ink.
        samples = self.samples(8)
        self.tracker._set_templates({'P': samples[:2], 'p': samples[2:]})
        scores = self.tracker.costs(list(samples))
        expected = (samples * np.sqrt([0.60, 0.25])).reshape(8, -1).astype(np.float32)
        np.testing.assert_array_equal(self.tracker._template_vectors, expected, strict=True)
        for symbol, indices in (('P', slice(None, 2)), ('p', slice(2, None))):
            self.assertEqual(scores[symbol].dtype, np.float32)
            np.testing.assert_allclose(scores[symbol][indices], 0, atol=5e-7)

    def test_low_distance_implies_full_stroke_agreement_for_every_builtin_piece(self):
        from piece_templates import template_sets

        bank = template_sets(BoardTracker.features)[0]
        self.tracker._set_templates(bank)
        for symbol, samples in bank.items():
            features = []
            for reference in samples:
                # Opposing channel errors are the worst case for ink
                # subtraction. Exercise both sides of the shortcut.
                mask, brightness = reference.transpose(2, 0, 1)
                shift = self.rng.choice((-1.0, 1.0), size=mask.shape)
                for strength in (0.0, 0.025, 0.05, 0.08, 0.125, 0.20):
                    area = np.clip(mask + shift * strength, 0, 1)
                    tone = np.clip(brightness - 2.4 * shift * strength, 0, area)
                    features.append(np.stack((area, tone), axis=2))
            costs = self.tracker.costs(features)[symbol]
            self.assertTrue(any(costs < 0.003))
            self.assertTrue(any(costs >= 0.003))
            for cost, feature in zip(costs, features, strict=True):
                if cost < 0.003:
                    self.assertTrue(self.tracker._matches_ink(feature, symbol))

    def test_missing_frame_cannot_reuse_previous_piece_set(self):
        samples = self.samples(2)
        self.tracker._set_templates({'Q': samples})
        self.assertIn('Q', self.tracker.costs(samples))
        self.tracker._set_templates({'p': samples})
        with self.assertRaises(CalibrationError):
            self.tracker.costs(None)
        self.assertEqual(set(self.tracker.costs(samples)), {'p'})

    def test_invalid_feature_shapes_never_leave_an_unweighted_channel(self):
        for shape in ((24, 24, 3), (24, 24, 1), (16, 36, 2), (24, 24)):
            with self.subTest(shape=shape):
                malformed = np.ones((3, *shape), dtype=np.float32)
                self.tracker._set_templates({'Q': malformed})
                with self.assertRaisesRegex(CalibrationError, '24x24'):
                    self.tracker.costs(malformed)
                self.tracker._set_templates({'P': self.samples(2)})
                with self.assertRaisesRegex(CalibrationError, '24x24'):
                    self.tracker.costs(malformed)

    def test_strided_features_keep_the_same_brightness_reduction_order(self):
        data = self.samples(9)
        bank = {'p': data[:2], 'R': data[2:]}
        self.tracker._set_templates(bank)
        for inputs in (np.asfortranarray(data), list(data.swapaxes(1, 2)), list(data[:, ::-1])):
            original = np.stack(inputs).astype(np.float32)
            expected = original[..., 1].sum(axis=(1, 2)) / np.maximum(original[..., 0].sum(axis=(1, 2)), 1.0)
            self.tracker.costs(inputs)
            np.testing.assert_array_equal(self.tracker._brightness, expected, strict=True)

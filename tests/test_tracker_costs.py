"""Keep the vector scoring kernel consistent with independent piece comparisons."""

import unittest
from unittest.mock import patch

import numpy as np

from tracker import BoardTracker, CalibrationError


class EmptySquareTests(unittest.TestCase):
    def test_a_quiet_tile_needs_no_foreground_mask_but_the_board_still_gets_checked(self):
        image = np.full((480, 480, 3), (128, 129, 130), dtype=np.uint8)
        image[21:39, 21:39, 2] += 10
        with patch.object(BoardTracker, '_foreground', wraps=BoardTracker._foreground) as full:
            features = BoardTracker.features(image, reference_sheet=True)
        self.assertTrue(features[0].any())
        self.assertFalse(any(cell.any() for cell in features[1:]))
        self.assertEqual(full.call_count, 1)
        with self.assertRaises(CalibrationError):
            BoardTracker.features(image)

    def test_quiet_area_proof_covers_every_retained_size_and_half_level_median(self):
        for n in range(20, 65):
            h, w = n, 84 - n
            my, mx = max(2, round(h * 0.12)), max(2, round(w * 0.12))
            self.assertLessEqual(my, h // 6)
            self.assertLessEqual(mx, w // 6)
            for background in (np.array([0.0, 128.0, 255.0]), np.array([230.5, 240.5, 254.5])):
                tile = np.full((h, w, 3), background, dtype=np.uint8)
                # Resampled cell borders may be arbitrary. Vary one inside
                # channel through the integer decision boundary.
                tile[:my] = tile[-my:] = 10
                for delta in (0, 7, 8, 9, 10, 11):
                    tile[h // 2, w // 2, 1] = int(background[1]) + delta
                    if BoardTracker._flat_interior(tile, background, background, my, mx):
                        mask, color, _ = BoardTracker._foreground(tile.astype(float), background, background)
                        self.assertFalse(mask[my:-my, mx:-mx].any())
                        np.testing.assert_array_equal(color, background)
                    else:
                        self.assertGreaterEqual(delta, 8)
                self.assertFalse(BoardTracker._flat_interior(tile, background, background, my, mx))

    def test_tinted_corners_and_fractional_pixels_require_normal_background_recovery(self):
        base = np.array([225.0, 231.0, 236.0])
        corners = base * 0.7 + np.array([20.0, 85.0, 0.0]) * 0.3
        tile = np.full((40, 40, 3), corners, dtype=np.uint8)
        self.assertFalse(BoardTracker._flat_interior(tile, corners, base, 5, 5))
        _, recovered, _ = BoardTracker._foreground(tile.astype(float), corners, base)
        np.testing.assert_array_equal(recovered, base)
        self.assertFalse(BoardTracker._flat_interior(tile.astype(float), corners, corners, 5, 5))

    def test_every_channel_matches_the_full_path_on_strided_and_fractional_grids(self):
        rng = np.random.default_rng(980313)
        for h, w in ((160, 160), (211, 214), (256, 256), (480, 496), (491, 487), (616, 612)):
            bg = rng.integers(0, 256, (8, 8, 4), dtype=np.uint8)
            pixels = bg[np.arange(h)[:, None] * 8 // h, np.arange(w)[None] * 8 // w]
            # Hold stroke size fixed as pitch changes. Leave most cells
            # flat and include a fourth channel that must be ignored.
            for y, x in ((1, 7), (2, 4), (5, 6), (7, 1)):
                top, left = (2 * y + 1) * h // 16, (2 * x + 1) * w // 16
                pixels[top - 4 : top + 4, left - 4 : left + 4, :3] ^= 127
            for image in (pixels[::-1, ::-1, :3], pixels, pixels.astype(float)):
                with self.subTest(size=(h, w), dtype=image.dtype, strides=image.strides):
                    image.setflags(write=False)
                    actual = BoardTracker.features(image, reference_sheet=True)
                    with patch.object(BoardTracker, '_flat_interior', return_value=False):
                        full = BoardTracker.features(image, reference_sheet=True)
                    np.testing.assert_array_equal(np.stack(actual), np.stack(full), strict=True)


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

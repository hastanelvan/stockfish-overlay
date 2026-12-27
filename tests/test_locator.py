import random
import unittest

import chess
import cv2
import numpy as np
from test_calibration import silver
from test_tracker import render, render_svg

from board_locator import BoardLocator, BoardRegion


def inset_boards():
    large = cv2.resize(render_svg(chess.Board()), (528, 528), interpolation=cv2.INTER_AREA)
    endgame = render_svg(chess.Board('2R5/4Ppk1/5bp1/7p/3r1P2/4K2P/5P2/8 w - - 0 32'))
    for old, new in ((endgame[0, 0].copy(), 237), (endgame[60, 0].copy(), 158)):
        endgame[np.all(endgame == old, axis=-1)] = new
    return large, endgame


class LocatorTests(unittest.TestCase):
    def test_tight_color_mask_preserves_full_frame_component_geometry(self):
        def check(mask):
            copy = mask.copy()
            expected = cv2.connectedComponentsWithStats(mask, connectivity=4)[2][1:]
            actual = BoardLocator._components(mask)
            self.assertEqual(actual.dtype, np.int32)
            self.assertEqual(actual.shape, expected.shape)
            self.assertEqual(sorted(map(tuple, actual)), sorted(map(tuple, expected)))
            np.testing.assert_array_equal(mask, copy)

        blank = np.zeros((185, 353), dtype=np.uint8)
        check(blank)
        check(np.full_like(blank, 255))
        for x, y in ((0, 0), (331, 163), (87, 113), (0, 163), (331, 0)):
            sample = blank.copy()
            sample[y, x] = 255
            check(sample)
            sample[y : y + 11, x : x + 11] = 255
            check(sample)
            sample[y + 11 : y + 22, x + 11 : x + 22] = 255
            check(sample)
        sample = blank.copy()
        sample[0, -1] = sample[-1, 0] = 255
        check(sample)
        rng = np.random.default_rng(4622)
        for n in range(12):
            sample = blank.copy()
            sample[29:-73, 7:-23] = rng.integers(0, 2, (83, 323), dtype=np.uint8) * 255
            check(sample[:, :: 1 + n % 2])

    def test_tied_group_cutoff_and_grid_votes_ignore_component_order(self):
        # Nineteen equally frequent sizes compete for twelve search slots.
        # Neither OpenCV label order nor set insertion order is geometric evidence.
        rng = random.Random(3)
        points = [(rng.randrange(1341), rng.randrange(709), s) for s in range(20, 39) for _ in range(13)]
        variants = set()
        for _ in range(8):
            rng.shuffle(points)
            groups = list(BoardLocator._groups(set(points)))
            self.assertEqual(len(groups), 19)
            variants.add(tuple((size, tuple(tiles)) for tiles, size in groups))
        self.assertEqual(len(variants), 1)

    def test_competing_board_cannot_be_excluded_by_size_vote_limits(self):
        image = np.zeros((1200, 1400, 3), np.uint8)
        previous = BoardRegion(20, 10, 352)
        for left, pitch in ((20, 44), (500, 52)):
            grid = (np.indices((8, 8)).sum(axis=0) % 2) * 140 + 70
            tiles = np.repeat(np.repeat(grid, pitch, axis=0), pitch, axis=1)
            image[10 : 10 + 8 * pitch, left : left + 8 * pitch] = tiles[:, :, None]
        # Twelve unrelated sizes can crowd the second board out of both
        # fitting passes, even with fewer than 1200 total rectangles.
        top = 436
        for pitch in range(18, 42, 2):
            for _ in range(2):
                for index in range(32):
                    left = 6 + index * (pitch + 3)
                    image[top : top + pitch, left : left + pitch] = 145
                top += pitch + 2
        for prior in (previous, None):
            if prior is None:
                image[16:60, 1020:1064] = 145
            with self.subTest(previous=prior):
                locator = BoardLocator()
                self.assertIsNone(locator.find(image, prior))
                self.assertTrue(locator.ambiguous)
                self.assertIsNone(locator.find(image))
                self.assertTrue(locator.ambiguous)

    def test_densely_repeated_non_chess_grid_stops_before_fitting_every_origin(self):
        image = np.zeros((1000, 1420, 3), np.uint8)
        for row in range(34):
            for column in range(34):
                x, y = 120 + column * 24, 80 + row * 24
                image[y : y + 23, x : x + 23] = 150

        class CountingLocator(BoardLocator):
            checks = 0

            def confidence(self, *args, **kwargs):
                self.checks += 1
                return super().confidence(*args, **kwargs)

        locator = CountingLocator()
        self.assertIsNone(locator.find(image))
        self.assertTrue(locator.ambiguous)
        self.assertEqual(locator.checks, 0)

    def test_origin_budget_counts_all_size_groups_and_rejects_partial_results(self):
        class VoteCounter(BoardLocator):
            calls = 0

            def confidence(self, *args, **kwargs):
                self.calls += 1
                return 0.0

        prior = BoardRegion(0, 0, 160, 1.0)
        first = {(126 + 18 * i, 126 + 18 * j, 18) for i in range(8) for j in range(8)}
        for rows, columns, limit_exceeded in ((12, 18, False), (9, 23, True)):
            # 145 origins from the 8x8 grid plus either 367 or 368.
            second = {(420 + 21 * i, 147 + 21 * j, 21) for i in range(columns) for j in range(rows)}
            locator = VoteCounter()
            board = locator._fit(None, 1.0, (600, 1100), first | second, [prior])
            self.assertIs(board, None if limit_exceeded else prior)
            self.assertEqual(locator.ambiguous, limit_exceeded)
            self.assertEqual(locator.calls, 368 if limit_exceeded else 512)

    def test_overlapping_pitch_groups_validate_each_native_box_once(self):
        screen = np.full((1080, 1920, 3), 40, np.uint8)
        board = chess.Board()
        board.push_san('e4')
        screen[239:716, 231:708] = cv2.resize(render_svg(board), (477, 477), interpolation=cv2.INTER_AREA)
        observations = []

        class MeasuredLocator(BoardLocator):
            def confidence(self, image, region, minimum=128, *, margin=0.12):
                if minimum == 152:
                    observations.append((region, margin))
                return super().confidence(image, region, minimum, margin=margin)

        self.assertEqual(MeasuredLocator().find(screen), BoardRegion(231, 239, 477, 1.0))
        self.assertTrue(observations)
        self.assertEqual(len(observations), len(set(observations)))

    def test_half_scale_voting_can_lose_all_support_on_either_axis(self):
        # Distinct tile bands share a median pitch. At half size, edge
        # correction moves all support for one proposed grid out of its bin.
        image = np.zeros((480, 2880, 3), np.uint8)
        boxes = {(32 + 25 * i, 32 + 25 * j, 20) for i in range(2) for j in range(6)}
        boxes.update((320 + 25 * i, 20 + 25 * j, 22) for i in range(4) for j in range(4))
        boxes.add((470, 170, 21))
        for x, y, size in boxes:
            image[2 * y : 2 * (y + size), 2 * x : 2 * (x + size)] = 145
        for sample in (image, image[:, :2400].transpose(1, 0, 2)):
            with self.subTest(shape=sample.shape), np.errstate(invalid='raise'):
                locator = BoardLocator()
                self.assertIsNone(locator.find(sample))
                self.assertTrue(locator.ambiguous)

    def test_close_pitches_do_not_average_two_independent_boards(self):
        start = render_svg(chess.Board())
        board = chess.Board()
        board.push_san('e4')
        later = render_svg(board, True)
        for width, height, left, right, x, top in (
            (2560, 1440, 474, 494, 960, 157),
            (2560, 1440, 482, 497, 960, 106),
            (2560, 1440, 384, 374, 504, 138),
            (3840, 2160, 384, 399, 469, 124),
            (3840, 2160, 460, 439, 545, 125),
            (3840, 2160, 401, 387, 493, 53),
        ):
            frame = np.full((height, width, 3), (35, 36, 38), np.uint8)
            frame[68 : 68 + left, 80 : 80 + left] = cv2.resize(
                start, (left, left), interpolation=cv2.INTER_AREA
            )
            locator = BoardLocator()
            previous = locator.find(frame)
            self.assertIsNotNone(previous)
            frame[top : top + right, x : x + right] = cv2.resize(
                later, (right, right), interpolation=cv2.INTER_AREA
            )
            for prior in (None, previous, BoardRegion(1600, 68, 480)):
                with self.subTest(primary=left, secondary=right, prior=prior):
                    self.assertIsNone(locator.find(frame, prior))
                    self.assertTrue(locator.ambiguous)

    def test_unrelated_gradient_cannot_crowd_an_inset_out_of_the_palette(self):
        image = np.full((1080, 1920, 3), (35, 36, 38), np.uint8)
        board = chess.Board()
        image[68:548, 80:560] = render_svg(board)
        board.push_san('e4')
        image[101:293, 850:1042] = cv2.resize(
            silver(board, 480, 238, True), (192, 192), interpolation=cv2.INTER_AREA
        )
        y, x = np.indices((540, 960))
        image[540:, 960:] = np.dstack((20 + x * 90 // 960, 20 + y * 120 // 540, 50 + x * 90 // 960))
        locator = BoardLocator()
        self.assertIsNone(locator.find(image))
        self.assertTrue(locator.ambiguous)

    def test_small_inset_blocks_an_otherwise_clear_main_diagram(self):
        large, endgame = inset_boards()
        for width, height, x, y, side in (
            (1920, 1048, 832, 347, 168),
            (2560, 1440, 832, 347, 176),
            (2560, 1440, 1121, 51, 192),
            (3840, 2160, 832, 347, 160),
            (3840, 2160, 1121, 51, 168),
            (5120, 1440, 832, 347, 176),
            (5120, 1440, 832, 347, 192),
        ):
            with self.subTest(width=width, side=side):
                frame = np.full((height, width, 3), (35, 36, 38), np.uint8)
                frame[182:710, 26:554] = large
                locator = BoardLocator()
                previous = locator.find(frame)
                self.assertIsNotNone(previous)
                frame[y : y + side, x : x + side] = cv2.resize(
                    endgame, (side, side), interpolation=cv2.INTER_AREA
                )
                self.assertIsNone(locator.find(frame, previous))
                self.assertTrue(locator.ambiguous)
                initial = BoardLocator()
                self.assertIsNone(initial.find(frame))
                self.assertTrue(initial.ambiguous)
                frame[y : y + side, x : x + side] = (35, 36, 38)
                self.assertEqual(locator.find(frame, previous), previous)
                self.assertFalse(locator.ambiguous)

    def screen(self, x=170, y=90, size=480, screen_shape=(900, 1400)):
        image = np.full((*screen_shape, 3), 40, dtype=np.uint8)
        board = render(chess.Board())
        if size != 480:
            board = cv2.resize(board, (size, size))
        image[y : y + size, x : x + size] = board
        return image

    def test_locate_and_follow_move_resize(self):
        previous = None
        for x, y, size in [(170, 90, 480), (600, 220, 560), (30, 80, 320)]:
            with self.subTest(size=size):
                region = BoardLocator().find(self.screen(x, y, size), previous)
                self.assertIsNotNone(region)
                self.assertLessEqual(abs(region.x - x), 5)
                self.assertLessEqual(abs(region.y - y), 5)
                self.assertLessEqual(abs(region.size - size), 8)
                previous = region

    def test_fractional_tile_pitch_at_adjacent_screen_positions(self):
        # At 1920 px wide, a native 60 px square becomes 37.5 search pixels.
        for x, y in [(480, 160), (479, 160), (480, 161)]:
            with self.subTest(x=x, y=y):
                region = BoardLocator().find(self.screen(x, y, screen_shape=(1080, 1920)))
                self.assertIsNotNone(region)
                self.assertEqual((region.x, region.y, region.size), (x, y, 480))

    def test_reject_empty_and_obscured(self):
        self.assertIsNone(BoardLocator().find(np.full((600, 900, 3), 50, dtype=np.uint8)))
        image = self.screen()
        image[150:400, 200:550] = 30
        self.assertLess(BoardLocator.confidence(image, BoardRegion(170, 90, 480)), 0.88)

    def test_highlights_tolerated(self):
        board = render(chess.Board(), highlighted=(chess.E2, chess.E4))
        self.assertGreaterEqual(BoardLocator.confidence(board), 0.88)


if __name__ == '__main__':
    unittest.main()

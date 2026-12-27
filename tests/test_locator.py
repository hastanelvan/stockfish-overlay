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

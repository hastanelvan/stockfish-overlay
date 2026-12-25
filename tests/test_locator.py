import unittest

import chess
import cv2
import numpy as np
from test_tracker import render

from board_locator import BoardLocator, BoardRegion


class LocatorTests(unittest.TestCase):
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

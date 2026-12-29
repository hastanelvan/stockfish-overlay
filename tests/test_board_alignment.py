"""A grid-wide raster offset may be corrected only with independent piece evidence."""

import unittest

import chess
import cv2
import numpy as np
from PySide6.QtWidgets import QApplication
from test_calibration import silver
from test_tracker import render, render_svg

from board_view import BoardView
from board_visibility import _change, _common_light, _local_contrast
from preferences import Options
from tools.study_matrix import SCENES, board_crop
from tools.visibility_matrix import BADGES, PATCHES, cover
from tools.vision_matrix import tile_board
from tracker import BoardTracker, CalibrationError


def shifted(image, dx, dy):
    # Render a controlled residual pixel shift, including subpixel coverage
    # at a non-integral display scale, with no changes to piece labels.
    return cv2.warpAffine(
        image,
        np.float32([[1, 0, dx], [0, 1, dy]]),
        image.shape[1::-1],
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )


def custom(board, flipped=False):
    return np.maximum(silver(board, 480, 238, flipped), 30)


class LocalContrastTests(unittest.TestCase):
    def test_a_tint_can_explain_any_blend_but_no_extra_ink(self):
        old = np.full((1, 9), 128, dtype=np.uint8)
        for sign in (-1, 1):
            for tint in (0, 4, 27, 82):
                mixed = [0, 1, tint // 2, tint, tint + 1, tint + 42, -4, 125, -125]
                new = (128 + sign * np.array([mixed])).astype(np.uint8)
                residual = _change((old, new), backdrop=sign * tint)
                expected = [sign * (v - min(max(v, 0), tint)) for v in mixed]
                self.assertEqual(residual.dtype, np.int16)
                np.testing.assert_array_equal(residual, [expected])

    def test_contrast_checks_both_signs_and_excludes_padding(self):
        diff = np.zeros((22, 22), dtype=np.int16)
        diff[:4, :2] = -64
        diff[:4, 2:4] = 64
        self.assertEqual(int(diff.sum()), 0)
        self.assertTrue(_local_contrast(diff))
        diff[-4:, -4:] = diff[:4, :4]
        self.assertFalse(_local_contrast(diff))
        # Extending or reflecting the rim must not multiply this one sample.
        diff.fill(0)
        diff[0, 0] = 90
        self.assertFalse(_local_contrast(diff))

    def test_a_single_resampled_edge_is_not_sufficient_after_a_tint_change(self):
        for orientation in (False, True):
            diff = np.zeros((22, 22), dtype=np.int16)
            diff[9, 6:15] = 54
            diff[10, 6:15] = -52
            diff[12, 6:15] = 22
            sample = diff.T if orientation else diff
            self.assertTrue(_local_contrast(sample))
            self.assertFalse(_local_contrast(sample, resized_tint=True))
            # Adjacent lines of the same sign need independent assessment.
            diff[10] *= -1
            self.assertTrue(_local_contrast(sample, resized_tint=True))
            diff[10] = 0
            self.assertFalse(_local_contrast(sample, resized_tint=True))


class StudyRedrawTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def assert_patch_suspends(self, tracker, image):
        fen = tracker.board.fen(en_passant='fen')
        for _ in range(2):
            vote = tracker.observe(image)
            self.assertFalse(vote and vote.moves)
            self.assertFalse(tracker.last_position_matches)
            self.assertFalse(tracker.black_bottom)
            self.assertFalse(tracker.board.move_stack)
            self.assertEqual(tracker.board.fen(en_passant='fen'), fen)

    def assert_transition(self, tracker, frame, expected, flipped):
        old = tracker.black_bottom
        self.assertIsNone(tracker.observe(frame))
        self.assertFalse(tracker.last_position_matches)
        self.assertEqual(tracker.black_bottom, old)
        self.assertFalse(tracker.board.move_stack)
        self.assertEqual(tracker.observe(frame).moves, [expected.peek().uci()])
        self.assertTrue(tracker.last_position_matches)
        self.assertEqual(tracker.black_bottom, flipped)
        self.assertEqual(tracker.board.move_stack, [expected.peek()])
        self.assertEqual(
            tracker.board.fen(en_passant='fen').split()[:4], expected.fen(en_passant='fen').split()[:4]
        )

    @staticmethod
    def known_position(start, before, flipped):
        tracker = BoardTracker(
            start,
            flipped,
            turn=before.turn,
            castling=before.castling_xfen(),
            en_passant=before.fen(en_passant='fen').split()[3],
            trust_highlights=False,
            remember_theme=False,
        )
        tracker.set_orientation(flipped, automatic=True)
        return tracker

    def test_small_exposure_corrections_match_clipping_at_every_gray_level(self):
        pixels = np.arange(256, dtype=np.int16)
        for delta in range(-12, 13):
            shifted = np.clip(pixels + delta, 0, 255)
            old, new = _common_light(pixels, shifted, delta)
            self.assertEqual(old.dtype, np.int16)
            self.assertEqual(new.dtype, np.int16)
            np.testing.assert_array_equal(old, new)
            np.testing.assert_array_equal(old, np.clip(pixels, max(-delta, 0), min(255 - delta, 255)))
            # Bring the light sums back to the original signed scale.
            self.assertEqual(int(old.sum() - pixels.sum()), -(delta * (abs(delta) + 1)) // 2)
            back, restored = _common_light(shifted, pixels, -delta)
            np.testing.assert_array_equal(back, restored)
            np.testing.assert_array_equal(back, old + delta)

    def test_local_patch_must_survive_a_fading_highlight_or_an_unchanged_outline(self):
        view = BoardView(Options())
        self.addCleanup(view.close)
        # First a light and then a dark square lose their previous move tint.
        # On both bishops the paint barely changes the outline. On e7 it
        # darkens the light strokes and brightens adjacent dark strokes.
        for fen, prior, move, first, second, flip, origin, rgb, center, radius, paint in (
            (
                'rn3bn1/q4kp1/3p4/pp2p3/3p2P1/1PP4r/P1K1P2P/RNB3NR w - - 2 15',
                'c3c4',
                'g7g5',
                (542, 491, 21, 8, 1.75, 'png'),
                (467, 417, 21, 8, 1.75, 'png'),
                True,
                -4,
                (0, -2, 0),
                (464, 299),
                13,
                (36, 39, 47),
            ),
            (
                '1rb1r3/2Bp1kpp/pp4q1/5P2/1nPnp3/bP5P/P3NPP1/R2BK2R w KQ - 5 24',
                'h1g1',
                'e8d8',
                (481, 403, 21, 8, 1.75, 'png'),
                (511, 453, 21, 8, 1.25, 'png'),
                False,
                0,
                (2, 2, 2),
                (420, 488),
                11,
                (36, 39, 47),
            ),
            (
                'rnbqkb1r/1p1ppppp/2p5/p4n2/4P1P1/P2P1N2/1PPK1P1P/RNBQ1BR1 b kq - 5 7',
                'b7b5',
                'f1h3',
                (575, 512, 21, 8, 2, 'png'),
                (576, 499, 21, 8, 2, 'png'),
                True,
                -2,
                (0, 0, 0),
                (638, 58),
                19,
                (0, 0, 0),
            ),
            (
                'r1bqk3/p1p1b2r/1N1pp2p/1p4p1/1n1PQ3/6PP/P2NKP1R/R1B2B2 b q - 0 21',
                'd6d5',
                'd2f3',
                (682, 628, 21, 8, 2, 'png'),
                (735, 701, 21, 8, 1.5, 'png'),
                True,
                2,
                (-3, -3, -3),
                (425, 789),
                19,
                (36, 39, 47),
            ),
        ):
            with self.subTest(prior=prior, move=move):
                before = chess.Board(fen)
                before.push_uci(prior)
                start = cv2.add(board_crop(view, before, False, first), (origin, origin, origin, 0))
                after = before.copy()
                after.push_uci(move)
                frame = board_crop(view, after, flip, second)
                clear = cv2.add(frame, (*rgb, 0))
                self.assert_transition(self.known_position(start, before, False), clear, after, flip)
                ink = frame.copy()
                cv2.circle(ink, center, radius, paint, -1, cv2.LINE_AA)
                mark = cv2.add(cv2.addWeighted(frame, 0.55, ink, 0.45, 0), (*rgb, 0))
                tracker = self.known_position(start, before, False)
                self.assert_patch_suspends(tracker, mark)
                self.assert_transition(tracker, clear, after, flip)

    def test_local_contrast_survives_a_change_of_both_board_colors(self):
        before = chess.Board()
        for move in ('e3', 'b6', 'Bd3'):
            before.push_san(move)
        start = render_svg(before, lastmove=before.peek())
        after = before.copy()
        after.push_san('Na6')
        for flipped, center in ((False, (199, 334)), (True, (259, 154))):
            with self.subTest(flipped=flipped):
                clear = tile_board(after, 'cburnett', flipped, 'slate', 480)
                self.assert_transition(self.known_position(start, before, False), clear, after, flipped)
                ink = clear.copy()
                cv2.ellipse(ink, center, (11, 8), 33, 0, 360, (237, 237, 237), -1, cv2.LINE_AA)
                covered = cv2.addWeighted(clear, 0.5, ink, 0.5, 0)
                tracker = self.known_position(start, before, False)
                self.assert_patch_suspends(tracker, covered)
                self.assert_transition(tracker, clear, after, flipped)

    def test_redrawn_rook_baseline_does_not_hide_a_bishop_move(self):
        # The h8 rook's thin horizontal stroke spans a different pixel
        # row after resizing. No new paint was added to the diagram.
        board = chess.Board('2b4r/8/2p1P1kp/P2pQ2R/p1PP2P1/4r1PN/8/2b2K2 b - - 1 45')
        start = tile_board(board, 'cburnett', False, 'walnut', 246)
        tracker = self.known_position(start, board, False)
        board.push_uci('c1a3')
        self.assert_transition(tracker, tile_board(board, 'cburnett', False, 'slate', 408), board, False)

    def test_a_flipped_rook_can_shift_across_two_adjacent_rows(self):
        before = chess.Board()
        before.push_san('h3')
        after = before.copy()
        after.push_san('b6')
        for flipped in (True, False):
            with self.subTest(flipped=flipped):
                old = ('slate', 253) if flipped else ('sage', 312)
                new = ('sage', 312) if flipped else ('slate', 253)
                start = tile_board(before, 'cburnett', flipped, *old)
                clear = tile_board(after, 'cburnett', not flipped, *new)
                self.assert_transition(self.known_position(start, before, flipped), clear, after, not flipped)

    def test_ink_on_a_redrawn_rook_can_also_change_total_light_locally(self):
        before = chess.Board()
        for san in ('h4', 'a5', 'Rh3'):
            before.push_san(san)
        start = render_svg(before, lastmove=before.peek())
        after = before.copy()
        after.push_san('d6')
        for size, center, axes in ((367, (15, 118), (8, 6)), (617, (24, 198), (14, 10))):
            with self.subTest(size=size):
                clear = tile_board(after, 'cburnett', True, 'slate', size)
                self.assert_transition(self.known_position(start, before, False), clear, after, True)
                overlay = clear.copy()
                cv2.ellipse(overlay, center, axes, 33, 0, 360, (237, 237, 237), -1, cv2.LINE_AA)
                tracker = self.known_position(start, before, False)
                self.assert_patch_suspends(tracker, cv2.addWeighted(clear, 0.32, overlay, 0.68, 0))
                self.assert_transition(tracker, clear, after, True)

    def test_red_check_halo_appears_and_clears_around_a_stationary_king(self):
        before = chess.Board()
        before.push_san('e4')
        before.push_san('d5')
        checked = before.copy()
        checked.push_san('Bb5+')
        self.assertTrue(checked.is_check())
        after = checked.copy()
        after.push_san('c6')
        self.assertFalse(after.is_check())
        for flipped in (False, True):
            with self.subTest(flipped=flipped):
                start = tile_board(before, 'cburnett', flipped, 'slate', 480)
                halo = render_svg(checked, not flipped, lichess_marks=(chess.C6,))
                final = tile_board(after, 'cburnett', flipped, 'sage', 480)
                self.assert_transition(self.known_position(start, before, flipped), halo, checked, not flipped)
                self.assert_transition(self.known_position(halo, checked, not flipped), final, after, flipped)

    def test_check_and_last_move_colors_accept_resampled_glyphs(self):
        view = BoardView(Options())
        self.addCleanup(view.close)
        for fen, prior, move, first, second in (
            (
                'rn2kbnr/pp6/2p1b3/3P2pp/5q2/1PN3N1/P1PPKPPP/R1B2B1R w kq - 3 11',
                'g3f5',
                'f4e3',
                (686, 625, 21, 8, 1.75, 'png'),
                (447, 412, 21, 8, 1.25, 'png'),
            ),
            (
                '1n1qk1r1/r1p1b1Qp/1pb1pp2/p2p2N1/3P2nB/8/1PP1PPPP/RN2KB1R w KQ - 1 14',
                'g7h8',
                'a5a4',
                (424, 341, 21, 8, 1.25, 'png'),
                (673, 579, 21, 8, 1.25, 'png'),
            ),
        ):
            with self.subTest(prior=prior, move=move):
                board = chess.Board(fen)
                board.push_uci(prior)
                tracker = self.known_position(board_crop(view, board, True, first), board, True)
                board.push_uci(move)
                self.assert_transition(tracker, board_crop(view, board, True, second), board, True)

    def test_shared_rook_redraw_survives_exposure_without_excusing_a_local_patch(self):
        view = BoardView(Options())
        self.addCleanup(view.close)
        board = chess.Board()
        start = board_crop(view, board, False, (759, 691, 21, 8, 1.75, 'png'))
        tracker = BoardTracker(start, None, remember_theme=False)
        board.push_uci('c2c3')
        crop = board_crop(view, board, True, (405, 372, 21, 8, 1.25, 'png'))
        marked = crop.copy()
        cv2.circle(marked, (31, 323), 8, (36, 39, 47), -1, cv2.LINE_AA)
        obscured = cv2.addWeighted(crop, 0.55, marked, 0.45, 6)
        self.assert_patch_suspends(tracker, obscured)
        clear = cv2.add(crop, (6, 6, 6, 0))
        self.assert_transition(tracker, clear, board, True)
        self.assertEqual(tracker.board.fen(), board.fen())

    def test_rook_redraw_can_be_valid_after_the_other_rook_was_exchanged(self):
        view = BoardView(Options())
        self.addCleanup(view.close)
        before = chess.Board()
        for san in ('a4', 'a5', 'Ra3', 'Ra6', 'Rg3', 'Rg6', 'Rxg6', 'fxg6'):
            before.push_san(san)
        start = board_crop(view, before, False, (759, 691, 21, 8, 1.75, 'png'))
        after = before.copy()
        after.push_san('c3')
        crop = board_crop(view, after, True, (405, 372, 21, 8, 1.25, 'png'))
        for change in (0, 4, 6, 8):
            with self.subTest(change=change):
                tracker = BoardTracker(
                    start,
                    False,
                    turn=before.turn,
                    castling=before.castling_xfen(),
                    en_passant='-',
                    remember_theme=False,
                )
                tracker.set_orientation(False, automatic=True)
                clear = cv2.add(crop, (change, change, change, 0))
                badge = crop.copy()
                cv2.circle(badge, (24, 24), 8, (36, 39, 47), -1, cv2.LINE_AA)
                marked = cv2.addWeighted(crop, 0.55, badge, 0.45, change)
                self.assert_patch_suspends(tracker, marked)
                self.assert_transition(tracker, clear, after, True)

    def test_rook_base_redraw_during_brightness_and_device_scale_change(self):
        view = BoardView(Options())
        self.addCleanup(view.close)
        cases = (
            (
                'rnb1kb1r/3ppp1p/2pq2p1/pp3nN1/3PP1P1/P7/1PPK1PBP/RNBQ2R1 b kq - 0 11',
                'd6a3',
                True,
                (471, 391, 1.25),
                (721, 676, 1.5),
                2,
                (-2, -2, -2),
            ),
            (
                'rnbqkbnr/ppppppp1/7p/8/3P2P1/8/PPP1PP1P/RNBQKBNR b KQkq - 0 2',
                'a7a6',
                False,
                (557, 515, 1),
                (520, 452, 1.75),
                2,
                (-2, -4, -2),
            ),
            (
                'r1b1kbnr/pp2ppp1/7p/q2p4/1np4P/P1PP1N2/1P2PPP1/RNBQKB1R b KQkq - 2 9',
                'c8d7',
                True,
                (656, 588, 1.25),
                (461, 427, 1.25),
                -10,
                (0, 0, -2),
            ),
        )
        for fen, move, flipped, first, second, origin, rgb in cases:
            with self.subTest(move=move):
                before = chess.Board(fen)
                after = before.copy()
                after.push_uci(move)
                a = board_crop(view, before, False, (*first[:2], 21, 8, first[2], 'png'))
                b = board_crop(view, after, flipped, (*second[:2], 21, 8, second[2], 'png'))
                start = cv2.add(a, (origin, origin, origin, 0))
                clear = cv2.add(b, (*rgb, 0))
                tracker = self.known_position(start, before, False)
                self.assert_transition(tracker, clear, after, flipped)

    def test_mark_on_a_queen_is_not_a_stroke_redrawn_across_its_full_width(self):
        view = BoardView(Options())
        self.addCleanup(view.close)
        before = chess.Board('3k2nr/p3p2p/1pr2p1b/2pq4/P2P4/RP1BBN1b/5PPP/1N2QKR1 w - - 2 24')
        board = before.copy()
        board.push_uci('d3g6')
        start = board_crop(view, before, False, (624, 581, 21, 8, 1.5, 'png'))
        clean = board_crop(view, board, True, (757, 680, 21, 8, 1.5, 'png'))
        # One pixel of displacement can bring the net difference below
        # the whole-tile threshold while a local obstruction remains.
        for dx, dy, shift in ((0, 0, -6), (0, 1, -6), (-2, 2, -6), (2, 2, 0), (1, -1, 4)):
            with self.subTest(dx=dx, dy=dy, shift=shift):
                patch = clean.copy()
                cv2.circle(patch, (527 + dx, 532 + dy), 19, (36, 39, 47), -1, cv2.LINE_AA)
                covered = cv2.addWeighted(clean, 0.55, patch, 0.45, 0)
                offset = (shift, shift, shift, 0)
                tracker = BoardTracker(start, False, turn=before.turn, castling='-', en_passant='-')
                tracker.set_orientation(False, automatic=True)
                self.assert_patch_suspends(tracker, cv2.add(covered, offset))
                self.assert_transition(tracker, cv2.add(clean, offset), board, True)

    def test_a_queen_keeps_its_color_on_pale_and_dark_squares(self):
        view = BoardView(Options())
        self.addCleanup(view.close)
        for fen, flipped, scene in (
            (chess.STARTING_FEN, False, (470, 414, 21, 8, 1.25, 'png')),
            (
                'r1bqkbnr/p1p3pp/1n1p1p2/1p6/3P3P/1P2Pp2/PBP1QPP1/RN2KB1R w KQkq - 2 9',
                False,
                (397, 352, 21, 8, 1.5, 'png'),
            ),
            (
                'rn2k3/2p2pp1/4bn2/1p1Pp1p1/P4qPr/b1PP4/PBK2P2/R4BR1 b q - 0 19',
                True,
                (416, 382, 21, 8, 1.5, 'png'),
            ),
        ):
            with self.subTest(fen=fen):
                board = chess.Board(fen)
                crop = board_crop(view, board, flipped, scene)
                actual = BoardTracker(crop, flipped, turn=board.turn, remember_theme=False)
                self.assertEqual(actual.board.board_fen(), board.board_fen())

    def test_distributed_or_opposite_edge_changes_can_survive_study_redraw(self):
        view = BoardView(Options())
        self.addCleanup(view.close)
        cases = (
            (
                'r1bqkbnr/p1pn1ppp/3p4/1p6/3P4/1P2Pp1P/PBP2PP1/RN1QKB1R w KQkq - 0 7',
                'h3h4',
                True,
                False,
                (803, 717, 1.25),
                (394, 346, 1),
            ),
            (
                'rnbqkb1r/pppp1ppp/5n2/4p3/P4P2/2N5/1PPPP1PP/R1BQKBNR b KQkq - 1 3',
                'b8a6',
                False,
                False,
                (504, 414, 1.5),
                (412, 363, 1.5),
            ),
            (
                'r3kb2/p1p2p2/1p1qpn2/2nb2Qp/3P3P/PP3P2/2K1PPR1/RN3B2 w q - 2 23',
                'c2b2',
                True,
                True,
                (504, 418, 1.5),
                (509, 414, 1.5),
            ),
        )
        for fen, move, start_flip, end_flip, first, second in cases:
            with self.subTest(move=move):
                board = chess.Board(fen)
                initial = board_crop(view, board, start_flip, (*first[:2], 21, 8, first[2], 'png'))
                tracker = self.known_position(initial, board, start_flip)
                board.push_uci(move)
                frame = board_crop(view, board, end_flip, (*second[:2], 21, 8, second[2], 'png'))
                self.assert_transition(tracker, frame, board, end_flip)

    def test_redrawing_thin_strokes_does_not_freeze_the_position(self):
        view = BoardView(Options())
        self.addCleanup(view.close)
        for opening, move, start, final, flipped in (
            (None, 'e2e4', SCENES[0], SCENES[2], False),
            (None, 'e2e4', SCENES[1], SCENES[3], True),
            ('b1a3', 'g8f6', (723, 634, 21, 8, 1.25, 'png'), (731, 640, 21, 8, 1.25, 'png'), True),
            (None, 'e2e4', SCENES[3], SCENES[0], False),
        ):
            with self.subTest(first=start, last=final):
                board = chess.Board()
                if opening:
                    board.push_uci(opening)
                first = board_crop(view, board, flipped, start)
                tracker = BoardTracker(
                    first,
                    flipped,
                    turn=board.turn,
                    castling=board.castling_xfen(),
                    trust_highlights=False,
                    remember_theme=False,
                )
                board.push_uci(move)
                second = board_crop(view, board, flipped, final)
                self.assertIsNone(tracker.observe(second))
                self.assertFalse(tracker.last_position_matches)
                self.assertEqual(tracker.observe(second).moves, [move])
                self.assertEqual(tracker.board.board_fen(), board.board_fen())


class AlignmentTests(unittest.TestCase):
    def test_fractional_scroll_across_the_board_is_not_a_local_badge(self):
        for draw in (render_svg, render, custom):
            for flip in (False, True):
                board = chess.Board()
                opening = draw(board, flip)
                bank = BoardTracker.learn_reference(opening, flip)
                board.push_san('e4')
                image = draw(board, flip)
                for dx, dy in ((0.25, 0), (0, 0.5), (0.25, 0.25)):
                    with self.subTest(art=draw.__name__, flip=flip, dx=dx, dy=dy):
                        tracker = BoardTracker(opening, None, templates=bank)
                        bad = shifted(cover(image, flip, BADGES['red']), dx, dy)
                        for _ in range(2):
                            tracker.observe(bad)
                            self.assertFalse(tracker.last_position_matches)
                            self.assertFalse(tracker.board.move_stack)
                        frame = shifted(image, dx, dy)
                        self.assertIsNone(tracker.observe(frame))
                        self.assertFalse(tracker.last_position_matches)
                        move = tracker.observe(frame)
                        self.assertIsNotNone(move)
                        self.assertEqual(move.moves, ['e2e4'])
                        self.assertEqual(tracker.board.fen(), board.fen())
                        self.assertEqual(tracker.black_bottom, flip)

    def test_local_badge_on_king_cannot_be_explained_by_a_shared_shift(self):
        for flipped in (False, True):
            board = chess.Board()
            start = custom(board, flipped)
            bank = BoardTracker.learn_reference(start, flipped)
            board.push_san('e4')
            clean = custom(board, flipped)
            changed = clean.copy()
            x, y = (180, 420) if flipped else (240, 0)
            tile = changed[y : y + 60, x : x + 60]
            cv2.circle(tile, (30, 29), 9, (30,) * 3, -1, cv2.LINE_AA)
            cv2.polylines(tile, [np.int32([(25, 29), (28, 32), (35, 25)])], False, (190,) * 3, 2, cv2.LINE_AA)
            for dy in (0, 0.75):
                with self.subTest(flipped=flipped, dy=dy):
                    view = BoardTracker(start, None, templates=bank)
                    frame = shifted(changed, -0.75, dy)
                    for _ in range(3):
                        view.observe(frame)
                        self.assertFalse(view.last_position_matches)
                        self.assertEqual(view.board.fen(), chess.STARTING_FEN)
                    restored = shifted(clean, -0.75, dy)
                    self.assertIsNone(view.observe(restored))
                    self.assertEqual(view.observe(restored).moves, ['e2e4'])

    def test_diagonal_shift_must_recover_only_after_obstruction_clears(self):
        for flipped in (False, True):
            board = chess.Board()
            opening = custom(board, flipped)
            bank = BoardTracker.learn_reference(opening, flipped)
            board.push_san('e4')
            moved = custom(board, flipped)
            for name, mark in (('badge', BADGES['green']), ('panel', PATCHES['pale panel'])):
                with self.subTest(flipped=flipped, mark=name):
                    view = BoardTracker(opening, None, templates=bank)
                    dirty = shifted(cover(moved, flipped, mark), -1, 1)
                    clear = shifted(moved, -1, 1)
                    for _ in range(3):
                        view.observe(dirty)
                        self.assertFalse(view.last_position_matches)
                        self.assertEqual(view.board.fen(), chess.STARTING_FEN)
                    self.assertIsNone(view.observe(clear))
                    second = view.observe(clear)
                    self.assertIsNotNone(second)
                    self.assertEqual(second.moves, ['e2e4'])
                    self.assertEqual(view.board.fen(), board.fen())

    def test_registered_single_scale_set_can_follow_a_shifted_source(self):
        for flipped in (True, False):
            board = chess.Board()
            start = custom(board, flipped)
            bank = BoardTracker.learn_reference(start, flipped)
            self.assertEqual(len(bank['K']), 1)
            view = BoardTracker(start, None, templates=bank)
            for san, dx, dy in [('e4', 0.75, 0.75), ('c5', -1, 0), ('Nf3', 0, -1)]:
                with self.subTest(flipped=flipped, san=san):
                    board.push_san(san)
                    photo = shifted(custom(board, flipped), dx, dy)
                    self.assertIsNone(view.observe(photo))
                    result = view.observe(photo)
                    self.assertIsNotNone(result)
                    self.assertEqual(result.moves, [board.peek().uci()])
                    self.assertEqual(view.board.move_stack, board.move_stack)
                    read = BoardTracker(photo, flipped, templates=bank, turn=board.turn)
                    self.assertEqual(read.board.board_fen(), board.board_fen())
                    read.resync(photo, turn=board.turn)
                    self.assertEqual(read.board.board_fen(), board.board_fen())

    def test_global_raster_shift_survives_both_orientations_and_resync(self):
        for flipped in (True, False):
            board = chess.Board()
            for san in ('e4', 'c5', 'Nf3'):
                board.push_san(san)
            for dx, dy in ((1, 0), (0, -1), (0.75, 0.75), (-0.75, 0.75)):
                with self.subTest(flipped=flipped, dx=dx, dy=dy):
                    photo = shifted(render_svg(board, flipped), dx, dy)
                    view = BoardTracker(photo, flipped, turn=board.turn, remember_theme=False)
                    self.assertEqual(view.board.board_fen(), board.board_fen())
                    self.assertEqual(view.board.turn, board.turn)
                    view.resync(photo, turn=board.turn)
                    self.assertEqual(view.board.board_fen(), board.board_fen())

    def test_shift_cannot_cast_an_extra_vote_or_lose_history(self):
        for flipped in (True, False):
            for palette in ('normal', 'silver'):
                with self.subTest(flipped=flipped, palette=palette):

                    def image(board, flip=flipped, style=palette):
                        return render_svg(board, flip) if style == 'normal' else silver(board, 480, 238, flip)

                    board = chess.Board()
                    view = BoardTracker(image(board), None, remember_theme=False)
                    self.assertEqual(view.black_bottom, flipped)
                    for san, dx, dy in [('e4', 0.75, 0.75), ('c5', -1, 0), ('Nf3', 0, 1)]:
                        board.push_san(san)
                        photo = shifted(image(board), dx, dy)
                        self.assertIsNone(view.observe(photo))
                        self.assertFalse(view.last_position_matches)
                        result = view.observe(photo)
                        self.assertIsNotNone(result)
                        self.assertEqual(result.moves, [board.peek().uci()])
                        self.assertEqual(view.board.move_stack, board.move_stack)
                        self.assertEqual(view.black_bottom, flipped)

    def test_obstruction_does_not_become_an_alignment_vote(self):
        board = chess.Board()
        opening = render_svg(board)
        board.push_san('e4')
        clean = render_svg(board)
        for name, mark in {**BADGES, **PATCHES}.items():
            with self.subTest(name=name):
                view = BoardTracker(opening, None, remember_theme=False)
                image = shifted(cover(clean, False, mark), 0.75, 0.75)
                for _ in range(3):
                    view.observe(image)
                    self.assertFalse(view.last_position_matches)
                    self.assertEqual(view.board.fen(), chess.STARTING_FEN)
                self.assertIsNone(view.observe(clean))
                self.assertEqual(view.observe(clean).moves, ['e2e4'])

    def test_one_displaced_piece_does_not_move_the_grid(self):
        board = chess.Board()
        # Use the single-scale reference. The built-in bank contains
        # extra scales and can already recognize this shifted bishop.
        clean = custom(board)
        view = BoardTracker(clean, None, templates=BoardTracker.learn_reference(clean))
        bad = clean.copy()
        bad[:60, 120:180] = shifted(clean[:60, 120:180], 1, 1)
        for _ in range(3):
            view.observe(bad)
            self.assertFalse(view.last_position_matches)
        self.assertIsNone(view.observe(clean))
        self.assertTrue(view.last_position_matches)

    def test_weak_separation_is_not_evidence_for_a_global_correction(self):
        # This geometric set has nearly identical silhouettes. A shift can
        # change which symbol is nearest. Keep its original ambiguity gate.
        board = chess.Board()
        bank = BoardTracker.learn_reference(render(board))
        with self.assertRaises(CalibrationError):
            BoardTracker(shifted(render(board), 1, 1), False, templates=bank)

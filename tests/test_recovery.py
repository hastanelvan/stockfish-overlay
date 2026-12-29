"""Synthetic frames only. An interruption must never rewrite verified history."""
import tempfile
import time
import unittest
import zipfile
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import MagicMock, patch

import chess
import cv2
import numpy as np
from PySide6.QtCore import QPoint, QRect, QSettings
from PySide6.QtWidgets import QApplication
from test_board_view import example
from test_tracker import render, render_svg

from auto_app import AutoWindow
from board_locator import BoardLocator, BoardRegion
from engine import Analyzer
from game_history import GameHistory
from recognition import State
from study_import import DocumentReader
from tools.vision_matrix import tile_board
from tracker import REFERENCE_MARK, BoardTracker, CalibrationError, ObscuredFrame


def badge(image, x, y, radius, color):
    marked = image.copy()
    cv2.circle(marked, (x, y), radius, color, -1, cv2.LINE_AA)
    cv2.line(marked, (x-8, y-6), (x+5, y+7), (223, 216, 205), 2, cv2.LINE_AA)
    return marked


def bishop_promotion(flipped, radius=18):
    before = chess.Board('7k/8/8/8/8/3P4/1p6/4K3 b - - 0 1')
    after = before.copy()
    after.push_uci('b2b1b')
    clean = render_svg(after, flipped)
    x, y = (388, 32) if flipped else (88, 452)
    return before, after, clean, badge(clean, x, y, radius, (0, 0, 0))


def canvas(board, x, y, width=1100, height=560):
    pixels = np.full((height, width, 3), 35, np.uint8)
    pixels[y:y+board.shape[0], x:x+board.shape[1]] = board
    return pixels


class GeometryTests(unittest.TestCase):
    def test_one_file_shift_matching_half_an_edge_is_not_a_second_board(self):
        board = render(chess.Board())
        exterior = board[0, 0].copy()
        for horizontal in (False, True):
            image = np.empty((480, 600, 3), np.uint8)
            image[:] = exterior
            image[:, 60:540] = board
            if horizontal:
                image = image.transpose(1, 0, 2).copy()
            locator = BoardLocator()
            geometry = locator.find(image)
            self.assertFalse(locator.ambiguous)
            self.assertEqual((geometry.x, geometry.y, geometry.size),
                             (0, 60, 480) if horizontal else (60, 0, 480))

    def test_unfamiliar_back_rank_exchange_is_not_a_standard_opening(self):
        board = chess.Board()
        for i, san in enumerate('Na3 Rb1 Nb5 Nd4 Nb3 Na1 Nh3 Rg1 Ng5 Ne4 Ng3 Nh1'.split()):
            board.push_san(san)
            board.push_san('Nf6' if i % 2 == 0 else 'Ng8')
        self.assertEqual(board.castling_xfen(), 'kq')
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder) / 'custom.npz'
            for flipped in (False, True):
                with self.assertRaises(CalibrationError):
                    BoardTracker(render(board, flipped), None, profile_path=profile)
                self.assertFalse(profile.exists())
                known = BoardTracker(render_svg(board, flipped), None, profile_path=profile)
                self.assertEqual(known.board.board_fen(), board.board_fen())

    def test_unchanged_source_reuses_only_verified_geometry(self):
        image = render_svg(chess.Board())
        screen = canvas(image, 20, 20)
        locator = BoardLocator()
        previous = locator.find(screen)
        with patch.object(locator, '_scan', wraps=locator._scan) as scan:
            self.assertEqual(locator.find(screen.copy(), previous), previous)
            scan.assert_not_called()
            screen[0, 0, 0] ^= 1
            self.assertEqual(locator.find(screen, previous), previous)
            scan.assert_called_once()
            screen[20:500, 580:1060] = image
            self.assertIsNone(locator.find(screen, previous))
            self.assertTrue(locator.ambiguous)
            self.assertIsNone(locator.find(screen))
            self.assertTrue(locator.ambiguous)
            self.assertEqual(scan.call_count, 2)

    def test_refit_drift_even_when_prior_checker_score_is_perfect(self):
        image = render_svg(chess.Board())
        region = BoardRegion(20, 20, 480)
        for x, y in ((24, 20), (26, 18), (19, 23)):
            with self.subTest(x=x, y=y):
                detected = BoardLocator().find(canvas(image, x, y), region)
                self.assertEqual((detected.x, detected.y, detected.size), (x, y, 480))

    def test_competing_boards_are_ambiguous_even_with_old_location(self):
        image = render_svg(chess.Board())
        screen = canvas(image, 20, 20)
        screen[20:500, 580:1060] = image
        for previous in (None, BoardRegion(20, 20, 480)):
            with self.subTest(previous=previous):
                self.assertIsNone(BoardLocator().find(screen, previous))

    def test_small_board_on_wide_source(self):
        import cv2
        for size in (240, 320):
            with self.subTest(size=size):
                image = cv2.resize(render_svg(chess.Board()), (size, size), interpolation=cv2.INTER_AREA)
                result = BoardLocator().find(canvas(image, 480, 160, width=3840, height=1080))
                self.assertIsNotNone(result)
                self.assertLessEqual(abs(result.x - 480) + abs(result.y - 160) + abs(result.size - size), 3)


class ProfileTests(unittest.TestCase):
    def test_repeated_or_compressed_badges_do_not_vote_for_a_move(self):
        for double, compressed in ((False, True), (True, False), (True, True)):
            with self.subTest(double=double, compressed=compressed):
                board = chess.Board()
                view = BoardTracker(render_svg(board), None, remember_theme=False)
                for san in (None, 'Nf3'):
                    if san:
                        board.push_san(san)
                    image = render_svg(board)
                    for x in ([88, 388] if double else [88]):
                        image = badge(image, x, 32, 15, (30, 40, 48))
                    if compressed:
                        ok, data = cv2.imencode('.jpg', cv2.cvtColor(image, cv2.COLOR_RGB2BGR),
                                                [cv2.IMWRITE_JPEG_QUALITY, 83])
                        self.assertTrue(ok)
                        image = cv2.cvtColor(cv2.imdecode(data, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
                    for _ in range(3):
                        view.observe(image)
                        self.assertFalse(view.last_position_matches)
                        self.assertFalse(view.board.move_stack)
                    with self.assertRaises(CalibrationError):
                        BoardTracker(image, None, remember_theme=False)
                clean = render_svg(board)
                self.assertIsNone(view.observe(clean))
                self.assertEqual(view.observe(clean).moves, ['g1f3'])

    def test_obscured_bishop_cannot_be_imported_as_a_knight(self):
        for flipped in (False, True):
            for radius in (18, 20, 22):
                with self.subTest(flipped=flipped, radius=radius), tempfile.TemporaryDirectory() as directory:
                    _, after, clean, dirty = bishop_promotion(flipped, radius)
                    image = Path(directory) / 'position.png'
                    for frame in (clean, dirty):
                        ok, data = cv2.imencode('.png', cv2.cvtColor(frame, cv2.COLOR_RGB2BGR))
                        self.assertTrue(ok)
                        image.write_bytes(data.tobytes())
                        reader = DocumentReader(image, image.with_suffix('.npz'))
                        reader.run()
                        if frame is clean:
                            self.assertIsNone(reader.error)
                            choices = [c.board.board_fen() for c in reader.choices if c.flipped == flipped]
                            self.assertEqual(choices, [after.board_fen()])
                        else:
                            self.assertFalse(reader.choices)
                            self.assertIsNone(reader.study)
                            self.assertTrue(reader.error)
                            with self.assertRaises(CalibrationError):
                                BoardTracker(frame, flipped, turn=after.turn, remember_theme=False)

    def test_flat_center_of_a_single_rook_is_part_of_the_piece(self):
        for size, palette in ((240, 'walnut'), (271, 'sage'), (512, 'slate'), (625, 'sage'), (779, 'slate')):
            for flipped in (False, True):
                with self.subTest(size=size, flipped=flipped):
                    board = chess.Board('7k/8/8/8/8/3P4/1p6/4K3 b - - 0 1')
                    start = tile_board(board, 'cburnett', flipped, palette, size)
                    view = BoardTracker(start, flipped, turn=board.turn, remember_theme=False)
                    board.push_uci('b2b1r')
                    image = tile_board(board, 'cburnett', flipped, palette, size)
                    self.assertIsNone(view.observe(image))
                    self.assertEqual(view.observe(image).moves, ['b2b1r'])
                    self.assertEqual(view.board.fen(), board.fen())
                    diagram = BoardTracker(image, flipped, turn=board.turn, remember_theme=False)
                    self.assertEqual(diagram.board.board_fen(), board.board_fen())

    def test_white_badge_inside_a_promoted_rook_is_not_an_intact_piece(self):
        before = chess.Board('7k/8/8/8/8/3P4/1p6/R3K3 b - - 0 1').mirror()
        after = before.copy()
        after.push_uci('b7a8r')
        for flipped in (False, True):
            with self.subTest(flipped=flipped):
                start = tile_board(before, 'cburnett', flipped, 'walnut', 480)
                clean = tile_board(after, 'cburnett', flipped, 'walnut', 480)
                center = 450 if flipped else 30
                dirty = clean.copy()
                cv2.circle(dirty, (center-2, center+2), 15, (255, 255, 255), -1, cv2.LINE_AA)
                cv2.line(dirty, (center-10, center-4), (center+3, center+9), (34, 41, 54), 2, cv2.LINE_AA)
                view = BoardTracker(start, flipped, turn=before.turn, remember_theme=False)
                for _ in range(3):
                    view.observe(dirty)
                    self.assertFalse(view.last_position_matches)
                    self.assertFalse(view.board.move_stack)
                with self.assertRaises(CalibrationError):
                    BoardTracker(dirty, flipped, turn=after.turn, remember_theme=False)
                self.assertIsNone(view.observe(clean))
                self.assertEqual(view.observe(clean).moves, ['b7a8r'])
                self.assertEqual(view.board.fen(), after.fen())

    def test_jpeg_shades_in_the_same_sparse_piece_are_consistent(self):
        board = chess.Board('7k/8/8/8/8/3P4/1p6/4K3 b - - 0 1').mirror()
        board.push_uci('b7b8q')
        for side, theme in ((779, 'slate'), (951, 'walnut')):
            for flipped in (False, True):
                with self.subTest(side=side, flipped=flipped):
                    image = tile_board(board, 'cburnett', flipped, theme, side)
                    ok, data = cv2.imencode('.jpg', cv2.cvtColor(image, cv2.COLOR_RGB2BGR),
                                            [cv2.IMWRITE_JPEG_QUALITY, 83])
                    self.assertTrue(ok)
                    decoded = cv2.cvtColor(cv2.imdecode(data, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
                    view = BoardTracker(decoded, flipped, turn=board.turn, remember_theme=False)
                    self.assertEqual(view.board.board_fen(), board.board_fen())

    def test_batched_medians_match_each_square_without_crossing_grid_lines(self):
        rng = np.random.default_rng(437)
        for h, w in ((20, 20), (60, 60), (61, 63), (64, 64)):
            # Non-contiguous RGB view of a flipped four-channel buffer.
            rgb = rng.integers(0, 256, (8*h, 8*w, 4), dtype=np.uint8)[::-1, :, :3]
            tiles = rgb.reshape(8, h, 8, w, 3).swapaxes(1, 2)
            corners, sides = BoardTracker._edge_colors(tiles)
            e, y, x = max(2, int(min(h, w)*.08)), h//2, w//2
            for row, col in np.ndindex(8, 8):
                tile = rgb[row*h:(row+1)*h, col*w:(col+1)*w]
                for values, areas in (
                    (corners, (tile[:e, :e], tile[:e, -e:], tile[-e:, :e], tile[-e:, -e:])),
                    (sides, (tile[:e, x-e:x+e], tile[-e:, x-e:x+e], tile[y-e:y+e, :e], tile[y-e:y+e, -e:])),
                ):
                    samples = np.vstack([area.reshape(-1, 3) for area in areas])
                    np.testing.assert_array_equal(values[row, col], np.median(samples, axis=0))

    def test_tiny_components_are_discarded_only_below_the_area_threshold(self):
        board = render_svg(chess.Board())
        # At 60 px a component must contain at least 44 pixels to be retained.
        for width, expected in ((10, False), (11, True)):
            trial = board.copy()
            trial[265:269, 85:85+width] = (17, 36, 52)
            mask = BoardTracker.features(trial, reference_sheet=True)[33][:, :, 0]
            self.assertEqual(bool(mask.any()), expected)

    def test_compressed_background_blocks_and_opposite_color_highlights_are_valid(self):
        board = chess.Board()
        for san in ('Nf3', 'd5', 'g3', 'Bg4'):
            board.push_san(san)
        for flipped in (False, True):
            image = render_svg(board, flipped, board.peek())
            ok, data = cv2.imencode('.jpg', cv2.cvtColor(image, cv2.COLOR_RGB2BGR),
                                    [cv2.IMWRITE_JPEG_QUALITY, 83])
            self.assertTrue(ok)
            decoded = cv2.cvtColor(cv2.imdecode(data, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
            view = BoardTracker(decoded, None, remember_theme=False)
            self.assertEqual(view.black_bottom, flipped)
            self.assertEqual(view.board.board_fen(), board.board_fen())

    def test_translucent_color_on_a_small_queen_cannot_confirm_a_move(self):
        board = chess.Board('7k/8/8/8/6q1/8/4P3/K7 w - - 0 1')
        first = render_svg(board)
        board.push_uci('e2e4')
        for flip in (False, True):
            clean = cv2.resize(render_svg(board, flip), (246, 246), interpolation=cv2.INTER_AREA)
            x, y = (46, 108) if flip else (200, 138)
            for radius, offset, alpha in ((3, 0, .45), (4, 8, .45), (4, 8, 1.0),
                                          (4, 10, .45), (5, 10, .45), (4, 10, 1.0)):
                with self.subTest(flip=flip, radius=radius, offset=offset, alpha=alpha):
                    view = BoardTracker(first, False, turn=True)
                    view.set_orientation(False, automatic=True)
                    overlay = clean.copy()
                    cv2.circle(overlay, (x, y+offset), radius, (0, 175, 0), -1, cv2.LINE_AA)
                    image = cv2.addWeighted(clean, 1-alpha, overlay, alpha, 0)
                    for _ in range(3):
                        seen = view.observe(image)
                        self.assertFalse(seen and seen.moves)
                        self.assertFalse(view.last_position_matches)
                    with self.assertRaises(CalibrationError):
                        BoardTracker(image, flip, turn=False)
                    self.assertFalse(view.board.move_stack)
                    self.assertIsNone(view.observe(clean))
                    self.assertEqual(view.observe(clean).moves, ['e2e4'])
                    self.assertEqual(view.black_bottom, flip)

    def test_saved_builtin_reference_keeps_resampling_checks_after_round_trip(self):
        bank = BoardTracker.learn_reference(render_svg(chess.Board()), False)
        board = chess.Board('7k/8/8/8/6q1/8/4P3/K7 w - - 0 1')
        first = render_svg(board)
        board.push_uci('e2e4')
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder) / 'opening.npz'
            BoardTracker.save_profile(profile, bank, reference=True)
            loaded = BoardTracker.load_profile(profile, reference_only=True)
            self.assertIsNotNone(loaded)
            for flip in (False, True):
                frame = cv2.resize(render_svg(board, flip), (246, 246), interpolation=cv2.INTER_AREA)
                with self.subTest(flip=flip):
                    view = BoardTracker(first, False, turn=True, profile_path=profile, remember_theme=False)
                    view.set_orientation(False, automatic=True)
                    self.assertIsNone(view.observe(frame))
                    self.assertEqual(view.observe(frame).moves, ['e2e4'])
                    self.assertEqual(view.black_bottom, flip)
            altered = {s: glyphs.copy() for s, glyphs in loaded.items()}
            altered['P'][0, 0, 0, 0] = .00001
            view = BoardTracker(first, False, turn=True, templates=loaded)
            view.change_templates(altered)
            frame = cv2.resize(render_svg(board), (246, 246), interpolation=cv2.INTER_AREA)
            for _ in range(3):
                view.observe(frame)
                self.assertFalse(view.board.move_stack)
                self.assertFalse(view.last_position_matches)

    def test_same_ink_badge_off_center_on_a_small_queen_is_not_a_clean_diagram(self):
        board = chess.Board('r1b1k2r/pppn1ppp/4pn2/3p3q/2P5/N2PP3/PP3PPP/R1BQKBNR w KQkq - 1 8')
        for flipped in (False, True):
            with self.subTest(flipped=flipped):
                frame = tile_board(board, 'cburnett', flipped, 'slate', 253)
                clean = BoardTracker(frame, flipped, turn=True)
                self.assertEqual(clean.board.board_fen(), board.board_fen())
                col, row = (0, 4) if flipped else (7, 3)
                center = (round((col+.65)*253/8-.5), round((row+.64)*253/8-.5))
                cv2.circle(frame, center, 5, (0, 0, 0), -1, cv2.LINE_AA)
                with self.assertRaises(CalibrationError):
                    BoardTracker(frame, flipped, turn=True)
                clean.observe(frame)
                self.assertFalse(clean.last_position_matches)

    @staticmethod
    def marked_cells():
        # On c8 and a6 the bishop shares the same background and grid
        # alignment. In the other recording the marked knight stays on b5.
        return (
            ('r1b4r/1p1k1ppp/4pn2/pNpp4/2P5/3PP2q/PP1BNPPP/R3KB1R b KQ - 1 12',
             'h3g3', True, 244, (193, 133), (36, 39, 47)),
            ('rn1q1bnr/p3kp2/bp4p1/2pppB1p/P1P4P/2N1P3/1P1P1PP1/R1BQK1NR b KQ - 1 10',
             'a6c8', False, 196, (61, 12), (0, 0, 0)),
            # The mark also touches the top edge midpoint of b1. It
            # must not invalidate the comparison against a clean knight.
            ('5kr1/ppp3pp/P2p3n/2P1r1b1/b4P2/PQ5N/3PP1BP/RNBK2R1 w - - 3 29',
             'f4f5', False, 213, (39, 194), (36, 39, 47)),
        )

    @classmethod
    def marked_transitions(cls):
        for fen, move, flipped, side, center, paint in cls.marked_cells():
            before = chess.Board(fen)
            board = before.copy()
            board.push_uci(move)
            image = tile_board(board, 'cburnett', flipped, 'slate', side)
            patch = image.copy()
            cv2.circle(patch, center, round(.16*side/8), paint, -1, cv2.LINE_AA)
            covered = cv2.addWeighted(image, .55, patch, .45, 0)
            yield before, board, flipped, image, covered

    def test_few_pieces_can_survive_a_uniform_exposure_change_and_resize(self):
        for fen in ('7k/7p/8/8/8/8/3R4/1K6 w - - 0 1', '7k/8/8/8/8/8/3R4/1K6 w - - 0 1'):
            before = chess.Board(fen)
            after = before.copy()
            after.push_uci('d2d4')
            start = tile_board(before, 'cburnett', False, 'slate', 480)
            clean = tile_board(after, 'cburnett', False, 'slate', 244)
            for change in (-12, -4, 2, 4, 12):
                with self.subTest(fen=fen, change=change):
                    view = BoardTracker(start, False, turn=before.turn, remember_theme=False)
                    frame = cv2.add(clean, (change, change, change, 0))
                    self.assertIsNone(view.observe(frame))
                    self.assertFalse(view.last_position_matches)
                    self.assertEqual(view.observe(frame).moves, ['d2d4'])
                    self.assertEqual(view.board.fen(), after.fen())

    def test_exposure_change_cannot_cover_a_mark_during_rotation_and_resize(self):
        for prior, board, flipped, clean, covered in self.marked_transitions():
            start = tile_board(prior, 'cburnett', not flipped, 'slate', 480)
            move = board.peek().uci()
            shifts = [(n, n, n, 0) for n in (-6, -4, -1, 2, 4, 6)]
            shifts.extend([(-7, -5, -5, 0), (-5, -7, -5, 0), (-5, -5, -7, 0), (9, 7, 9, 0)])
            for offset in shifts:
                with self.subTest(move=move, exposure=offset):
                    view = BoardTracker(start, not flipped, turn=prior.turn,
                                        castling=prior.castling_xfen(), remember_theme=False)
                    view.set_orientation(not flipped, automatic=True)
                    fen = view.board.fen()
                    mark = cv2.add(covered, offset)
                    for _ in range(3):
                        result = view.observe(mark)
                        self.assertFalse(result and result.moves)
                        self.assertFalse(view.last_position_matches)
                        self.assertEqual(view.board.fen(), fen)
                        self.assertEqual(view.black_bottom, not flipped)
                        self.assertFalse(view.board.move_stack)
                    # A readable clean dimmer frame can recover directly.
                    # Some brighter ones also fail the single-frame check.
                    clear = cv2.add(clean, offset) if offset[0] < 0 or len(set(offset[:3])) > 1 else clean
                    self.assertIsNone(view.observe(clear))
                    self.assertEqual(view.observe(clear).moves, [move])
                    self.assertEqual(view.black_bottom, flipped)
                    self.assertEqual(view.board.board_fen(), board.board_fen())

    def test_small_concentrated_mark_is_not_a_redrawn_piece(self):
        cases = (
            ('1n1qkbn1/2pppp1r/b7/pN2r2p/1p1P4/6PN/PPP1PP1P/2BRKB1R w K - 0 13',
             'f1g2', 'slate', (56, 11), (0, 0, 0), 6),
            ('rnbqkbnr/pppppppp/8/8/8/5P2/PPPPP1PP/RNBQKBNR b KQkq - 0 1',
             'g7g6', 'sage', (87, 51), (36, 39, 47), -1),
        )
        for fen, move, style, center, paint, shift in cases:
            prior = chess.Board(fen)
            start = tile_board(prior, 'cburnett', True, style, 520)
            board = prior.copy()
            board.push_uci(move)
            image = tile_board(board, 'cburnett', False, style, 300)
            patch = image.copy()
            cv2.circle(patch, center, 6, paint, -1, cv2.LINE_AA)
            covered = cv2.addWeighted(image, .55, patch, .45, 0)
            for delta in (0, shift):
                with self.subTest(move=move, delta=delta):
                    view = BoardTracker(start, True, turn=prior.turn, castling=prior.castling_xfen(),
                                        en_passant='-', remember_theme=False)
                    view.set_orientation(True, automatic=True)
                    offset = (delta, delta, delta, 0)
                    for _ in range(2):
                        vote = view.observe(cv2.add(covered, offset))
                        self.assertFalse(vote and vote.moves)
                        self.assertFalse(view.last_position_matches)
                        self.assertTrue(view.black_bottom)
                        self.assertFalse(view.board.move_stack)
                    clean = cv2.add(image, offset)
                    self.assertIsNone(view.observe(clean))
                    self.assertEqual(view.observe(clean).moves, [move])
                    self.assertFalse(view.black_bottom)
                    self.assertEqual(view.board.board_fen(), board.board_fen())

    def _cold_read_with_mark(self, board, covered, flipped, **kwargs):
        if board.peek().uci() == 'h3g3':
            # The equally colored e2 knight now exposes the mark on b5.
            with self.assertRaises(ObscuredFrame):
                BoardTracker(covered, flipped, turn=board.turn, **kwargs)
            # Selecting e2 removes the comparable background. The new ink
            # on b5 still has to stop an uncompressed read.
            covered = covered.copy()
            peer = covered[31:61, 92:122]
            peer[np.all(peer == peer[2, 2], axis=2)] = (210, 218, 171)
            with self.assertRaises(ObscuredFrame):
                BoardTracker(covered, flipped, turn=board.turn, **kwargs)

            def compressed(quality):
                ok, encoded = cv2.imencode('.jpg', cv2.cvtColor(covered, cv2.COLOR_RGB2BGR),
                                           (cv2.IMWRITE_JPEG_QUALITY, quality))
                self.assertTrue(ok)
                return cv2.cvtColor(cv2.imdecode(encoded, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)

            # These two encodings of the same mark fall on opposite
            # sides of the noise check. Preserve all later frames.
            with self.assertRaises(ObscuredFrame):
                BoardTracker(compressed(98), flipped, turn=board.turn, **kwargs)
            covered = compressed(96)
        view = BoardTracker(covered, flipped, turn=board.turn, **kwargs)
        self.assertTrue(view.last_position_matches)
        self.assertEqual(view.board.board_fen(), board.board_fen())
        return view

    def test_cold_read_can_recover_from_a_sharper_reversed_copy(self):
        for _, board, flipped, _, covered in self.marked_transitions():
            bigger = tile_board(board, 'cburnett', not flipped, 'slate', 480)
            for automatic in (False, True):
                with self.subTest(move=board.peek(), automatic=automatic):
                    view = self._cold_read_with_mark(board, covered, flipped, castling=board.castling_xfen())
                    fen = view.board.fen()
                    view.set_orientation(flipped, automatic=automatic)
                    self.assertIsNone(view.observe(bigger))
                    self.assertFalse(view.last_position_matches)
                    self.assertEqual(view.black_bottom, flipped)
                    result = view.observe(bigger)
                    self.assertFalse(result and result.moves)
                    self.assertEqual(view.last_position_matches, automatic)
                    self.assertEqual(view.black_bottom, flipped ^ automatic)
                    self.assertFalse(view.board.move_stack)
                    self.assertEqual(view.board.fen(), fen)
                    if automatic:
                        # The old mark must not be usable on return.
                        for _ in range(2):
                            view.observe(covered)
                            self.assertFalse(view.last_position_matches)
                            self.assertEqual(view.black_bottom, not flipped)

    def test_a_local_mark_on_a_familiar_piece_cannot_supply_a_vote(self):
        for prior, board, flipped, clean, covered in self.marked_transitions():
            move = board.peek().uci()
            with self.subTest(move=move):
                start = tile_board(prior, 'cburnett', flipped, 'slate', len(clean))
                view = BoardTracker(start, flipped, turn=prior.turn, castling=prior.castling_xfen())
                before = view.board.fen()
                with self.subTest(resize='480 to compact'):
                    large = tile_board(prior, 'cburnett', flipped, 'slate', 480)
                    changed = BoardTracker(large, flipped, turn=prior.turn, castling=prior.castling_xfen())
                    for _ in range(3):
                        result = changed.observe(covered)
                        self.assertFalse(result and result.moves)
                        self.assertFalse(changed.last_position_matches)
                        self.assertFalse(changed.board.move_stack)
                    self.assertIsNone(changed.observe(clean))
                    self.assertEqual(changed.observe(clean).moves, [move])
                with self.subTest(resize='combined with flip'):
                    reversed_start = tile_board(prior, 'cburnett', not flipped, 'slate', 480)
                    changed = BoardTracker(reversed_start, not flipped, turn=prior.turn,
                                           castling=prior.castling_xfen())
                    changed.set_orientation(not flipped, automatic=True)
                    for _ in range(2):
                        result = changed.observe(covered)
                        self.assertFalse(result and result.moves)
                        self.assertFalse(changed.last_position_matches)
                        self.assertFalse(changed.board.move_stack)
                        self.assertEqual(changed.black_bottom, not flipped)
                    self.assertIsNone(changed.observe(clean))
                    self.assertEqual(changed.observe(clean).moves, [move])
                    self.assertEqual(changed.black_bottom, flipped)
                with self.subTest(brightness=4):
                    shifted = cv2.add(covered, (4,4,4,0))
                    for _ in range(2):
                        result = view.observe(shifted)
                        self.assertFalse(result and result.moves)
                        self.assertFalse(view.last_position_matches)
                self.assertIsNone(view.observe(clean))
                for _ in range(3):
                    seen = view.observe(covered)
                    self.assertFalse(seen and seen.moves)
                    self.assertFalse(view.last_position_matches)
                    self.assertEqual(view.board.fen(), before)
                self.assertIsNone(view.observe(clean))
                self.assertEqual(view.observe(clean).moves, [move])
                verified = view.board.fen()
                # A new patch over an otherwise unchanged position must
                # suspend the current result on the first affected frame.
                view.observe(covered)
                self.assertFalse(view.last_position_matches)
                self.assertEqual(view.board.fen(), verified)
                view.observe(clean)
                self.assertTrue(view.last_position_matches)
                # A retry cannot turn the same rejected sample into a new
                # reference, even with an explicit side or slight color drift.
                for retry in (covered, cv2.add(covered, (1, 1, 1, 0))):
                    for turn in (None, board.turn):
                        with self.assertRaises(CalibrationError):
                            view.resync(retry, turn=turn)
                        self.assertFalse(view.last_position_matches)
                        self.assertEqual(view.board.fen(), verified)
                        self.assertEqual(view.board.move_stack, [board.peek()])
                view.resync(clean)
                self.assertTrue(view.last_position_matches)
                self.assertEqual(view.board.move_stack, [board.peek()])

    def test_cold_read_can_recover_when_the_mark_has_no_matching_copy(self):
        for _, board, flipped, clean, covered in self.marked_transitions():
            with self.subTest(move=board.peek()):
                # A cold still can be readable despite the partial mark. A
                # demonstrably better stroke match must restore the reference.
                cold = self._cold_read_with_mark(board, covered, flipped)
                cold.observe(clean)
                self.assertTrue(cold.last_position_matches)
                cold.observe(covered)
                self.assertFalse(cold.last_position_matches)
                cold.resync(clean)
                self.assertTrue(cold.last_position_matches)
                cold.observe(covered)
                self.assertFalse(cold.last_position_matches)
                # A clean, sharper copy of the very same position can
                # recover even when the initial mark went undetected.
                cold = self._cold_read_with_mark(board, covered, flipped)
                sharper = tile_board(board, 'cburnett', flipped, 'slate', 480)
                cold.observe(sharper)
                self.assertTrue(cold.last_position_matches)
                self.assertEqual(cold.board.board_fen(), board.board_fen())
                cold.observe(covered)
                self.assertFalse(cold.last_position_matches)
                self.assertFalse(cold.board.move_stack)

    def test_a_resize_can_improve_the_match_of_a_partly_covered_knight(self):
        board = chess.Board('r1b4r/1p1k1ppp/4pn2/pNpp4/2P5/3PP2q/PP1BNPPP/R3KB1R b KQ - 1 12')
        large = tile_board(board, 'cburnett', True, 'slate', 480)
        view = BoardTracker(large, True, turn=board.turn, castling=board.castling_xfen())
        board.push_uci('h3g3')
        clean = tile_board(board, 'cburnett', True, 'slate', 244)
        marked = clean.copy()
        cv2.circle(marked, (111, 50), 5, (255, 255, 255), -1, cv2.LINE_AA)
        frame = cv2.addWeighted(clean, .55, marked, .45, 0)
        for _ in range(3):
            move = view.observe(frame)
            self.assertFalse(move and move.moves)
            self.assertFalse(view.last_position_matches)
            self.assertFalse(view.board.move_stack)
        self.assertIsNone(view.observe(clean))
        self.assertEqual(view.observe(clean).moves, ['h3g3'])

    def test_marks_cannot_turn_black_queens_and_bishops_into_white_pieces(self):
        # A wrong color can still make a plausible orthodox position.
        # Check the complete PNG path, including both orientation choices.
        cases = (
            ('2rk4/8/rp1N1Pp1/B1p4p/P1P1P3/1P6/6bP/K4B1R b - - 0 37', 202, False, (164, 159), 1.0),
            ('r2k4/4b3/4Pr2/1pp2PpP/Pp1p3P/1P6/8/1K2B1Nb b - - 1 35', 194, True, (12, 7), 1.0),
            ('3k2r1/ppp3pp/P1B2b2/2p4b/6N1/P6P/2K5/2B5 w - - 4 49', 231, False, (216, 95), 1.0),
            ('7k/1pp2p2/5r2/pP6/NP1Q2q1/3nQPPp/4P2R/K4BN1 w - - 3 47', 231, True, (43, 101), .45),
            ('6r1/2p4p/ppPpk2P/4ppb1/PP1P1P2/1NQ5/r1q5/R1B2K1R b - - 6 32', 235, False, (73, 190), .45),
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'diagram.png'
            for fen, size, flip, center, opacity in cases:
                with self.subTest(fen=fen):
                    board = chess.Board(fen)
                    image = tile_board(board, 'cburnett', flip, 'slate', size)
                    cover = image.copy()
                    cv2.circle(cover, center, round(.255*size/8), (255, 255, 255), -1, cv2.LINE_AA)
                    marked = cv2.addWeighted(image, 1-opacity, cover, opacity, 0)
                    ok, encoded = cv2.imencode('.png', cv2.cvtColor(marked, cv2.COLOR_RGB2BGR))
                    self.assertTrue(ok)
                    path.write_bytes(encoded.tobytes())
                    reader = DocumentReader(path, path.with_suffix('.npz'))
                    reader.run()
                    self.assertEqual(reader.choices, [])
                    self.assertIsNone(reader.study)
                    self.assertIsNotNone(reader.error)
                    with self.assertRaises(CalibrationError):
                        BoardTracker(marked, flip, trust_highlights=False, remember_theme=False)
                    clear = render_svg(board, flip)
                    self.assertEqual(BoardTracker(clear, flip).board.board_fen(), board.board_fen())

    def test_compact_piece_scale_requires_the_same_identity(self):
        # Light tile fill affects the detected outline of a white knight.
        for fen in (
            'r1b4r/1p1k1ppp/4pn2/pNpp4/2P5/3PP1q1/PP1BNPPP/R3KB1R w KQ - 2 13',
            'r1b2b1r/ppppqkpp/n6n/1P2pQ2/2P2P2/8/P2PPNPP/RNB1KB1R b KQ - 0 12',
        ):
            with self.subTest(fen=fen):
                board = chess.Board(fen)
                frame = tile_board(board, 'cburnett', True, 'slate', 244)
                view = BoardTracker(frame, True, turn=board.turn)
                self.assertEqual(view.board.board_fen(), board.board_fen())
        # This 203 px view ranks g1 as a pawn at one scale and a rook
        # at another. The legal position cannot settle conflicting pixels.
        uncertain = chess.Board('r1b2b1r/ppp2kpp/n2p1q1n/1P2pQ2/2P2P2/8/P2PPNPP/RNB1KBR1 w Q - 0 14')
        image = tile_board(uncertain, 'cburnett', True, 'sage', 203)
        with self.assertRaises(CalibrationError):
            BoardTracker(image, True, turn=uncertain.turn)

    def test_small_resampled_queens_survive_resize_but_reject_obstructions(self):
        # Independent legal plies from longer seeded recordings, including a
        # capture and a view flip. Each board has both a black and a white queen.
        cases = (
            ('1n6/rppk3p/2N2rp1/pQp1p3/4p1q1/1PP2P2/P2bKRPn/5BNR b - - 3 25', 'a7a6', True),
            ('1nb1k2r/3P1p1p/npr1q2p/p1pPpQ2/1P4P1/3PNP1N/P3B2P/2R1K1R1 b k - 0 25', 'b8d7', True),
            ('2b1k2r/3n1p1p/1pr1q2p/p1PPpQ2/1n4P1/3PNP1N/P3B2P/2R1KR2 b k - 2 27', 'e6g6', False),
            ('r5r1/5ppp/5b1k/1q2n3/3R4/P3pNnP/1P2P3/2QK1BR1 w - - 19 44', 'c1c4', True),
            ('r5r1/5ppp/5b1k/2q1n3/3R4/P3pNnP/1P2P3/2QK1BR1 b - - 18 43', 'c5b5', False),
        )
        for fen, move, marked in cases:
            for flipped in (False, True):
                with self.subTest(move=move, flipped=flipped):
                    board = chess.Board(fen)
                    tracker = BoardTracker(render_svg(board), False, turn=board.turn,
                                           castling=board.castling_xfen(), trust_highlights=marked)
                    # The initial orientation is known from the recorded game.
                    tracker.set_orientation(False, automatic=True)
                    before = tracker.board.fen()
                    board.push_uci(move)
                    if marked:
                        frame = cv2.resize(render_svg(board, flipped, board.peek()),
                                           (246, 246), interpolation=cv2.INTER_AREA)
                    else:
                        frame = tile_board(board, 'cburnett', flipped, 'walnut', 246)
                    queen = next(iter(board.pieces(chess.QUEEN, chess.BLACK)))
                    file, rank = chess.square_file(queen), chess.square_rank(queen)
                    col, row = (7 - file, rank) if flipped else (file, 7 - rank)
                    center = (round((col + .5) * 246 / 8), round((row + .5) * 246 / 8))
                    for color in ((0, 0, 0), (255, 255, 255), (32, 38, 50)):
                        covered = frame.copy()
                        cv2.circle(covered, center, 8, color, -1, cv2.LINE_AA)
                        with self.assertRaises(CalibrationError):
                            BoardTracker(covered, flipped, turn=board.turn)
                        for _ in range(2):
                            seen = tracker.observe(covered)
                            self.assertFalse(seen and seen.moves)
                            self.assertFalse(tracker.last_position_matches)
                            self.assertEqual(tracker.board.fen(), before)
                    self.assertIsNone(tracker.observe(frame))
                    self.assertFalse(tracker.last_position_matches)
                    result = tracker.observe(frame)
                    self.assertIsNotNone(result)
                    self.assertEqual(result.moves, [move])
                    self.assertEqual(tracker.black_bottom, flipped)
                    self.assertEqual(tracker.board.board_fen(), board.board_fen())
                    self.assertEqual(tracker.board.castling_xfen(), board.castling_xfen())
                    reread = BoardTracker(frame, flipped, turn=board.turn)
                    self.assertEqual(reread.board.board_fen(), board.board_fen())

    def test_rounded_badge_cannot_confirm_a_knight(self):
        board = chess.Board()
        view = BoardTracker(render_svg(board), None, remember_theme=False)
        for move in (None, 'Nf3'):
            if move:
                board.push_san(move)
            bad = render_svg(board)
            cv2.circle(bad, (88, 32), 15, (71, 86, 99), -1, cv2.LINE_AA)
            cv2.line(bad, (80, 26), (93, 39), (223, 216, 205), 2, cv2.LINE_AA)
            with self.assertRaises(CalibrationError):
                BoardTracker(bad, None, remember_theme=False)
            for _ in range(3):
                view.observe(bad)
                self.assertFalse(view.last_position_matches)
                self.assertFalse(view.board.move_stack)
        clean = render_svg(board)
        self.assertIsNone(view.observe(clean))
        self.assertEqual(view.observe(clean).moves, ['g1f3'])

    def test_dark_badge_is_not_valid_ink_under_different_piece_types(self):
        for file in ('a', 'b', 'c', 'd', 'e'):
            with self.subTest(file=file):
                board = chess.Board()
                view = BoardTracker(render_svg(board), None, remember_theme=False)
                x = 60 * (ord(file) - ord('a')) + 28
                for san in (None, 'Nf3'):
                    if san:
                        board.push_san(san)
                    dirty = render_svg(board)
                    cv2.circle(dirty, (x, 32), 15, (30, 40, 48), -1, cv2.LINE_AA)
                    cv2.line(dirty, (x-8, 26), (x+5, 39), (223, 216, 205), 2, cv2.LINE_AA)
                    with self.assertRaises(CalibrationError):
                        BoardTracker(dirty, None, remember_theme=False)
                    for _ in range(3):
                        view.observe(dirty)
                        self.assertFalse(view.last_position_matches)
                        self.assertFalse(view.board.move_stack)
                clean = render_svg(board)
                self.assertIsNone(view.observe(clean))
                self.assertEqual(view.observe(clean).moves, ['g1f3'])

    def test_fractional_pitch_can_learn_repeated_pieces_and_follow_a_move(self):
        for flipped in (False, True):
            with self.subTest(flipped=flipped):
                board = chess.Board()

                def resized(position, side=flipped):
                    return cv2.resize(render(position, side), (271, 271), interpolation=cv2.INTER_AREA)

                tracker = BoardTracker(resized(board), None, remember_theme=False)
                self.assertEqual(tracker.black_bottom, flipped)
                board.push_san('e4')
                self.assertIsNone(tracker.observe(resized(board)))
                self.assertEqual(tracker.observe(resized(board)).moves, ['e2e4'])

    def test_occluded_frame_does_not_vote_for_a_move_with_the_same_piece_guesses(self):
        initial = chess.Board()
        advanced = initial.copy()
        advanced.push_san('e4')
        for draw in (render_svg, render):
            for flipped in (False, True):
                with self.subTest(draw=draw.__name__, flipped=flipped):
                    tracker = BoardTracker(draw(initial, flipped), None, remember_theme=False)
                    clean = draw(advanced, flipped)
                    dirty = clean.copy()
                    dirty[262:278, 75:105] = (35, 40, 46)
                    self.assertIsNone(tracker.observe(dirty))
                    self.assertIsNone(tracker.observe(clean))
                    self.assertFalse(tracker.last_position_matches)
                    self.assertEqual(tracker.board.fen(), initial.fen())
                    self.assertEqual(tracker.observe(clean).moves, ['e2e4'])
                    self.assertEqual(tracker.board.fen(), advanced.fen())

    def test_an_unexplained_patch_cannot_validate_an_empty_square(self):
        board = chess.Board()
        for draw in (render, render_svg):
            clean = draw(board)
            for w, h in ((60, 60), (16, 14), (120, 60)):
                with self.subTest(draw=draw.__name__, width=w):
                    frame = clean.copy()
                    x = 60 if w >= 60 else 90 - w // 2
                    frame[270 - h // 2:270 + h // 2, x:x + w] = (35, 40, 46)
                    tracker = BoardTracker(clean, None, remember_theme=False)
                    for _ in range(5):
                        seen = tracker.observe(frame)
                        self.assertFalse(seen and seen.moves)
                        self.assertFalse(tracker.last_position_matches)
                    self.assertEqual(tracker.board.fen(), chess.STARTING_FEN)
                    with self.assertRaises(CalibrationError):
                        BoardTracker(frame, None, remember_theme=False)
                    tracker.observe(clean)
                    self.assertTrue(tracker.last_position_matches)

    def test_fading_highlights_can_agree_on_one_transition(self):
        board = chess.Board()
        tracker = BoardTracker(render_svg(board), None)
        board.push_san('e4')
        self.assertIsNone(tracker.observe(render_svg(board, lastmove=board.peek())))
        self.assertEqual(tracker.observe(render_svg(board)).moves, ['e2e4'])
        self.assertEqual(tracker.board.fen(), board.fen())

    def test_flat_opaque_panel_can_look_like_a_dark_piece(self):
        for draw in (render_svg, render):
            for flipped in (False, True):
                with self.subTest(draw=draw.__name__, flipped=flipped):
                    initial = chess.Board()
                    reference = draw(initial, flipped)
                    tracker = BoardTracker(reference, None, remember_theme=False)
                    y = 450 if flipped else 30
                    for size in (16, 42):
                        panel = reference.copy()
                        r = size // 2
                        panel[y-r:y+r, 30-r:30+r] = (35, 40, 46)
                        tracker.observe(panel)
                        self.assertFalse(tracker.last_position_matches)
                        tracker.observe(reference)
                        self.assertTrue(tracker.last_position_matches)
                        self.assertEqual(tracker.board.fen(), initial.fen())

    def test_drawing_or_stale_highlight_does_not_rotate_the_opening(self):
        board = chess.Board()
        board.push_san('e4')
        board.push_san('c5')
        for flipped in (True, False):
            for mark in ('e4e5', 'c5c4', 'e2e4', 'c7c5'):
                with self.subTest(flipped=flipped, mark=mark):
                    frame = render_svg(board, flipped, chess.Move.from_uci(mark))
                    tracker = BoardTracker(frame, None, trust_highlights=False)
                    self.assertEqual(tracker.black_bottom, flipped)
                    self.assertEqual(tracker.board.board_fen(), board.board_fen())
                    self.assertTrue(tracker.turn_assumed)
                    self.assertIsNone(tracker.board.ep_square)

    def test_box_on_custom_theme_singleton_must_not_create_a_profile(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'invalid.npz'
            for y in (0, 420):
                for x in (180, 240):
                    with self.subTest(x=x, y=y):
                        image = render(chess.Board())
                        image[y+10:y+50, x+10:x+50] = 70
                        with self.assertRaises(CalibrationError):
                            BoardTracker(image, None, profile_path=path)
                        self.assertFalse(path.exists())

    def test_reread_preserves_stack_and_rejects_a_reversed_opening(self):
        for initial_side in (True, False):
            board = chess.Board()
            image = render_svg(board, initial_side)
            with self.assertRaisesRegex(CalibrationError, 'Orientation uncertain'):
                BoardTracker(image, not initial_side)
            tracker = BoardTracker(image, None)
            reread = tracker.resync(render_svg(board, not initial_side))
            self.assertEqual(reread.fen(), board.fen())
            self.assertEqual(tracker.black_bottom, not initial_side)
            for san in ('e4', 'a6', 'e5', 'd5'):
                board.push_san(san)
            tracker.board = board.copy()
            reread = tracker.resync(render_svg(board, initial_side))
            self.assertTrue(reread.has_legal_en_passant())
            self.assertEqual(reread.fen(), board.fen())
            self.assertEqual(reread.move_stack, board.move_stack)
            self.assertEqual(tracker.black_bottom, initial_side)

    def test_auto_calibration_needs_unique_evidence(self):
        for flipped in (True, False):
            with self.subTest(flipped=flipped):
                board = chess.Board()
                tracker = BoardTracker(render_svg(board, flipped), black_bottom=None)
                self.assertEqual(tracker.black_bottom, flipped)
                self.assertEqual(tracker.board.fen(), board.fen())
                board.push_san('e4')
                inferred = BoardTracker(render_svg(board, flipped, board.peek()), black_bottom=None)
                self.assertEqual(inferred.black_bottom, flipped)
                self.assertEqual(inferred.board.turn, chess.BLACK)
        with self.assertRaisesRegex(CalibrationError, 'Orientation uncertain'):
            BoardTracker(render_svg(chess.Board('7k/7p/8/8/8/8/2R5/1K6 w - - 0 1')),
                         black_bottom=None)

    def test_flip_during_a_legal_sequence_keeps_the_stack(self):
        board = chess.Board()
        tracker = BoardTracker(render_svg(board), black_bottom=None)
        for move, flipped in [('e4', True), ('c5', True), (None, False), ('Nf3', True)]:
            if move is not None:
                board.push_san(move)
            image = render_svg(board, flipped)
            self.assertIsNone(tracker.observe(image))
            self.assertFalse(tracker.last_position_matches)
            seen = tracker.observe(image)
            self.assertTrue(tracker.last_position_matches)
            self.assertEqual(tracker.black_bottom, flipped)
            self.assertEqual(tracker.board.fen(), board.fen())
            self.assertEqual(tracker.board.move_stack, board.move_stack)
            if move is None:
                self.assertIsNone(seen)
            else:
                self.assertEqual(seen.moves, [board.peek().uci()])

    def test_damaged_profile_is_a_cache_miss(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'broken.npz'
            path.write_bytes(b'PK\x03\x04truncated')
            self.assertIsNone(BoardTracker.load_profile(path))
            for dtype in ('U1', 'complex64', 'float32'):
                matrix = np.ones((1, 24, 24, 2), dtype=dtype)
                if dtype == 'float32':
                    matrix *= 5
                np.savez(path, **{s: matrix for s in 'pnbrqkPNBRQK'})
                self.assertIsNone(BoardTracker.load_profile(path))

    def test_ordinary_and_compressed_profiles_round_trip(self):
        bank = {s: np.full((1, 24, 24, 2), i / 12, dtype=np.float32)
                for i, s in enumerate('pnbrqkPNBRQK')}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'theme.npz'
            for compressed in (False, True):
                with self.subTest(compressed=compressed):
                    if compressed:
                        BoardTracker.save_profile(path, bank, reference=True)
                    else:
                        np.savez(path, **bank)
                        self.assertEqual(set(BoardTracker.load_profile(path)), set(bank))
                        self.assertIsNone(BoardTracker.load_profile(path, reference_only=True))
                        with zipfile.ZipFile(path, 'a') as archive:
                            archive.comment = REFERENCE_MARK
                    loaded = BoardTracker.load_profile(path, reference_only=True)
                    self.assertEqual(set(loaded), set(bank))
                    for symbol in bank:
                        self.assertTrue(np.array_equal(loaded[symbol], bank[symbol]))

    def test_unexpected_profile_codec_is_rejected_before_any_member_is_read(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'theme.npz'
            methods = [zipfile.ZIP_LZMA, zipfile.ZIP_BZIP2]
            if hasattr(zipfile, 'ZIP_ZSTANDARD'):
                methods.append(zipfile.ZIP_ZSTANDARD)
            for method in methods:
                with self.subTest(method=method):
                    with zipfile.ZipFile(path, 'w') as data:
                        data.comment = REFERENCE_MARK
                        for symbol in 'pnbrqkPNBRQK':
                            codec = method if symbol == 'K' else zipfile.ZIP_DEFLATED
                            data.writestr(symbol + '.npy', b'fixture', compress_type=codec)
                    with patch.object(zipfile.ZipFile, 'open', side_effect=AssertionError('unexpected decode')):
                        self.assertIsNone(BoardTracker.load_profile(path, reference_only=True))

    def test_unknown_patch_must_not_become_a_learned_king_or_queen(self):
        for x in (180, 240):
            with self.subTest(x=x), tempfile.TemporaryDirectory() as folder:
                image = render_svg(chess.Board())
                image[430:470, x+10:x+50] = 70
                path = Path(folder) / 'theme.npz'
                with self.assertRaises(CalibrationError):
                    BoardTracker(image, profile_path=path)
                self.assertFalse(path.exists())


class RecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        folder = Path(directory.name)
        settings = QSettings(str(folder / 'ui.ini'), QSettings.Format.IniFormat)
        with patch('auto_app.QSettings', return_value=settings):
            self.window = AutoWindow()
        self.addCleanup(self.window.close)
        self.window.profile_path = folder / 'theme.npz'
        self.window.new_game()
        self.window.running = self.window.board_visible = True
        self.window.read_position(render_svg(chess.Board()))
        self.window.last_capture_ok = True
        self.enterContext(patch.object(self.window, 'begin_detection'))
        self.start = self.enterContext(patch.object(Analyzer, 'start'))
        self.window.request_analysis()
        self.window.worker.snapshot.emit(example(self.window.worker.position, ('e2e4',), (40,)))
        self.assertTrue(self.window.overlay.isVisible())

    def synthetic_display(self):
        window = self.window
        screen = window.selected_display = MagicMock()
        geometry = QRect(-1280, 0, 1280, 720)
        screen.geometry.return_value = geometry
        screen.devicePixelRatio.return_value = 1.
        window.detect_geometry = (geometry, 1280, 720, 1.)
        window.accepted_display = (geometry, 1.)
        area = QRect(-1200, 60, 480, 480)
        window.overlay.setGeometry(area)
        window.overlay.set_board(area)
        self.enterContext(patch.object(QApplication, 'screens', return_value=[screen]))
        self.enterContext(patch.object(window, '_rgb', return_value=render_svg(chess.Board())))
        return screen

    def test_stable_arrow_captures_leave_the_window_and_analysis_alone(self):
        window = self.window
        screen = self.synthetic_display()
        overlay = window.overlay
        worker = window.worker
        region = BoardRegion(80, 60, 480)
        window.candidate_region, window.candidate_count = region, 2
        with patch('auto_app._exclude_from_capture', return_value=True) as exclude, \
                patch.object(overlay, 'hide', wraps=overlay.hide) as hide, \
                patch.object(overlay, 'show', wraps=overlay.show) as show, \
                patch.object(overlay, 'setGeometry', wraps=overlay.setGeometry) as resize, \
                patch.object(overlay, 'update', wraps=overlay.update) as update:
            window._track_crop(window._screenshot())
            window._capture(whole=True)
            window.detection_done(region, window.locator_generation)
            window._track_crop(window._screenshot())
            exclude.assert_called_once_with(int(overlay.winId()))
            hide.assert_not_called()
            show.assert_not_called()
            resize.assert_not_called()
            update.assert_not_called()
        self.assertEqual(screen.grabWindow.call_count, 4)
        self.assertTrue(overlay.isVisible())
        self.assertIs(window.worker, worker)
        self.assertEqual(overlay.moves, ['e2e4'])
        moved = BoardRegion(100, 70, 480)
        window.detection_done(moved, window.locator_generation)
        window.detection_done(moved, window.locator_generation)
        self.assertTrue(overlay.isHidden())
        self.assertEqual(overlay.geometry(), QRect(-1180, 70, 480, 480))
        self.assertEqual(overlay.square_center('e2'), QPoint(270, 390))
        worker.snapshot.emit(example(worker.position, ('e2e4',), (40,)))
        self.assertFalse(overlay.moves)

    def test_rejected_capture_exclusion_keeps_text_without_flashing(self):
        window = self.window
        screen = self.synthetic_display()
        screen.grabWindow.side_effect = lambda *args: self.assertTrue(window.overlay.isHidden())
        with patch('auto_app._exclude_from_capture', return_value=False) as exclude:
            window._track_crop(window._screenshot())
            window._capture(whole=True)
            window._track_crop(window._screenshot())
            exclude.assert_called_once()
        self.assertFalse(window.capture_warning.isHidden())
        self.assertIn('e4', window.status.text())
        self.assertTrue(window.overlay.isHidden())
        window.language.toggle_button.click()
        self.assertIn('Öneriler', window.capture_warning.text())
        window.stop_tracking()
        self.assertTrue(window.capture_warning.isHidden())

    def test_idle_exit_hides_old_analysis_without_changing_verified_history(self):
        window = self.window
        initial = window.tracker.board.fen(), window.history.text
        window.engine_session.engine = peer = MagicMock()
        peer.returncode = Future()
        result = example(window.worker.position, ('e2e4',), (40,))
        window.worker.snapshot.emit(result)
        window.worker.finished.emit()
        self.assertTrue(window.overlay.isVisible())
        starts = self.start.call_count
        peer.returncode.set_result(1)
        self.app.processEvents()
        self.assertTrue(window.overlay.isHidden())
        self.assertFalse(window.overlay.moves)
        self.assertIsNone(window.last_analyzed_fen)
        self.assertFalse(window.pending_analysis)
        self.assertFalse(window.retry_engine.isHidden())
        self.assertIn('unexpectedly', window.status.text())
        self.assertEqual((window.tracker.board.fen(), window.history.text), initial)
        self.assertEqual(self.start.call_count, starts)
        window.retry_engine.click()
        self.assertEqual(self.start.call_count, starts + 1)
        window.worker.snapshot.emit(result)
        self.assertTrue(window.overlay.isHidden())
        self.assertFalse(window.retry_engine.isHidden())

    def feed(self, image, count=1):
        with patch.object(self.window, '_screenshot', return_value=image):
            for _ in range(count):
                self.window.last_detection = time.monotonic()
                self.window.tick()

    def knight_opening(self):
        board = chess.Board()
        frames = [render_svg(board)]
        for san in ('Nf3', 'Nf6'):
            board.push_san(san)
            frames.append(render_svg(board, lastmove=board.peek()))
            self.feed(frames[-1], 2)
        self.assertEqual(self.window.history.text, '1. Nf3 Nf6')
        return board, frames

    def blocked_reread(self, *, turn_index=2):
        board = chess.Board('5kr1/ppp3pp/P2p3n/2P1r1b1/b4P2/PQ5N/3PP1BP/RNBK2R1 w - - 3 29')
        window = self.window
        opening = tile_board(board, 'cburnett', False, 'slate', 213)
        window.tracker = tracker = BoardTracker(opening, False, turn=board.turn)
        board.push_uci('f4f5')
        image = tile_board(board, 'cburnett', False, 'slate', 213)
        mark = image.copy()
        cv2.circle(mark, (39, 194), 4, (36, 39, 47), -1, cv2.LINE_AA)
        blocked = cv2.addWeighted(image, .55, mark, .45, 0)
        self.feed(blocked, 2)
        self.assertFalse(window.last_capture_ok)
        prior = tracker.board.fen()
        window.resync_turn.setCurrentIndex(turn_index)
        with patch.object(window, '_screenshot', return_value=blocked):
            window.resync_position()
        self.assertIs(window.tracker, tracker)
        self.assertTrue(window.resync_retry)
        self.assertEqual(tracker.board.fen(), prior)
        self.assertFalse(window.overlay.moves)
        return tracker, board, image

    def test_reread_cannot_replace_a_tracker_when_a_known_piece_is_obscured(self):
        tracker, board, image = self.blocked_reread()
        window = self.window
        with patch.object(window, '_screenshot', return_value=image):
            window.resync_position()
        self.assertIs(window.tracker, tracker)
        self.assertFalse(window.resync_retry)
        self.assertEqual(tracker.board.board_fen(), board.board_fen())
        self.assertEqual(tracker.board.turn, board.turn)

    def test_retry_answers_cannot_cross_an_unseen_move(self):
        tracker, board, _ = self.blocked_reread()
        window = self.window
        window.only_bottom.setChecked(False)
        prior = tracker.board.fen()
        history, calls = window.history.text, self.start.call_count
        board.push_uci('f8e8')
        next_image = tile_board(board, 'cburnett', False, 'slate', 213)
        self.feed(next_image, 4)
        self.assertEqual(self.start.call_count, calls)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertIsNone(window.resync_turn.currentData())
        self.assertFalse(window.resync_retry)
        self.assertFalse(window.last_capture_ok)
        self.assertFalse(window.overlay.moves)
        self.assertEqual(window.tracker.board.fen(), prior)
        self.assertEqual(window.history.text, history)
        self.assertIn('position changed', window.status.text().lower())
        window.language.toggle_button.click()
        self.assertIn('konum değişti', window.status.text().lower())
        # A new explicit read can start a new section on the current diagram.
        window.resync_turn.setCurrentIndex(1)
        with patch.object(window, '_screenshot', return_value=next_image):
            window.resync_position()
        self.feed(next_image, 3)
        self.assertEqual(self.start.call_count, calls + 1)
        self.assertEqual(window.worker.position.turn, chess.WHITE)
        self.assertEqual(window.tracker.board.board_fen(), board.board_fen())

    def test_automatic_retry_on_same_cleared_diagram_keeps_explicit_answer(self):
        tracker, board, image = self.blocked_reread()
        window = self.window
        self.feed(image, 3)
        self.assertIs(window.tracker, tracker)
        self.assertFalse(window.resync_retry)
        self.assertFalse(tracker.turn_assumed)
        self.assertEqual(tracker.board.turn, chess.BLACK)
        self.assertEqual(tracker.board.board_fen(), board.board_fen())
        self.assertTrue(window.last_capture_ok)

    def test_retry_checks_the_only_frame_captured_in_this_tick(self):
        tracker, board, image = self.blocked_reread()
        window = self.window
        window.last_detection = time.monotonic()
        with patch.object(window, '_screenshot', return_value=image) as capture:
            window.tick()
        capture.assert_called_once()
        self.assertFalse(window.resync_retry)
        self.assertEqual(tracker.board.board_fen(), board.board_fen())

    def test_stopping_a_blocked_reread_drops_its_answer(self):
        self.blocked_reread()
        self.window.stop_tracking()
        self.assertIsNone(self.window.resync_turn.currentData())
        self.assertFalse(self.window.resync_retry)

    def test_unsent_turn_edit_cannot_be_applied_by_a_blank_retry(self):
        tracker, board, _ = self.blocked_reread(turn_index=0)
        window = self.window
        window.only_bottom.setChecked(False)
        prior = tracker.board.fen()
        calls = self.start.call_count
        window.resync_turn.setCurrentIndex(2)
        board.push_uci('f8e8')
        self.feed(tile_board(board, 'cburnett', False, 'slate', 213), 4)
        self.assertEqual(self.start.call_count, calls)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertFalse(window.last_capture_ok)
        self.assertEqual(tracker.board.fen(), prior)

    def test_automatic_retry_after_missing_capture_cannot_consume_a_late_edit(self):
        board = chess.Board('5kr1/ppp3pp/P2p3n/2P1r1b1/b4P2/PQ5N/3PP1BP/RNBK2R1 w - - 3 29')
        image = tile_board(board, 'cburnett', False, 'slate', 213)
        window = self.window
        window.only_bottom.setChecked(False)
        window.tracker = tracker = BoardTracker(image, False, turn=board.turn)
        prior = tracker.board.fen()
        calls = self.start.call_count
        with patch.object(window, '_screenshot', side_effect=CalibrationError('Interrupted')):
            window.resync_position()
        self.assertTrue(window.resync_retry)
        window.resync_turn.setCurrentIndex(2)
        self.feed(image, 4)
        self.assertEqual(self.start.call_count, calls)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertFalse(window.last_capture_ok)
        self.assertFalse(window.resync_retry)
        self.assertIsNone(window.resync_turn.currentData())
        self.assertEqual(tracker.board.fen(), prior)

    def test_midgame_start_waits_for_bottom_side_then_reads_fresh_placement(self):
        window = self.window
        stale = window.worker
        window.stop_tracking()
        window.engine.setText(__file__)
        window.only_bottom.setChecked(False)
        board = chess.Board('rn1qkb1r/1p3ppp/p2pbn2/4p3/4P3/1NN1B3/PPP2PPP/R2QKB1R w KQkq - 2 8')
        screen = window.selected_display
        geometry = screen.geometry()
        for flipped in (False, True):
            with self.subTest(flipped=flipped):
                window.new_game_button.click()
                window.auto_orientation.setChecked(True)
                window.start_tracking()
                window.timer.stop()
                window.detect_geometry = (geometry, geometry.width(), geometry.height(), screen.devicePixelRatio())
                region = BoardRegion(0, 0, 480)
                calls = self.start.call_count
                with patch.object(window, '_screenshot', return_value=render_svg(board, flipped)):
                    window.detection_done(region, window.locator_generation)
                    window.detection_done(region, window.locator_generation)
                    window.detection_done(region, window.locator_generation)
                self.assertTrue(window.board_visible)
                self.assertEqual(window.state, State.CONFIRM)
                self.assertIsNone(window.tracker)
                self.assertFalse(window.white_below.isHidden())
                self.assertFalse(window.black_below.isHidden())
                stale.snapshot.emit(example(stale.position, ('e2e4',), (40,)))
                self.assertFalse(window.overlay.moves)
                window.language.toggle_button.click()
                self.assertEqual(window.white_below.text(), 'White at the bottom' if flipped else 'Beyaz altta')
                (window.black_below if flipped else window.white_below).click()
                current = board.copy()
                current.push_san('f3')
                image = render_svg(current, flipped)
                with patch.object(window, '_screenshot', return_value=image):
                    window.detection_done(region, window.locator_generation)
                self.feed(image, 2)
                self.assertTrue(window.white_below.isHidden())
                self.assertTrue(window.recovery_panel.isChecked())
                self.assertEqual(window.tracker.board.board_fen(), current.board_fen())
                self.assertTrue(window.tracker.turn_assumed)
                self.assertEqual(self.start.call_count, calls)
                window.resync_turn.setCurrentIndex(2)
                window.castling.setText('KQkq')
                window.en_passant.setText('-')
                with patch.object(window, '_screenshot', return_value=image):
                    window.resync_button.click()
                self.feed(image, 2)
                self.assertEqual(window.state, State.READY)
                self.assertEqual(window.tracker.board.fen().split()[:4], current.fen().split()[:4])
                self.assertFalse(window.tracker.board.move_stack)
                self.assertFalse(window.history.text)
                self.assertEqual(self.start.call_count, calls + 1)
                window.stop_tracking()

    def test_initial_detection_does_not_carry_the_turn_across_an_unreadable_frame(self):
        window = self.window
        window.stop_tracking()
        window.new_game_button.click()
        window.engine.setText(__file__)
        window.only_bottom.setChecked(False)
        window.resync_turn.setCurrentIndex(2)
        window.start_tracking()
        window.timer.stop()
        self.assertIs(window.resync_turn.currentData(), chess.BLACK)
        window.auto_orientation.setChecked(False)
        board = chess.Board('5kr1/ppp3pp/P2p3n/2P1r1b1/b4P2/PQ5N/3PP1BP/RNBK2R1 w - - 3 29')
        board.push_uci('f4f5')
        blocked = tile_board(board, 'cburnett', False, 'slate', 213)
        cv2.rectangle(blocked, (34, 186), (47, 199), (236, 19, 26), -1)
        screen = window.selected_display
        geometry = screen.geometry()
        window.detect_geometry = (geometry, geometry.width(), geometry.height(), screen.devicePixelRatio())
        region = BoardRegion(0, 0, 213)

        def offer(image):
            with patch.object(window, '_screenshot', return_value=image):
                for _ in range(2):
                    window.detection_done(region, window.locator_generation)

        calls = self.start.call_count
        offer(blocked)
        self.assertIsNone(window.tracker)
        board.push_uci('f8e8')
        image = tile_board(board, 'cburnett', False, 'slate', 213)
        offer(image)
        self.feed(image, 3)
        self.assertEqual(self.start.call_count, calls)
        self.assertIsNone(window.resync_turn.currentData())
        self.assertEqual(window.state, State.CONFIRM)

    def test_fading_last_move_cannot_retry_a_conflicting_correction(self):
        window = self.window
        window.trust_highlights.setChecked(True)
        window.tracker.trust_highlights = True
        board, _ = self.knight_opening()
        prior = board.copy()
        requests, history = self.start.call_count, window.history.text
        for san in 'Rg1 Rg8 Rh1 Rh8'.split():
            board.push_san(san)
        frame = render_svg(board, lastmove=board.peek())
        window.resync_turn.setCurrentIndex(1)
        window.castling.setText('Qkq')
        with patch.object(window, '_screenshot', return_value=frame):
            window.resync_position()
        self.assertIn('trusted last-move marks', window.status.text())
        window.last_resync_attempt = 0
        plain = render_svg(board)
        self.feed(plain, 4)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertFalse(window.last_capture_ok)
        self.assertFalse(window.overlay.moves)
        self.assertEqual(window.tracker.board.move_stack, prior.move_stack)
        self.assertEqual(window.tracker.board.fen(), prior.fen())
        self.assertEqual(self.start.call_count, requests)
        self.assertEqual(window.history.text, history)
        # The same diagram occurred before either rook moved. A blank
        # reread cannot restore its old KQkq after the marks have faded.
        with patch.object(window, '_screenshot', return_value=plain):
            window.resync_button.click()
        self.feed(plain, 2)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertTrue(window.tracker.turn_assumed)
        self.assertFalse(window.tracker.board.move_stack)
        self.assertFalse(window.tracker.board.castling_rights)
        self.assertEqual(self.start.call_count, requests)
        window.resync_turn.setCurrentIndex(1)
        window.castling.setText('Qq')
        with patch.object(window, '_screenshot', return_value=plain):
            window.resync_position()
        self.feed(plain, 2)
        self.assertEqual(window.state, State.READY)
        self.assertEqual(window.tracker.board.castling_xfen(), 'Qq')
        self.assertFalse(window.tracker.board.move_stack)
        self.assertEqual(self.start.call_count, requests + 1)
        self.assertEqual(window.history.text, history)

    def test_trusted_return_cannot_keep_or_invent_en_passant(self):
        window = self.window
        window.tracker.trust_highlights = True
        board = chess.Board()
        for san in 'e4 a6 e5 d5'.split():
            board.push_san(san)
            self.feed(render_svg(board, lastmove=board.peek()), 2)
        prior = board.copy()
        requests, history = self.start.call_count, window.history.text
        window.suspend_tracking()
        window.board_visible = True
        for san in 'Nf3 Nf6 Ng1 Ng8'.split():
            board.push_san(san)
        self.assertFalse(board.has_legal_en_passant())
        frame = render_svg(board, lastmove=board.peek())
        self.feed(frame, 3)
        self.feed(render_svg(board), 3)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertFalse(window.last_capture_ok)
        self.assertFalse(window.overlay.moves)
        self.assertEqual(window.tracker.board.fen(), prior.fen())
        self.assertEqual(self.start.call_count, requests)
        self.assertEqual(window.history.text, history)
        # Returning to the exact verified frame is a safe recovery.
        self.feed(render_svg(prior, lastmove=prior.peek()), 2)
        self.assertTrue(window.last_capture_ok)
        self.assertEqual(window.tracker.board.move_stack, prior.move_stack)
        self.assertEqual(self.start.call_count, requests + 1)

    def test_trusted_return_is_not_a_fresh_double_push(self):
        window = self.window
        window.tracker.trust_highlights = True
        board = chess.Board()
        for san in 'e4 a6 e5'.split():
            board.push_san(san)
            self.feed(render_svg(board, lastmove=board.peek()), 2)
        requests, history = self.start.call_count, window.history.text
        window.suspend_tracking()
        window.board_visible = True
        for san in 'd5 Nf3 Nf6 Ng1 Ng8'.split():
            board.push_san(san)
        self.feed(render_svg(board, lastmove=board.peek()), 3)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertFalse(window.last_capture_ok)
        self.assertEqual(window.history.text, history)
        self.assertEqual(self.start.call_count, requests)

    def test_unknown_en_passant_can_be_the_only_escape_from_check(self):
        board = chess.Board('5r2/3p4/8/2k1P3/4K3/r7/8/8 b - - 0 1')
        board.push_san('d5')
        self.assertEqual(list(board.legal_moves), [chess.Move.from_uci('e5d6')])
        image = render_svg(board)
        window = self.window
        window.auto_orientation.setChecked(False)
        requests = self.start.call_count
        window.read_position(image)
        self.feed(image, 3)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertIn('d6', window.status.text())
        self.assertNotIn('Game over', window.status.text())
        self.assertEqual(self.start.call_count, requests)
        self.assertFalse(window.overlay.moves)
        window.en_passant.setText('d6')
        window.read_position(image)
        self.feed(image, 2)
        self.assertEqual(window.state, State.READY)
        self.assertEqual(self.start.call_count, requests + 1)
        self.assertTrue(window.tracker.board.has_legal_en_passant())
        self.assertFalse(window.en_passant.text())
        window.en_passant.setText('-')
        window.read_position(image)
        self.feed(image, 2)
        self.assertEqual(self.start.call_count, requests + 1)
        self.assertEqual(window.status.text(), 'Game over.')

    def test_ep_confirmation_retains_the_chosen_turn_and_castling_rights(self):
        board = chess.Board()
        for san in 'e4 a6 e5 d5'.split():
            board.push_san(san)
        image = render_svg(board)
        window = self.window
        window.resync_turn.setCurrentIndex(1)
        window.castling.setText('Kq')
        requests = self.start.call_count
        window.read_position(image)
        self.feed(image, 2)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertEqual(self.start.call_count, requests)
        self.assertEqual(window.castling.text(), 'Kq')
        self.assertIs(window.resync_turn.currentData(), True)
        window.en_passant.setText('-')
        window.read_position(image)
        self.feed(image, 2)
        self.assertEqual(self.start.call_count, requests + 1)
        self.assertEqual(window.tracker.board.turn, chess.WHITE)
        self.assertEqual(window.tracker.board.castling_xfen(), 'Kq')
        self.assertIsNone(window.tracker.board.ep_square)

    def test_no_history_or_analysis_while_en_passant_remains_unknown(self):
        board = chess.Board()
        for san in 'e4 a6 e5 d5'.split():
            board.push_san(san)
        window = self.window
        requests, history = self.start.call_count, window.history.text
        window.resync_turn.setCurrentIndex(1)
        window.read_position(render_svg(board))
        self.feed(render_svg(board), 2)
        self.assertEqual(window.tracker.ep_options, ('d6',))
        self.feed(render_svg(board, flipped=True), 2)
        self.assertTrue(window.tracker.black_bottom)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertIn('d6', window.status.text())
        window.language.toggle_button.click()
        self.assertIn('Geçerken alma', window.status.text())
        self.assertIn('d6', window.status.text())
        before = window.tracker.board.fen()
        board.push_san('Nf3')
        self.feed(render_svg(board, flipped=True), 3)
        self.assertEqual(window.tracker.board.fen(), before)
        self.assertEqual(window.history.text, history)
        self.assertEqual(self.start.call_count, requests)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertFalse(window.overlay.moves)

    def test_continuous_double_push_and_trusted_mark_need_no_ep_prompt(self):
        board = chess.Board('5r2/3p4/8/2k1P3/4K3/r7/8/8 b - - 0 1')
        window = self.window
        window.auto_orientation.setChecked(False)
        window.resync_turn.setCurrentIndex(2)
        window.read_position(render_svg(board))
        self.feed(render_svg(board), 2)
        board.push_san('d5')
        image = render_svg(board, lastmove=board.peek())
        self.feed(image, 2)
        self.assertEqual(window.state, State.READY)
        self.assertTrue(window.tracker.board.has_legal_en_passant())
        self.assertFalse(window.tracker.ep_options)
        window.tracker = None
        window.trust_highlights.setChecked(True)
        requests = self.start.call_count
        window.read_position(image)
        self.feed(image, 2)
        self.assertEqual(window.state, State.READY)
        self.assertTrue(window.tracker.board.has_legal_en_passant())
        self.assertFalse(window.tracker.ep_options)
        self.assertEqual(self.start.call_count, requests + 1)

    def test_retained_ep_answers_cannot_follow_a_changed_diagram(self):
        window = self.window
        board = chess.Board()
        for san in 'e4 a6 e5 d5'.split():
            board.push_san(san)
        window.resync_turn.setCurrentIndex(1)
        window.castling.setText('Kq')
        window.read_position(render_svg(board))
        self.feed(render_svg(board), 2)
        board.push_san('e6')
        changed = render_svg(board)
        self.feed(changed, 2)
        requests = self.start.call_count
        window.read_position(changed)
        self.feed(changed, 2)
        self.assertTrue(window.tracker.turn_assumed)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertFalse(window.tracker.board.castling_rights)
        self.assertEqual(self.start.call_count, requests)
        self.assertFalse(window.castling.text())
        self.assertIsNone(window.resync_turn.currentData())

    def test_entered_rights_survive_turn_then_ep_confirmation_on_the_same_board(self):
        window = self.window
        board = chess.Board()
        for san in 'e4 a6 e5 d5'.split():
            board.push_san(san)
        window.castling.setText('Kq')
        window.read_position(render_svg(board))
        self.assertTrue(window.tracker.turn_assumed)
        self.assertEqual(window.castling.text(), 'Kq')
        window.resync_turn.setCurrentIndex(1)
        window.read_position(render_svg(board, flipped=True))
        self.assertEqual(window.tracker.ep_options, ('d6',))
        window.en_passant.setText('d6')
        window.read_position(render_svg(board))
        self.assertEqual(window.tracker.board.castling_xfen(), 'Kq')
        self.assertTrue(window.tracker.board.has_legal_en_passant())
        self.assertFalse(window.castling.text())

    def test_stop_clears_retained_answers_before_a_different_session(self):
        window = self.window
        board = chess.Board()
        for san in 'a3 e5 a4 e4 d4'.split():
            board.push_san(san)
        window.castling.setText('Kq')
        window.resync_turn.setCurrentIndex(2)
        window.read_position(render_svg(board))
        self.assertEqual(window.tracker.ep_options, ('d3',))
        window.stop_tracking()
        self.assertIsNone(window.resync_turn.currentData())
        self.assertFalse(window.castling.text())
        window.new_game()
        window.read_position(render_svg(chess.Board()))
        self.assertEqual(window.tracker.board.fen(), chess.STARTING_FEN)

    def test_a_late_answer_to_an_automatic_prompt_is_scoped_to_the_old_board(self):
        window = self.window
        window.auto_orientation.setChecked(False)
        old = chess.Board('5r2/3p4/8/2k1P3/4K3/r7/8/8 b - - 0 1')
        old.push_san('d5')
        window.read_position(render_svg(old))
        self.assertEqual(window.tracker.ep_options, ('d6',))
        self.assertIsNone(window.resync_turn.currentData())
        window.en_passant.setText('d6')
        new = chess.Board()
        for san in 'e4 a6 e5 d5 Nf3'.split():
            new.push_san(san)
        requests = self.start.call_count
        image = render_svg(new)
        window.read_position(image)
        self.feed(image, 2)
        self.assertTrue(window.tracker.turn_assumed)
        self.assertIsNone(window.tracker.board.ep_square)
        self.assertFalse(window.en_passant.text())
        self.assertEqual(self.start.call_count, requests)

    def test_obstruction_cannot_record_or_analyze_a_different_underpromotion(self):
        window = self.window
        window.auto_orientation.setChecked(False)
        for flipped in (False, True):
            with self.subTest(flipped=flipped):
                before, after, clean, dirty = bishop_promotion(flipped)
                window.black_bottom.setChecked(flipped)
                window.resync_turn.setCurrentIndex(2)
                window.read_position(render_svg(before, flipped))
                self.feed(render_svg(before, flipped), 2)
                self.assertEqual(window.tracker.board.fen(), before.fen())
                old = window.history.text
                requests = self.start.call_count
                self.feed(dirty, 4)
                self.assertFalse(window.last_capture_ok)
                self.assertFalse(window.overlay.moves)
                self.assertEqual(window.tracker.board.fen(), before.fen())
                self.assertEqual(window.history.text, old)
                self.assertEqual(self.start.call_count, requests)
                self.feed(clean)
                self.assertFalse(window.last_capture_ok)
                self.assertEqual(window.history.text, old)
                self.feed(clean)
                self.assertEqual(window.tracker.board.fen(), after.fen())
                self.assertEqual(window.tracker.board.move_stack, after.move_stack)
                self.assertTrue(window.history.text.endswith('1...b1=B'))
                saved = window.history.path.read_text(encoding='utf-8')
                self.assertIn('1...b1=B', saved)
                self.assertNotIn('b1=N', saved)

    def test_rewinding_a_recording_cannot_create_a_fivefold_draw(self):
        verified, (opening, first, second) = self.knight_opening()
        window = self.window
        saved = window.history.path.read_bytes()
        for _ in range(4):
            starts = self.start.call_count
            self.feed(first, 6)
            self.feed(opening, 4)
            self.assertEqual(window.tracker.board.move_stack, verified.move_stack)
            self.assertEqual(window.state, State.CONFIRM)
            self.assertFalse(window.last_capture_ok)
            self.assertFalse(window.overlay.moves)
            self.assertEqual(self.start.call_count, starts)
            self.feed(first, 2)
            self.feed(second, 3)
            self.assertTrue(window.last_capture_ok)
            self.assertEqual(window.history.path.read_bytes(), saved)
            self.assertEqual(window.tracker.board.fen(), verified.fen())
            self.assertIsNone(window.tracker.board.outcome())

    def test_covered_rewind_requires_explicit_resync(self):
        verified, (opening, _, _) = self.knight_opening()
        window = self.window
        saved = window.history.path.read_bytes()
        self.feed(np.zeros_like(opening), 3)
        self.assertFalse(window.board_visible)
        starts = self.start.call_count
        window.board_visible = True
        self.feed(opening, 4)
        self.assertEqual(window.tracker.board.fen(), verified.fen())
        self.assertEqual(window.history.path.read_bytes(), saved)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertEqual(self.start.call_count, starts)
        self.assertFalse(window.last_capture_ok)
        with patch.object(window, '_screenshot', return_value=opening):
            window.resync_position()
        self.feed(opening, 3)
        # The rewound diagram alone cannot restore the opening rights.
        self.assertTrue(window.tracker.turn_assumed)
        self.assertEqual(window.tracker.castling_options, 'KQkq')
        self.assertEqual(window.state, State.CONFIRM)
        self.assertFalse(window.overlay.moves)
        self.assertEqual(self.start.call_count, starts)
        self.assertEqual(window.history.path.read_bytes(), saved)
        window.resync_turn.setCurrentIndex(1)
        window.castling.setText('KQkq')
        with patch.object(window, '_screenshot', return_value=opening):
            window.resync_position()
        self.feed(opening, 3)
        self.assertEqual(window.tracker.board.fen(), chess.STARTING_FEN)
        self.assertTrue(window.last_capture_ok)
        self.assertEqual(window.history.path.read_bytes(), saved)
        self.assertIsNone(window.history.last_position)

    def test_brief_backward_frames_must_not_record_a_legal_looking_return(self):
        board = chess.Board()
        frames = [render_svg(board)]
        for san in ('Nc3', 'Nc6', 'Nb1'):
            board.push_san(san)
            frames.append(render_svg(board, lastmove=board.peek()))
            self.feed(frames[-1], 2)
        window = self.window
        saved = window.history.path.read_bytes()
        for _ in range(4):
            starts = self.start.call_count
            self.feed(frames[2])
            self.feed(frames[1])
            self.feed(frames[0], 3)
            self.assertFalse(window.last_capture_ok)
            self.assertFalse(window.overlay.moves)
            self.assertEqual(window.state, State.CONFIRM)
            self.assertEqual(self.start.call_count, starts)
            self.assertEqual(window.history.text, '1. Nc3 Nc6 2. Nb1')
            self.assertEqual(window.history.path.read_bytes(), saved)
            self.assertEqual(window.tracker.board.move_stack, board.move_stack)
            self.assertIsNone(window.tracker.board.outcome())
            self.feed(frames[3])
            self.assertFalse(window.last_capture_ok)
            self.feed(frames[3])
            self.assertTrue(window.last_capture_ok)
        board.push_san('Nb8')
        self.feed(render_svg(board, lastmove=board.peek()), 2)
        self.assertEqual(window.tracker.board.move_stack, board.move_stack)
        self.assertEqual(window.history.text, '1. Nc3 Nc6 2. Nb1 Nb8')

    def test_discarded_earlier_frame_conflicts_with_an_unseen_continuation(self):
        for gap in ('none', 'covered', 'interrupted', 'one current'):
            with self.subTest(gap=gap):
                # Each case starts a separate recording with a known root.
                self.window.resync_turn.setCurrentIndex(1)
                self.window.castling.setText('KQkq')
                self.window.read_position(render_svg(chess.Board()))
                self.assertEqual(self.window.tracker.board.fen(), chess.STARTING_FEN)
                self.window.history = GameHistory()
                verified, (_, first, second) = self.knight_opening()
                later = verified.copy()
                later.push_san('g3')
                later.push_san('d5')
                self.feed(first)
                if gap == 'covered':
                    dirty = second.copy()
                    dirty[180:300, 180:300] = 40
                    self.feed(dirty)
                    self.window.board_visible = True
                elif gap == 'interrupted':
                    self.window.suspend_tracking()
                    self.window.board_visible = True
                elif gap == 'one current':
                    self.feed(second)
                self.feed(render_svg(later), 3)
                self.assertEqual(self.window.tracker.board.move_stack, verified.move_stack)
                self.assertEqual(self.window.state, State.CONFIRM)
                self.assertFalse(self.window.last_capture_ok)
                self.feed(second, 2)
                self.assertTrue(self.window.last_capture_ok)

    def test_brief_forward_intermediate_frame_can_still_catch_up(self):
        board = chess.Board()
        for san in ('c4', 'e5', 'Nc3', 'Nf6'):
            board.push_san(san)
            self.feed(render_svg(board), 1 if board.turn == chess.BLACK else 2)
        self.assertEqual(self.window.tracker.board.move_stack, board.move_stack)
        self.assertEqual(self.window.history.text, '1. c4 e5 2. Nc3 Nf6')

    def test_incompatible_forward_glimpse_cannot_fabricate_moves_or_analysis(self):
        window = self.window
        board, _ = self.knight_opening()
        original = board.copy()
        saved = window.history.path.read_bytes()
        starts = self.start.call_count
        board.push_san('e3')
        self.feed(render_svg(board))
        window.suspend_tracking()
        window.board_visible = True
        board.push_san('a6')
        board.push_san('e4')
        self.feed(render_svg(board, flipped=True), 4)
        self.assertEqual(window.state, State.CONFIRM)
        self.assertFalse(window.last_capture_ok)
        self.assertFalse(window.overlay.moves)
        self.assertEqual(window.tracker.board.move_stack, original.move_stack)
        self.assertEqual(window.history.text, '1. Nf3 Nf6')
        self.assertEqual(window.history.path.read_bytes(), saved)
        self.assertEqual(self.start.call_count, starts)

    def test_earlier_intermediate_position_conflicts_with_new_two_ply_path(self):
        verified, (_, first, second) = self.knight_opening()
        later = verified.copy()
        later.push_san('g3')
        later.push_san('d5')
        self.feed(first, 2)
        self.feed(render_svg(later), 3)
        self.assertEqual(self.window.tracker.board.move_stack, verified.move_stack)
        self.assertFalse(self.window.last_capture_ok)
        self.feed(second, 3)
        self.feed(render_svg(later), 2)
        self.assertEqual(self.window.tracker.board.move_stack, later.move_stack)

    def test_one_unseen_return_move_after_an_interruption_needs_confirmation(self):
        verified, (opening, _, _) = self.knight_opening()
        verified.push_san('Ng1')
        self.feed(render_svg(verified), 2)
        self.window.suspend_tracking()
        self.window.board_visible = True
        self.feed(opening, 3)
        self.assertEqual(self.window.tracker.board.move_stack, verified.move_stack)
        self.assertFalse(self.window.last_capture_ok)
        self.assertEqual(self.window.state, State.CONFIRM)

    def test_uninterrupted_single_ply_repetitions_still_count(self):
        board = chess.Board()
        for san in ('Nf3', 'Nf6', 'Ng1', 'Ng8') * 4:
            board.push_san(san)
            self.feed(render_svg(board, lastmove=board.peek()), 2)
            self.assertEqual(self.window.tracker.board.move_stack, board.move_stack)
        self.assertTrue(self.window.tracker.board.is_fivefold_repetition())

    def test_novel_two_ply_catchup_after_coverage_still_works(self):
        board = chess.Board()
        self.window.suspend_tracking()
        self.window.board_visible = True
        board.push_san('Nf3')
        board.push_san('Nf6')
        self.feed(render_svg(board), 2)
        self.assertEqual(self.window.tracker.board.move_stack, board.move_stack)
        self.assertEqual(self.window.history.text, '1. Nf3 Nf6')

    def test_direct_rewind_without_an_intermediate_frame_is_ambiguous_in_either_orientation(self):
        verified, (opening, _, second) = self.knight_opening()
        for earlier in (opening, render_svg(chess.Board(), flipped=True)):
            starts = self.start.call_count
            self.feed(earlier, 3)
            self.assertEqual(self.window.tracker.board.move_stack, verified.move_stack)
            self.assertEqual(self.window.state, State.CONFIRM)
            self.assertIn('rewind', self.window.status.text())
            self.assertFalse(self.window.last_capture_ok)
            self.feed(second)
            self.assertFalse(self.window.last_capture_ok)
            self.assertEqual(self.start.call_count, starts)
            self.feed(second)
            self.assertTrue(self.window.last_capture_ok)
            self.assertEqual(self.start.call_count, starts + 1)

    def test_one_clear_frame_between_two_obstructions_cannot_resume_analysis(self):
        clean = render_svg(chess.Board())
        obscured = clean.copy()
        cv2.circle(obscured, (88, 32), 15, (30, 40, 48), -1, cv2.LINE_AA)
        cv2.line(obscured, (80, 26), (93, 39), (223, 216, 205), 2, cv2.LINE_AA)
        starts = self.start.call_count
        for _ in range(2):
            self.feed(obscured, 3)
            self.assertFalse(self.window.last_capture_ok)
            self.feed(clean)
            self.assertFalse(self.window.last_capture_ok)
            self.assertEqual(self.start.call_count, starts)
        self.feed(clean)
        self.assertTrue(self.window.last_capture_ok)
        self.assertEqual(self.start.call_count, starts + 1)

    def test_notification_cannot_erase_a_pawn_and_reset_the_turn(self):
        board = chess.Board()
        board.push_san('e4')
        image = render_svg(board)
        self.feed(image, 2)
        self.assertEqual(self.window.history.text, '1. e4')
        before = self.start.call_count
        bad = image.copy()
        bad[60:120, 180:240] = 60
        self.feed(bad, 10)
        with patch.object(self.window.tracker, 'features', wraps=self.window.tracker.features) as features:
            self.feed(bad, 4)
            features.assert_not_called()
            changed = bad.copy()
            changed[2, 2, 0] ^= 1
            self.feed(changed)
            features.assert_called_once()
        self.assertFalse(self.window.overlay.moves)
        self.assertEqual(self.start.call_count, before)
        self.assertEqual(self.window.tracker.board.fen(), board.fen())
        self.assertEqual(self.window.tracker.board.move_stack, board.move_stack)
        self.feed(image, 3)
        self.assertTrue(self.window.last_capture_ok)
        self.assertEqual(self.window.tracker.board.fen(), board.fen())
        self.assertEqual(self.window.tracker.board.move_stack, board.move_stack)
        self.assertTrue(self.window.history.matches_position(board))

    def test_single_hidden_tile_suspends_the_score_and_blocks_unverified_moves(self):
        board = chess.Board()
        before = self.start.call_count
        for move in (None, 'e4'):
            if move:
                board.push_san(move)
            covered = render_svg(board)
            covered[240:300, 60:120] = (35, 40, 46)
            self.feed(covered, 6)
            self.assertFalse(self.window.last_capture_ok)
            self.assertFalse(self.window.overlay.moves)
            self.assertNotIn('+0.4', self.window.status.text())
            self.assertFalse(self.window.tracker.board.move_stack)
            self.assertEqual(self.start.call_count, before)
        self.feed(render_svg(board))
        self.assertFalse(self.window.tracker.board.move_stack)
        self.feed(render_svg(board))
        self.assertEqual(self.window.history.text, '1. e4')
        self.assertEqual(self.start.call_count, before + 1)

    def test_capture_gap_breaks_streak_and_clears_presentation(self):
        board = chess.Board()
        board.push_san('e4')
        image = render_svg(board)
        self.feed(image)
        self.assertNotIn('+0.4', self.window.status.text())
        self.window.detection_done(None, self.window.locator_generation)
        self.assertFalse(self.window.overlay.moves)
        self.window.board_visible = True
        self.feed(image)
        self.assertEqual(self.window.tracker.board.fen(), chess.STARTING_FEN)
        self.feed(image)
        self.assertEqual(self.window.history.text, '1. e4')

    def test_aligned_block_over_empty_squares_hides_the_current_score(self):
        covered = render_svg(chess.Board())
        covered[180:300, 180:300] = 40
        self.feed(covered, 5)
        self.assertFalse(self.window.board_visible)
        self.assertFalse(self.window.overlay.moves)
        self.assertNotIn('+0.4', self.window.status.text())
        self.assertEqual(self.window.tracker.board.fen(), chess.STARTING_FEN)

    def test_reference_change_preserves_fivefold_history(self):
        window = self.window
        board = chess.Board()
        for san in ('Nf3', 'Nf6', 'Ng1', 'Ng8') * 4:
            board.push_san(san)
        window.tracker.board = board.copy()
        window.record_moves(len(board.move_stack))
        history = window.history.text
        before = self.start.call_count
        image = render(board)
        bank = BoardTracker.learn_reference(image)
        with patch('auto_app.QFileDialog.getOpenFileName', return_value=('start.png', '')), \
                patch('auto_app.import_reference_image', return_value=bank):
            window.choose_reference()
        self.assertIsNotNone(window.tracker)
        self.feed(image, 3)
        self.assertTrue(window.last_capture_ok)
        self.assertEqual(window.tracker.board.move_stack, board.move_stack)
        self.assertTrue(window.tracker.board.is_fivefold_repetition())
        self.assertEqual(window.history.text, history)
        self.assertEqual(self.start.call_count, before)

    def test_view_only_flip_preserves_repetition_and_en_passant(self):
        for moves in (['e4', 'a6', 'e5', 'd5'], ['Nf3', 'Nf6', 'Ng1', 'Ng8'] * 4):
            with self.subTest(moves=moves):
                board = chess.Board()
                window = self.window
                window.black_bottom.setChecked(False)
                window.read_position(render_svg(board))
                for san in moves:
                    board.push_san(san)
                window.tracker.board = board.copy()
                window.record_moves(len(moves))
                history = window.history.text
                window.black_bottom.setChecked(True)
                self.feed(render_svg(board, flipped=True), 3)
                self.assertIsNotNone(window.tracker)
                self.assertEqual(window.tracker.board.fen(), board.fen())
                self.assertEqual(window.tracker.board.move_stack, board.move_stack)
                self.assertEqual(window.tracker.board.outcome(), board.outcome())
                self.assertEqual(window.history.text, history)
                self.assertTrue(window.history.matches_position(board))

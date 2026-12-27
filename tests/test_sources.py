"""Recorded image and synthetic monitor tests. Never capture a real screen."""
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import Mock, patch

import chess
import cv2
import numpy as np
from PySide6.QtCore import QRect, QSettings
from PySide6.QtWidgets import QApplication
from test_tracker import render, render_svg

from auto_app import AutoWindow
from board_locator import BoardLocator, BoardRegion
from recognition import State, load_image, locate_image, logical_board
from study_import import DocumentReader
from tracker import BoardTracker, CalibrationError


class ImageTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_recorded_screen_locates_orientation_and_handles_unicode(self):
        pixels = np.full((790, 1347, 3), 23, np.uint8)
        pixels[117:597, 772:1252] = render_svg(chess.Board(), True)
        for suffix in ('.png', '.jpg', '.bmp'):
            with self.subTest(suffix=suffix):
                path = self.directory / ('Tahta görüntüsü' + suffix)
                path.write_bytes(cv2.imencode(suffix, cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR))[1].tobytes())
                loaded = load_image(path)
                self.assertEqual(loaded.shape, pixels.shape)
                if suffix != '.jpg':
                    np.testing.assert_array_equal(loaded, pixels)
                crop = locate_image(loaded)
                self.assertEqual((crop.region.x, crop.region.y, crop.region.size), (772, 117, 480))
                track = BoardTracker(crop.pixels, black_bottom=None)
                self.assertTrue(track.black_bottom)
                self.assertEqual(track.board.fen(), chess.STARTING_FEN)

    def test_decoder_accepts_only_bounded_raster_with_matching_extension(self):
        data = cv2.imencode('.png', render(chess.Board()))[1].tobytes()
        tiny = cv2.imencode('.png', np.zeros((32, 32, 3), np.uint8))[1].tobytes()
        for name, contents in [('image.png', b'unreadable'), ('image.png', b'<svg/>'),
                               ('image.png', tiny), ('wrong.jpg', data), ('wrong.svg', data),
                               ('missing.png', None)]:
            with self.subTest(name=name):
                path = self.directory / name
                if contents:
                    path.write_bytes(contents)
                with self.assertRaises(CalibrationError):
                    load_image(path)
        pixels = render(chess.Board())
        with self.assertRaisesRegex(CalibrationError, 'Multiple'):
            locate_image(np.hstack((pixels, np.zeros((480, 72, 3), np.uint8), pixels)))
        with self.assertRaisesRegex(CalibrationError, 'No board'):
            locate_image(np.zeros_like(pixels))

    def test_animated_board_cannot_silently_become_a_study_or_reference(self):
        board = chess.Board()
        first = render_svg(board)
        board.push_san('e4')
        animation = cv2.Animation()
        animation.frames = [cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR) for rgb in (first, render_svg(board))]
        animation.durations = [300, 300]
        for extension in ('.png', '.webp', '.gif'):
            with self.subTest(extension=extension):
                encoded, data = cv2.imencodeanimation(extension, animation)
                self.assertTrue(encoded)
                valid, decoded = cv2.imdecodeanimation(data.reshape(1, -1))
                self.assertTrue(valid)
                self.assertEqual(len(decoded.frames), 2)
                self.assertFalse(np.array_equal(*decoded.frames))
                path = self.directory / ('two boards' + extension)
                path.write_bytes(data.tobytes())
                profile = self.directory / 'reference.npz'
                for reference in (False, True):
                    reader = DocumentReader(path, profile, reference=reference)
                    reader.run()
                    self.assertEqual(reader.error, 'Choose a supported still image.')
                    self.assertFalse(reader.choices)
                    self.assertIsNone(reader.study)
                    self.assertIsNone(reader.reference_sample)
                self.assertFalse(profile.exists())
                with self.assertRaises(CalibrationError):
                    load_image(path)

    def test_png_text_is_not_an_animation_control_chunk(self):
        image = render_svg(chess.Board())
        encoded, data = cv2.imencode('.png', cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
        self.assertTrue(encoded)
        png = data.tobytes()
        body = b'tEXtDescription\x00acTL, fcTL and fdAT'
        comment = (len(body) - 4).to_bytes(4, 'big') + body + zlib.crc32(body).to_bytes(4, 'big')
        after_ihdr = 8 + 12 + int.from_bytes(png[8:12], 'big')
        path = self.directory / 'annotation.png'
        path.write_bytes(png[:after_ihdr] + comment + png[after_ihdr:])
        np.testing.assert_array_equal(load_image(path), image)
        path.write_bytes(png[:after_ihdr] + b'\x7f\xff\xff\xff' + comment[4:] + png[after_ihdr:])
        with self.assertRaises(CalibrationError):
            load_image(path)

    def test_low_contrast_at_fractional_pitch(self):
        board = chess.Board()
        tracker = None
        for move in (None, 'e4', 'c5', 'Nf3', 'd6'):
            if move:
                board.push_san(move)
            original = render(board, True)
            recolored = original.copy()
            for color, target in ((original[0, 0], (210, 226, 242)), (original[0, 60], (94, 124, 158))):
                recolored[np.all(original == color, axis=2)] = target
            frame = cv2.resize(recolored, (320, 320), interpolation=cv2.INTER_AREA)
            if tracker is None:
                tracker = BoardTracker(frame, black_bottom=None)
            else:
                self.assertIsNone(tracker.observe(frame))
                self.assertEqual(tracker.observe(frame).moves, [board.peek().uci()])
            self.assertTrue(tracker.black_bottom)
            self.assertEqual(tracker.board.fen(), board.fen())

    def test_transparent_rgb_cannot_become_a_visible_board(self):
        visible = cv2.cvtColor(render_svg(chess.Board()), cv2.COLOR_RGB2BGRA)
        path = self.directory / 'invisible.png'
        for alpha in (0, 40, 255):
            visible[:, :, 3] = alpha
            path.write_bytes(cv2.imencode('.png', visible)[1].tobytes())
            if alpha == 255:
                np.testing.assert_array_equal(load_image(path), render_svg(chess.Board()))
            else:
                with self.assertRaises(CalibrationError):
                    load_image(path)

    def test_opposite_source_edges_cannot_hide_a_second_board(self):
        original = render_svg(chess.Board())
        for w, h in ((1280, 720), (1920, 1080)):
            for side in (240, 320, 401, 479, 480):
                with self.subTest(source=(w, h), side=side):
                    both = np.full((h, w, 3), 40, np.uint8)
                    tile = cv2.resize(original, (side, side))
                    both[2:side+2, 2:side+2] = tile
                    both[-side:, -side:] = tile
                    locator = BoardLocator()
                    self.assertIsNone(locator.find(both, BoardRegion(2, 2, side)))
                    self.assertTrue(locator.ambiguous)


class DisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        settings = QSettings(str(directory / 'ui.ini'), QSettings.Format.IniFormat)
        with patch('auto_app.QSettings', return_value=settings):
            self.window = AutoWindow()
        self.addCleanup(self.window.close)
        self.window.profile_path = directory / 'theme.npz'
        self.enterContext(patch.object(self.window, '_capture', side_effect=AssertionError('unexpected capture')))

    def test_display_change_and_edge_rounding(self):
        display = QRect(-1280, -216, 1280, 720)
        physical = BoardRegion(477, 161, 481)
        self.assertEqual(logical_board(display, 1920, 1080, physical), QRect(-962, -109, 321, 321))
        for region in (BoardRegion(-1, 0, 240), BoardRegion(0, 0, 0), BoardRegion(0, 600, 481)):
            with self.assertRaises(CalibrationError):
                logical_board(display, 1920, 1080, region)

    def test_custom_program_in_settings_needs_explicit_selection(self):
        settings = self.window.settings
        path = self.window.profile_path.parent / 'recorded.exe'
        path.write_bytes(b'inert')
        settings.setValue('engine', str(path))
        with patch('auto_app.QSettings', return_value=settings):
            candidate = AutoWindow()
        self.addCleanup(candidate.close)
        self.assertEqual(candidate.engine.text(), '')
        with patch.object(candidate, 'start_tracking') as start:
            candidate.display_source.activated.emit(0)
            start.assert_not_called()
            with patch('auto_app.QFileDialog.getOpenFileName', return_value=(str(path), '')) as select:
                candidate.browse.click()
                self.assertEqual(select.call_args.args[2], str(path))
            candidate.display_source.activated.emit(0)
            start.assert_called_once()
        settings.setValue('engine', r'\\remote.invalid\share\app.exe')
        with patch('auto_app.QFileDialog.getOpenFileName', return_value=('', '')) as select:
            candidate.browse.click()
            self.assertEqual(select.call_args.args[2], '')

    def test_stale_geometry_or_dpi_never_reuses_old_crop(self):
        window = self.window
        window.running = True
        window.selected_display = display = Mock()
        display.geometry.return_value = QRect(0, 0, 1920, 1080)
        display.devicePixelRatio.return_value = 1.25
        for width, dpr in ((1280, 1.25), (1920, 1.0)):
            window.detect_geometry = (display.geometry(), width, 1080, dpr)
            region = BoardRegion(1350, 80, 480)
            window.detection_done(region, window.locator_generation)
            window.detection_done(region, window.locator_generation)
            self.assertFalse(window.board_visible)
            self.assertFalse(window.last_capture_ok)
            self.assertEqual(window.state, State.UNAVAILABLE)

    def test_select_authorized_source_starts_once_disconnect_clears_state(self):
        window = self.window
        window.engine.setText(__file__)
        with patch.object(window, 'begin_detection') as start:
            window.display_source.activated.emit(0)
            self.assertTrue(window.running)
            start.assert_called_once()
            window.display_source.activated.emit(0)
            start.assert_called_once()
            generation = window.locator_generation
            with patch.object(QApplication, 'screens', return_value=[]):
                window.refresh_displays()
            self.assertFalse(window.running)
            self.assertFalse(window.timer.isActive())
            self.assertIsNone(window.selected_display)
            window.detection_done(BoardRegion(0, 0, 480), generation)
            self.assertFalse(window.board_visible)
            self.assertFalse(window.overlay.moves)

    def test_display_moves_between_detections_no_out_of_bounds_grab(self):
        window = self.window
        window.running = True
        window.selected_display = screen = Mock()
        screen.geometry.return_value = QRect(0, 0, 1280, 720)
        screen.devicePixelRatio.return_value = 1.0
        window.detect_geometry = (QRect(screen.geometry()), 1280, 720, 1.)
        region = BoardRegion(100, 80, 480)
        with patch.object(window, '_screenshot', return_value=render_svg(chess.Board())):
            for _ in range(2):
                window.detection_done(region, window.locator_generation)
        self.assertTrue(window.board_visible)
        with patch.object(QApplication, 'screens', return_value=[screen]):
            for origin, ratio in (((1280, -40), 1.0), ((0, 0), 1.5)):
                screen.geometry.return_value = QRect(*origin, 1280, 720)
                screen.devicePixelRatio.return_value = ratio
                with self.assertRaises(CalibrationError):
                    AutoWindow._capture(window)
                screen.grabWindow.assert_not_called()

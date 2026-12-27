import hashlib
import io
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import numpy as np

import content_digest as digests
from board_locator import BoardLocator, BoardRegion
from engine import EngineBinary, EngineSession


class SourceChecks(unittest.TestCase):
    def test_source_hashes_only_the_unread_part(self):
        source = io.BytesIO(b'padding' + b'binary data')
        source.seek(7)
        self.assertEqual(digests.file_sha256(source), hashlib.sha256(b'binary data').hexdigest())
        self.assertEqual(source.read(), b'')

    def test_source_uses_python_for_both_operations(self):
        self.assertIsNone(digests._native)
        self.assertEqual(digests.provider(), 'hashlib')
        data = b'abc'
        self.assertEqual(digests.file_sha256(io.BytesIO(data)), hashlib.sha256(data).hexdigest())
        self.assertEqual(digests.frame_sha256(data), hashlib.sha256(data).digest())


@unittest.skipUnless(os.name == 'nt', 'Windows CNG')
class WindowsChecks(unittest.TestCase):
    def setUp(self):
        self.provider = digests._WindowsSHA256()
        self.enterContext(patch.object(digests, '_native', self.provider))
        self.assertEqual(digests.provider(), 'Windows CNG')

    def test_empty_short_and_multiple_blocks(self):
        for n in (0, 1, 63, 64, 65, 262143, 262144, 262145, 524288, 524301):
            with self.subTest(n=n):
                data = bytearray(range(256)) * (n // 256) + bytearray(range(n % 256))
                expected = hashlib.sha256(data)
                self.assertEqual(digests.file_sha256(io.BytesIO(data)), expected.hexdigest())
                self.assertEqual(digests.frame_sha256(data), expected.digest())

    def test_short_reads_consume_all_bytes_once(self):
        class Partial(io.BytesIO):
            def readinto(self, buffer):
                return super().readinto(buffer[:13])

        data = b'\0binary\0' * 901
        with Partial(b'padding' + data) as source:
            source.seek(7)
            self.assertEqual(digests.file_sha256(source), hashlib.sha256(data).hexdigest())

    def test_disjoint_file_and_frame_handles(self):
        def check(i):
            data = bytearray([i]) * (399000 + 31 * i)
            expected = hashlib.sha256(data)
            self.assertEqual(digests.file_sha256(io.BytesIO(data)), expected.hexdigest())
            self.assertEqual(digests.frame_sha256(data), expected.digest())

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(check, range(24)))

    def test_reads_the_full_multidimensional_buffer(self):
        data = np.arange(4 * 201 * 206, dtype=np.uint16).reshape(201, 206, 4)
        for pixels in (data, data[2:], data.view(np.uint8)):
            with self.subTest(shape=pixels.shape):
                self.assertEqual(digests.frame_sha256(pixels), hashlib.sha256(pixels.tobytes()).digest())
        data.setflags(write=False)
        with patch.object(self.provider, 'update', side_effect=AssertionError):
            self.assertEqual(digests.frame_sha256(data), hashlib.sha256(data.tobytes()).digest())

    def test_cache_checks_last_byte_even_on_strided_frames(self):
        image = np.zeros((323, 348, 4), np.uint8)[:, ::2, :3]
        region = BoardRegion(1, 1, 161)
        locator = BoardLocator()
        with patch.object(locator, '_scan', side_effect=[region, None]) as scan:
            self.assertEqual(locator.find(image), region)
            self.assertEqual(locator.find(image.copy(), region), region)
            image[-1, -1, -1] = 1
            self.assertIsNone(locator.find(image, region))
        self.assertEqual(scan.call_count, 2)

    def test_rejects_length_overflow_before_native_read(self):
        with (
            patch.object(digests, '_MAX_BLOCK', 3),
            patch.object(self.provider, 'update', side_effect=AssertionError),
            self.assertRaises(OverflowError),
        ):
            self.provider.digest([memoryview(bytearray(4))])

    def test_read_failure_never_uses_a_partial_result(self):
        for result in (None, -1, 262145, OSError('read stopped')):
            with self.subTest(result=result):
                source = io.BytesIO()
                with (
                    patch.object(self.provider, 'destroy', wraps=self.provider.destroy) as close,
                    patch.object(self.provider, 'finish', side_effect=AssertionError),
                    patch.object(source, 'readinto', side_effect=[3, result]),
                    self.assertRaises(OSError),
                ):
                    digests.file_sha256(source)
                close.assert_called_once()

    def test_cng_error_does_not_launch_or_reuse_cached_result(self):
        data = np.zeros((160, 160, 3), np.uint8)
        locator = BoardLocator()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'fixture.exe'
            path.write_bytes(b'fixture')
            target = EngineBinary(path, hashlib.sha256(b'fixture').hexdigest())
            for step in ('create', 'update', 'finish'):
                with (
                    self.subTest(step=step),
                    patch.object(locator, '_scan', return_value=BoardRegion(0, 0, 160)),
                ):
                    prior = locator.find(data)
                    with (
                        patch.object(self.provider, 'destroy', wraps=self.provider.destroy) as close,
                        patch.object(self.provider, step, return_value=-1),
                        patch('chess.engine.SimpleEngine.popen') as launch,
                    ):
                        with self.assertRaisesRegex(OSError, 'FFFFFFFF'):
                            EngineSession().get(target)
                        with self.assertRaisesRegex(OSError, 'FFFFFFFF'):
                            locator.find(data, prior)
                    launch.assert_not_called()
                    self.assertEqual(close.call_count, 0 if step == 'create' else 2)

    def test_status_of_release_is_checked(self):
        destroy = self.provider.destroy

        def fail_after_free(handle):
            self.assertEqual(destroy(handle), 0)
            return -1

        with patch.object(self.provider, 'destroy', side_effect=fail_after_free), self.assertRaises(OSError):
            digests.frame_sha256(bytearray(1))

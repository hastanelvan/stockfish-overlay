"""The offline build must not need a package repository or run downloaded content."""

import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.request import Request

from tools.package_inputs import Input
from tools.windows_fetch import SecureRedirect, fetch


class Response(io.BytesIO):
    status = 200

    def geturl(self):
        return 'https://www.python.org/locked.zip'


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.cache = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.data = b'synthetic input'
        self.opener = Mock()
        self.item = Input(
            'locked.zip', hashlib.sha256(self.data).hexdigest(), 'https://www.python.org/locked.zip', 'runtime'
        )
        self.target = self.cache / self.item.filename

    def test_successful_cache_is_reusable_without_a_second_request(self):
        self.opener.open.return_value = Response(self.data)
        self.assertEqual(fetch(self.item, self.cache, self.opener), 'downloaded')
        self.assertEqual(fetch(self.item, self.cache, self.opener), 'verified')
        self.opener.open.assert_called_once()
        self.assertEqual(self.target.read_bytes(), self.data)

    def test_never_replace_an_unverified_existing_file(self):
        self.target.write_bytes(b'owner file')
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            fetch(self.item, self.cache, self.opener)
        self.opener.open.assert_not_called()
        self.assertEqual(self.target.read_bytes(), b'owner file')

    def test_failed_download_never_produces_a_locked_input(self):
        for response in (Response(b'wrong'), Response(self.data)):
            if response.getvalue() == self.data:
                response.status = 206
            self.opener.open.return_value = response
            with self.assertRaises(ValueError):
                fetch(self.item, self.cache, self.opener)
            self.assertFalse(self.target.exists())
        self.assertFalse(list(self.cache.iterdir()))

    def test_no_insecure_redirects(self):
        redirect = SecureRedirect()
        request = Request(self.item.url)
        for target in ('http://example.invalid/', 'file:///private', 'https://name@example.invalid/'):
            with self.subTest(target=target), self.assertRaises(ValueError):
                redirect.redirect_request(request, None, 302, '', {}, target)
        secure = 'https://mirror.example.org/locked.zip'
        self.assertEqual(redirect.redirect_request(request, None, 302, '', {}, secure).full_url, secure)

    def test_interruption_keeps_the_final_name_available_for_retry(self):
        self.opener.open.side_effect = [Response(self.data), Response(self.data)]
        with patch('tools.windows_fetch.os.fsync', side_effect=OSError('Interrupted')):
            with self.assertRaisesRegex(OSError, 'Interrupted'):
                fetch(self.item, self.cache, self.opener)
        self.assertEqual(list(self.cache.iterdir()), [])
        self.assertEqual(fetch(self.item, self.cache, self.opener), 'downloaded')
        self.assertEqual(self.target.read_bytes(), self.data)

    def test_racing_writer_keeps_its_file(self):
        def concurrent(*args, **kwargs):
            self.target.write_bytes(b'other writer')
            return Response(self.data)

        self.opener.open.side_effect = concurrent
        with self.assertRaises(FileExistsError):
            fetch(self.item, self.cache, self.opener)
        self.assertEqual(self.target.read_bytes(), b'other writer')
        self.assertEqual(list(self.cache.iterdir()), [self.target])

import hashlib
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

from tools import stockfish_archive as sf


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.output = self.directory / 'engine'
        self.source = self.directory / 'input.zip'

    def fixture(self, *, duplicate=False, symlink=False):
        with zipfile.ZipFile(self.source, 'w') as archive:
            for name in ('Copying.txt', 'AUTHORS', 'README.md'):
                archive.writestr('stockfish/' + name, 'test')
            archive.writestr('stockfish/../../escape', 'test')
            info = zipfile.ZipInfo('stockfish/' + sf.ENGINE)
            if symlink:
                info.external_attr = 0o120777 << 16
            archive.writestr(info, b'synthetic')
            if duplicate:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore', UserWarning)
                    archive.writestr('stockfish/' + sf.ENGINE, b'duplicate')
        self.enterContext(patch.object(sf, 'ARCHIVE_SHA256',
                                       hashlib.sha256(self.source.read_bytes()).hexdigest()))
        self.enterContext(patch.object(sf, 'ENGINE_SHA256', hashlib.sha256(b'synthetic').hexdigest()))

    def test_only_named_files_to_new_directory(self):
        self.fixture()
        self.assertEqual(sf.extract(self.source, self.output).read_bytes(), b'synthetic')
        self.assertEqual({p.name for p in self.output.iterdir()},
                         {sf.ENGINE, 'Copying.txt', 'AUTHORS', 'README.md'})
        self.assertFalse((self.directory / 'escape').exists())
        with self.assertRaises(FileExistsError):
            sf.extract(self.source, self.output)

    def test_digest_failure_before_writing(self):
        self.source.write_bytes(b'unverified')
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            sf.extract(self.source, self.output)
        self.assertFalse(self.output.exists())
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            sf.verify(BytesIO(b'unverified'), sf.ENGINE_SHA256)

    def test_reject_duplicate(self):
        self.fixture(duplicate=True)
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            sf.extract(self.source, self.output)

    def test_reject_link_or_oversize(self):
        self.fixture(symlink=True)
        with self.assertRaisesRegex(ValueError, 'Unsupported'):
            sf.extract(self.source, self.output)
        with zipfile.ZipFile(self.source) as archive, self.assertRaisesRegex(ValueError, 'Unsupported'):
            sf.copy_member(archive, 'README.md', self.directory / 'readme', 2)

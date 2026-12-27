"""Defensive Windows staging using only synthetic archives."""

from __future__ import annotations

import io
import json
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tools import stockfish_archive, windows_fetch
from tools.package_inputs import LOCK, ROOT, Destination, Input, clean_name, digest, manifest


class PackagingInputTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.target = self.home / 'Örnek (yer) & test!'
        self.output = Destination(self.target, limit=20, file_limit=12, count=3)

    def test_windows_paths_are_literal_relative_files(self):
        self.assertEqual(clean_name('a/b with spaces/şöyle.txt'), 'a/b with spaces/şöyle.txt')
        for name in (
            '',
            '../outside',
            '/root',
            'a//b',
            'a/./b',
            'C:/foo',
            r'..\outside',
            'a.txt:stream',
            'dir/CON.txt',
            'a/nul',
            'com1',
            'p/LPT2.bak',
            'com¹',
            'b/conin$',
            'a/one ',
            'x/a.',
            'nul .txt',
            'a/?',
            'o\x00k',
            'a\nb',
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                clean_name(name)

    def test_collision_and_size_limits_preserve_existing_files(self):
        output = self.output
        path = output.write('app/doc', 4, io.BytesIO(b'text'))
        self.assertEqual(path.read_bytes(), b'text')
        with self.assertRaises(FileExistsError):
            Destination(self.target)
        for name, size in (('APP/doc', 1), ('app/DOC', 1), ('too-large', 13), ('negative', -1)):
            with self.subTest(name=name), self.assertRaises(ValueError):
                output.write(name, size, io.BytesIO(b'x' * max(0, size)))
        output.write('app/next', 12, io.BytesIO(b'x' * 12))
        with self.assertRaises(ValueError):
            output.write('app/budget', 5, io.BytesIO(b'12345'))
        output.write('app/third', 1, io.BytesIO(b'x'))
        with self.assertRaises(ValueError):
            output.write('app/extra', 1, io.BytesIO(b'y'))
        self.assertEqual(path.read_bytes(), b'text')

    def test_enforce_exclusive_create_and_member_size(self):
        (self.target / 'keep').write_bytes(b'original')
        with self.assertRaises(FileExistsError):
            self.output.write('keep', 1, io.BytesIO(b'x'))
        self.assertEqual((self.target / 'keep').read_bytes(), b'original')
        with self.assertRaisesRegex(ValueError, 'size mismatch'):
            self.output.write('short', 4, io.BytesIO(b'x'))
        with self.assertRaisesRegex(ValueError, 'size mismatch'):
            self.output.write('extra', 1, io.BytesIO(b'xx'))

    def item(self, path):
        return Input(path.name, digest(path), 'https://www.python.org/test/' + path.name, 'runtime')

    def test_verified_zip_only_selected_names_and_no_link_members(self):
        path = self.home / 'payload.zip'
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr('dir/', b'')
            z.writestr('dir/ok', b'example')
            z.writestr('../unselected', b'bad')
            link = zipfile.ZipInfo('link')
            link.external_attr = 0o120777 << 16
            z.writestr(link, b'file')
        item = self.item(path)
        self.output.archive(item, self.home, lambda n: n if n.endswith('/ok') else None)
        self.assertEqual((self.target / 'dir/ok').read_bytes(), b'example')
        self.assertFalse((self.home / 'unselected').exists())
        with self.assertRaisesRegex(ValueError, 'Unsupported ZIP'):
            self.output.archive(item, self.home, lambda n: n if n == 'link' else None)
        with self.assertRaisesRegex(ValueError, 'Unsafe archive'):
            self.output.archive(item, self.home, lambda n: 'safe' if n.startswith('..') else None)
        path.write_bytes(b'tampered')
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            self.output.archive(item, self.home, lambda n: n)

    def test_reject_tar_links_and_devices(self):
        path = self.home / 'payload.tar.gz'
        with tarfile.open(path, 'w:gz') as archive:
            member = tarfile.TarInfo('ok')
            member.size = 3
            archive.addfile(member, io.BytesIO(b'abc'))
            for i, kind in enumerate((tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE, tarfile.CHRTYPE)):
                other = tarfile.TarInfo(f'link{i}')
                other.type = kind
                other.linkname = '../outside'
                archive.addfile(other)
        item = self.item(path)
        self.output.archive(item, self.home, lambda n: n if n == 'ok' else None)
        self.assertEqual((self.target / 'ok').read_bytes(), b'abc')
        for i in range(4):
            with self.subTest(kind=i), self.assertRaisesRegex(ValueError, 'Unsupported tar'):
                self.output.archive(item, self.home, lambda n, index=i: n if n == f'link{index}' else None)

    def test_development_runtime_wheels_are_opt_in_references_only(self):
        files = manifest()
        references = {name for name, item in files.items() if item.role == 'reference'}
        self.assertEqual(
            references,
            {
                'pyside6_essentials-6.12.1-cp310-abi3-win_amd64.whl',
                'shiboken6-6.12.1-cp310-abi3-win_amd64.whl',
                'numpy-2.5.5-cp315-cp315-win_amd64.whl',
            },
        )
        self.assertFalse(
            any(item.role == 'runtime' and item.filename.endswith('.whl') for item in files.values())
        )
        for include in (False, True):
            with (
                self.subTest(include=include),
                patch.object(windows_fetch, 'fetch') as get,
                patch('builtins.print'),
            ):
                if include:
                    windows_fetch.prepare(self.home, references=True)
                else:
                    windows_fetch.prepare(self.home)
                actual = [call.args[0].filename for call in get.call_args_list]
                expected = set(files) if include else set(files) - references
                self.assertCountEqual(expected, actual)
                self.assertTrue(any(name.startswith('shiboken6_generator-') for name in actual))

    def test_checked_in_locks_agree_and_reject_unexpected_origins(self):
        files = manifest()
        self.assertEqual(files[stockfish_archive.ARCHIVE].sha256, stockfish_archive.ARCHIVE_SHA256)
        requirements = (ROOT / 'requirements.txt').read_text(encoding='utf-8')
        for item in files.values():
            if item.role in ('runtime', 'reference') and not item.filename.startswith('python-'):
                self.assertIn(item.sha256, requirements)
        entries = json.loads(LOCK.read_text(encoding='utf-8'))
        lock = self.home / 'inputs.json'
        lock.write_text(json.dumps(entries + entries[:1]), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            manifest(lock)
        for url in (
            'http://www.python.org/name',
            'https://files.pythonhosted.org@invalid.example/name',
            'https://www.python.org/name?value=1',
            'https://www.python.org/other',
        ):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, 'Invalid input'):
                Input('name', 'a' * 64, url, 'runtime')

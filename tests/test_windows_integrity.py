"""Only tiny local archives and in-memory synthetic notices are used here."""

import hashlib
import io
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.package_inputs import digest
from tools.windows_integrity import (
    INVENTORY,
    archive,
    inventory,
    parse_inventory,
    seal,
    verify_archive,
    verify_tree,
)
from tools.windows_notices import check_references, qt_notice, texts


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.home / 'Uygulama (ç) & test!'
        self.app = self.source / 'app'
        self.app.mkdir(parents=True)
        (self.app / 'asset').write_bytes(bytes(range(256)))
        (self.app / 'konum ş.pgn').write_bytes(b'1. e4 *\n')
        self.package = self.home / 'test.zip'

    def test_roundtrip_stable_bytes_order_names_and_new_destination(self):
        seal(self.source)
        archive(self.source, self.package)
        other = self.home / 'other.zip'
        for file in self.app.iterdir():
            file.touch()
        archive(self.source, other)
        self.assertEqual(digest(other), digest(self.package))
        self.assertEqual(verify_tree(self.source), verify_archive(self.package))
        self.assertEqual(len(verify_archive(self.package)), 3)
        with self.assertRaises(FileExistsError):
            archive(self.source, self.package)
        with self.assertRaises(ValueError):
            seal(self.source)

    def test_corruption_addition_deletion_and_rename(self):
        with self.assertRaisesRegex(ValueError, 'inventory'):
            verify_tree(self.source)
        seal(self.source)
        path = self.app / 'asset'
        path.write_bytes(b'wrong')
        with self.assertRaisesRegex(ValueError, 'verification'):
            verify_tree(self.source)
        path.write_bytes(bytes(range(256)))
        path.rename(self.app / 'elsewhere')
        with self.assertRaisesRegex(ValueError, 'missing'):
            verify_tree(self.source)
        path.write_bytes(bytes(range(256)))
        with self.assertRaisesRegex(ValueError, 'missing'):
            verify_tree(self.source)
        path.unlink()
        (self.app / 'elsewhere').unlink()
        with self.assertRaisesRegex(ValueError, 'missing'):
            verify_tree(self.source)

    def test_records_are_canonical_and_can_be_extracted_on_windows(self):
        for names in (
            ['one', 'ONE'],
            ['app/a', 'App/b'],
            ['File', 'file/nested'],
            ['a/b', 'a'],
            ['x/../a'],
            ['x:y'],
            ['/foo'],
            ['bad.'],
            ['aux'],
            [INVENTORY],
            [INVENTORY + '/x'],
        ):
            with self.subTest(names=names), self.assertRaises(ValueError):
                parse_inventory(inventory(dict.fromkeys(names, '0' * 64)))
        good = inventory({'ü': '1' * 64})
        for data in (
            b'',
            b'a' * 1_048_577,
            b'bad record',
            good + good,
            good.rstrip(),
            good.replace(b'\n', b'\r\n'),
        ):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                parse_inventory(data)

    def test_malicious_zip_members_and_missing_or_wrong_payload(self):
        entries = {'app/doc': hashlib.sha256(b'data').hexdigest()}
        for i, materials in enumerate(
            (
                {'app/doc': b'wrong'},
                {'app/extra': b'other'},
                {'app/doc': b'data', 'app/DOC': b'data'},
                {'../outside': b'traversal'},
                {'app/doc/': b''},
                {'app/doc': b'data', 'extra': b'unknown'},
                {},
            )
        ):
            target = self.home / f'case-{i}.zip'
            with zipfile.ZipFile(target, 'x') as package:
                package.writestr(INVENTORY, inventory(entries))
                for name, content in materials.items():
                    package.writestr(name, content)
            with self.subTest(i=i), self.assertRaises(ValueError):
                verify_archive(target)
        self.assertFalse((self.home / 'outside').exists())

    def test_zip_redirect_is_rejected_even_with_a_valid_hash(self):
        info = zipfile.ZipInfo('link')
        info.external_attr = 0o120777 << 16
        with zipfile.ZipFile(self.package, 'x') as package:
            package.writestr(INVENTORY, inventory({'link': hashlib.sha256(b'other').hexdigest()}))
            package.writestr(info, b'other')
        with self.assertRaisesRegex(ValueError, 'Unexpected'):
            verify_archive(self.package)


class NoticeTests(unittest.TestCase):
    def read(self, name, content, kind=tarfile.REGTYPE):
        buffer = io.BytesIO()
        with tarfile.open(mode='w', fileobj=buffer) as tar:
            entry = tarfile.TarInfo('vendor/' + name)
            entry.type = kind
            entry.size = len(content)
            tar.addfile(entry, io.BytesIO(content))
        buffer.seek(0)
        with tarfile.open(fileobj=buffer, mode='r|') as tar:
            return texts(tar, lambda path: True)

    def test_extract_notices_as_text_only(self):
        self.assertEqual(self.read('LICENSE', b'notice\r\n'), {'LICENSE': 'notice\n'})
        for name, content, kind in (
            ('LICENSE', b'text\0', tarfile.REGTYPE),
            ('../escape', b'bad', tarfile.REGTYPE),
            ('redirect', b'', tarfile.SYMTYPE),
            ('too-large', b'x' * 2_097_153, tarfile.REGTYPE),
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.read(name, content, kind)

    def test_qt_attribution_fails_if_text_is_absent(self):
        docs = {
            'LICENSES/GPL-3.0-only.txt': 'gpl',
            'LICENSES/LGPL-3.0-only.txt': 'lgpl',
            'src/gui/qt_attribution.json': '[{"LicenseFile": "../3rdparty/LICENSE"}]',
        }
        with self.assertRaisesRegex(ValueError, 'Missing Qt'):
            check_references(docs)
        docs['src/3rdparty/LICENSE'] = 'license'
        check_references(docs)
        self.assertTrue(all(map(qt_notice, docs)))
        self.assertFalse(qt_notice('tests/qt_attribution.json'))
        self.assertFalse(qt_notice('src/3rdparty/codec.c'))

    def test_pyside_requires_upstream_license_references(self):
        files = {
            'LICENSES/GPL-3.0-only.txt': 'gpl',
            'LICENSES/LGPL-3.0-only.txt': 'lgpl',
            'sources/pyside6/COPYING': 'historical text',
            'sources/pyside6/PySide6/licensecomment.txt': 'upstream terms',
        }
        self.assertTrue(all(map(qt_notice, files)))
        check_references(files, pyside=True)
        for name in files:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'Missing Qt'):
                check_references(files | {name: '  '}, pyside=True)

    def test_embedded_notices_are_exact_and_do_not_copy_implementation_code(self):
        from tools.windows_notices import QT_EMBEDDED, embedded_texts, libf2c_notice

        sample = 'Copyright\nTerms\n'
        selection = {'src.c': (2, 3, hashlib.sha256(sample.encode()).hexdigest())}
        source = {'src.c': 'before\n' + sample + 'after\n'}
        self.assertEqual(embedded_texts(source, selection), {'src.c (lines 2-3)': sample})
        for broken in ({}, {'src.c': sample}, {'src.c': 'before\nCopyright\nchanged\nafter'}):
            with self.assertRaisesRegex(ValueError, 'embedded notice'):
                embedded_texts(broken, selection)
        self.assertTrue(all(map(qt_notice, QT_EMBEDDED)))
        notice = libf2c_notice()
        self.assertIn('AT&T, Lucent Technologies and Bellcore', notice)
        self.assertEqual(
            hashlib.sha256(notice.encode()).hexdigest(),
            '44561c447e91203ddc747beeca5cc2794d95ee982c17c578670e4f0408bc3904',
        )

    def test_numpy_notices_match_the_sdist_declarations(self):
        from tools.windows_notices import numpy_licenses

        names = [
            'LICENSE.txt',
            'numpy/linalg/lapack_lite/LICENSE.txt',
            'numpy/fft/pocketfft/LICENSE.md',
            'numpy/_core/src/highway/LICENSE',
            'numpy/random/LICENSE.md',
            *(f'numpy/lib{i}/LICENSE' for i in range(12)),
        ]
        docs = {name: 'notice' for name in names}
        headers = ''.join(f'License-File: {name}\n' for name in names)
        self.assertEqual(numpy_licenses(docs | {'PKG-INFO': headers}), docs)
        for changed in (
            docs | {'PKG-INFO': headers, names[1]: ''},
            docs | {'PKG-INFO': headers + 'License-File: LICENSE.txt\n'},
            docs | {'PKG-INFO': headers.replace('lib4/', 'missing/')},
            docs | {'PKG-INFO': headers.replace('lib4/', '../')},
        ):
            with self.assertRaises(ValueError):
                numpy_licenses(changed)

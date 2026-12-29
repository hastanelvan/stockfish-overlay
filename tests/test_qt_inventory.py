"""Synthetic vendor inventories and signing logs. No external tools or binary loading."""

import hashlib
import io
import tarfile
import unittest

from tools.qt_inventory import check_exceptions, compare_sources, signed_hash


class QtInventoryTests(unittest.TestCase):
    def test_timestamps_do_not_supply_the_signer(self):
        value = b'3A' * 32
        prefix = b'Hash of file (sha256): ' + value + b'\r\nIssued to: Root\r\n'
        publisher = b'    Issued to: The QT Company Oy\r\n'
        other = b'    Issued to: Fixture\r\n'
        timestamp = b'The signature is timestamped\r\n'
        self.assertEqual(signed_hash(prefix + publisher + timestamp + other), value.lower().decode())
        for log in (
            prefix + other + timestamp + publisher,
            prefix + publisher + other,
            prefix + prefix + publisher,
            publisher,
            prefix + timestamp,
        ):
            with self.subTest(log=log), self.assertRaises(ValueError):
                signed_hash(log)

    @staticmethod
    def compare(entries, content):
        text = ''.join(
            f'FileName: ./{name}\r\nSPDXID: SPDXRef-file-{i}\r\nFileChecksum: SHA1: '
            f'{hashlib.sha1(data).hexdigest()}\r\n'
            for i, (name, data) in enumerate(entries)
        )
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode='w') as archive:
            for path, data in content.items():
                record = tarfile.TarInfo('fixture/' + path)
                record.size = len(data)
                archive.addfile(record, io.BytesIO(data))
        buffer.seek(0)
        with tarfile.open(fileobj=buffer, mode='r|') as archive:
            return compare_sources(text, archive)

    def test_explicitly_reported_metadata_and_line_endings(self):
        entries = [('.tag', b'old'), (r'src\core.cpp', b'return;\r\n'), ('asset', b'\0'), ('.gitignore', b'')]
        content = {
            '.tag': b'1' * 40 + b'\n',
            'src/core.cpp': b'return;\n',
            'asset': b'\0',
            'LICENSES/BSD.txt': b'License',
            'empty': b'',
        }
        result = self.compare(entries, content)
        self.assertEqual((result['exact'], result['crlf']), (1, 1))
        self.assertEqual(result['extra'], {'empty': 1, 'notices': 1})
        self.assertEqual(result['changed'], ['.tag'])
        self.assertEqual(result['absent'], ['.gitignore'])
        check_exceptions('qtsvg', result)
        with self.assertRaises(ValueError):
            check_exceptions('qtimageformats', result)
        for edits in ({'src/core.cpp': b'different\n'}, {'extra.cpp': b'int main();\n'}, {'.tag': b'tag'}):
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                check_exceptions('qtsvg', self.compare(entries, content | edits))
        with self.assertRaises(ValueError):
            check_exceptions('qtsvg', self.compare(entries + [('required.c', b'code')], content))

    def test_duplicate_windows_separators_are_not_independent_paths(self):
        with self.assertRaises(ValueError):
            self.compare([('source/c', b'ok'), (r'source\c', b'ok')], {'source/c': b'ok'})

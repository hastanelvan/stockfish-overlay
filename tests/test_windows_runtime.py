"""Build-time policy checks without downloading or running a package."""

import json
import struct
import tempfile
import unittest
from pathlib import Path

from release_info import ENGINE_DIGEST, VERSION
from tools import stockfish_archive
from tools.package_inputs import ROOT, Destination, digest, manifest
from tools.windows_launcher import ICON_SIZES, icon_bytes, version_header
from tools.windows_runtime import (
    MODULES,
    PTH,
    QT,
    SITE,
    member,
    text_file,
    vision,
)
from tools.windows_sources import REQUIRED, selection
from tools.windows_vision import SOURCE


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.inputs = manifest()
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def item(self, prefix):
        return next(item for item in self.inputs.values() if item.filename.startswith(prefix))

    def test_runtime_is_a_closed_selection(self):
        self.assertEqual(ENGINE_DIGEST, stockfish_archive.ENGINE_SHA256)
        self.assertEqual(self.item('python-3').role, 'runtime')
        self.assertNotIn('import site', PTH)
        self.assertEqual(PTH.splitlines(), ['python315.zip', '.', r'Lib\site-packages', r'..\app'])
        for name in MODULES:
            self.assertTrue((ROOT / (name + '.py')).is_file())
        self.assertNotIn('install', MODULES)
        self.assertTrue(all('tests/' not in path for path in QT))
        for prefix, original, expected in (
            ('python-', 'pythonw.exe', 'runtime/pythonw.exe'),
            ('python-', 'python315._pth', None),
            ('python-', 'Scripts/pip.exe', None),
            ('pyside6_', 'PySide6/Qt6Core.dll', SITE + 'PySide6/Qt6Core.dll'),
            ('pyside6_', 'PySide6/Qt6Network.dll', None),
            ('pyside6_', 'PySide6/plugins/platforms/evil.dll', None),
            ('shiboken6-', 'shiboken6/shiboken6.abi3.dll', SITE + 'shiboken6/shiboken6.abi3.dll'),
            ('shiboken6-', 'shiboken6/msvcp140.dll', None),
            ('numpy-', 'numpy/core/tests/test_a.py', None),
            ('numpy-', 'numpy/f2py/main.py', None),
            ('numpy-', 'numpy/core/logic.py', SITE + 'numpy/core/logic.py'),
            ('numpy-', 'numpy.libs/BLAS.dll', SITE + 'numpy.libs/BLAS.dll'),
            ('numpy-', 'numpy.libs/BLAS.cmd', None),
            ('chess-', 'chess-1.11.2/chess/engine.py', SITE + 'chess/engine.py'),
            ('chess-', 'chess-1.11.2/examples/main.py', None),
        ):
            with self.subTest(original=original):
                self.assertEqual(member(original, self.item(prefix)), expected)

    def test_native_icon_directory_and_versions(self):
        data = icon_bytes(ROOT / 'assets/overlay.svg')
        self.assertEqual(struct.unpack_from('<HHH', data), (0, 1, len(ICON_SIZES)))
        end = 6 + 16 * len(ICON_SIZES)
        for index, size in enumerate(ICON_SIZES):
            w, h, _, _, planes, bits, length, offset = struct.unpack_from('<BBBBHHII', data, 6 + 16 * index)
            self.assertEqual((w or 256, h or 256, planes, bits), (size, size, 1, 32))
            self.assertEqual(offset, end)
            self.assertEqual(data[offset : offset + 8], b'\x89PNG\r\n\x1a\n')
            self.assertEqual(struct.unpack_from('>II', data, offset + 16), (size, size))
            end += length
        self.assertEqual(len(data), end)
        self.assertIn(VERSION, version_header(VERSION))
        for invalid in ('1.0.0', '1.0.0-rc.65536', '1.0.0-rc.1\n', '1.0.0-rc.01"'):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                version_header(invalid)

    def test_build_only_copies_the_declared_vision_binary(self):
        source = self.home / 'build/lib/python3/cv2.cp315-win_amd64.pyd'
        source.parent.mkdir(parents=True)
        source.write_bytes(b'fake data for copy tests')
        record = {
            'file': source.relative_to(self.home).as_posix(),
            'input': self.inputs[SOURCE + '.tar.gz'].sha256,
            'sha256': digest(source),
            'size': source.stat().st_size,
        }

        def copy(label, **updates):
            (self.home / 'opencv.json').write_text(json.dumps(record | updates), encoding='utf-8')
            output = Destination(self.home / label)
            vision(output, self.home)
            return output.base / SITE / 'cv2.pyd'

        self.assertEqual(copy('ok').read_bytes(), source.read_bytes())
        for label, inputs in (
            ('changed', {'sha256': '0' * 64}),
            ('wrong-input', {'input': '0' * 64}),
            ('escape', {'file': '../cv2.pyd'}),
            ('another', {'file': 'build/other.pyd'}),
        ):
            with self.subTest(label=label), self.assertRaises(ValueError):
                copy(label, **inputs)

    def test_sources_exclude_unrelated_build_data(self):
        files = selection(list(REQUIRED) + ['.gitignore', 'AGENTS.md'])
        self.assertEqual(set(files), REQUIRED)
        with self.assertRaisesRegex(ValueError, 'Missing'):
            selection(REQUIRED - {'tools/package_inputs.py'})
        for unsafe in ('other/release.py', 'app.env', 'engine.exe', '../private.txt', 'debug.log', 'settings.json'):
            with self.subTest(file=unsafe), self.assertRaises(ValueError):
                selection([*REQUIRED, unsafe])
        destination = Destination(self.home / 'notices')
        self.assertEqual(text_file(destination, 'docs/Özet.txt', 'İnceleme').read_bytes(), 'İnceleme'.encode())

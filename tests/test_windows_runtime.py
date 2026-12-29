"""Build-time policy checks without downloading or running a package."""

import hashlib
import json
import struct
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from release_info import ENGINE_DIGEST, VERSION
from tools import stockfish_archive, windows_bundle, windows_runtime, windows_sources
from tools.package_inputs import ROOT, Destination, digest, manifest
from tools.windows_launcher import ICON_SIZES, icon_bytes, version_header
from tools.windows_runtime import (
    MODULES,
    PTH,
    QT,
    SHIBOKEN,
    SITE,
    member,
    native,
    text_file,
    vision,
)
from tools.windows_sources import REQUIRED, selection
from tools.windows_vision import KIT, NUMPY_HEADERS, SOURCE


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.inputs = manifest()
        # Hosted Windows runners can expose TEMP through an 8.3 alias.
        # Give the build the canonical root its receipt policy requires.
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve(strict=True)

    def item(self, prefix):
        return next(item for item in self.inputs.values() if item.filename.startswith(prefix))

    def test_source_selection_resists_role_changes_and_missing_entries(self):
        reviewed = {item.filename for item in windows_sources.source_inputs()}
        self.assertEqual(len(reviewed), 20)
        for name in sorted(reviewed):
            for action in ('reclassified', 'removed', 'replaced'):
                with self.subTest(name=name, action=action):
                    changed = self.inputs.copy()
                    if action == 'reclassified':
                        changed[name] = replace(changed[name], role='build')
                    elif action == 'removed':
                        del changed[name]
                    else:
                        changed[name] = replace(changed[name], sha256='0' * 64)
                    with (
                        patch.object(windows_sources, 'manifest', return_value=changed),
                        self.assertRaisesRegex(ValueError, 'upstream'),
                    ):
                        windows_sources.source_inputs()

    def test_app_and_revision_mismatches_stop_before_launch(self):
        # No interpreter or installer may be started by this simulation.
        revision = '3' * 40
        commit = (revision, sorted(windows_sources.REQUIRED))
        originals = {
            dest: hashlib.sha256(windows_sources.source_bytes(ROOT / rel)).hexdigest()
            for dest, rel in windows_runtime.PROJECT_FILES.items()
        }
        originals['REVISION'] = hashlib.sha256((revision + '\n').encode()).hexdigest()
        self.enterContext(
            patch.object(windows_bundle, 'sys', SimpleNamespace(platform='win32', version_info=(3, 15)))
        )
        self.enterContext(patch.object(windows_bundle, 'manifest', return_value={}))
        self.enterContext(patch.object(windows_bundle, 'build'))
        self.enterContext(patch.object(windows_bundle, 'inspect'))
        first = self.enterContext(
            patch.object(windows_bundle, 'diagnostic', side_effect=AssertionError('unexpected launch'))
        )
        work = self.home
        for key in (
            'app/desktop_start.py',
            'app/study.py',
            'licenses/input-lock.json',
            'REVISION',
            'tree',
            'checkout',
        ):
            staged = originals if key in ('tree', 'checkout') else originals | {key: '0' * 64}
            later = commit if key != 'checkout' else ('4' * 40, commit[1])
            disk = staged if key != 'tree' else originals | {'app/desktop_start.py': '1' * 64}
            with (
                self.subTest(key=key),
                patch.object(windows_bundle, 'snapshot', side_effect=[commit, later]),
                patch.object(windows_bundle, 'stage', return_value=staged),
                patch.object(windows_bundle, 'verify_tree', return_value=disk),
            ):
                with self.assertRaisesRegex(ValueError, 'before diagnostics'):
                    windows_bundle.bundle(work, work, work, work, work / key.replace('/', '-'))
                first.assert_not_called()

    def test_launcher_version_requires_a_reviewed_runtime(self):
        self.assertEqual(windows_runtime.RUNTIME_VERSION, VERSION)
        files = dict.fromkeys(windows_runtime.PROJECT_FILES, '0' * 64)
        files.update({f'licenses/native/{name}.json': sha for name, sha in windows_runtime.NATIVE.items()})
        files[windows_runtime.EXE] = '1' * 64
        with patch.object(windows_runtime, 'RUNTIME_SHA256', windows_runtime.runtime_fingerprint(files)):
            windows_runtime.check_runtime(files)
            with self.assertRaisesRegex(ValueError, 'runtime differs'):
                windows_runtime.check_runtime(files | {windows_runtime.EXE: '2' * 64})
            with patch.object(windows_runtime, 'RUNTIME_VERSION', '0.0.0-rc.0'):
                with self.assertRaisesRegex(ValueError, 'launcher version'):
                    windows_runtime.check_runtime(files)

    def test_runtime_is_a_closed_selection(self):
        self.assertEqual(ENGINE_DIGEST, stockfish_archive.ENGINE_SHA256)
        self.assertEqual(self.item('python-3').role, 'runtime')
        self.assertNotIn('import site', PTH)
        self.assertEqual(PTH.splitlines(), ['python315.zip', '.', r'Lib\site-packages', r'..\app'])
        for name in MODULES:
            self.assertTrue((ROOT / (name + '.py')).is_file())
        self.assertTrue({'practice_overlay', 'practice_startup'} <= set(MODULES))
        self.assertEqual(windows_runtime.PROJECT_FILES['app/assets/check.svg'], 'assets/check.svg')
        self.assertTrue({'windows/portable.c', 'tools/windows_standalone.py'} <= set(REQUIRED))
        self.assertNotIn('install', MODULES)
        self.assertTrue(all('tests/' not in path for path in QT))
        for prefix, original, expected in (
            ('python-', 'pythonw.exe', 'runtime/pythonw.exe'),
            ('python-', 'python315._pth', None),
            ('python-', 'Scripts/pip.exe', None),
            ('python-', '_ssl.pyd', None),
            ('python-', '_hashlib.pyd', None),
            ('python-', 'libssl-3.dll', None),
            ('python-', 'libcrypto-3.dll', None),
            ('python-', '_bz2.pyd', None),
            ('python-', '_lzma.pyd', None),
            ('python-', '_zstd.pyd', None),
            ('python-', '_socket.pyd', 'runtime/_socket.pyd'),
            # Reference wheels must never replace a reviewed source build.
            ('pyside6_', 'PySide6/Qt6Core.dll', None),
            ('pyside6_', 'PySide6/Qt6Network.dll', None),
            ('pyside6_', 'PySide6/plugins/platforms/evil.dll', None),
            ('shiboken6-', 'shiboken6/shiboken6.abi3.dll', None),
            ('shiboken6-', 'shiboken6/msvcp140.dll', None),
            ('numpy-', 'numpy/core/tests/test_a.py', None),
            ('numpy-', 'numpy/f2py/main.py', None),
            ('numpy-', 'numpy/core/logic.py', None),
            ('numpy-', 'numpy.libs/BLAS.dll', None),
            ('numpy-', 'numpy.libs/BLAS.cmd', None),
            ('chess-', 'chess-1.11.2/chess/engine.py', SITE + 'chess/engine.py'),
            ('chess-', 'chess-1.11.2/examples/main.py', None),
        ):
            with self.subTest(original=original):
                self.assertEqual(member(original, self.item(prefix)), expected)

    def sample_qt(self):
        work = self.home / 'native'
        item = self.item('qtbase-')
        files = {}
        for name in sorted(QT | SHIBOKEN):
            file = work / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(name.encode())
            files[name] = dict(file=name, size=file.stat().st_size, sha256=digest(file))
        receipt = work / 'qt.json'
        data = dict(component='qt', inputs={item.filename: item.sha256}, files=files)
        receipt.write_text(json.dumps(data), encoding='utf-8')
        return work, receipt, data

    def test_only_reviewed_qt_files_and_receipt_are_copied(self):
        work, receipt, data = self.sample_qt()
        (work / 'foreign.dll').write_bytes(b'not selected')
        with self.assertRaisesRegex(ValueError, 'Unreviewed'):
            native(Destination(self.home / 'untrusted'), work, 'qt')
        with patch.dict(windows_runtime.NATIVE, qt=digest(receipt)):
            output = Destination(self.home / 'runtime')
            native(output, work, 'qt')
            self.assertEqual(len(output.entries), 27)
            self.assertEqual((output.base / 'licenses/native/qt.json').read_bytes(), receipt.read_bytes())
            for name, row in data['files'].items():
                self.assertEqual(digest(output.base / SITE / name), row['sha256'])
            target = work / 'PySide6/Qt6Core.dll'
            target.write_bytes(b'x' * target.stat().st_size)
            with self.assertRaisesRegex(ValueError, 'Copy verification'):
                native(Destination(self.home / 'changed'), work, 'qt')
            with receipt.open('ab') as handle:
                handle.write(b'\n')
            with self.assertRaisesRegex(ValueError, 'Unreviewed'):
                native(Destination(self.home / 'changed-json'), work, 'qt')

    def test_native_receipt_semantics_are_validated_even_with_a_matching_hash(self):
        work, receipt, data = self.sample_qt()
        name = 'PySide6/Qt6Core.dll'
        files = data['files']
        row = files[name]
        for label, change, reason in (
            ('component', {'component': 'numpy'}, 'lock'),
            ('bad-input', {'inputs': {self.item('qtbase-').filename: '0' * 64}}, 'lock'),
            ('absent-input', {'inputs': {}}, 'lock'),
            ('extra', {'files': files | {'other.dll': row}}, 'contents'),
            ('missing', {'files': {k: v for k, v in files.items() if k != name}}, 'contents'),
            ('escape', {'files': files | {name: row | {'file': '../private.dll'}}}, 'Unsafe'),
            ('size', {'files': files | {name: row | {'size': 0}}}, 'Invalid compiled'),
        ):
            receipt.write_text(json.dumps(data | change), encoding='utf-8')
            with (
                self.subTest(label=label),
                patch.dict(windows_runtime.NATIVE, qt=digest(receipt)),
                self.assertRaisesRegex(ValueError, reason),
            ):
                native(Destination(self.home / label), work, 'qt')
        with self.assertRaisesRegex(ValueError, 'absolute'):
            native(Destination(self.home / 'relative'), Path('native'), 'qt')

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
        final = version_header('1.0.0', standalone=True)
        self.assertIn('#define RELEASE_VERSION 1,0,0,0\n', final)
        self.assertIn('#define RELEASE_FLAGS 0\n', final)
        self.assertIn('Stockfish-Overlay-1.0.0-windows-x64.exe', final)
        self.assertIn('Stockfish Overlay.exe', version_header('1.0.0'))
        rc = version_header('1.0.0-rc.9')
        self.assertIn('#define RELEASE_VERSION 1,0,0,9\n', rc)
        self.assertIn('#define RELEASE_FLAGS VS_FF_PRERELEASE\n', rc)
        invalid_versions = (
            '1.0', '1.00.0', '65536.0.0', '1.0.0-rc.0', '1.0.0-rc.65536', '1.0.0-rc.1\n', '1.0.0-rc.01"',
        )
        for invalid in invalid_versions:
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                version_header(invalid)

    def test_build_only_copies_the_declared_vision_binary(self):
        source = self.home / 'build/lib/python3/cv2.cp315-win_amd64.pyd'
        source.parent.mkdir(parents=True)
        source.write_bytes(b'fake data for copy tests')
        record = {
            'file': source.relative_to(self.home).as_posix(),
            'input': self.inputs[SOURCE + '.tar.gz'].sha256,
            'cmake': self.inputs[KIT + '.zip'].sha256,
            'numpy_headers': NUMPY_HEADERS,
            'sha256': digest(source),
            'size': source.stat().st_size,
        }

        def copy(label, **updates):
            (self.home / 'opencv.json').write_text(json.dumps(record | updates), encoding='utf-8')
            output = Destination(self.home / label)
            vision(output, self.home)
            return output.base / SITE / 'cv2.pyd'

        self.assertEqual(copy('ok').read_bytes(), source.read_bytes())
        self.assertEqual(json.loads((self.home / 'ok/licenses/native/opencv.json').read_bytes()), record)
        for label, inputs in (
            ('changed', {'sha256': '0' * 64}),
            ('wrong-input', {'input': '0' * 64}),
            ('wrong-kit', {'cmake': '0' * 64}),
            ('wrong-headers', {'numpy_headers': '0' * 64}),
            ('foreign', {'unreviewed': 'extra'}),
            ('size', {'size': float(source.stat().st_size)}),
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
        for unsafe in (
            'other/release.py',
            'app.env',
            'engine.exe',
            '../private.txt',
            'debug.log',
            'settings.json',
        ):
            with self.subTest(file=unsafe), self.assertRaises(ValueError):
                selection([*REQUIRED, unsafe])
        destination = Destination(self.home / 'notices')
        self.assertEqual(text_file(destination, 'docs/Özet.txt', 'İnceleme').read_bytes(), 'İnceleme'.encode())

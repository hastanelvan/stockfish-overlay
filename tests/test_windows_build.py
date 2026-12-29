"""Pin the identity of local builds and reject unsafe or misleading native receipts."""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from unittest.mock import patch

from tools import windows_build as native
from tools import windows_numpy as np_build
from tools import windows_qt as qt
from tools import windows_vision as cv
from tools.package_inputs import digest, manifest
from tools.windows_runtime import QT, SHIBOKEN


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.lock = MappingProxyType(manifest())
        self.build = SimpleNamespace(work=self.root, inputs=self.lock)
        tool = self.root / 'nb/ninja.exe'
        tool.parent.mkdir()
        tool.write_bytes(b'synthetic compiler. never executed')
        self.enterContext(patch.object(native, 'NINJA_SHA256', digest(tool)))
        self.file = self.root / 'source.py'
        self.file.write_bytes(b'pass\n')

    def record(self):
        return native.record(self.build, 'numpy', {'numpy/test.py': self.file}, np_build.INPUTS, {})

    def test_changed_input_during_build_cannot_relabel_output(self):
        key = np_build.NUMPY
        for changed in (replace(self.lock[key], sha256='a' * 64), replace(self.lock[key], role='build'), None):
            lock = dict(self.lock)
            if changed is None:
                del lock[key]
            else:
                lock[key] = changed
            with self.subTest(change=changed), patch.object(native, 'manifest', return_value=lock):
                with self.assertRaisesRegex(ValueError, 'inputs changed'):
                    self.record()
                self.assertFalse((self.root / 'numpy.json').exists())
        result = json.loads(self.record().read_bytes())
        self.assertEqual(result['inputs'], {k: self.lock[k].sha256 for k in np_build.INPUTS})
        self.assertEqual(result['files']['numpy/test.py']['sha256'], digest(self.file))
        with self.assertRaises(FileExistsError):
            self.record()

    def header_fixture(self):
        include = self.root / 'include'
        header = include / 'numpy/arrayobject.h'
        header.parent.mkdir(parents=True)
        header.write_bytes(b'fixture header')
        expected = cv.inventory({'numpy/arrayobject.h': digest(header)})
        self.enterContext(patch.object(cv, 'NUMPY_HEADERS', hashlib.sha256(expected).hexdigest()))
        return include

    def test_header_inventory_rejects_changes_additions_and_removals(self):
        include = self.header_fixture()
        self.assertEqual(cv.numpy_headers(include), cv.NUMPY_HEADERS)
        extra = include / 'other.h'
        extra.write_bytes(b'additional header')
        with self.assertRaisesRegex(ValueError, 'headers'):
            cv.numpy_headers(include)
        extra.unlink()
        original = include / 'numpy/arrayobject.h'
        original.write_bytes(b'changed header')
        with self.assertRaisesRegex(ValueError, 'headers'):
            cv.numpy_headers(include)
        original.unlink()
        with self.assertRaisesRegex(ValueError, 'headers'):
            cv.numpy_headers(include)

    def test_opencv_receipt_binds_all_verified_inputs_before_and_after_compilation(self):
        include = self.header_fixture()
        src, kit = cv.SOURCE + '.tar.gz', cv.KIT + '.zip'
        prepared = cv.Prepared(self.root, self.lock[src], self.lock[kit])
        binary = self.root / 'build/cv2.pyd'
        binary.parent.mkdir()
        binary.write_bytes(b'not executable')
        receipt = self.root / 'opencv.json'
        for key in (src, kit):
            changed = dict(self.lock)
            changed[key] = replace(self.lock[key], sha256='0' * 64)
            with self.subTest(key=key), patch.object(cv, 'manifest', return_value=changed):
                with self.assertRaisesRegex(ValueError, 'inputs changed'):
                    prepared.check_lock()
                with self.assertRaisesRegex(ValueError, 'inputs changed'):
                    prepared.record(binary, include)
                self.assertFalse(receipt.exists())
        with self.assertRaisesRegex(ValueError, 'output'):
            prepared.record(self.file, include)
        with patch.object(cv, 'NUMPY_HEADERS', '0' * 64), self.assertRaisesRegex(ValueError, 'headers'):
            prepared.record(binary, include)
        self.assertFalse(receipt.exists())
        with patch('builtins.print'):
            prepared.record(binary, include)
        data = json.loads(receipt.read_bytes())
        self.assertEqual(data['input'], self.lock[src].sha256)
        self.assertEqual(data['cmake'], self.lock[kit].sha256)
        self.assertEqual(data['numpy_headers'], cv.NUMPY_HEADERS)
        self.assertEqual(data['sha256'], digest(binary))
        with self.assertRaises(FileExistsError):
            prepared.record(binary, include)

    def test_opencv_steps_are_bounded_and_keep_failure_evidence(self):
        command = [self.root / 'kit/bin/cmake.exe', '--build', self.root / 'build']
        for step, deadline in (('configure', 600), ('compile', 7200)):

            def interrupted(argv, deadline=deadline, **settings):
                self.assertEqual(argv, list(map(str, command)))
                self.assertEqual(settings['timeout'], deadline)
                self.assertEqual(
                    settings['creationflags'],
                    subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS,
                )
                settings['stdout'].write(b'compile diagnostic')
                raise subprocess.TimeoutExpired(argv, deadline)

            with patch.object(cv.windows_job, 'run', side_effect=interrupted):
                with self.assertRaises(subprocess.TimeoutExpired):
                    cv.compile_step(self.root, {'PATH': 'private'}, step, command)
                self.assertEqual((self.root / (step + '.log')).read_bytes(), b'compile diagnostic')
                self.assertFalse((self.root / 'opencv.json').exists())

    def test_opencv_probes_cannot_default_to_debug_configuration(self):
        kit, source = cv.KIT + '.zip', cv.SOURCE + '.tar.gz'
        prepared = cv.Prepared(self.root, self.lock[source], self.lock[kit])
        src = self.root / 'src'
        src.mkdir()
        (src / 'CMakeLists.txt').write_bytes(b'')
        # Inspect the command without running CMake or depending on a
        # particular test interpreter or installed compiler.
        python = SimpleNamespace(
            platform='win32',
            version_info=(3, 15),
            executable=self.root / 'python.exe',
            base_prefix=self.root,
            prefix=self.root,
        )
        include = self.header_fixture()
        numpy = SimpleNamespace(__version__='2.5.5', get_include=lambda: include)
        self.enterContext(patch.dict(cv.sys.modules, {'numpy': numpy}))
        self.enterContext(patch.object(cv, 'sys', python))
        self.enterContext(patch.object(cv, 'short_path', side_effect=lambda x: x))
        self.enterContext(patch.object(cv, 'environment', return_value={}))
        with patch.object(cv, 'compile_step', side_effect=RuntimeError('stopped before configure')) as step:
            with self.assertRaisesRegex(RuntimeError, 'stopped before configure'):
                cv.build(prepared)
        step.assert_called_once()
        self.assertEqual(step.call_args.args[2], 'configure')
        command = step.call_args.args[3]
        self.assertIn('-DCMAKE_BUILD_TYPE=Release', command)
        self.assertIn('-DCMAKE_TRY_COMPILE_CONFIGURATION=Release', command)

    def test_private_paths_and_unexpected_images_fail_before_sealing(self):
        self.file.write_text(f'# {self.root.as_posix()}\n', encoding='utf8')
        with self.assertRaisesRegex(ValueError, 'Private path'):
            self.record()
        self.file = self.root / 'core.pyd'
        self.file.write_bytes(b'MZ')
        with self.assertRaisesRegex(ValueError, 'image'):
            self.record()
        header = bytearray(256)
        header[:2] = b'MZ'
        header[60] = 64
        header[64:70] = b'PE\0\0\x64\x86'
        header[88:90] = b'\x0b\x02'
        header[158:160] = b'\x60\x00'
        self.file.write_bytes(header)
        with self.assertRaisesRegex(ValueError, 'protection'):
            self.record()
        self.assertFalse((self.root / 'numpy.json').exists())

    def test_qt_selected_from_exact_build_locations(self):
        files = qt.select(self.root)
        self.assertEqual(len(files), 26)
        self.assertEqual(set(files), QT | SHIBOKEN)
        self.assertEqual(files['PySide6/Qt6Core.dll'], self.root / 'qt/bin/Qt6Core.dll')
        self.assertEqual(files['shiboken6/Shiboken.pyd'], self.root / 'sdk/site/shiboken6/Shiboken.pyd')
        self.assertEqual(files['shiboken6/shiboken6.abi3.dll'], self.root / 'sdk/bin/shiboken6.abi3.dll')
        self.assertNotIn('PySide6/Qt6Network.dll', files)
        self.assertFalse(any('shiboken6_generator' in path.parts for path in files.values()))


class NumpyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def test_only_source_codegen_and_runtime_members(self):
        self.assertEqual(np_build.num_source('numpy-2.5.5/meson.build'), 'meson.build')
        self.assertEqual(np_build.cy_source('cython-3.3.2/cython.py'), 'cython.py')
        self.assertIsNone(np_build.cy_source('cython-3.3.2/bin/cython.bat'))
        self.assertIsNone(np_build.cy_source('cython-3.3.2/Cython/Tests/input.pyx'))
        for path in ('bin/other.py', 'numpy/fake.dll', 'numpy/start.pth', 'numpy/run.cmd'):
            self.assertIsNone(np_build.num_source('numpy-2.5.5/' + path))
        for path in ('_core/_multiarray_umath.cp315-win_amd64.pyd', '__init__.py'):
            self.assertTrue(np_build.runtime_module(path))
        for path in (
            'tests/run.py',
            'core/tests/setup.py',
            'f2py/main.py',
            'random/enable.pth',
            'local.dll',
            '_umath_tests.cp315-win_amd64.pyd',
        ):
            self.assertFalse(np_build.runtime_module(path))

    def test_lapack_checks_configuration_and_link_plan(self):
        cfg = '"blas": {"name": "none", "found": False, }, "lapack": {"name": "none", "found": False, }'
        plan = 'numpy/linalg/lapack_lite.cp315-win_amd64.pyd'
        np_build.assert_internal_linalg(cfg, plan)
        for data, targets in (
            (cfg.replace('none', 'openblas'), plan),
            (cfg.replace('False', 'True'), plan),
            (cfg, 'foo'),
            (cfg, plan + ' openblas64_.lib'),
            (cfg, plan + ' MKL_RT.dll'),
        ):
            with self.subTest(plan=targets), self.assertRaises(ValueError):
                np_build.assert_internal_linalg(data, targets)

    def test_prefix_validation_checks_normalized_and_templated_forms(self):
        folder = self.root / 'b/meson-info'
        folder.mkdir(parents=True)
        output = folder / 'intro-installed.json'
        stage = self.root / 'stage/Lib/site-packages/numpy'
        output.write_text(json.dumps({'key': str(stage / '__init__.py')}))
        plan = folder / 'intro-install_plan.json'
        group = {'python': {}, 'configure': {}, 'targets': {}, 'install_subdirs': {}}
        entry = {'destination': '{py_platlib}/numpy/core', 'tag': 'runtime'}
        group['targets']['core'] = entry
        plan.write_text(json.dumps(group))
        self.assertEqual(np_build.check_install(self.root), 1)
        output.write_text(json.dumps({'key': str(self.root / 'other/module')}))
        with self.assertRaisesRegex(ValueError, 'outside'):
            np_build.check_install(self.root)
        output.write_text(json.dumps({'key': str(stage / '__init__.py')}))
        for path in ('{py_platlib}/numpy/../other', '{py_platlib}/numpy/C:/else', '//network/share'):
            entry['destination'] = path
            plan.write_text(json.dumps(group))
            with self.assertRaisesRegex(ValueError, 'instruction'):
                np_build.check_install(self.root)

    def test_reproducible_paths_only_in_recognized_config_fields(self):
        f = self.root / 'config.py'
        py = self.root.parent / 'test-python/python.exe'
        lines = ['"args": r"/pathmap:' + self.root.as_posix() + '=/b",'] * 2
        lines += [
            '"commands": r"' + self.root.as_posix() + '/cy/cython.py",',
            '"path": r"' + py.as_posix() + '",',
        ]
        f.write_text('BUILD={\n' + '\n'.join(lines) + '\n}\n', encoding='utf8')
        public = np_build.public_config(f, self.root, py)
        self.assertIn('"/pathmap:<build>=/b"', public)
        self.assertIn('"<python>/python.exe"', public)
        self.assertNotIn(self.root.as_posix(), public)
        f.write_text(f.read_text(encoding='utf8') + '# ' + self.root.as_posix(), encoding='utf8')
        with self.assertRaisesRegex(ValueError, 'metadata'):
            np_build.public_config(f, self.root, py)

"""Exercise only synthetic build metadata. No compiler, network or host installation."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tools import windows_build as native
from tools import windows_qt as qt
from tools import windows_qt_inputs as inputs
from tools.package_inputs import digest, manifest
from tools.windows_sources import source_inputs


class SourceTests(unittest.TestCase):
    def test_source_archive_includes_patch_and_qt_modules(self):
        locked = manifest()
        self.assertEqual(inputs.INPUTS.intersection(locked), inputs.INPUTS)
        self.assertTrue(
            {inputs.PATCH, *inputs.SOURCES.values(), native.NINJA + '.tar.gz'}
            <= {item.filename for item in source_inputs()}
        )
        self.assertEqual(locked[inputs.GENERATOR].role, 'build')
        self.assertEqual(len(inputs.PATCHED), 5)
        self.assertEqual(len(native.TOOLS), 2)
        for sha in [*inputs.PATCHED.values(), *native.TOOLS.values(), inputs.GENERATOR_SHA256]:
            self.assertRegex(sha, r'^[0-9a-f]{64}$')

    def test_separate_build_sources_and_generator(self):
        core = 'qtbase-everywhere-src-' + inputs.VERSION + '/'
        py = 'pyside-setup-everywhere-src-' + inputs.VERSION + '/'
        ninja = f'ninja-{native.NINJA}/'
        cases = (
            ('qtbase', core + 'doc/CMakeLists.txt', 'doc/CMakeLists.txt'),
            ('qtbase', core + 'src/gui/text/qfontengine_p.h', 'src/gui/text/qfontengine_p.h'),
            ('qtbase', core + 'doc/global/bundle.js', None),
            ('qtbase', core + 'tests/auto/fonts/font.ttf', None),
            ('qtbase', py + 'CMakeLists.txt', None),
            ('pyside-setup', py + 'sources/pyside6/tests/service.py', None),
            ('pyside-setup', py + 'build_scripts/setup.py', None),
            ('pyside-setup', py + 'scripts/setup.ps1', None),
            ('pyside-setup', py + 'sources/pyside6/CMakeLists.txt', 'sources/pyside6/CMakeLists.txt'),
        )
        for module, name, expected in cases:
            with self.subTest(name=name):
                self.assertEqual(inputs.source_part(module, name), expected)
        self.assertEqual(native.ninja_part(ninja + 'src/getopt.c'), 'src/getopt.c')
        self.assertIsNone(native.ninja_part(ninja + 'test.exe'))
        self.assertIsNone(inputs.generator_part('unknown/shiboken6.exe'))
        self.assertEqual(inputs.generator_part('shiboken6_generator/shiboken6.exe'), 'shiboken6.exe')
        self.assertIsNone(inputs.generator_part('shiboken6_generator/extra.exe'))
        self.assertIsNone(native.cmake_part(native.KIT + '/bin/cpack.exe'))
        self.assertIsNone(native.cmake_part(native.KIT + '/share/cmake-4.5/Modules/run.bat'))

    def test_patch_requires_full_apply_reverse_and_all_file_hashes(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            test_file = root / 'font.cpp'
            test_file.write_bytes(b'patched')
            run = Mock()
            git = root / 'git.exe'
            patch_file = root / 'patch.diff'
            with patch.dict(inputs.PATCHED, {'font.cpp': digest(test_file)}, clear=True):
                inputs.patch_qt(root, git, patch_file, run)
                self.assertEqual(run.call_count, 3)
                commands = [call.args[0] for call in run.call_args_list]
                self.assertIn('--check', commands[0])
                self.assertNotIn('--check', commands[1])
                self.assertIn('--reverse', commands[2])
                for command in commands:
                    self.assertIn('--include=src/gui/text/*', command)
                    self.assertEqual(command[-1], patch_file)
                test_file.write_bytes(b'old text')
                with self.assertRaisesRegex(ValueError, 'mismatch'):
                    inputs.patch_qt(root, git, patch_file, run)
                run.side_effect = subprocess.CalledProcessError(1, 'git')
                with self.assertRaises(subprocess.CalledProcessError):
                    inputs.patch_qt(root, git, patch_file, run)

    def test_reject_unrecognized_helper_before_editing(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            f = root / 'shiboken6/libshiboken/embed/embedding_generator.py'
            f.parent.mkdir(parents=True)
            f.write_bytes(b'unrecognized')
            with self.assertRaisesRegex(ValueError, 'embedding helper'):
                inputs.prepare_embedding(root)
            self.assertEqual(f.read_bytes(), b'unrecognized')


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.stage = self.home / 'qt'
        self.build = self.home / 'bb'
        self.build.mkdir()
        self.cache = self.build / 'CMakeCache.txt'
        self.cache.write_text(f'CMAKE_INSTALL_PREFIX:PATH={self.stage.as_posix()}\n', encoding='utf8')
        self.ninja = self.build / 'build.ninja'
        self.ninja.write_text('  COMMAND = cmake.exe -E touch test\n')
        self.stage_script = self.build / 'cmake_install.cmake'
        self.stage_script.write_text('file(INSTALL DESTINATION "$' + '{CMAKE_INSTALL_PREFIX}/bin" TYPE FILE)\n')

    def check(self):
        qt.check_plan(self.home, self.build, self.stage)

    def test_local_prefix_only(self):
        self.check()
        for bad in (
            '',
            'file(INSTALL DESTINATION "../bin" TYPE FILE)',
            'file(INSTALL DESTINATION "$' + '{CMAKE_INSTALL_PREFIX}/../other" TYPE FILE)',
            'execute_process(COMMAND "reg.exe" query)',
            'file(REMOVE_RECURSE "other")',
            'file(DOWNLOAD file target)',
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.stage_script.write_text(bad)
                self.check()

    def test_wrong_prefix_or_unexpected_tool(self):
        for bad in (
            'command = curl.exe --version',
            '  COMMAND = git clone repo',
            '  PRE_LINK = https://invalid.example',
        ):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, 'command'):
                self.ninja.write_text(bad)
                self.check()
        self.ninja.write_text('  command = cmake.exe --version\n')
        self.cache.write_text('CMAKE_INSTALL_PREFIX:PATH=elsewhere\n')
        with self.assertRaisesRegex(ValueError, 'prefix'):
            self.check()

    @unittest.skipUnless(os.name == 'nt', 'Windows build root')
    def test_unsupported_build_locations_fail_before_creation(self):
        for path in (Path('relative'), Path('C:/a b'), Path('C:/a&b'), Path('C:/İş'), Path('C:/' + 80 * 's')):
            with self.subTest(path=path), patch.object(Path, 'mkdir') as create:
                with self.assertRaises(ValueError):
                    native.private_folder(path)
                create.assert_not_called()

    def test_scanner_repairs_only_a_missing_tool_and_checks_the_hash(self):
        scanner = self.home / 'k/bin/cmcldeps.exe'
        scanner.parent.mkdir(parents=True)
        scanner.write_bytes(b'verified tool')
        rules = self.build / 'CMakeFiles/rules.ninja'
        rules.parent.mkdir()
        marker = b' RC $in $DEP_FILE $out '
        rule = b'  command = ' + marker + b'rc.flags\r\n'
        data = b'# raw\r\n' + rule + b'  command = echo unchanged\r\n' + rule
        rules.write_bytes(data)
        with patch.dict(native.TOOLS, {'k/bin/cmcldeps.exe': digest(scanner)}):
            with self.assertRaisesRegex(ValueError, 'scanner'):
                qt.resource_scanner(self.home, self.build)
            qt.resource_scanner(self.home, self.build, prepare=True)
            qt.resource_scanner(self.home, self.build)
            expected = data.replace(marker, scanner.as_posix().encode('utf-8') + marker)
            self.assertEqual(rules.read_bytes(), expected)
            other = self.home / 'other.exe'
            other.write_bytes(scanner.read_bytes())
            redirected = data.replace(marker, other.as_posix().encode('utf-8') + marker)
            rules.write_bytes(redirected)
            with self.assertRaisesRegex(ValueError, 'scanner'):
                qt.resource_scanner(self.home, self.build, prepare=True)
            self.assertEqual(rules.read_bytes(), redirected)
            scanner.write_bytes(b'some other tool')
            rules.write_bytes(data)
            with self.assertRaisesRegex(ValueError, 'scanner'):
                qt.resource_scanner(self.home, self.build, prepare=True)
            self.assertEqual(rules.read_bytes(), data)

    def test_valid_install_cannot_hide_an_untracked_write_or_removal(self):
        install = self.stage_script.read_text()
        for extra in (
            'file(WRITE "C:/outside/example" "x")',
            'file(REMOVE "C:/outside/example")',
            'file(COPY "item" DESTINATION "C:/outside")',
            'file(REMOVE ${_cmake_old_config_files})',
            'configure_file("a" "C:/outside/config.h")',
            'file(CREATE_LINK "a" "C:/outside/example")',
        ):
            with self.subTest(command=extra), self.assertRaises(ValueError):
                self.stage_script.write_text(install + extra)
                self.check()

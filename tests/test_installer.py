"""Exercise Windows entry points in disposable projects without network access."""
import os
import shutil
import stat
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import install

ROOT = Path(__file__).resolve().parents[1]


class DiscoveryTests(unittest.TestCase):
    def test_reparse_attribute_alone_prevents_environment_replacement(self):
        entry = SimpleNamespace(st_mode=stat.S_IFDIR,
                                st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        with patch.object(Path, 'lstat', return_value=entry), patch.object(install, 'reusable_base') as reuse:
            with self.assertRaisesRegex(OSError, 'file or link'):
                install.install([(Path('python.exe'), (3, 11, 9))])
        reuse.assert_not_called()

    def test_rank_real_versions_and_ignore_failed_probes(self):
        old, new = Path('older'), Path('newer')
        first = install.Interpreter((3, 12, 9), old, old.parent, old.parent)
        second = install.Interpreter((3, 15, 2), new, new.parent, new.parent)
        results = [None, first, second, first]
        with patch.object(install, 'candidates', return_value=range(4)), \
                patch.object(install, 'probe', side_effect=results):
            self.assertEqual(install.interpreters(), [(new, (3, 15, 2)), (old, (3, 12, 9))])

    def test_unsupported_or_incompatible_interpreters_are_excluded(self):
        for version, compatible in [([3, 10, 1], True), ([3, 16, 0], True), ([3, 15, 1], False)]:
            with self.subTest(version=version):
                result = [version, sys.executable, sys.prefix, sys.base_prefix, compatible]
                with patch('install.subprocess.run'), patch('install.json.loads', return_value=result):
                    self.assertIsNone(install.probe(['python']))

    def test_failed_upgrade_keeps_working_fallback(self):
        with TemporaryDirectory() as folder:
            env = Path(folder) / '.venv'
            env.mkdir()
            marker = env / 'original.txt'
            marker.touch()
            old = Path('older.exe')
            with patch.object(install, 'ENV', env), \
                    patch.object(install, 'reusable_base', return_value=old), \
                    patch('install.subprocess.run', side_effect=OSError('venv unavailable')) as run:
                self.assertTrue(install.install([(Path('new.exe'), (3, 15, 2)), (old, (3, 12, 9))]))
            run.assert_called_once()
            self.assertTrue(marker.is_file())

    def test_timeout_preserves_backup_and_falls_back(self):
        with TemporaryDirectory() as folder:
            env = Path(folder) / '.venv'
            env.mkdir()
            marker = env / 'previous'
            marker.touch()
            with patch.object(install, 'ENV', env), patch.object(install, 'reusable_base', return_value=None), \
                    patch('install.subprocess.run', side_effect=subprocess.TimeoutExpired('venv', 15)):
                self.assertFalse(install.install([(Path('python.exe'), (3, 11, 9))]))
            self.assertTrue(marker.is_file())

    def test_failed_setup_never_deletes_replacement_directory(self):
        with TemporaryDirectory() as folder:
            env = Path(folder) / '.venv'
            other = env / 'not-created-by-installer'

            def replace_during_setup(*args, **kwargs):
                env.rename(env.with_name('interrupted'))
                env.mkdir()
                other.touch()
                raise OSError('environment changed')

            with patch.object(install, 'ENV', env), \
                    patch('install.subprocess.run', side_effect=replace_during_setup):
                with self.assertRaisesRegex(OSError, 'changed'):
                    install.install([(Path('python.exe'), (3, 11, 9))])
            self.assertTrue(other.is_file())


@unittest.skipUnless(sys.platform == 'win32', 'Windows batch entry points')
class WindowsInstallerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / 'Overlay (test) & spaces!'
        self.folder.mkdir()
        for name in ('install.py', 'install.bat', 'run.bat', 'run_auto.bat', 'run_study.bat'):
            shutil.copy(ROOT / name, self.folder)
        self.env = dict(os.environ, OVERLAY_NO_PAUSE='1', PIP_NO_INDEX='1',
                        PIP_CONFIG_FILE=os.devnull)
        self.env.pop('OVERLAY_PYTHON', None)
        self.env['PATH'] = str(Path(sys._base_executable).parent)
        (self.folder / 'requirements.txt').touch()
        (self.folder / 'requirements-build.txt').touch()

    def batch(self, name, expected):
        result = subprocess.run([os.environ['COMSPEC'], '/d', '/c', 'call', str(self.folder / name)],
                                env=self.env, cwd=self.folder.parent, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors='replace', timeout=90)
        self.assertEqual(result.returncode, expected, result.stdout)
        return result.stdout

    def make_junction(self, link, target):
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
        self.addCleanup(link.rmdir)

    def assert_link_refused(self, link):
        base = Path(sys._base_executable)
        with patch.object(install, 'ENV', link), patch.object(install, 'reusable_base') as reuse:
            with self.assertRaisesRegex(OSError, 'file or link'):
                install.install([(base, sys.version_info[:3])])
        reuse.assert_not_called()
        self.assertTrue(link.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        self.assertEqual(list(link.parent.glob('.venv.backup-*')), [])

    def test_junction_environment_is_preserved(self):
        target = self.folder.parent / 'shared'
        target.mkdir()
        marker = target / 'keep.txt'
        marker.write_text('original')
        link = self.folder / '.venv'
        self.make_junction(link, target)
        self.assert_link_refused(link)
        self.assertEqual(marker.read_text(), 'original')

    def test_dangling_junction_environment_is_preserved(self):
        target = self.folder.parent / 'removed'
        target.mkdir()
        link = self.folder / '.venv'
        self.make_junction(link, target)
        target.rmdir()
        self.assert_link_refused(link)
        self.assertFalse(target.exists())

    def test_environment_and_nested_links_are_rejected_before_discovery(self):
        for entry in ('.', 'Scripts', 'Lib', 'Lib/site-packages'):
            with self.subTest(entry=entry), TemporaryDirectory() as folder:
                env = Path(folder) / '.venv'
                target = Path(folder) / 'inert'
                target.mkdir()
                link = env / entry
                link.parent.mkdir(parents=True, exist_ok=True)
                import _winapi
                _winapi.CreateJunction(str(target), str(link))
                try:
                    python = env / 'Scripts' / 'python.exe'
                    python.parent.mkdir(exist_ok=True)
                    python.touch()
                    (env / 'pyvenv.cfg').touch()
                    with patch.object(install, 'ENV', env), patch.object(install, 'PYTHON', python), \
                            patch('install.probe', return_value=None) as probe:
                        with self.assertRaises(OSError):
                            install.interpreters()
                        with self.assertRaises(OSError):
                            install.environment_base()
                        probe.assert_not_called()
                finally:
                    link.rmdir()

    def test_launchers_do_not_use_a_linked_environment(self):
        target = self.folder.parent / 'inert'
        target.mkdir()
        (target / 'pyvenv.cfg').touch()
        (target / 'Scripts').mkdir()
        self.make_junction(self.folder / '.venv', target)
        for name in ('install.bat', 'run.bat', 'run_auto.bat', 'run_study.bat'):
            with self.subTest(name=name):
                self.assertIn('link', self.batch(name, 1).lower())

    def test_aliased_runtime_is_one_option(self):
        target = self.folder / 'Çalışma alanı'
        target.mkdir()
        alias = self.folder.parent / 'alias'
        self.make_junction(alias, target)
        executable = target / 'python.exe'
        executable.touch()
        infos = [install.Interpreter((3, 11, 9), path / executable.name, path, path)
                 for path in (target, alias)]
        with patch.object(install, 'candidates', return_value=[1, 2]), \
                patch.object(install, 'probe', side_effect=infos):
            self.assertEqual(install.interpreters(), [(executable, (3, 11, 9))])

    def test_directory_symlink_environment_is_preserved(self):
        link = self.folder / '.venv'
        target = self.folder.parent / 'shared'
        target.mkdir()
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError as error:
            if error.winerror == 1314:
                self.skipTest('Creating a symbolic link requires Developer Mode or link privilege')
            raise
        self.addCleanup(link.unlink)
        self.assert_link_refused(link)
        target.rmdir()
        self.assert_link_refused(link)

    def test_regular_environment_under_aliased_parent(self):
        alias = self.folder.parent / 'alias'
        self.make_junction(alias, self.folder)
        env = alias / '.venv'
        subprocess.run([sys._base_executable, '-I', '-m', 'venv', '--without-pip', env], check=True)
        real_python = self.folder / '.venv' / 'Scripts' / 'python.exe'
        with patch.object(install, 'ENV', env), patch.object(install, 'PYTHON', real_python):
            self.assertEqual(install.environment_base(), Path(sys._base_executable))

    def test_validation_failure_restores_environment_under_alias(self):
        alias = self.folder.parent / 'alias'
        self.make_junction(alias, self.folder)
        env = alias / '.venv'
        env.mkdir()
        marker = env / 'original.txt'
        marker.write_text('original')
        base = Path(sys._base_executable)
        with patch.object(install, 'ENV', env), patch.object(install, 'reusable_base', return_value=None), \
                patch.object(install, 'environment_base', return_value=base), patch('install.subprocess.run'), \
                patch.object(install, 'validate', side_effect=OSError('import failed')) as validate:
            self.assertFalse(install.install([(base, sys.version_info[:3])]))
        validate.assert_called_once()
        self.assertEqual(marker.read_text(), 'original')
        self.assertEqual(list(self.folder.glob('.venv.backup-*')), [])

    def test_missing_python_and_environment(self):
        self.env['PATH'] = str(self.folder.parent)
        self.assertIn('No usable Python', self.batch('install.bat', 1))
        for script in ('run.bat', 'run_auto.bat', 'run_study.bat'):
            self.assertIn('install.bat', self.batch(script, 1))

    def test_numeric_thread_default_is_local_and_respects_existing_limits(self):
        variables = ('OPENBLAS_NUM_THREADS', 'OPENBLAS_DEFAULT_NUM_THREADS',
                     'GOTO_NUM_THREADS', 'OMP_NUM_THREADS')
        # Exercise the real cmd launchers with inert Python entry points.
        subprocess.run([sys._base_executable, '-I', '-m', 'venv', '--without-pip',
                        self.folder / '.venv'], check=True, timeout=60)
        self.env['OVERLAY_PYTHON'] = sys._base_executable
        for script, module in [('install.bat', 'install.py'), ('run_auto.bat', 'auto_app.py'),
                               ('run_study.bat', 'study_app.py'), ('run.bat', 'app.py')]:
            (self.folder / module).write_text(
                'import os\n'
                f'print("child", *(os.getenv(k, "-") for k in {variables!r}))\n'
            )
            wrapper = self.folder / 'check_scope.bat'
            wrapper.write_text(
                f'@echo off\npushd "%~dp0" || exit /b 1\ncall {script}\n'
                'if errorlevel 1 exit /b 1\npopd\n'
                'echo parent [%OPENBLAS_NUM_THREADS%]\n'
            )
            for override in (None, *variables):
                with self.subTest(script=script, override=override):
                    for key in variables:
                        self.env.pop(key, None)
                    if override:
                        self.env[override] = '3'
                    expected = [self.env.get(key, '-') for key in variables]
                    if script != 'run.bat' and not override:
                        expected[0] = '1'
                    output = self.batch(wrapper.name, 0)
                    self.assertIn('child ' + ' '.join(expected), output.splitlines())
                    self.assertIn('parent [' + self.env.get(variables[0], '') + ']', output.splitlines())

    def test_path_without_launcher_and_exit_codes(self):
        # Supply tiny import fixtures so installation works with an empty offline index.
        for module in ('numpy.py', 'cv2.py', 'chess/__init__.py', 'chess/engine.py', 'chess/pgn.py',
                       'chess/svg.py', 'PySide6/__init__.py'):
            path = self.folder / 'fixtures' / module
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text('QtCore = QtGui = QtWidgets = QtSvg = None\n')
        # Install the fixtures only into this test environment.
        env = self.folder / '.venv'
        subprocess.run([sys._base_executable, '-I', '-m', 'venv', env], check=True)
        shutil.copytree(self.folder / 'fixtures', env / 'Lib/site-packages', dirs_exist_ok=True)
        for _ in range(2):
            self.assertIn('Reusing', self.batch('install.bat', 0))
        # A developer shell may redirect bytecode to another project's cache.
        foreign_cache = self.folder.parent / 'other-cache'
        self.env['PYTHONPYCACHEPREFIX'] = str(foreign_cache)
        self.env.pop('PYTHONDONTWRITEBYTECODE', None)
        for script, module, status in [('run.bat', 'app.py', 17), ('run_auto.bat', 'auto_app.py', 0),
                                       ('run_study.bat', 'study_app.py', 23)]:
            (self.folder / module).write_text(
                'import sys\n'
                'if sys.pycache_prefix is not None: raise SystemExit(91)\n'
                f'raise SystemExit({status})\n'
            )
            with self.subTest(script=script):
                self.batch(script, status)
        self.assertFalse(foreign_cache.exists())

    def test_dependency_failure_restores_broken_environment(self):
        self.env['OVERLAY_PYTHON'] = sys._base_executable
        (self.folder / 'requirements.txt').write_text('nonexistent-overlay-package==0\n')
        scripts = self.folder / '.venv' / 'Scripts'
        scripts.mkdir(parents=True)
        marker = scripts / 'preserve.txt'
        marker.write_text('original')
        self.assertIn('Restored', self.batch('install.bat', 1))
        self.assertEqual(marker.read_text(), 'original')
        self.assertFalse((scripts / 'python.exe').exists())
        self.assertFalse((self.folder / '.venv.install.lock').exists())

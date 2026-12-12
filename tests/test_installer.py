"""Exercise Windows entry points in disposable projects without network access."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import install


ROOT = Path(__file__).resolve().parents[1]


class DiscoveryTests(unittest.TestCase):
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


@unittest.skipUnless(sys.platform == 'win32', 'Windows batch entry points')
class WindowsInstallerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / 'Overlay (test) & spaces!'
        self.folder.mkdir()
        for name in ('install.py', 'install.bat', 'run.bat', 'run_auto.bat'):
            shutil.copy(ROOT / name, self.folder)
        self.env = dict(os.environ, OVERLAY_NO_PAUSE='1', PIP_NO_INDEX='1',
                        PIP_CONFIG_FILE=os.devnull)
        self.env.pop('OVERLAY_PYTHON', None)
        self.env['PATH'] = str(Path(sys._base_executable).parent)
        (self.folder / 'requirements.txt').touch()

    def batch(self, name, expected):
        result = subprocess.run([os.environ['COMSPEC'], '/d', '/c', 'call', str(self.folder / name)],
                                env=self.env, cwd=self.folder.parent, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors='replace', timeout=90)
        self.assertEqual(result.returncode, expected, result.stdout)
        return result.stdout

    def test_missing_python_and_environment(self):
        self.env['PATH'] = str(self.folder.parent)
        self.assertIn('No usable Python', self.batch('install.bat', 1))
        for script in ('run.bat', 'run_auto.bat'):
            self.assertIn('install.bat', self.batch(script, 1))

    def test_path_without_launcher_and_exit_codes(self):
        # Supply tiny import fixtures so installation works with an empty offline index.
        for module in ('numpy.py', 'cv2.py', 'chess/__init__.py', 'chess/engine.py',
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
        for script, module, status in [('run.bat', 'app.py', 17), ('run_auto.bat', 'auto_app.py', 0)]:
            (self.folder / module).write_text(f'raise SystemExit({status})\n')
            self.batch(script, status)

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

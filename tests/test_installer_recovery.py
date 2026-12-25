"""Exercise the source installer in private directories with no network or host install."""

import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import install


class ProjectEnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(prefix='Çalışma (2) & ')))
        self.env = self.root / '.venv'
        self.python = self.env / 'Scripts/python.exe'
        self.cfg = self.env / 'pyvenv.cfg'
        self.base = Path(sys._base_executable).resolve()
        self.option = (self.base, sys.version_info[:3])
        self.enterContext(patch.object(install, 'ENV', self.env))
        self.enterContext(patch.object(install, 'PYTHON', self.python))
        self.enterContext(patch.object(install, 'PIP', [self.python, *install.PIP[1:]]))
        self.info = install.Interpreter(self.option[1], self.base, self.env, self.base.parent)

    def populate(self, config=b'include-system-site-packages = false\n'):
        self.python.parent.mkdir(parents=True)
        self.python.write_bytes(b'not an executable')
        self.cfg.write_bytes(config)

    def test_interrupted_backup_message_restores_original_environment(self):
        self.populate()
        with (
            patch.object(install, 'reusable_base', return_value=None),
            patch('builtins.print', side_effect=BrokenPipeError('log endpoint closed')),
            patch.object(install.subprocess, 'run') as process,
        ):
            with self.assertRaises(BrokenPipeError):
                install.install([self.option])
        process.assert_not_called()
        self.assertEqual(self.python.read_bytes(), b'not an executable')
        self.assertEqual(list(self.root.glob('.venv.backup-*')), [])

    def test_inherited_or_ambiguous_site_configuration_never_reused(self):
        self.populate()
        for content in (
            b'include-system-site-packages = true\n',
            b'Include-System-Site-Packages=True\n',
            b'include-system-site-packages=false\ninclude-system-site-packages=true\n',
            b'include-system-site-packages = maybe\n',
            b'home = example\n',
            b'\xff',
            b'include-system-site-packages = false\n' + b'f' * 100000,
        ):
            with (
                self.subTest(cfg=content[:70]),
                patch.object(install, 'probe', return_value=self.info) as probe,
            ):
                self.cfg.write_bytes(content)
                self.assertIsNone(install.environment_base())
                probe.assert_not_called()

    def test_alternative_configuration_next_to_the_interpreter_is_not_used(self):
        self.populate()
        (self.python.parent / 'pyvenv.cfg').write_bytes(b'include-system-site-packages = true\n')
        with patch.object(install, 'probe', return_value=self.info) as probe:
            self.assertIsNone(install.environment_base())
            probe.assert_not_called()

    def test_inherited_environment_preserved_on_failed_replacement(self):
        original = b'include-system-site-packages = true\r\n'
        self.populate(original)
        with (
            patch.object(install, 'probe', return_value=self.info),
            patch.object(install.subprocess, 'run', side_effect=OSError('temporary failure')) as run,
        ):
            self.assertFalse(install.install([self.option]))
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0][0], self.base)
        self.assertEqual(self.cfg.read_bytes(), original)
        self.assertFalse(list(self.root.glob('.venv.backup-*')))

    def test_clean_prefix_and_all_validation_steps_required_before_reuse(self):
        self.populate(b'home = example\r\ninclude-system-site-packages = false\r\n')
        with (
            patch.object(install, 'probe', return_value=self.info),
            patch.object(install.subprocess, 'run') as run,
        ):
            run.return_value.stdout = b'{"version": "1", "install": []}'
            self.assertTrue(install.install([self.option]))
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(len(commands), 3)
        self.assertIn('--dry-run', commands[0])
        self.assertIn('--no-index', commands[0])
        self.assertIn('--isolated', commands[0])
        self.assertIn('--report', commands[0])
        self.assertIn('requirements-build.txt', commands[0])
        self.assertIn('requirements.txt', commands[0])
        self.assertIn('check', commands[1])
        self.assertTrue(all(cmd[0] == self.python and '-I' in cmd for cmd in commands))
        self.assertFalse(list(self.root.glob('.venv.backup-*')))
        for bad in (None, self.info._replace(prefix=self.root), self.info._replace(home=self.env)):
            with patch.object(install, 'probe', return_value=bad):
                self.assertIsNone(install.environment_base())

    def test_pending_or_unreadable_install_plan_never_qualifies_for_reuse(self):
        for reply in (
            b'{"version":"1","install":[{"metadata":{"name":"pip","version":"26.3.1"}}]}',
            b'{"version":"1","install":null}',
            b'{"version":"2","install":[]}',
            b'{"install":[]}',
            b'{"install":{}}',
            b'{}',
            b'[]',
            b'',
            b'{"install": [',
            b'\xff',
        ):
            with (
                self.subTest(reply=reply),
                patch.object(install, 'environment_base', return_value=self.base),
                patch.object(install.subprocess, 'run') as run,
                patch.object(install, 'validate') as validate,
            ):
                run.return_value.stdout = reply
                self.assertIsNone(install.reusable_base())
                validate.assert_not_called()
                run.assert_called_once()

    def test_wrong_base_does_not_install_packages_and_preserves_backup(self):
        self.populate()
        with (
            patch.object(install, 'reusable_base', return_value=None),
            patch.object(install, 'environment_base', return_value=self.root / 'foreign.exe'),
            patch.object(install.subprocess, 'run') as run,
        ):
            self.assertFalse(install.install([self.option]))
        run.assert_called_once()
        self.assertEqual(self.python.read_bytes(), b'not an executable')

    def test_replacement_commands_pinned_and_success_keeps_the_old_data(self):
        self.populate()
        with (
            patch.object(install, 'reusable_base', return_value=None),
            patch.object(install, 'environment_base', return_value=self.base),
            patch.object(install.subprocess, 'run') as run,
        ):
            self.assertTrue(install.install([self.option]))
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(commands[0], [self.base, '-I', '-m', 'venv', self.env])
        self.assertEqual(len(commands), 5)
        for index, requirements in ((1, 'requirements-build.txt'), (2, 'requirements.txt')):
            self.assertEqual(commands[index][0], self.python)
            self.assertIn('--require-hashes', commands[index])
            self.assertIn('--require-virtualenv', commands[index])
            self.assertEqual(commands[index][-1], requirements)
        self.assertIn('--only-binary=:all:', commands[1])
        self.assertIn('--no-deps', commands[1])
        self.assertIn('--no-build-isolation', commands[2])
        self.assertEqual(commands[3][-1], 'check')
        for call in run.call_args_list:
            self.assertTrue(call.kwargs['check'])
            self.assertGreater(call.kwargs['timeout'], 0)
        [backup] = self.root.glob('.venv.backup-*')
        self.assertEqual((backup / 'Scripts/python.exe').read_bytes(), b'not an executable')

    def test_failed_dry_run_and_interrupted_pip_restore_an_unmodified_backup(self):
        self.populate()
        with (
            patch.object(install, 'probe', return_value=self.info),
            patch.object(install.subprocess, 'run', side_effect=subprocess.TimeoutExpired('pip', 60)),
        ):
            self.assertIsNone(install.reusable_base())
        with (
            patch.object(install, 'reusable_base', return_value=None),
            patch.object(install, 'environment_base', return_value=self.base),
            patch.object(install.subprocess, 'run', side_effect=[None, None, KeyboardInterrupt()]),
        ):
            with self.assertRaises(KeyboardInterrupt):
                install.install([self.option])
        self.assertEqual(self.python.read_bytes(), b'not an executable')
        self.assertFalse(list(self.root.glob('.venv.backup-*')))

    def test_bootstrap_candidates_ignore_working_directory_and_store_alias(self):
        local = self.root / 'LocalTools'
        store = self.root / 'WindowsApps'
        local.mkdir()
        store.mkdir()
        for path in (local / 'py.exe', local / 'python3.exe', store / 'python.exe', store / 'python3.exe'):
            path.touch()
        with (
            patch.dict(os.environ, {'OVERLAY_PYTHON': ''}),
            patch.object(os, 'get_exec_path', return_value=['.', str(Path.cwd()), str(local), str(store), '']),
        ):
            commands = list(install.candidates())
        self.assertEqual(commands[0], [sys._base_executable])
        self.assertIn([local / 'py.exe', '-3.15'], commands)
        self.assertIn([local / 'python3.exe'], commands)
        self.assertFalse(any(Path(cmd[0]).parent == store for cmd in commands))
        with patch.dict(os.environ, {'OVERLAY_PYTHON': str(self.base)}):
            self.assertEqual(list(install.candidates()), [[str(self.base)]])

    @unittest.skipUnless(os.name == 'nt', 'Windows temporary installer lock')
    def test_main_locks_only_the_project_and_releases_on_interruption(self):
        # Use a private working directory in this process and always restore it.
        original = Path.cwd()
        script = self.root / 'install.py'
        for name in ('requirements.txt', 'requirements-build.txt'):
            (self.root / name).touch()
        lock = self.root / '.venv.install.lock'
        foreign = {
            name: str(self.root / 'another-project')
            for name in (
                'PYTHONHOME', 'PYTHONPATH', 'PYTHONPYCACHEPREFIX', 'PYTHONSTARTUP',
                'PYTHONINSPECT', 'PYTHONUSERBASE', 'PIP_DRY_RUN', 'PIP_BUILD_TRACKER',
            )
        }
        selected = {
            'OVERLAY_PYTHON': str(self.base),
            'PIP_NO_INDEX': '1',
            'PIP_FIND_LINKS': (self.root / 'offline').as_uri(),
        }

        def interrupted(options):
            self.assertEqual(options, [self.option])
            self.assertTrue(lock.exists())
            self.assertNotIn('PIP_TARGET', os.environ)
            self.assertEqual(os.environ['PIP_CONFIG_FILE'], os.devnull)
            self.assertEqual(os.environ['PYTHON_MANAGER_AUTOMATIC_INSTALL'], 'false')
            self.assertEqual(set(foreign).intersection(os.environ), set())
            self.assertEqual(os.environ['PYTHONNOUSERSITE'], '1')
            self.assertEqual({key: os.environ[key] for key in selected}, selected)
            raise KeyboardInterrupt

        try:
            with (
                patch.object(install, '__file__', str(script)),
                patch.dict(os.environ, {'PIP_TARGET': str(self.root / 'unused'), **foreign, **selected}),
                patch.object(install, 'interpreters', return_value=[self.option]),
                patch.object(install, 'install', side_effect=interrupted),
            ):
                with self.assertRaises(KeyboardInterrupt):
                    install.main()
                self.assertFalse(lock.exists())
                lock.write_bytes(b'other installer')
                with self.assertRaisesRegex(SystemExit, 'already running'):
                    install.main()
                self.assertEqual(lock.read_bytes(), b'other installer')
        finally:
            os.chdir(original)

    @unittest.skipUnless(os.name == 'nt', 'Windows temporary installer lock')
    def test_main_reports_missing_metadata_interpreter_and_setup_errors(self):
        original = Path.cwd()
        try:
            with (
                patch.object(install, '__file__', str(self.root / 'install.py')),
                patch.dict(os.environ, clear=False),
                patch.object(install, 'interpreters', return_value=[]) as discover,
                patch.object(install, 'install', return_value=False) as run,
                patch('builtins.print') as message,
            ):
                with self.assertRaisesRegex(SystemExit, 'Missing requirements'):
                    install.main()
                discover.assert_not_called()
                for name in ('requirements.txt', 'requirements-build.txt'):
                    (self.root / name).touch()
                with self.assertRaisesRegex(SystemExit, 'standard x64'):
                    install.main()
                run.assert_not_called()
                discover.return_value = [self.option]
                with self.assertRaisesRegex(SystemExit, 'Setup failed'):
                    install.main()
                run.return_value = True
                install.main()
                self.assertIn('run_study.bat', message.call_args.args[0])
                self.assertFalse((self.root / '.venv.install.lock').exists())
        finally:
            os.chdir(original)

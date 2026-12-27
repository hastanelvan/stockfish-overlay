"""Only synthetic, self-expiring child trees may be used for the Windows job tests."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from tools import windows_job

# The lock is released by Windows when the descendant exits. It has its own
# short lifetime even if the containment mechanism under test fails.
LEAF = """
import msvcrt, time
from pathlib import Path
with open('lock', 'w+b') as handle:
    handle.write(b'1')
    handle.flush()
    handle.seek(0)
    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    Path('ready').write_text('locked')
    time.sleep(8)
    Path('late').write_text('unexpected')
"""
PARENT = f"""
import subprocess, sys, time
from pathlib import Path
subprocess.Popen([sys.executable, '-I', '-S', '-B', '-c', {LEAF!r}],
    creationflags=subprocess.DETACHED_PROCESS,
    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
end = time.monotonic() + 6
while not Path('ready').exists() and time.monotonic() < end:
    time.sleep(.02)
print('child created', flush=True)
"""


@unittest.skipUnless(sys.platform == 'win32', 'Windows job objects')
class JobTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / 'İşlem (1) & Test!'
        self.home.mkdir()
        self.env = {
            'SystemRoot': os.environ['SystemRoot'],
            'TEMP': str(self.home),
            'TMP': str(self.home),
            'OVERLAY_RESULT': 'İşlem & test ➊',
        }
        self.command = [sys._base_executable, '-I', '-S', '-B', '-X', 'utf8', '-c']
        self.log = self.home / 'raw.log'

    def exercise(self, program, *, flags=None, timeout=12):
        with self.log.open('xb') as handle:
            return windows_job.run(
                [*self.command, program],
                cwd=self.home,
                env=self.env,
                stdin=subprocess.DEVNULL,
                stdout=handle,
                stderr=subprocess.STDOUT,
                creationflags=flags or subprocess.DETACHED_PROCESS,
                timeout=timeout,
            )

    def assert_tree_stopped(self):
        import msvcrt

        self.assertEqual((self.home / 'ready').read_text(), 'locked')
        self.assertIn('child created', self.log.read_text())
        with (self.home / 'lock').open('r+b') as handle:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        self.assertFalse((self.home / 'late').exists())

    def test_timeout_stops_only_the_owned_tree(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            self.exercise(PARENT + 'time.sleep(10)', timeout=3)
        self.assert_tree_stopped()

    def test_parent_cannot_report_success_with_a_remaining_worker(self):
        with self.assertRaisesRegex(RuntimeError, 'left a child running'):
            self.exercise(PARENT, flags=subprocess.CREATE_NO_WINDOW)
        self.assert_tree_stopped()

    def test_only_low_priority_offline_builds_get_a_longer_budget(self):
        flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
        for mode, timeout in (
            (subprocess.CREATE_NO_WINDOW, 3601),
            (subprocess.DETACHED_PROCESS, 3601),
            (flags, 10801),
            (flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, 20),
        ):
            self.log = self.home / f'rejected-{mode}.log'
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                self.exercise('pass', flags=mode, timeout=timeout)
        self.log = self.home / 'build.log'
        result = self.exercise('print("complete")', flags=flags, timeout=9000)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.log.read_text().strip(), 'complete')

    def test_detached_endurance_deadline_requires_low_priority_and_offscreen(self):
        flags = subprocess.DETACHED_PROCESS | subprocess.BELOW_NORMAL_PRIORITY_CLASS
        with self.assertRaises(ValueError):
            self.exercise('pass', flags=flags, timeout=86400)
        self.env['QT_QPA_PLATFORM'] = 'offscreen'
        for mode, seconds in (
            (flags, 86701),
            (subprocess.DETACHED_PROCESS, 86400),
            (flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, 20),
        ):
            self.log = self.home / f'blocked-{mode}.log'
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                self.exercise('pass', flags=mode, timeout=seconds)
        self.log = self.home / 'endurance.log'
        result = self.exercise('print("short probe")', flags=flags, timeout=86700)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.log.read_text().strip(), 'short probe')

    def test_streams_environment_and_original_exit_status(self):
        program = """
import os,sys
from pathlib import Path
assert Path.cwd() == Path(os.environ['TEMP'])
assert not sys.stdin.buffer.read()
assert 'PATH' not in os.environ
print(os.environ['OVERLAY_RESULT'], flush=True)
print('stderr', file=sys.stderr)
sys.exit(87)
"""
        result = self.exercise(program, flags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(result.returncode, 87)
        self.assertEqual(self.log.read_text(encoding='utf8').splitlines(), ['İşlem & test ➊', 'stderr'])

    def test_job_list_failure_aborts_before_running_the_child(self):
        api = windows_job._kernel()
        original = api.UpdateProcThreadAttribute

        def fail_assignment(pointer, flags, kind, *args):
            if kind == windows_job.JOB_LIST:
                return False
            return original(pointer, flags, kind, *args)

        with (
            patch.object(windows_job, '_kernel', return_value=api),
            patch.object(api, 'UpdateProcThreadAttribute', side_effect=fail_assignment),
            patch.object(api, 'CreateProcessW') as launch,
            patch.object(api, 'CloseHandle', wraps=api.CloseHandle) as close,
        ):
            with self.assertRaises(OSError):
                self.exercise('raise SystemExit(1)')
            launch.assert_not_called()
            self.assertEqual(close.call_count, 3)  # two duplicates and the private job

    def test_reject_ambiguous_environment_before_creating_any_job(self):
        self.env['temp'] = 'other'
        with patch.object(windows_job, '_kernel') as kernel, self.assertRaises(ValueError):
            self.exercise('')
        kernel.assert_not_called()

    def teardown_api(self, *, fail_wait=False, late_child=False):
        # No real processes. The initial wait expires and the driver owns
        # job 11, root process handle 22 and one other process handle 33.
        api = Mock()
        api.CreateJobObjectW.return_value = 11
        api.GetProcessId.return_value = 120
        api.OpenProcess.return_value = 33

        def observe(job, kind, pointer, size, written):
            self.assertEqual(job, 11)
            if kind == windows_job.JOB_BASIC_ACCOUNTING:
                info = ctypes.cast(pointer, ctypes.POINTER(windows_job._Accounting)).contents
                info.total = 2 + int(late_child and api.TerminateJobObject.called)
                info.active = 0 if api.TerminateJobObject.called else 2
            else:
                members = ctypes.cast(pointer, ctypes.POINTER(windows_job._Members)).contents
                members.count = members.assigned = 1
                members.ids[0] = 121
            return True

        def owned(process, job, result):
            ctypes.cast(result, ctypes.POINTER(windows_job.BOOL)).contents.value = 1
            return True

        def wait(process, ms):
            if not api.TerminateJobObject.called:
                return windows_job.WAIT_TIMEOUT
            if fail_wait and process == 33:
                ctypes.set_last_error(6)
                return 0xFFFFFFFF
            return 0

        api.QueryInformationJobObject.side_effect = observe
        api.IsProcessInJob.side_effect = owned
        api.WaitForSingleObject.side_effect = wait
        self.enterContext(patch.object(windows_job, '_kernel', return_value=api))
        self.enterContext(patch.object(windows_job, '_start', return_value=22))
        return api

    def test_new_process_during_termination_is_an_unverified_cleanup(self):
        api = self.teardown_api(late_child=True)
        with self.assertRaisesRegex(RuntimeError, 'membership changed'):
            self.exercise('')
        api.TerminateJobObject.assert_called_once_with(11, windows_job.WAIT_TIMEOUT)
        self.assertEqual([c.args[0] for c in api.WaitForSingleObject.call_args_list], [22, 22, 33])
        api.CloseHandle.assert_has_calls([call(33), call(22), call(11)])

    def test_failed_wait_preserves_the_native_error_and_closes_all_handles(self):
        api = self.teardown_api(fail_wait=True)
        with self.assertRaises(OSError) as failure:
            self.exercise('')
        self.assertEqual(failure.exception.winerror, 6)
        api.CloseHandle.assert_has_calls([call(33), call(22), call(11)])

"""Windows study measurements must not allocate a second console host."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import study_benchmark, windows_job


@unittest.skipUnless(sys.platform == 'win32', 'Windows process creation flags')
class BenchmarkLaunchTests(unittest.TestCase):
    def test_direct_console_python_has_no_console_and_keeps_redirected_streams(self):
        # Run the actual base interpreter, bypassing the virtual environment
        # redirector. An embedded python.exe has the same console subsystem.
        script = (
            'import ctypes,sys\n'
            'assert sys.stdin.buffer.read() == b""\n'
            'print("console", ctypes.windll.kernel32.GetConsoleCP(), flush=True)\n'
            'print("stderr retained", file=sys.stderr, flush=True)\n'
            'sys.exit(17)\n'
        )
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'run.log'
            environment = {'SYSTEMROOT': os.environ['SystemRoot'], 'TEMP': folder, 'TMP': folder}
            with output.open('xb') as out:
                result = study_benchmark.run_sample_process(
                    [sys._base_executable, '-I', '-B', '-S', '-c', script],
                    Path(folder),
                    environment,
                    out,
                    1000,
                )
            self.assertEqual(result.returncode, 17)
            self.assertEqual(output.read_text().splitlines(), ['console 0', 'stderr retained'])

    def test_deadline_allows_the_longest_idle_window_and_both_waits(self):
        with patch.object(windows_job, 'run') as launch:
            study_benchmark.run_sample_process(['private-python'], Path('.'), {}, object(), 60_000)
        arguments = launch.call_args.kwargs
        self.assertGreater(arguments['timeout'], 60 + 30 + 30)
        self.assertLessEqual(arguments['timeout'], 150)
        self.assertEqual(arguments['creationflags'], subprocess.DETACHED_PROCESS)
        self.assertEqual(arguments['stdin'], subprocess.DEVNULL)
        self.assertEqual(arguments['stderr'], subprocess.STDOUT)

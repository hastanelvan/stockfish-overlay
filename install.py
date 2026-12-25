"""Windows installer. Bootstrap with install.bat or a Python 3.9+ interpreter."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from typing import NamedTuple
from uuid import uuid4


ENV = Path('.venv')
PYTHON = ENV / 'Scripts' / 'python.exe'
SUPPORTED = range(11, 16)
PIP = [PYTHON, '-I', '-m', 'pip', '--require-virtualenv', '--disable-pip-version-check']
PROBE = """
import ensurepip, json, sys, sysconfig, venv
print(json.dumps([
    sys.version_info[:3], sys._base_executable, sys.prefix, sys.base_prefix,
    sys.implementation.name == 'cpython' and sys.version_info.releaselevel == 'final'
    and sysconfig.get_platform() == 'win-amd64'
    and not sysconfig.get_config_var('Py_GIL_DISABLED')
    and not sysconfig.get_config_var('Py_DEBUG')
]))
"""


class Interpreter(NamedTuple):
    version: tuple
    base: Path
    prefix: Path
    home: Path


def probe(command):
    try:
        result = subprocess.run([*command, '-I', '-c', PROBE], capture_output=True,
                                timeout=12, check=True)
        version, base, prefix, home, compatible = json.loads(result.stdout)
        if compatible and version[0] == 3 and version[1] in SUPPORTED and Path(base).is_file():
            return Interpreter(tuple(version), Path(base), Path(prefix), Path(home))
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        return None


def candidates():
    override = os.environ.get('OVERLAY_PYTHON')
    if override:
        yield [override]
        return
    yield [sys._base_executable]
    for folder in os.get_exec_path():
        directory = Path(folder.strip('"'))
        if not directory.is_absolute() or directory == Path.cwd():
            continue
        launcher = directory / 'py.exe'
        if launcher.is_file():
            for minor in reversed(SUPPORTED):
                yield [launcher, f'-3.{minor}']
        if directory.name.lower() == 'windowsapps':
            continue  # Skip Microsoft Store python.exe aliases.
        for name in ('python.exe', 'python3.exe'):
            executable = directory / name
            if executable.is_file():
                yield [executable]
    if PYTHON.is_file():
        yield [PYTHON]


def interpreters():
    found = {}
    for command in candidates():
        info = probe(command)
        if info:
            found[info.base] = info.version
    return sorted(found.items(), key=lambda item: item[1], reverse=True)


def validate():
    subprocess.run([*PIP, 'check'], check=True)
    subprocess.run([PYTHON, '-I', '-c',
                    'import chess.engine, chess.svg, cv2, numpy; '
                    'from PySide6 import QtCore, QtGui, QtWidgets, QtSvg'], check=True)


def environment_base():
    if not PYTHON.is_file() or not (ENV / 'pyvenv.cfg').is_file():
        return None
    info = probe([PYTHON])
    if not info or info.prefix.resolve() != ENV.resolve() or info.prefix.resolve() == info.home.resolve():
        return None
    return info.base


def reusable_base():
    base = environment_base()
    if not base:
        return None
    try:
        # Check the actual requirements without changing a functioning environment.
        subprocess.run([*PIP, 'install', '--dry-run', '--no-index', '--no-deps',
                        '-r', 'requirements.txt'], check=True)
        validate()
        return base
    except (OSError, subprocess.CalledProcessError):
        return None


def install(options):
    backup = ENV.with_name('.venv.backup-' + uuid4().hex)
    existing = None
    try:
        entry = ENV.lstat()
    except FileNotFoundError:
        entry = None
    if entry is not None:
        # An ancestor can have a short Windows path (e.g. RUNNER~1). Inspect
        # the environment itself for links and junctions before renaming it.
        attributes = getattr(entry, 'st_file_attributes', 0)
        if not stat.S_ISDIR(entry.st_mode) or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise OSError('Move the existing .venv file or link aside and retry.')
        existing = reusable_base()
        if existing == options[0][0]:
            print('Reusing the verified .venv.')
            return True
        # Windows venv launchers embed absolute paths. Build at the final location.
        ENV.rename(backup)
        print(f'Previous environment preserved at {backup}', flush=True)
    installed = False
    try:
        for base, version in options:
            if base == existing:
                backup.rename(ENV)
                installed = True
                print(f'Reusing the verified .venv with {base}.')
                return True
            print(f"Installing with Python {'.'.join(map(str, version))} at {base}", flush=True)
            ENV.mkdir()
            try:
                subprocess.run([base, '-I', '-m', 'venv', ENV], check=True)
                if environment_base() != base:
                    raise OSError('The new environment uses an unexpected interpreter.')
                subprocess.run([*PIP, 'install',
                                '--only-binary=numpy,opencv-python-headless,PySide6-Essentials,shiboken6',
                                '-r', 'requirements.txt'], check=True)
                validate()
                installed = True
                return True
            except (OSError, subprocess.CalledProcessError) as error:
                print(f'Installation failed with {base}: {error}', file=sys.stderr)
            finally:
                if not installed:
                    shutil.rmtree(ENV)
        return False
    finally:
        if not installed and backup.exists():
            if ENV.exists():
                print(f'Recovery required. Previous environment at {backup}', file=sys.stderr)
            else:
                backup.rename(ENV)
                print('Restored the previous .venv.')


def main():
    os.chdir(Path(__file__).resolve().parent)
    os.environ['PYTHON_MANAGER_AUTOMATIC_INSTALL'] = 'false'
    os.environ.pop('PYLAUNCHER_ALLOW_INSTALL', None)
    os.environ.pop('PYLAUNCHER_ALWAYS_INSTALL', None)
    for key in ('PIP_TARGET', 'PIP_PREFIX', 'PIP_USER', 'PIP_ROOT', 'PIP_PYTHON'):
        os.environ.pop(key, None)
    if not Path('requirements.txt').is_file():
        sys.exit('Missing requirements.txt. Extract the complete project and retry.')
    try:
        lock = os.open('.venv.install.lock', os.O_CREAT | os.O_EXCL | os.O_TEMPORARY)
    except FileExistsError:
        sys.exit('An installer is already running in this folder.')
    try:
        options = interpreters()
        if not options:
            sys.exit('Install standard x64 CPython 3.11 through 3.15 with venv and pip. '
                     'Check OVERLAY_PYTHON if set.')
        if not install(options):
            sys.exit('Setup failed. Check the errors above, network, package index and wheel availability.')
        print('Setup complete. Run run_auto.bat or run.bat.')
    finally:
        os.close(lock)


if __name__ == '__main__':
    try:
        main()
    except OSError as error:
        sys.exit(f'Setup failed: {error}. Close running overlay processes and check folder permissions.')

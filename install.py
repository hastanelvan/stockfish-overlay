"""Windows installer. Bootstrap with install.bat or a Python 3.9+ interpreter."""

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple
from uuid import uuid4

ENV = Path('.venv')
PYTHON = ENV / 'Scripts' / 'python.exe'
SUPPORTED = range(11, 16)
PIP = [PYTHON, '-I', '-m', 'pip', '--require-virtualenv', '--disable-pip-version-check',
       '--no-cache-dir', '--no-input']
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


def environment_entry():
    """Check entries in parent-first order, before probing any interpreter.

    A junction *above* the checkout is a valid alternate spelling of the
    checkout. An entry *inside* the environment can redirect setup elsewhere.
    """
    root = None
    for path in (ENV, ENV / 'Scripts', ENV / 'Scripts/python.exe', ENV / 'pyvenv.cfg',
                 ENV / 'Lib', ENV / 'Lib/site-packages'):
        try:
            info = path.lstat()
        except FileNotFoundError:
            if path == ENV:
                return None
            continue
        directory = path.name not in ('python.exe', 'pyvenv.cfg')
        expected = stat.S_ISDIR if directory else stat.S_ISREG
        if (not expected(info.st_mode)
                or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise OSError(f'Move the existing .venv file or link aside and retry ({path}).')
        if path == ENV:
            root = info
    return root


def check_identity(original):
    current = environment_entry()
    if current is None or not os.path.samestat(original, current):
        raise OSError('Environment changed during setup. Preserving it for manual recovery.')


def probe(command):
    try:
        result = subprocess.run([*command, '-I', '-c', PROBE], capture_output=True,
                                timeout=12, check=True)
        version, base, prefix, home, compatible = json.loads(result.stdout)
        if (compatible is True and isinstance(version, list) and len(version) == 3
                and all(type(n) is int for n in version)
                and version[0] == 3 and version[1] in SUPPORTED
                and all(Path(item).is_absolute() for item in (base, prefix, home))
                and Path(base).is_file()):
            return Interpreter(tuple(version), Path(base).resolve(), Path(prefix), Path(home))
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        return None


def private_environment():
    """Require one explicit, isolated venv configuration before testing for reuse.

    Python -I ignores the user site but still honors a venv that opts into
    system site packages. A second configuration next to python.exe can
    take precedence over the one at the environment root.
    """
    if not PYTHON.is_file() or os.path.lexists(PYTHON.with_name('pyvenv.cfg')):
        return False
    config = ENV / 'pyvenv.cfg'
    try:
        with config.open('rb') as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            return False
        values = []
        for line in raw.decode('utf-8').splitlines():
            key, sep, value = line.partition('=')
            if sep and key.strip().lower() == 'include-system-site-packages':
                values.append(value.strip().lower())
        return values == ['false']
    except (OSError, UnicodeError):
        return False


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
    if private_environment():
        yield [PYTHON]


def interpreters():
    environment_entry()
    found = {}
    for command in candidates():
        info = probe(command)
        if info:
            found.setdefault(info.base.resolve(), (info.base, info.version))
    return sorted(found.values(), key=lambda item: item[1], reverse=True)


def validate():
    environment_entry()
    subprocess.run([*PIP, 'check'], check=True, timeout=60)
    subprocess.run([PYTHON, '-I', '-c',
                    'import chess.engine, chess.svg, chess.pgn, cv2, numpy; '
                    'from PySide6 import QtCore, QtGui, QtWidgets, QtSvg'], check=True, timeout=60)


def environment_base():
    environment_entry()
    if not private_environment():
        return None
    info = probe([PYTHON])
    if not info or info.prefix.resolve() != ENV.resolve() or info.prefix.resolve() == info.home.resolve():
        return None
    return info.base


def reusable_base():
    base = environment_base()
    if not base:
        return None
    print('Checking the existing .venv offline. If pip reports missing versions here, '
          'setup will keep a backup and try a fresh install.', flush=True)
    try:
        # A successful dry run can mean "would install" from a local wheel
        # directory. Only an empty plan proves that both sets of pins match.
        result = subprocess.run(
            [*PIP, '--isolated', 'install', '--dry-run', '--quiet', '--report', '-',
             '--no-index', '--no-deps', '--only-binary=:all:',
             '-r', 'requirements-build.txt', '-r', 'requirements.txt'],
            stdout=subprocess.PIPE, check=True, timeout=60)
        report = json.loads(result.stdout)
        if not isinstance(report, dict) or report.get('version') != '1' or report.get('install') != []:
            return None
        validate()
        return base
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def display_path(path):
    # Redirected Windows stdout can use a code page that cannot represent
    # the checkout. A progress message must not interrupt backup or setup.
    encoding = getattr(sys.stdout, 'encoding', None) or 'utf-8'
    return str(path).encode(encoding, errors='backslashreplace').decode(encoding)


def install(options):
    backup = None
    existing = None
    entry = environment_entry()
    if entry is not None:
        existing = reusable_base()
        check_identity(entry)
        if existing and existing.resolve() == options[0][0].resolve():
            print('Reusing the verified .venv.')
            return True
    installed = False
    try:
        if entry is not None:
            # Windows venv launchers embed absolute paths. Build at the final
            # location. Restore even if the status output is interrupted.
            backup = ENV.rename(ENV.with_name('.venv.backup-' + uuid4().hex))
            print(f'Previous environment preserved at {display_path(backup)}', flush=True)
        for base, version in options:
            if existing and base.resolve() == existing.resolve():
                backup.rename(ENV)
                installed = True
                print(f'Reusing the verified .venv with {display_path(base)}.')
                return True
            print(f"Installing with Python {'.'.join(map(str, version))} at {display_path(base)}", flush=True)
            ENV.mkdir()
            created = ENV.lstat()
            try:
                check_identity(created)
                subprocess.run([base, '-I', '-m', 'venv', ENV], check=True, timeout=180)
                check_identity(created)
                selected = environment_base()
                if not selected or selected.resolve() != base.resolve():
                    raise OSError('The new environment uses an unexpected interpreter.')
                # Use ensurepip only for hash-pinned wheels. Start the reviewed pip
                # in a new process before processing the chess source archive.
                subprocess.run([*PIP, 'install', '--require-hashes', '--only-binary=:all:', '--no-deps',
                                '-r', 'requirements-build.txt'], check=True, timeout=300)
                check_identity(created)
                subprocess.run([*PIP, 'install', '--require-hashes', '--no-build-isolation',
                                '--only-binary=numpy,opencv-python-headless,PySide6-Essentials,shiboken6',
                                '-r', 'requirements.txt'], check=True, timeout=900)
                check_identity(created)
                validate()
                check_identity(created)
                installed = True
                return True
            except (OSError, subprocess.SubprocessError) as error:
                print(f'Installation failed with {base}: {error}', file=sys.stderr)
            finally:
                if not installed:
                    check_identity(created)
                    shutil.rmtree(ENV)
        return False
    finally:
        if not installed and backup is not None and backup.exists():
            if os.path.lexists(ENV):
                print(f'Recovery required. Previous environment at {backup}', file=sys.stderr)
            else:
                backup.rename(ENV)
                print('Restored the previous .venv.')


def main():
    os.chdir(Path(__file__).resolve().parent)
    os.environ['PYTHON_MANAGER_AUTOMATIC_INSTALL'] = 'false'
    os.environ.pop('PYLAUNCHER_ALLOW_INSTALL', None)
    os.environ.pop('PYLAUNCHER_ALWAYS_INSTALL', None)
    # pip starts the source build backend in another interpreter without
    # inheriting our -I flag. Do not borrow another project's paths or hooks.
    os.environ['PYTHONNOUSERSITE'] = '1'
    for key in ('PYTHONHOME', 'PYTHONPATH', 'PYTHONPYCACHEPREFIX', 'PYTHONUSERBASE',
                'PYTHONSTARTUP', 'PYTHONINSPECT'):
        os.environ.pop(key, None)
    os.environ['PIP_CONFIG_FILE'] = os.devnull
    for key in ('PIP_TARGET', 'PIP_PREFIX', 'PIP_USER', 'PIP_ROOT', 'PIP_PYTHON',
                'PIP_CONSTRAINT', 'PIP_REQUIREMENT', 'PIP_LOG', 'PIP_REPORT',
                'PIP_BUILD_TRACKER', 'PIP_DRY_RUN', 'PIP_BUILD_CONSTRAINT', 'PIP_CONFIG_SETTINGS',
                'PIP_TRUSTED_HOST', 'PIP_IGNORE_INSTALLED', 'PIP_NO_BUILD_ISOLATION'):
        os.environ.pop(key, None)
    for name in ('requirements.txt', 'requirements-build.txt'):
        if not Path(name).is_file():
            sys.exit(f'Missing {name}. Extract the complete project and retry.')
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
        print('Setup complete. Open run_study.bat for offline study. '
              'Use run_auto.bat or run.bat only for authorized practice.')
    finally:
        os.close(lock)


if __name__ == '__main__':
    try:
        main()
    except OSError as error:
        sys.exit(f'Setup failed: {error}. Close running overlay processes and check folder permissions.')

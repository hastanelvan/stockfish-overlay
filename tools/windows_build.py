"""Private native toolchain for Windows x64 source builds. Never install into the host."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from types import MappingProxyType

from tools import windows_job
from tools.msvc import SDK, TOOLSET, environment
from tools.package_inputs import MIB, ROOT, Destination, clean_name, digest, manifest, new_folder, reparse
from tools.windows_vision import KIT, short_path

NINJA = '3441b633c2fe2c494e958780ba0f4227b1327634'
NINJA_SHA256 = 'fb54955def7703dc14b3196c8bae06af1b033d6b0ec5f594e9727ab9fed0dd73'
TOOL_INPUTS = {KIT + '.zip', NINJA + '.tar.gz'}
TOOLS = {
    'k/bin/cmake.exe': 'b361b6cd4a59fbc81066214c286e22bdef04baafb29d942aa66620d3a17c11ae',
    'k/bin/cmcldeps.exe': '67035f5bf7c23b152722452e030762805b534f6f22ca0989ba72ef4580c90f78',
}
# Some Qt build helpers and the Clang parser canonicalize their input and
# decode it using different local code pages. Restrict the build tree only.
BUILD_PATH = re.compile(r'[a-zA-Z]:\\(?:[A-Za-z0-9_-]+\\)*[A-Za-z0-9_-]+')
EPOCH = '1796083200'

COMMON = {
    # Probe release settings too. Debug PDB generation can leave a compiler
    # helper alive past successful CMake configuration.
    'CMAKE_TRY_COMPILE_CONFIGURATION': 'Release',
    'CMAKE_MSVC_DEBUG_INFORMATION_FORMAT': '',
    'CMAKE_POLICY_DEFAULT_CMP0141': 'NEW',
    'CMAKE_BUILD_TYPE': 'Release',
    'CMAKE_FIND_USE_PACKAGE_REGISTRY': 'OFF',
    'CMAKE_FIND_USE_SYSTEM_PACKAGE_REGISTRY': 'OFF',
    'CMAKE_EXPORT_NO_PACKAGE_REGISTRY': 'ON',
    'CMAKE_EXPORT_PACKAGE_REGISTRY': 'OFF',
    'CMAKE_DISABLE_FIND_PACKAGE_Git': 'ON',
    'FETCHCONTENT_FULLY_DISCONNECTED': 'ON',
    'FETCHCONTENT_UPDATES_DISCONNECTED': 'ON',
}


def cmake_part(name: str) -> str | None:
    if not name.startswith(KIT + '/'):
        return None
    path = name.removeprefix(KIT + '/')
    if path in ('bin/cmake.exe', 'bin/cmcldeps.exe') or (
        path.startswith(('share/cmake-4.5/Modules/', 'share/cmake-4.5/Templates/'))
        and not path.endswith(('.bat', '.sh', '.ps1'))
    ):
        return path
    return None


def ninja_part(name: str) -> str | None:
    if not name.startswith(f'ninja-{NINJA}/'):
        return None
    path = name.partition('/')[2]
    if path in ('CMakeLists.txt', 'COPYING', 'README.md', 'VERSION', 'windows/ninja.manifest') or (
        path.startswith('src/') and path.endswith(('.cc', '.h', '.in', '.manifest', '.rc', '.c', '.hpp'))
    ):
        return path
    return None


def private_folder(path: Path) -> Path:
    if not path.is_absolute() or not BUILD_PATH.fullmatch(str(path)) or len(str(path)) > 64:
        raise ValueError('Use a new, short Windows build directory with only ASCII letters, digits, _ or -.')
    if path.parent.resolve(strict=True) != path.parent or path.is_relative_to(ROOT) or reparse(path.parent):
        raise ValueError('Use a direct build location outside the source tree.')
    # On Windows 3.15 this requests a protected ACL, including in a shared temp parent.
    path.mkdir(mode=0o700)
    if path.resolve(strict=True) != path or reparse(path):
        raise ValueError('Build directory changed.')
    return path


def options(values):
    return [
        f'-D{name}={value.as_posix() if isinstance(value, Path) else value}' for name, value in values.items()
    ]


class NativeBuild:
    def __init__(self, path: Path):
        if sys.platform != 'win32' or sys.maxsize <= 2**32 or sys.version_info[:3] != (3, 15, 2):
            raise RuntimeError('Use the reviewed Windows x64 CPython 3.15.2 toolchain.')
        # Even a multi-hour build uses exactly this immutable set of Input
        # values. A later edit of the lock cannot relabel an earlier extraction.
        self.inputs = MappingProxyType(manifest())
        work = self.work = private_folder(path)
        self.logs = new_folder(work / 'logs')
        self.index = 0
        self.cmake = work / 'k/bin/cmake.exe'
        self.ninja = work / 'nb/ninja.exe'
        binary = Path(sys._base_executable).resolve(strict=True)
        py = self.python = short_path(binary.parent) / binary.name
        if (
            not str(py).isascii()
            or ' ' in str(py)
            or py.resolve(strict=True) != binary
            or not (py.parent / 'libs/python315.lib').is_file()
        ):
            raise RuntimeError('A short local CPython path and development files are required.')
        env = self.env = environment(new_folder(work / 't'))
        self.nmake = Path(env['PATH'].split(os.pathsep)[0]) / 'nmake.exe'
        self.git = Path(env['PROGRAMFILES']) / 'Git/cmd/git.exe'
        cppwinrt = Path(env['PROGRAMFILES(X86)']) / 'Windows Kits/10/Include' / SDK / 'cppwinrt'
        for item in (self.nmake, cppwinrt / 'winrt/base.h'):
            if not item.is_file():
                raise FileNotFoundError(item)
        env['INCLUDE'] += os.pathsep + str(cppwinrt)
        home = new_folder(work / 'home')
        env.update(
            HOME=str(home),
            USERPROFILE=str(home),
            HOMEDRIVE=home.drive,
            HOMEPATH=str(home)[2:],
            LOCALAPPDATA=str(new_folder(work / 'local')),
            APPDATA=str(new_folder(work / 'roaming')),
            FETCHCONTENT_FULLY_DISCONNECTED='ON',
            CMAKE_BUILD_PARALLEL_LEVEL='2',
            CMAKE_INSTALL_PARALLEL_LEVEL='2',
            GIT_CONFIG_NOSYSTEM='1',
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CEILING_DIRECTORIES=str(work),
            GIT_TERMINAL_PROMPT='0',
            PYTHONSAFEPATH='1',
            PIP_NO_INDEX='1',
            PIP_DISABLE_PIP_VERSION_CHECK='1',
            PYTHONHASHSEED='0',
            SOURCE_DATE_EPOCH=EPOCH,
            QT_QPA_PLATFORM='offscreen',
            VSLANG='1033',
        )
        self.add_path(self.cmake.parent)
        maps = [(work, '/b'), (py.parent, '/python'), (binary.parent, '/python')]
        flags = '/O2 /Ob2 /DNDEBUG /Brepro /experimental:deterministic /guard:cf /utf-8 /Zc:__cplusplus '
        flags += ' '.join(f'"/pathmap:{src}={alias}"' for src, alias in maps)
        link = '/INCREMENTAL:NO /Brepro /GUARD:CF /CETCOMPAT /PDBALTPATH:%_PDB%'
        self.native = COMMON | {
            'CMAKE_C_FLAGS_RELEASE': flags,
            'CMAKE_CXX_FLAGS_RELEASE': flags,
            'CMAKE_SHARED_LINKER_FLAGS_RELEASE': link,
            'CMAKE_EXE_LINKER_FLAGS_RELEASE': link,
            'CMAKE_MODULE_LINKER_FLAGS_RELEASE': link,
        }

    def add_path(self, *paths):
        self.env['PATH'] = os.pathsep.join([*map(str, paths), self.env['PATH']])

    def run(self, args, *, cwd=None, timeout=600):
        self.index += 1
        log = self.logs / f'{self.index:02}-{args[0].stem}.log'
        print('Starting', log.name, flush=True)
        start = time.monotonic()
        with log.open('xb') as output:
            result = windows_job.run(
                list(map(str, args)),
                cwd=cwd or self.work,
                env=self.env,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                timeout=timeout,
                creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS,
            )
        print(
            'Finished', log.name, result.returncode, round(time.monotonic() - start, 2), 'seconds', flush=True
        )
        result.check_returncode()
        return log

    def bootstrap(self, cache):
        lock = self.inputs
        Destination(self.work / 'k').archive(lock[KIT + '.zip'], cache, cmake_part)
        Destination(self.work / 'n').archive(lock[NINJA + '.tar.gz'], cache, ninja_part)
        for file, sha in TOOLS.items():
            if digest(self.work / file) != sha:
                raise ValueError(f'Unexpected compiler helper {file}.')
        folder = self.ninja.parent
        flags = self.native | {
            'CMAKE_INSTALL_PREFIX': self.work / 'unused',
            'BUILD_TESTING': 'OFF',
            'NINJA_CLANG_TIDY': 'OFF',
            'NINJA_BUILD_BINARY': 'ON',
            'CMAKE_MAKE_PROGRAM': self.nmake,
        }
        self.run([self.cmake, '-S', self.work / 'n', '-B', folder, '-G', 'NMake Makefiles', *options(flags)])
        self.run([self.cmake, '--build', folder, '--target', 'ninja'])
        if digest(self.ninja) != NINJA_SHA256:
            raise ValueError('Review the new Ninja binary before executing it.')
        result = self.run([self.ninja, '--version'])
        if result.read_bytes().strip() != b'1.13.2':
            raise ValueError('Unexpected Ninja version.')
        print('Build tool SHA-256', digest(self.ninja), flush=True)
        self.add_path(folder, self.python.parent)


def record(build: NativeBuild, name: str, selection: dict[str, Path], sources: set[str], details: dict):
    """Bind the selected relative names and file digests to the locked inputs."""
    work, locked = build.work, build.inputs
    if name not in ('numpy', 'qt') or not TOOL_INPUTS <= sources:
        raise ValueError('Unknown or incomplete native build receipt.')
    rows = {}
    for rel, path in sorted(selection.items()):
        clean_name(rel)
        if (
            not path.is_relative_to(work)
            or path.resolve(strict=True) != path
            or reparse(path)
            or not path.is_file()
            or path.stat().st_size > 40 * MIB
        ):
            raise ValueError(f'Invalid build output for {rel}.')
        data = path.read_bytes()
        if path.suffix == '.py':
            compile(data, rel, 'exec')
        elif path.suffix in ('.pyd', '.dll'):
            # x64 PE32+, ASLR, high-entropy addresses and NX.
            if len(data) < 64 or data[:2] != b'MZ':
                raise ValueError(f'Invalid native image for {rel}.')
            pe = int.from_bytes(data[60:64], 'little')
            if (
                data[pe : pe + 6] != b'PE\0\0\x64\x86'
                or data[pe + 24 : pe + 26] != b'\x0b\x02'
                or int.from_bytes(data[pe + 94 : pe + 96], 'little') & 0x160 != 0x160
            ):
                raise ValueError(f'Unexpected architecture or memory protection flags for {rel}.')
        else:
            raise ValueError(f'Unexpected output type for {rel}.')
        lowered = data.lower()
        for marker in (str(work), work.as_posix(), '\\Users\\', '/Users/'):
            if any(marker.lower().encode(codec) in lowered for codec in ('utf-8', 'utf-16le')):
                raise ValueError(f'Private path in {rel}.')
        rows[rel] = {
            'file': clean_name(path.relative_to(work).as_posix()),
            'size': len(data),
            'sha256': hashlib.sha256(data).hexdigest(),
        }
    if not rows or digest(work / 'nb/ninja.exe') != NINJA_SHA256:
        raise ValueError('Incomplete or unverified native build.')
    output = work / (clean_name(name) + '.json')
    result = {
        'component': name,
        'inputs': {key: locked[key].sha256 for key in sources},
        'python': sys.version.split()[0],
        'msvc': TOOLSET,
        'sdk': SDK,
        'ninja': NINJA_SHA256,
        'options': details,
        'files': rows,
    }
    current = manifest()
    if any(current.get(key) != locked[key] for key in sources):
        raise ValueError('The native build inputs changed. Review the lock and rebuild.')
    with output.open('x', encoding='utf-8', newline='\n') as file:
        json.dump(result, file, indent=2, sort_keys=True, allow_nan=False)
        file.write('\n')
    print(name, len(rows), 'files. Receipt SHA-256', digest(output), flush=True)
    return output

"""Build a private Windows OpenCV module from the locked source. No installer or network."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import windows_job
from tools.msvc import environment
from tools.package_inputs import MIB, ROOT, Destination, Input, digest, manifest, new_folder, reparse
from tools.windows_integrity import inventory, tree

KIT = 'cmake-4.5.2-windows-x86_64'
SOURCE = 'opencv_python_headless-4.14.0.94'
# The 29 members under numpy/_core/include in the pinned CPython 3.15
# Windows x64 wheel. These headers are needed only on the build machine.
NUMPY_HEADERS = '9be0b916e8caf3de29370c83c8a497ba8bdae25ed05930c3d11bf152d3b8e158'


def numpy_headers(include: Path) -> str:
    if not include.is_absolute() or include.resolve(strict=True) != include:
        raise ValueError('Use a direct NumPy include directory.')
    files = {name: digest(path) for name, path in tree(include).items()}
    fingerprint = hashlib.sha256(inventory(files)).hexdigest()
    if fingerprint != NUMPY_HEADERS:
        raise ValueError('NumPy build headers differ from the reviewed include tree.')
    return fingerprint


@dataclass(frozen=True)
class Prepared:
    work: Path
    source: Input
    cmake: Input

    def check_lock(self):
        current = manifest()
        if current.get(SOURCE + '.tar.gz') != self.source or current.get(KIT + '.zip') != self.cmake:
            raise ValueError('The OpenCV build inputs changed after extraction.')

    def record(self, binary: Path, include: Path):
        if (
            binary.resolve(strict=True) != binary
            or reparse(binary)
            or not binary.is_file()
            or not 0 < binary.stat().st_size <= 40 * MIB
            or not binary.is_relative_to(self.work / 'build')
        ):
            raise ValueError('Unexpected OpenCV build output.')
        raw = binary.read_bytes()
        lowered = raw.lower()
        if any(
            marker.encode(codec) in lowered
            for marker in ('users/', 'users\\')
            for codec in ('ascii', 'utf-16-le')
        ):
            raise RuntimeError('A local path remains in the compiled binary. Review the build maps.')
        data = {
            'file': binary.relative_to(self.work).as_posix(),
            'sha256': hashlib.sha256(raw).hexdigest(),
            'size': len(raw),
            'input': self.source.sha256,
            'cmake': self.cmake.sha256,
            'numpy_headers': numpy_headers(include),
        }
        self.check_lock()
        with (self.work / 'opencv.json').open('x', encoding='utf-8', newline='\n') as output:
            json.dump(data, output, indent=2, sort_keys=True)
            output.write('\n')
        print(data)


def short_path(path: Path) -> Path:
    """NMake also spells header paths with the Windows short directory names."""
    import ctypes
    from ctypes import wintypes

    short_name = ctypes.WinDLL('kernel32').GetShortPathNameW
    short_name.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD)
    short_name.restype = wintypes.DWORD
    directory = ctypes.create_unicode_buffer(32768)
    length = short_name(str(path), directory, len(directory))
    if not 0 < length < len(directory):
        raise ValueError('Could not resolve the build path.')
    return Path(directory.value)


def prepare(cache: Path, work: Path):
    inputs = manifest()
    work = new_folder(work)

    def cmake_part(name):
        if not name.startswith(KIT + '/'):
            return None
        rel = name.removeprefix(KIT + '/')
        if rel == 'bin/cmake.exe' or (
            rel.startswith(('share/cmake-4.5/Modules/', 'share/cmake-4.5/Templates/'))
            and not rel.endswith(('.bat', '.sh', '.ps1'))
        ):
            return rel
        return None

    def cv_part(name):
        if not name.startswith(SOURCE + '/opencv/'):
            return None
        rel = name.removeprefix(SOURCE + '/opencv/')
        if rel.startswith(('.', 'samples/', 'apps/', 'platforms/android/')):
            return None
        if rel.startswith(('doc/', 'data/')) and rel not in ('doc/CMakeLists.txt', 'data/CMakeLists.txt'):
            return None
        if rel.startswith('modules/') and not rel.startswith(
            ('modules/core/', 'modules/imgproc/', 'modules/python/')
        ):
            return None
        if rel.startswith('3rdparty/') and not rel.startswith(
            ('3rdparty/zlib/', '3rdparty/zlib-ng/', '3rdparty/include/', '3rdparty/dlpack/')
        ):
            return None
        return rel

    cmake = Destination(work / 'kit')
    cmake.archive(inputs[KIT + '.zip'], cache, cmake_part)
    cv = Destination(work / 'src')
    cv.archive(inputs[SOURCE + '.tar.gz'], cache, cv_part)
    # An upstream fallback must never fetch additional build inputs.
    module = work / 'src/cmake/OpenCVDownload.cmake'
    text = module.read_text(encoding='utf-8')
    hook = 'function(ocv_download)'
    if text.count(hook) != 1:
        raise ValueError('Re-audit the upstream download helper.')
    module.write_text(
        text.replace(hook, hook + '\n  message(FATAL_ERROR "Unpinned download disabled")'),
        encoding='utf-8',
        newline='\n',
    )
    # The upstream static Windows binding unconditionally enables debug data,
    # which records a private PDB path even in release builds.
    binding = work / 'src/modules/python/common.cmake'
    text = binding.read_text(encoding='utf-8')
    debug = '/NODEFAULTLIB:atlsd.lib /DEBUG"'
    if text.count(debug) != 1:
        raise ValueError('Re-audit the upstream linker settings.')
    binding.write_text(text.replace(debug, '/NODEFAULTLIB:atlsd.lib"'), encoding='utf-8', newline='\n')
    print(f'Prepared {len(cmake.entries)} CMake files and {len(cv.entries)} OpenCV files.')
    return Prepared(work, inputs[SOURCE + '.tar.gz'], inputs[KIT + '.zip'])


def compile_step(work: Path, env, name: str, command: list):
    log = work / (name + '.log')
    with log.open('xb') as output:
        result = windows_job.run(
            list(map(str, command)),
            cwd=work,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            timeout=600 if name == 'configure' else 7200,
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS,
        )
    if result.returncode:
        raise RuntimeError(f'{name} failed with status {result.returncode}. See {log.name}')


def build(prepared: Prepared, configure_only=False):
    import numpy

    if sys.platform != 'win32' or sys.version_info[:2] != (3, 15) or numpy.__version__ != '2.5.5':
        raise RuntimeError('Use the locked Windows x64 CPython 3.15 environment.')
    prepared.check_lock()
    include = Path(numpy.get_include())
    numpy_headers(include)
    work = prepared.work
    kit = work / 'kit/bin/cmake.exe'
    src, out = work / 'src', work / 'build'
    temp = new_folder(work / 'temp')
    env = environment(temp)
    python = Path(sys.base_prefix)
    mappings = [
        (path.as_posix(), name)
        for location, name in ((work, 'opencv'), (Path(sys.prefix), 'python'), (python, 'cpython'))
        for path in (location, short_path(location))
    ]
    flags = (
        '/O2 /Ob2 /DNDEBUG /D_USE_MATH_DEFINES /utf-8 /Brepro /experimental:deterministic /guard:cf '
        + ' '.join(f'"/pathmap:{path}={alias}"' for path, alias in mappings)
    )
    options = {
        'CMAKE_INSTALL_PREFIX': work / 'private',
        'CMAKE_BUILD_TYPE': 'Release',
        # CMake's default debug probes start the MSVC PDB server, which
        # outlives configure. Test the same configuration that we ship.
        'CMAKE_TRY_COMPILE_CONFIGURATION': 'Release',
        'CMAKE_USER_MAKE_RULES_OVERRIDE': ROOT / 'windows/direct-link.cmake',
        'BUILD_INFO_SKIP_TIMESTAMP': 'ON',
        'CMAKE_POLICY_VERSION_MINIMUM': '3.5',
        'CMAKE_FIND_USE_PACKAGE_REGISTRY': 'OFF',
        'CMAKE_FIND_USE_SYSTEM_PACKAGE_REGISTRY': 'OFF',
        'CMAKE_DISABLE_FIND_PACKAGE_Git': 'ON',
        'CMAKE_CXX_FLAGS_RELEASE': flags,
        'CMAKE_C_FLAGS_RELEASE': flags,
        'CMAKE_MODULE_LINKER_FLAGS_RELEASE': '/INCREMENTAL:NO /Brepro /GUARD:CF /CETCOMPAT /PDBALTPATH:cv2.pdb',
        'BUILD_LIST': 'core,imgproc,python3',
        'BUILD_opencv_python3': 'ON',
        'BUILD_ZLIB': 'ON',
        'BUILD_WITH_STATIC_CRT': 'OFF',
        'OPENCV_SKIP_PYTHON_LOADER': 'ON',
        'OPENCV_PYTHON3_VERSION': '3.15',
        'PYTHON3_EXECUTABLE': Path(sys.executable),
        'PYTHON3_INCLUDE_DIR': python / 'include',
        'PYTHON3_LIBRARY': python / 'libs/python315.lib',
        'PYTHON3_NUMPY_INCLUDE_DIRS': include,
        'PYTHON3_PACKAGES_PATH': work / 'private',
        'CPU_BASELINE': 'SSE2',
        'CPU_DISPATCH': '',
    }
    cmake = (src / 'CMakeLists.txt').read_text(encoding='utf-8')
    disabled = re.findall(r'OCV_OPTION\((WITH_[A-Za-z0-9_]+)', cmake)
    disabled.extend(
        (
            'BUILD_opencv_apps',
            'BUILD_opencv_python2',
            'BUILD_SHARED_LIBS',
            'BUILD_TESTS',
            'BUILD_PERF_TESTS',
            'BUILD_EXAMPLES',
            'BUILD_DOCS',
            'BUILD_JAVA',
            'ENABLE_PRECOMPILED_HEADERS',
            'ENABLE_IMPL_COLLECTION',
            'ENABLE_CCACHE',
            'ENABLE_PYLINT',
            'ENABLE_FLAKE8',
            'INSTALL_CREATE_DISTRIB',
            'INSTALL_TESTS',
        )
    )
    options.update(dict.fromkeys(disabled, 'OFF'))
    definitions = [f'-D{k}={v.as_posix() if isinstance(v, Path) else v}' for k, v in options.items()]

    compile_step(work, env, 'configure', [kit, '-G', 'NMake Makefiles', '-S', src, '-B', out, *definitions])
    report = (work / 'configure.log').read_text(encoding='utf-8', errors='replace')
    modules = re.search(r'To be built:\s*([^\r\n]+)', report)
    if not modules or set(modules[1].split()) != {'core', 'imgproc', 'python3'}:
        raise RuntimeError('Unexpected OpenCV module set. Review configure.log.')
    config = (out / 'cvconfig.h').read_text(encoding='utf-8')
    if re.search(r'^#define HAVE_(?:IPP|ITT|FFMPEG|OPENCL|TBB|CUDA|QUIRC)', config, re.MULTILINE):
        raise RuntimeError('Unexpected optional library. Review cvconfig.h.')
    # Normalise only generated strings. Preserve actual build settings in the
    # report while keeping the builder's temporary and home paths private.
    for metadata in (out / 'opencv_data_config.hpp', out / 'modules/core/version_string.inc'):
        data = metadata.read_text(encoding='utf-8')
        for path, public in mappings:
            data = data.replace(path, public)
        metadata.write_text(data, encoding='utf-8', newline='\n')
    prepared.check_lock()
    numpy_headers(include)
    if configure_only:
        return
    compile_step(
        work, env, 'compile', [kit, '--build', out, '--config', 'Release', '--target', 'opencv_python3']
    )
    binaries = list(out.rglob('cv2*.pyd'))
    if len(binaries) != 1:
        raise RuntimeError('Expected a single compiled cv2 module.')
    prepared.record(binaries[0], include)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--prepare-only', action='store_true')
    parser.add_argument('--configure-only', action='store_true')
    args = parser.parse_args()
    output = prepare(args.cache, args.work)
    if not args.prepare_only:
        build(output, args.configure_only)

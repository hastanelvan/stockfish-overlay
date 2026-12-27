"""Offline Windows Qt and PySide build. Write exclusively into a new private build tree."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import windows_qt_inputs as inputs
from tools.package_inputs import digest, reparse
from tools.windows_build import TOOLS, NativeBuild, options, record

BASE = {
    'FEATURE_windeployqt': 'OFF',
    'FEATURE_concurrent': 'OFF',
    'FEATURE_dbus': 'OFF',
    'FEATURE_network': 'OFF',
    'FEATURE_printsupport': 'OFF',
    'FEATURE_sql': 'OFF',
    'FEATURE_testlib': 'OFF',
    'FEATURE_gui': 'ON',
    'FEATURE_widgets': 'ON',
    'FEATURE_xml': 'ON',
    'FEATURE_accessibility': 'ON',
    'FEATURE_openssl': 'OFF',
    'FEATURE_vulkan': 'OFF',
    'FEATURE_system_png': 'OFF',
    'FEATURE_system_jpeg': 'OFF',
    'FEATURE_system_zlib': 'OFF',
    'FEATURE_system_pcre2': 'OFF',
    'FEATURE_system_harfbuzz': 'OFF',
    'FEATURE_directwrite': 'ON',
    'FEATURE_directwrite3': 'ON',
    'QT_BUILD_EXAMPLES_AS_EXTERNAL': 'OFF',
}
SBOM = {
    'QT_SBOM_GENERATE_SPDX_V2_JSON': 'OFF',
    'QT_SBOM_VERIFY_SPDX_V2': 'OFF',
    'QT_SBOM_VERIFY_CYDX_V1_6': 'OFF',
    'QT_SBOM_GENERATE_CYDX_V1_6': 'OFF',
    'QT_SBOM_GENERATE_SPDX_V2': 'ON',
    'QT_GENERATE_SBOM': 'ON',
}


class Build(NativeBuild):
    def __init__(self, path: Path):
        super().__init__(path)
        self.qt = self.work / 'qt'
        self.sdk = self.work / 'sdk'
        self.gen = self.work / 'shiboken6_generator'

    def prepare(self, cache):
        if not self.git.is_file():
            raise FileNotFoundError(self.git)
        self.bootstrap(cache)
        inputs.prepare(self.work, cache, self.git, self.run, self.inputs)

    def component(self, source: str, directory: str, prefix: Path, settings: dict):
        work = self.work
        build = work / directory
        if build.exists():
            raise FileExistsError(build)
        print('Configuring', source, flush=True)
        flags = (
            self.native
            | SBOM
            | {
                'CMAKE_MAKE_PROGRAM': self.ninja,
                'CMAKE_INSTALL_PREFIX': prefix,
                'CMAKE_UNITY_BUILD': 'OFF',
                'CMAKE_CXX_SCAN_FOR_MODULES': 'OFF',
                'CMAKE_JOB_POOLS': 'compile=2;link=1',
                'CMAKE_JOB_POOL_COMPILE': 'compile',
                'CMAKE_JOB_POOL_LINK': 'link',
            }
            | settings
        )
        self.run([self.cmake, '-G', 'Ninja', '-S', work / source, '-B', build, *options(flags)])
        resource_scanner(work, build, prepare=True)
        check_plan(work, build, prefix)
        self.run([self.ninja, '-C', build, '-j', '2', '-k', '1'], timeout=9000)
        resource_scanner(work, build)
        check_plan(work, build, prefix)
        self.run([self.cmake, '--install', build, '--prefix', prefix, '--config', 'Release'])
        files = (build / 'install_manifest.txt').read_text(encoding='utf-8').splitlines()
        if not files:
            raise ValueError('Empty staging manifest.')
        for entry in files:
            path = Path(entry)
            if not path.resolve(strict=True).is_relative_to(prefix) or not path.is_file() or reparse(path):
                raise ValueError('Unexpected staged file.')
        print('Staged', source, len(files), 'files', flush=True)

    def framework(self):
        qt = self.qt
        self.add_path(qt / 'bin')
        shared = {
            'BUILD_SHARED_LIBS': 'ON',
            'QT_BUILD_TESTS': 'OFF',
            'QT_BUILD_EXAMPLES': 'OFF',
            'QT_BUILD_EXAMPLES_BY_DEFAULT': 'OFF',
            'QT_BUILD_BENCHMARKS': 'OFF',
            'QT_BUILD_MANUAL_TESTS': 'OFF',
            'QT_BUILD_DOCS': 'OFF',
            'QT_BUILD_DOC_SNIPPETS': 'OFF',
            'QT_BUILD_TOOLS_BY_DEFAULT': 'ON',
            'Python3_EXECUTABLE': self.python,
        }
        self.component('base', 'bb', qt, shared | BASE)
        inputs.verify_patched(self.work / 'base')
        extra = shared | {'CMAKE_PREFIX_PATH': qt, 'Qt6_DIR': qt / 'lib/cmake/Qt6'}
        self.component('svg', 'bv', qt, extra)
        self.component(
            'image',
            'bi',
            qt,
            extra
            | {
                'FEATURE_jasper': 'OFF',
                'FEATURE_mng': 'OFF',
                'FEATURE_tiff': 'OFF',
                'FEATURE_webp': 'ON',
                'FEATURE_system_webp': 'OFF',
            },
        )

    def bindings(self):
        qt, sdk, py = self.qt, self.sdk, self.python
        self.add_path(sdk / 'bin')
        common = {
            'CMAKE_PREFIX_PATH': qt.as_posix() + ';' + sdk.as_posix(),
            'Qt6_DIR': qt / 'lib/cmake/Qt6',
            'Shiboken6Tools_DIR': self.gen / 'lib/cmake/Shiboken6Tools',
            'BUILD_TESTS': 'OFF',
            'ENABLE_ICECC': 'OFF',
            'FORCE_LIMITED_API': 'ON',
            'STANDALONE': 'ON',
            'PYTHON_SITE_PACKAGES': sdk / 'site',
            'DISABLE_DOCSTRINGS': 'ON',
            'QFP_NO_OVERRIDE_OPTIMIZATION_FLAGS': 'ON',
            'Python_EXECUTABLE': py,
            'Python_ROOT_DIR': py.parent,
            'Python_INCLUDE_DIR': py.parent / 'include',
            'Python_LIBRARY': py.parent / 'libs/python315.lib',
            'SHIBOKEN_WRAPPER_HOST_QT_LIB_PATH': self.gen,
            'SHIBOKEN_WRAPPER_HOST_CLANG_LIB_PATH': self.gen,
            # The generator's Clang uses the SDK's stddef.h. Select its builtin
            # offsetof in constant expressions without changing MSVC flags.
            'SHIBOKEN_GENERATOR_EXTRA_FLAGS': '--clang-option=-D_CRT_USE_BUILTIN_OFFSETOF',
        }
        # generate_pyi.py imports the build tree. PySide looks for the
        # Shiboken DLL under this exact sibling name before importing it.
        self.component('py/sources/shiboken6', 'shiboken6', sdk, common)
        self.component(
            'py/sources/pyside6',
            'bp',
            sdk,
            common
            | {
                'MODULES': 'Core;Gui;Widgets;Svg',
                'Shiboken6_DIR': sdk / 'lib/cmake/Shiboken6',
            },
        )


# Extra checks on the generated instructions from reviewed, digest-pinned inputs.
# These catch recipe drift. They cannot sandbox an untrusted CMake project.
UNEXPECTED = re.compile(
    r'\b(?:wget|curl|git|reg|cscript|wscript|pwsh|powershell|winget|setx|rundll32|msiexec|pip|'
    r'bitsadmin|certutil)(?:\.exe)?(?:\s|")|https?://',
    re.I,
)


def resource_scanner(work: Path, build: Path, *, prepare=False):
    """Check CMake 4.5.2's Ninja RC helper. Only fill an empty short path.

    GetShortPathNameW can fail below a private directory whose parent does
    not permit enumeration. The canonical build path is already shell safe.
    No SDK, upstream source, or global CMake files are modified.
    """
    rules = build / 'CMakeFiles/rules.ninja'
    scanner = work / 'k/bin/cmcldeps.exe'
    if (
        reparse(rules)
        or not rules.resolve(strict=True).is_relative_to(build)
        or reparse(scanner)
        or scanner.resolve(strict=True) != scanner
        or digest(scanner) != TOOLS['k/bin/cmcldeps.exe']
    ):
        raise ValueError('Unexpected CMake resource scanner or rule file.')
    raw = rules.read_bytes()
    empty = b'  command =  RC $in $DEP_FILE $out '
    match = b' RC $in $DEP_FILE $out '
    found = 0
    replacements = 0
    lines = raw.splitlines(keepends=True)
    for i, line in enumerate(lines):
        if match not in line:
            continue
        if prepare and line.startswith(empty):
            line = lines[i] = line.replace(
                empty, b'  command = ' + scanner.as_posix().encode('utf-8') + match, 1
            )
            replacements += 1
        tool = line.partition(match)[0].removeprefix(b'  command = ')
        if not tool or Path(tool.decode('utf-8')).resolve(strict=True) != scanner:
            raise ValueError('Missing or redirected CMake resource scanner.')
        found += 1
    if build.name == 'bb' and not found:
        raise ValueError('Missing QtBase resource rules.')
    if replacements:
        rules.write_bytes(b''.join(lines))
        print('Restored verified RC scanner in', replacements, 'generated rules', flush=True)


def staging_operations(script: Path, prefix: Path) -> int:
    """Accept only the staging operations emitted by the pinned CMake build."""
    data = script.read_text(encoding='utf-8')
    for call in re.findall(r'\bexecute_process\s*\((.*?\))', data, re.S | re.I):
        if not call.lstrip().startswith('COMMAND "CMAKE_STRIP-NOTFOUND" '):
            raise ValueError('Unexpected staging command.')
    for call in re.findall(r'\bconfigure_file\s*\((.*?)\)', data, re.S | re.I):
        if not re.fullmatch(
            r'"[^"]+/qt_sbom/(?:pyside6-[a-z]+/)?staging-[\w-]+\.spdx\.in"\s+"\$\{QT_SBOM_OUTPUT_PATH\}"',
            call.strip(),
        ):
            raise ValueError('Unexpected staging configuration.')
    local = script.parent.as_posix()
    manifests = {
        f'"{local}/{name}" "$' + '{CMAKE_INSTALL_MANIFEST_CONTENT}"'
        for name in ('install_local_manifest.txt', '$' + '{CMAKE_INSTALL_MANIFEST}')
    }
    count = 0
    matched_glob = False
    for operation, params in re.findall(r'\bfile\s*\(\s*(\w+)\b([^)]*)\)', data, re.S | re.I):
        args = ' '.join(params.split())
        if operation == 'WRITE' and args in manifests:
            continue
        if operation == 'DIFFERENT':
            continue
        if operation == 'GLOB' and re.fullmatch(
            r'_cmake_old_config_files "\$ENV\{DESTDIR\}\$\{CMAKE_INSTALL_PREFIX\}/lib/(?:wheels/)?cmake/\w[\w.+-]*/[\w.+-]+\*\.cmake"',
            args,
        ):
            matched_glob = True
            continue
        if operation == 'REMOVE' and matched_glob and args == '$' + '{_cmake_old_config_files}':
            matched_glob = False
            continue
        if operation == 'CREATE_LINK' and re.fullmatch(
            r'"\$\{qt_full_install_prefix\}/bin/[\w.-]+\.exe" "\$\{qt_full_install_prefix\}/bin/[\w.-]+\.exe" COPY_ON_ERROR',
            args,
        ):
            continue
        if operation == 'MAKE_DIRECTORY' and re.fullmatch(
            r'"\$ENV\{DESTDIR\}\$\{CMAKE_INSTALL_PREFIX\}/(?:share/)?sbom(?:/[\w-]+)?"', args
        ):
            continue
        match = re.match(r'DESTINATION\s+"([^"]+)"', args)
        if operation != 'INSTALL' or not match:
            raise ValueError(f'Unexpected staging operation {operation}.')
        expanded = match[1].replace('$' + '{CMAKE_INSTALL_PREFIX}', prefix.as_posix())
        if not Path(expanded).is_relative_to(prefix) or '..' in Path(expanded).parts or '$' in expanded:
            raise ValueError('Unexpected staging path.')
        count += 1
    return count


def check_plan(work: Path, build: Path, prefix: Path):
    if (
        prefix not in (work / 'qt', work / 'sdk')
        or build.parent != work
        or build.resolve(strict=True) != build
        or prefix.resolve() != prefix
        or prefix.exists()
        and reparse(prefix)
        or any(reparse(p) for p in prefix.rglob('*'))
    ):
        raise ValueError('Use a direct, private staging path.')
    cache = (build / 'CMakeCache.txt').read_text(encoding='utf-8')
    if f'CMAKE_INSTALL_PREFIX:PATH={prefix.as_posix()}\n' not in cache:
        raise ValueError('Unexpected staging prefix.')
    if not (build / 'build.ninja').is_file():
        raise ValueError('Missing build plan.')
    for path in build.rglob('*.ninja'):
        for line in path.read_text(encoding='utf-8').splitlines():
            if re.match(r' *(?:command|COMMAND|PRE_LINK|POST_BUILD|PRE_BUILD) *=', line) and UNEXPECTED.search(
                line
            ):
                raise ValueError(f'Review external build command in {path.name}.')
    targets = sum(staging_operations(script, prefix) for script in build.rglob('cmake_install.cmake'))
    if not targets:
        raise ValueError('No staging instructions.')


def select(work: Path):
    files = {}
    for path in inputs.QT | inputs.SHIBOKEN:
        _, name = path.split('/', 1)
        if name.startswith('plugins/'):
            file = work / 'qt' / name
        elif name.startswith('Qt6') and name.endswith('.dll'):
            file = work / 'qt/bin' / name
        elif name.endswith('.dll'):
            file = work / 'sdk/bin' / name
        else:
            file = work / 'sdk/site' / path
        files[path] = file
    return files


def complete(build: Build):
    work = build.work
    inputs.verify_patched(work / 'base')
    return record(
        build,
        'qt',
        select(work),
        inputs.INPUTS,
        {
            'version': inputs.VERSION,
            'qtbase_after_patch': inputs.PATCHED,
            'module_list': ['Core', 'Gui', 'Svg', 'Widgets'],
            'build_type': 'Release',
            'embedded_python': 'source',
            'network': False,
            'accessibility': True,
            'directwrite': True,
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    args = parser.parse_args()
    build = Build(args.work)
    build.prepare(args.cache)
    build.framework()
    build.bindings()
    complete(build)


if __name__ == '__main__':
    main()

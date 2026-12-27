"""Build Windows NumPy directly from the pinned sdist with the bundled LAPACK routines."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.package_inputs import Destination, digest, new_folder, reparse
from tools.windows_build import TOOL_INPUTS, NativeBuild, record

NUMPY = 'numpy-2.5.5.tar.gz'
CYTHON = 'cython-3.3.2.tar.gz'
MESON = 'src/vendored-meson/meson/meson.py'
MESON_HASH = 'a84abd47e78259ea318a48163bcc3bc4e686c447e6cac4e20a709e1db6b187f0'
INPUTS = {*TOOL_INPUTS, NUMPY, CYTHON}


def num_source(name):
    if not name.startswith(NUMPY.removesuffix('.tar.gz') + '/'):
        return None
    p = name.split('/', 1)[1]
    if p.endswith(('.exe', '.dll', '.so', '.bat', '.ps1', '.cmd', '.sh', '.pyd', '.pth')):
        return None
    if p.startswith(('numpy/', 'meson_cpu/', 'vendored-meson/meson/mesonbuild/')) or p in (
        'meson.build',
        'meson.options',
        'pyproject.toml',
        'LICENSE.txt',
        'PKG-INFO',
        'vendored-meson/meson/meson.py',
        'vendored-meson/meson/COPYING',
    ):
        return p


def cy_source(name):
    if not name.startswith(CYTHON.removesuffix('.tar.gz') + '/'):
        return None
    p = name.split('/', 1)[1]
    if p in ('cython.py', 'LICENSE.txt', 'COPYING.txt', 'PKG-INFO'):
        return p
    if (
        p.startswith('Cython/')
        and '/Tests/' not in p
        and '/tests/' not in p
        and p.endswith(
            (
                '.py',
                '.pyx',
                '.pxd',
                '.pxi',
                '.pyi',
                '.h',
                '.hpp',
                '.c',
                '.cpp',
                '.dat',
                '.txt',
                '.cc',
                '.json',
                '.pyx.in',
                '.inc',
            )
        )
    ):
        return p


def configure(build):
    work = build.work
    py = build.python
    env = build.env
    # MSVC /? uses the Windows locale. CPython 3.15 defaults to UTF-8,
    # which failed to decode the Turkish toolchain's compiler identification.
    # Do not search the Qt kit for external numeric libraries.
    env['PATH'] = os.pathsep.join(p for p in env['PATH'].split(os.pathsep) if p != str(build.cmake.parent))
    env.update(
        NINJA=str(build.ninja),
        NINJA_STATUS='[%f/%t] ',
        CC='cl',
        CXX='cl',
        AR='lib',
        CYTHON_CACHE_DIR=str(work / 't/cythoncache'),
        PKG_CONFIG_LIBDIR=str(work / 'no-pkg'),
        PKG_CONFIG_PATH='',
        CMAKE_PREFIX_PATH=str(work / 'no-cmake'),
        PIP_NO_INDEX='1',
        PYTHONHASHSEED='0',
        PYTHONUTF8='0',
        GIT_CONFIG_NOSYSTEM='1',
        VSCMD_ARG_TGT_ARCH='x64',
        VSCMD_ARG_HOST_ARCH='x64',
    )
    src = work / 'src'
    cython = work / 'cy/cython.py'
    meson = work / MESON
    for f, expected in (
        (meson, MESON_HASH),
        (cython, '3932423f417f7de71058cb0638f243b8553b6eb33549c2400131fa7a4f7c868e'),
    ):
        if digest(f) != expected:
            raise ValueError('Unexpected entry point')
    paths = [(work, '/b'), (py.parent, '/python'), (py.parent.resolve(), '/python')]
    flags = [
        '/Brepro',
        '/experimental:deterministic',
        '/guard:cf',
        '/utf-8',
        *(f'/pathmap:{root}={alias}' for root, alias in paths),
    ]
    link = ['/INCREMENTAL:NO', '/Brepro', '/GUARD:CF', '/CETCOMPAT', '/PDBALTPATH:%_PDB%']
    lines = [
        '[binaries]',
        f"cython = ['{py.as_posix()}', '-I', '-S', '-B', '{cython.as_posix()}']",
        f"python = '{py.as_posix()}'",
        '[built-in options]',
    ]

    def values(x):
        return '[' + ', '.join("'" + k + "'" for k in x) + ']'

    for lang in ['c', 'cpp']:
        lines += [f'{lang}_args = {values(flags)}', f'{lang}_link_args = {values(link)}']
    native = work / 'native.ini'
    with native.open('x', encoding='ascii') as out:
        out.write('\n'.join(lines) + '\n')
    prefix = work / 'stage'
    build.run([py, '-I', '-S', '-B', cython, '--version'])
    build.run([py, '-I', '-S', '-B', '-X', 'utf8=0', meson, '--version'])
    build.run(
        [
            py,
            '-I',
            '-S',
            '-B',
            '-X',
            'utf8=0',
            meson,
            'setup',
            '--wrap-mode=nodownload',
            '--backend=ninja',
            '--buildtype=release',
            '--prefix',
            prefix,
            '--native-file',
            native,
            '-Db_ndebug=true',
            '-Db_vscrt=md',
            '-Dblas=none',
            '-Dlapack=none',
            '-Dallow-noblas=true',
            work / 'b',
            src,
        ],
        timeout=900,
    )
    print('Configured NumPy', digest(work / 'b/build.ninja'))


def check_plan(work: Path):
    b = work / 'b'
    nin = (b / 'build.ninja').read_text(encoding='utf-8')
    for row in nin.splitlines():
        if re.match(r'^\s*(?:COMMAND|command)\s*=', row) and re.search(
            r'(?i)\b(?:reg|msiexec|ftp|choco|powershell|pwsh|curl|wget|pip3?|winget|cscript|setx|'
            r'certutil|netsh|wmic|rundll32|git|vcpkg|start|explorer)(?:\.exe)?(?:\s|\$|")|https?://',
            row,
        ):
            raise ValueError('Review external command in NumPy build plan.')
    assert_internal_linalg((b / 'numpy/__config__.py').read_text(encoding='utf-8'), nin)
    check_install(work)


def assert_internal_linalg(config: str, plan: str):
    for name in ('blas', 'lapack'):
        pattern = r'"' + name + r'":\s*\{\s*"name":\s*"none",\s*"found":\s*False,'
        if len(re.findall(pattern, config)) != 1:
            raise ValueError('Expected NumPy internal BLAS and LAPACK routines.')
    if 'lapack_lite' not in plan or re.search(
        r'(?i)\b(?:[a-z0-9_-]*blas[a-z0-9_-]*|(?:lib)?lapack|mkl[a-z0-9_-]*)\.(?:lib|dll)\b', plan
    ):
        raise ValueError('Check NumPy link targets.')


def check_install(work):
    b = work / 'b/meson-info'
    prefix = work / 'stage'
    data = json.loads((b / 'intro-installed.json').read_bytes())
    plans = json.loads((b / 'intro-install_plan.json').read_bytes())
    if os.path.lexists(prefix) or not data:
        raise ValueError('Fresh private prefix required')
    for output in data.values():
        if not Path(output).is_relative_to(prefix / 'Lib/site-packages/numpy') or '..' in Path(output).parts:
            raise ValueError('Install destination outside build')
    if set(plans) != {'targets', 'python', 'configure', 'install_subdirs'}:
        raise ValueError('Unexpected installation kinds')
    for group in plans.values():
        for entry in group.values():
            name = entry['destination'].replace('\\', '/')
            if (
                not name.startswith('{py_platlib}/numpy/')
                or ':' in name
                or '//' in name
                or '..' in name.split('/')
                or entry['tag'] not in ('runtime', 'devel', 'tests', 'python-runtime')
            ):
                raise ValueError('Unexpected installation instruction ' + name)
    return len(data)


def stage(build):
    work = build.work
    prefix = work / 'stage'
    count = check_install(work)
    print('Reviewed', count, 'declared install paths')
    py = build.python
    meson = work / MESON
    if digest(meson) != MESON_HASH:
        raise ValueError('Meson changed')
    build.run(
        [
            py,
            '-I',
            '-S',
            '-B',
            '-X',
            'utf8=0',
            meson,
            'install',
            '-C',
            work / 'b',
            '--no-rebuild',
            '--tags',
            'runtime,python-runtime',
        ]
    )
    files = list(prefix.rglob('*'))
    for f in files:
        if reparse(f) or not f.resolve().is_relative_to(prefix):
            raise ValueError('Reparse point')
    print('staged', sum(1 for f in files if f.is_file()))
    return prefix / 'Lib/site-packages/numpy'


def public_config(src, work, py):
    text = src.read_text(encoding='utf-8')
    roots = [(work, '<build>'), (py.parent, '<python>'), (py.parent.resolve(), '<python-install>')]
    changes = 0
    result = []
    for line in text.splitlines(keepends=True):
        old = line
        for path, tag in roots:
            for form in (str(path), path.as_posix()):
                line = line.replace(form, tag)
        if line != old:
            if not line.strip().startswith(('"args": r"', '"commands": r"', '"path": r"')):
                raise ValueError('Review the generated NumPy path metadata.')
            changes += 1
        result.append(line)
    if changes != 4 or re.search(r'(?i)[a-z]:[\\/]', ''.join(result)):
        raise ValueError('Unexpected build path metadata')
    header = '# Stockfish Overlay local build. Absolute compiler paths replaced by labels on 2026-12-27.\n'
    data = header + ''.join(result)
    compile(data, '__config__.py', 'exec')
    return data


def select(src: Path, work: Path, py: Path):
    # Meson installs generated configuration containing absolute paths. Keep
    # the original in the private evidence tree. Emit a separate text copy.
    config = new_folder(work / 'metadata') / '__config__.py'
    public = public_config(src / '__config__.py', work, py)
    with config.open('x', encoding='utf8', newline='\n') as out:
        out.write(public)
    rows = {}
    for f in src.rglob('*'):
        if reparse(f):
            raise ValueError('Indirect staged member.')
        rel = f.relative_to(src).as_posix()
        if f.suffix.lower() in ('.dll', '.exe', '.pth'):
            raise ValueError(f'Unexpected runtime component {rel}.')
        if f.is_file() and runtime_module(rel):
            rows['numpy/' + rel] = config if rel == '__config__.py' else f
    if (
        len(rows) != 165
        or sum(p.suffix == '.pyd' for p in rows.values()) != 13
        or not {'numpy/__init__.py', 'numpy/__config__.py', 'numpy/version.py'} <= rows.keys()
    ):
        raise ValueError('Review NumPy payload selection.')
    return rows


def runtime_module(rel: str):
    return (
        rel.endswith(('.py', '.pyd'))
        and 'tests' not in rel.split('/')
        and not rel.startswith('f2py/')
        and '_tests.' not in rel
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    args = parser.parse_args()
    build = NativeBuild(args.work)
    work = build.work
    build.bootstrap(args.cache)
    items = build.inputs
    Destination(work / 'src').archive(items[NUMPY], args.cache, num_source)
    Destination(work / 'cy').archive(items[CYTHON], args.cache, cy_source)
    configure(build)
    check_plan(work)
    build.run([build.ninja, '-C', work / 'b', '-j', '2', '-k', '1'], timeout=3000)
    check_plan(work)
    staged = stage(build)
    record(
        build,
        'numpy',
        select(staged, work, build.python),
        INPUTS,
        {
            'version': '2.5.5',
            'blas': 'internal',
            'lapack': 'lapack_lite',
            'build_type': 'release',
            'runtime': 'md',
            'cython': '3.3.2',
            'meson': '1.12.1 (vendored)',
        },
    )


if __name__ == '__main__':
    main()

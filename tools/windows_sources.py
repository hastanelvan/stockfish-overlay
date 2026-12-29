"""Prepare corresponding sources alongside the local Windows review build."""

from __future__ import annotations

import hashlib
import io
import os
import re
import subprocess
from pathlib import Path

from release_info import VERSION
from tools import stockfish_archive
from tools.package_inputs import MIB, ROOT, Destination, clean_name, digest, manifest, new_folder, reparse
from tools.windows_integrity import INVENTORY, inventory, verify_archive, verify_tree
from tools.windows_runtime import MODULES, PROJECT_FILES, RESOURCES, check_runtime, copy_file, text_file

NET = 'nn-1a298aa575a0.nnue'
NET_SHA256 = '1a298aa575a085434d29027978dc36867fe9c5bcea9376654b7a8eba1e52dfc2'
# Exact selection from the verified Stockfish 19 universal archive and its exported network.
STOCKFISH_SOURCES = 'a251ffcc4316cf8f72c76ec51b61ac1f579bfafeaf778b7db3c0bd0139ad8452'
# Independent record of the 20 reviewed upstream roles, names and hashes.
# Re-audit the corresponding sources before updating this digest.
UPSTREAM_SOURCES = 'cfd26e1fe0b2c4f6ad2a5640b9d149333be686f9f8fa2600c9bfdb3772cf0af6'
COMPANION_INFO = (
    'Stockfish Overlay source companion for local review\n'
    'Read project/THIRD_PARTY_NOTICES.md and project/docs/windows.md before distribution.\n'
    'Project sources and build scripts are under project. REVISION records their Git commit.\n'
    'Upstream source archives and the CPython inventory are under upstream.\n'
    'Stockfish 19 sources, scripts, credits and the original NNUE weights are under stockfish.\n'
    'Restore executable bits on shell scripts when using a Unix toolchain.\n'
    'See stockfish/README.md for the engine build and LCZero data acknowledgment.\n'
    'For the offline build, obtain the platform and build tools separately as documented in\n'
    'project/docs/windows.md. Verify downloaded inputs against project/windows/inputs.json.\n'
)
LEGAL = ('LICENSE', 'THIRD_PARTY_NOTICES.md', 'windows/README.txt')
CODE_SUFFIXES = {
    '.py',
    '.txt',
    '.md',
    '.json',
    '.yml',
    '.toml',
    '.png',
    '.svg',
    '.pgn',
    '.bat',
    '.c',
    '.rc',
    '.cmake',
}
REQUIRED = {
    *LEGAL,
    *RESOURCES,
    *(name + '.py' for name in MODULES),
    'windows/inputs.json',
    'windows/launcher.c',
    'windows/portable.c',
    'windows/launcher.rc',
    'windows/libf2c.txt',
    'windows/desktop_start.py',
    'windows/direct-link.cmake',
    'tools/stockfish_archive.py',
    'tools/windows_bundle.py',
    'tools/windows_build.py',
    'tools/windows_numpy.py',
    'tools/windows_qt.py',
    'tools/windows_qt_inputs.py',
    'tools/windows_dependencies.py',
    'tools/windows_sources.py',
    'tools/windows_runtime.py',
    'tools/windows_vision.py',
    'tools/windows_notices.py',
    'tools/windows_integrity.py',
    'tools/windows_job.py',
    'tools/windows_msi.py',
    'tools/windows_msi_audit.py',
    'tools/msvc.py',
    'tools/windows_launcher.py',
    'tools/windows_standalone.py',
    'tools/windows_fetch.py',
    'tools/package_inputs.py',
    'install.py',
    'docs/windows.md',
    'requirements.txt',
    'requirements-build.txt',
}


def selection(paths):
    names = set()
    for path in paths:
        name = clean_name(path)
        if name in ('.gitignore', 'AGENTS.md'):
            continue
        if (
            (name != 'LICENSE' and Path(name).suffix not in CODE_SUFFIXES)
            or (
                name.endswith('.json')
                and name != 'windows/inputs.json'
                and not name.startswith('docs/evidence/')
            )
            or '/' in name
            and not name.startswith(
                ('windows/', 'tools/', 'tests/', 'docs/', 'examples/', 'assets/', '.github/workflows/')
            )
        ):
            raise ValueError(f'Unreviewed source input: {name}')
        names.add(name)
    if missing := REQUIRED.difference(names):
        raise ValueError(f'Missing build sources: {sorted(missing)}')
    return sorted(names)


def source_bytes(path: Path) -> bytes:
    if reparse(path) or not path.is_file() or path.stat().st_size > 12 * MIB:
        raise ValueError(f'Invalid project source {path.name!r}.')
    if path.suffix == '.png':
        return path.read_bytes()
    text = path.read_text(encoding='utf-8')
    if path.suffix == '.bat':
        text = text.replace('\n', '\r\n')
    return text.encode('utf-8')


def project_payload(revision: str) -> dict[str, str]:
    """Bind the normalized project files before any native staging starts."""
    expected = {'REVISION': hashlib.sha256((revision + '\n').encode('ascii')).hexdigest()}
    for destination, relative in PROJECT_FILES.items():
        path = ROOT / relative
        if path.resolve(strict=True) != path:
            raise ValueError(f'Indirect application source {relative!r}.')
        expected[destination] = hashlib.sha256(source_bytes(path)).hexdigest()
    return expected


def check_sources(sources: dict, files: dict):
    """Require the reviewed build recipes, notices and corresponding application code."""
    revision, expected = snapshot()
    paths = selection(name[8:] for name in sources if name.startswith('project/'))
    if paths != expected or files.get('REVISION') != hashlib.sha256((revision + '\n').encode()).hexdigest():
        raise ValueError('Source selection or revision differs from the reviewed project.')
    for name in paths:
        path = ROOT / name
        if (
            not path.resolve(strict=True).is_relative_to(ROOT)
            or hashlib.sha256(source_bytes(path)).hexdigest() != sources['project/' + name]
        ):
            raise ValueError(f'Source companion differs from checkout at {name!r}.')
    stockfish = {name: sha for name, sha in sources.items() if name.startswith('stockfish/')}
    if hashlib.sha256(inventory(stockfish)).hexdigest() != STOCKFISH_SOURCES:
        raise ValueError('Stockfish source inventory differs from the reviewed distribution.')
    check_runtime(files)
    required = {
        'REVISION': files['REVISION'],
        'README.txt': hashlib.sha256(COMPANION_INFO.encode()).hexdigest(),
        'stockfish/src/' + NET: NET_SHA256,
        **{'project/' + path: files[name] for name, path in PROJECT_FILES.items()},
        **{'upstream/' + item.filename: item.sha256 for item in source_inputs()},
    }
    if (
        not required.items() <= sources.items()
        or sources.keys() - required.keys() - stockfish.keys() - {'project/' + p for p in paths} - {INVENTORY}
        or files['engine/stockfish.exe'] != stockfish_archive.ENGINE_SHA256
    ):
        raise ValueError('Source archive and portable runtime disagree.')


def check_pair(build: Path, report: dict, files: dict):
    """Before authoring an MSI, re-read both ZIPs and bind the inputs to each other."""
    release = report['diagnostic']['version']
    if release != VERSION or not re.fullmatch(r'1\.0\.0-rc\.[1-9][0-9]{0,4}', release):
        raise ValueError('Unexpected review release.')
    prefix = 'Stockfish-Overlay-' + release
    portable, sources = prefix + '-windows-x64-portable.zip', prefix + '-sources.zip'
    folder = build / 'artifacts'
    if reparse(folder) or set(report['files']) != {portable, sources}:
        raise ValueError('Unexpected review artifacts.')
    listing = folder / INVENTORY
    if reparse(listing) or listing.stat().st_size > 1024 or listing.read_bytes() != inventory(report['files']):
        raise ValueError('Invalid archive checksums.')
    for name in (portable, sources):
        if reparse(folder / name) or digest(folder / name) != report['files'][name]:
            raise ValueError('Archive digest mismatch.')
    if verify_archive(folder / portable) != files:
        raise ValueError('Portable archive and staging disagree.')
    check_sources(verify_archive(folder / sources), files)


def source_inputs():
    selected = [
        item
        for item in manifest().values()
        if item.role in ('source', 'opencv') or item.filename.startswith('chess-')
    ]
    contents = inventory({item.role + '/' + item.filename: item.sha256 for item in selected})
    if hashlib.sha256(contents).hexdigest() != UPSTREAM_SOURCES:
        raise ValueError('The upstream source set differs from the approved roles, names and hashes.')
    return selected


def snapshot():
    """Use only tracked files in a reviewed commit, or a verified source archive."""
    if not (ROOT / '.git').exists():
        if ROOT.name != 'project' or not (ROOT.parent / 'REVISION').is_file():
            raise RuntimeError('Build from a clean checkout or from an extracted source companion.')
        inventory = verify_tree(ROOT.parent)
        revision = (ROOT.parent / 'REVISION').read_text(encoding='ascii').strip()
        paths = [name.removeprefix('project/') for name in inventory if name.startswith('project/')]
    else:

        def git(*args):
            result = subprocess.run(
                ['git', '--no-optional-locks', *args],
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                check=True,
                timeout=45,
            )
            return result.stdout.decode('utf-8')

        revision = git('rev-parse', '--verify', 'HEAD').strip()
        git('diff', '--no-ext-diff', '--quiet', revision, '--', '.')
        paths = git('ls-tree', '-rz', '--name-only', revision).rstrip('\0').split('\0')
    if not re.fullmatch('[0-9a-f]{40}', revision):
        raise ValueError('Invalid revision record.')
    return revision, selection(paths)


def network(executable: Path, scratch: Path):
    """Export the official embedded weights for an offline rebuild of the engine."""
    if digest(executable) != stockfish_archive.ENGINE_SHA256:
        raise ValueError('Stockfish executable changed.')
    target = new_folder(scratch / 'network')
    win = Path(os.environ['SystemRoot'])
    env = {'SystemRoot': str(win), 'PATH': str(win / 'System32'), 'TEMP': str(target), 'TMP': str(target)}
    result = subprocess.run(
        [executable],
        cwd=target,
        env=env,
        input=f'export_net {NET}\nquit\n'.encode('ascii'),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW,
        timeout=60,
        check=False,
    )
    with (scratch / 'export.log').open('xb') as output:
        output.write(result.stdout)
    result.check_returncode()
    return target / NET


def engine_source(output: Destination, cache: Path, net: Path):
    def choose(name):
        if not name.startswith('stockfish/'):
            return None
        relative = name.removeprefix('stockfish/')
        if relative in (
            'AUTHORS',
            'Copying.txt',
            'CITATION.cff',
            'README.md',
            'CONTRIBUTING.md',
            'Top CPU Contributors.txt',
        ) or relative.startswith(('scripts/', 'src/')):
            return name
        return None

    item = manifest()[stockfish_archive.ARCHIVE]
    output.archive(item, cache, choose)
    for file in (
        'stockfish/src/Makefile',
        'stockfish/src/evaluate.h',
        'stockfish/Copying.txt',
        'stockfish/AUTHORS',
        'stockfish/README.md',
    ):
        if not (output.base / file).is_file():
            raise ValueError(f'Missing engine source {file}.')
    if NET not in (output.base / 'stockfish/src/evaluate.h').read_text(encoding='utf-8'):
        raise ValueError('Stockfish weights do not match the release source.')
    copy_file(output, 'stockfish/src/' + NET, net, NET_SHA256)


def companion(output: Destination, cache: Path, net: Path, revision: str, paths: list[str]):
    text_file(output, 'REVISION', revision + '\n')
    for name in paths:
        path = ROOT / name
        if not path.resolve(strict=True).is_relative_to(ROOT):
            raise ValueError(f'Invalid project source {name}.')
        data = source_bytes(path)
        output.write('project/' + name, len(data), io.BytesIO(data))
    for item in source_inputs():
        with item.open(cache) as src:
            output.write('upstream/' + item.filename, os.fstat(src.fileno()).st_size, src)
    engine_source(output, cache, net)
    text_file(output, 'README.txt', COMPANION_INFO)

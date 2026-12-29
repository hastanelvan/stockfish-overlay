"""Build and test a local Windows review package using only verified offline inputs."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from release_info import ENGINE_DIGEST, VERSION
from tools import stockfish_archive, windows_job
from tools.package_inputs import MIB, ROOT, Destination, digest, manifest, new_folder
from tools.windows_dependencies import inspect
from tools.windows_integrity import archive, inventory, seal, verify_tree
from tools.windows_launcher import EXE, build
from tools.windows_notices import notices
from tools.windows_runtime import (
    SITE,
    application,
    check_runtime,
    copy_source,
    engine,
    runtime,
    text_file,
    vision,
)
from tools.windows_sources import check_sources, companion, network, project_payload, snapshot, source_inputs

LABEL = 'Stockfish-Overlay-' + VERSION
# Two clean MSVC builds in different work directories produced these bytes.
# Check independently of the local build record before importing native code.
VISION_SHA256 = '1cfd8f3e357f6f61e866c6937b220ee2fb6ab846b4d582d6d3b7ac8ae43b6e74'


def diagnostic(directory: Path, scratch: Path):
    """Both entry points must work offline, including launch from an unrelated cwd."""
    commands = [
        (
            'embedded',
            [directory / 'runtime/python.exe', '-I', '-B', '-X', 'utf8', '-m', 'desktop_start', '--self-test'],
            0,
        ),
        ('launcher', [directory / EXE, '--self-test'], 0),
        ('unexpected-argument', [directory / EXE, '--invalid-option'], 87),
    ]
    win = Path(os.environ['SystemRoot'])
    env = {
        'TEMP': str(scratch),
        'TMP': str(scratch),
        'SystemRoot': str(win),
        'WINDIR': str(win),
        'PATH': str(win / 'System32'),
        'QT_QPA_PLATFORM': 'offscreen',
        'PYTHONPATH': str(scratch / 'ignored'),
        'QT_PLUGIN_PATH': str(scratch / 'ignored'),
    }
    for name, command, expected in commands:
        log = scratch / (name + '.log')
        with log.open('xb') as output:
            result = windows_job.run(
                command,
                cwd=scratch,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=80,
            )
        if result.returncode != expected:
            raise RuntimeError(f'{name} exited with {result.returncode}. See {log.name}.')
    details = json.loads((scratch / 'embedded.log').read_text(encoding='utf-8').splitlines()[-1])
    required = dict(
        version=VERSION,
        python='3.15.3',
        qt='6.12.1',
        chess='1.11.2',
        numpy='2.5.5',
        vision='4.14.0',
        engine='Stockfish 19',
        sha256_provider='Windows CNG',
        candidates=3,
        image='black-bottom',
        profile='round-trip',
        game='italian-game.pgn',
        child_exit=0,
        tracking='opening-e4-both-turns',
        app_local_crt=6,
    )
    if not required.items() <= details.items() or not 1 <= details['depth'] <= 10:
        raise ValueError('Unexpected offline diagnostic result.')
    return details


def stage(
    destination: Destination,
    cache: Path,
    native: Path,
    cv: Path,
    qt: Path,
    numpy: Path,
    scratch: Path,
    revision: str,
):
    runtime(destination, cache, qt, numpy)
    application(destination, native)
    vision(destination, cv)
    if digest(destination.base / SITE / 'cv2.pyd') != VISION_SHA256:
        raise ValueError('Unreviewed OpenCV build. Inspect the toolchain, source and module before use.')
    engine(destination, cache, scratch)
    notices(destination, cache)
    for source, name in (
        ('THIRD_PARTY_NOTICES.md', 'THIRD_PARTY_NOTICES.md'),
        ('windows/README.txt', 'README.txt'),
        ('windows/inputs.json', 'licenses/input-lock.json'),
    ):
        copy_source(destination, name, ROOT / source)
    text_file(destination, 'REVISION', revision + '\n')
    seal(destination.base)
    files = verify_tree(destination.base)
    check_runtime(files)
    return files


def bundle(cache: Path, cv: Path, qt: Path, numpy: Path, work: Path):
    if sys.platform != 'win32' or sys.version_info[:2] != (3, 15):
        raise RuntimeError('Use the Windows x64 CPython 3.15 build environment.')
    work = new_folder(work)
    revision, paths = snapshot()
    expected = project_payload(revision)
    source_inputs()
    for item in manifest().values():
        if item.role == 'reference':
            continue
        with item.open(cache):
            pass
    if ENGINE_DIGEST != stockfish_archive.ENGINE_SHA256:
        raise ValueError('Inconsistent engine digests.')
    native = build(work / 'native')
    scratch = new_folder(work / 'checks')
    output = new_folder(work / 'artifacts')
    portable = Destination(work / 'portable')
    initial = stage(portable, cache, native, cv, qt, numpy, scratch, revision)
    binaries = inspect(portable.base, initial, scratch)
    if (
        not expected.items() <= initial.items()
        or snapshot() != (revision, paths)
        or project_payload(revision) != expected
        or verify_tree(portable.base) != initial
    ):
        raise ValueError('Project or staged files changed before diagnostics.')
    result = diagnostic(portable.base, scratch)
    if verify_tree(portable.base) != initial:
        raise ValueError('The diagnostic modified the portable payload.')
    source = Destination(work / 'sources', limit=1400 * MIB, file_limit=300 * MIB)
    net = network(portable.base / 'engine/stockfish.exe', scratch)
    companion(source, cache, net, revision, paths)
    seal(source.base)
    check_sources(verify_tree(source.base), initial)
    if snapshot() != (revision, paths):
        raise RuntimeError('Project changed during packaging.')
    files = {}
    for folder, suffix in [(portable.base, 'windows-x64-portable'), (source.base, 'sources')]:
        target = output / f'{LABEL}-{suffix}.zip'
        archive(folder, target)
        files[target.name] = digest(target)
    with (output / 'SHA256SUMS').open('xb') as listing:
        listing.write(inventory(files))
    report = dict(
        images=binaries,
        revision=revision,
        files=files,
        diagnostic=result,
        payload_files=len(initial),
        launcher=initial[EXE],
        inventory=initial['SHA256SUMS'],
        engine=initial['engine/stockfish.exe'],
    )
    with (work / 'review.json').open('x', encoding='utf-8') as data:
        json.dump(report, data, indent=2, sort_keys=True)
    print(json.dumps(report, sort_keys=True))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--vision', type=Path, required=True)
    parser.add_argument('--qt', type=Path, required=True)
    parser.add_argument('--numpy', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    args = parser.parse_args()
    bundle(args.cache, args.vision, args.qt, args.numpy, args.work)

"""Compile the verified portable tree into one offline tracking application."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from release_info import VERSION
from tools.package_inputs import digest, new_folder
from tools.windows_integrity import INVENTORY, inventory, verify_tree
from tools.windows_launcher import build
from tools.windows_runtime import check_runtime
from tools.windows_sources import project_payload, snapshot


def embed(payload: Path, work: Path):
    """Embed only the sealed application and reviewed runtime, using fixed Windows resources."""
    revision, _ = snapshot()
    files = verify_tree(payload)
    check_runtime(files)
    if not project_payload(revision).items() <= files.items():
        raise ValueError('The portable application must match the current source checkpoint.')
    folders = {Path('.')}
    for name in files:
        folders.update(Path(name).parents)
    lines = [
        f'#define PAYLOAD_ID L"{files[INVENTORY][:24]}"',
        'static const wchar_t *const directories[] = {',
    ]
    for folder in sorted(folders - {Path('.')}, key=lambda p: (len(p.parts), str(p))):
        lines.append(f'    L{json.dumps(str(folder))},')
    lines += ['};', 'static const PayloadFile payload[] = {']
    with (work / 'launcher.rc').open('a', encoding='utf-8', newline='\n') as resources:
        resources.write('\n')
        for number, name in enumerate(sorted(files), 1000):
            # Local numeric resource names keep build paths out of the PE.
            source = payload / name
            target = work / f'{number}.bin'
            shutil.copyfile(source, target)
            if digest(target) != files[name]:
                raise ValueError(f'Changed input during embedding: {name}')
            size = target.stat().st_size
            if size:
                resources.write(f'{number} RCDATA "{target.name}"\n')
            lines.append(f'    {{L{json.dumps(str(Path(name)))}, {size}, {number}}},')
    lines.append('};')
    (work / 'payload.h').write_text('\n'.join(lines) + '\n', encoding='ascii')


def standalone(payload: Path, work: Path):
    work = new_folder(work)
    exe = build(work / 'native', payload=payload)
    output = new_folder(work / 'artifacts')
    target = output / f'Stockfish-Overlay-{VERSION}-windows-x64.exe'
    shutil.copyfile(exe, target)
    (output / 'SHA256SUMS').write_bytes(inventory({target.name: digest(target)}))
    print(target)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--payload', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    args = parser.parse_args()
    standalone(args.payload, args.work)

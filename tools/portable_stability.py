"""Run one offscreen endurance workload against an independently verified portable build.

Use its runtime/python.exe with -I -S -B. Trust the package and this external QA checkout before
launching the interpreter. No source checkout or instrument is added to the shipped runtime.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

QA = Path(__file__).resolve().parents[1]


def verify(portable: Path, revision: str, inventory: str):
    from tools.windows_integrity import INVENTORY, verify_tree

    if not re.fullmatch('[a-f0-9]{40}', revision) or not re.fullmatch('[a-f0-9]{64}', inventory):
        raise ValueError('Use the complete revision and inventory SHA-256 from the reviewed build.')
    files = verify_tree(portable)
    if (
        files.get(INVENTORY) != inventory
        or files.get('REVISION') != hashlib.sha256((revision + '\n').encode('ascii')).hexdigest()
    ):
        raise ValueError('The portable payload does not match the requested review build.')
    return files


def check_imports(portable: Path, files: dict):
    # The measurement wheel, fixtures and test drivers are external. Never
    # accept an application module or a native dependency from that checkout.
    for relative in files:
        if relative.startswith('app/') and relative.endswith('.py'):
            module = sys.modules.get(Path(relative).stem)
            if module is not None and Path(module.__file__).resolve() != portable / relative:
                raise RuntimeError(f'Wrong application module {relative}')
    for name in ('chess', 'numpy', 'cv2', 'PySide6', 'shiboken6'):
        module = sys.modules.get(name)
        if module is not None and not Path(module.__file__).resolve().is_relative_to(portable / 'runtime'):
            raise RuntimeError(f'Wrong dependency {name}')


def track(portable: Path, files: dict, args):
    from desktop_start import initialize

    initialize(True)
    import chess
    import cv2
    import numpy
    import PySide6
    import shiboken6

    from release_info import ENGINE_DIGEST

    args.engine = portable / 'engine/stockfish.exe'
    if files.get('engine/stockfish.exe') != ENGINE_DIGEST:
        raise ValueError('Unexpected engine digest.')
    args.output = args.evidence
    sys.path.append(str(args.instrument.resolve(strict=True)))
    try:
        import psutil
    finally:
        sys.path.pop()
    if psutil.__version__ != '7.2.2' or not Path(psutil.__file__).resolve().is_relative_to(args.instrument):
        raise RuntimeError('Use the reviewed psutil measurement wheel.')
    sys.path.append(str(QA / 'tests'))
    from tools.stability import run

    check_imports(portable, files)
    run(
        args,
        versions={
            'chess': chess.__version__,
            'numpy': numpy.__version__,
            'cv2': cv2.__version__,
            'PySide6': PySide6.__version__,
            'shiboken6': shiboken6.__version__,
            'psutil': psutil.__version__,
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('tracking', 'study'))
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--instrument', type=Path, required=True)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--inventory', required=True)
    parser.add_argument('--seconds', type=int, required=True)
    parser.add_argument('--interval', type=int, default=120)
    args = parser.parse_args()
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        parser.error('Use the reviewed portable interpreter with -I -S -B.')
    if not 0 < args.seconds <= 172800 or not 1 <= args.interval <= 1800:
        parser.error('Invalid interval or duration.')
    runtime = Path(sys.executable).resolve().parent
    portable = runtime.parent
    args.instrument = args.instrument.resolve(strict=True)
    if runtime.name != 'runtime' or args.evidence.resolve().is_relative_to(portable):
        parser.error('Provide a new evidence directory outside the portable build.')
    # Preserve the interpreter search order, with packaged app code first.
    sys.path.append(str(QA))
    files = verify(portable, args.commit, args.inventory)
    from desktop_start import APP, RUNTIME

    if APP != portable / 'app' or RUNTIME != runtime:
        raise RuntimeError('Unexpected application roots.')
    try:
        if args.mode == 'tracking':
            track(portable, files, args)
        else:
            from tools.study_stability import run

            run(args)
    finally:
        check_imports(portable, files)
        if verify(portable, args.commit, args.inventory) != files:
            raise RuntimeError('The sealed package changed during endurance testing.')
    print(f'Verified {args.mode} inventory and imports for {args.commit}')


if __name__ == '__main__':
    main()

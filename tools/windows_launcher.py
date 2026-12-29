"""Compile the tiny Windows entry point and its multiresolution icon in a fresh directory."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.msvc import environment
from tools.package_inputs import ROOT, new_folder

EXE = 'Stockfish Overlay.exe'
ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)


def icon_bytes(svg: Path) -> bytes:
    from PySide6.QtCore import QBuffer, QIODevice, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    renderer = QSvgRenderer(str(svg))
    if not renderer.isValid():
        raise ValueError('Invalid application icon.')
    table = bytearray(struct.pack('<HHH', 0, 1, len(ICON_SIZES)))
    data = bytearray()
    for side in ICON_SIZES:
        icon = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
        icon.fill(Qt.GlobalColor.transparent)
        with QPainter(icon) as painter:
            renderer.render(painter)
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not icon.save(buffer, 'PNG'):
            raise ValueError('Could not encode icon.')
        png = bytes(buffer.data())
        table += struct.pack(
            '<BBBBHHII', side % 256, side % 256, 0, 0, 1, 32, len(png), 6 + 16 * len(ICON_SIZES) + len(data)
        )
        data += png
    return bytes(table + data)


def version_header(version: str, *, standalone: bool = False) -> str:
    field = r'(0|[1-9][0-9]{0,4})'
    match = re.fullmatch(r'\.'.join([field] * 3) + r'(?:-rc\.([1-9][0-9]{0,4}))?', version)
    if not match or any(int(part) > 65535 for part in match.groups('0')):
        raise ValueError('Expected a release or release candidate version.')
    flags = 'VS_FF_PRERELEASE' if match[4] else '0'
    filename = f'Stockfish-Overlay-{version}-windows-x64.exe' if standalone else EXE
    return (
        f'#define RELEASE_VERSION {",".join(match.groups("0"))}\n'
        f'#define RELEASE_DISPLAY "{version}\\0"\n'
        f'#define RELEASE_FLAGS {flags}\n'
        f'#define RELEASE_FILENAME "{filename}\\0"\n'
    )


def build(work: Path, *, payload: Path | None = None) -> Path:
    from release_info import VERSION

    work = new_folder(work)
    env = environment(new_folder(work / 'tmp'))
    compiler, sdk, *_ = map(Path, env['PATH'].split(os.pathsep))
    for source in ('launcher.c', 'launcher.rc'):
        shutil.copyfile(ROOT / 'windows' / source, work / source)
    if payload is not None:
        from tools.windows_standalone import embed

        embed(payload, work)
        shutil.copyfile(ROOT / 'windows/portable.c', work / 'portable.c')
    header = version_header(VERSION, standalone=payload is not None)
    (work / 'version.h').write_text(header, encoding='ascii', newline='\n')
    (work / 'overlay.ico').write_bytes(icon_bytes(ROOT / 'assets/overlay.svg'))
    steps = [
        [sdk / 'rc.exe', '/nologo', '/c65001', '/fo', 'launcher.res', 'launcher.rc'],
        [
            compiler / 'cl.exe',
            '/nologo',
            '/TC',
            '/c',
            '/utf-8',
            '/MT',
            '/O2',
            '/W4',
            '/WX',
            '/GS',
            '/sdl',
            '/guard:cf',
            '/Brepro',
            *(['/DSTANDALONE'] if payload is not None else []),
            'launcher.c',
        ],
        [
            compiler / 'link.exe',
            '/nologo',
            '/WX',
            '/MACHINE:X64',
            '/SUBSYSTEM:WINDOWS',
            '/DYNAMICBASE',
            '/HIGHENTROPYVA',
            '/NXCOMPAT',
            '/GUARD:CF',
            '/CETCOMPAT',
            '/DEPENDENTLOADFLAG:0x800',
            '/MANIFEST:EMBED',
            "/MANIFESTUAC:level='asInvoker' uiAccess='false'",
            '/Brepro',
            '/INCREMENTAL:NO',
            '/OUT:' + EXE,
            'launcher.obj',
            'launcher.res',
            'kernel32.lib',
            'user32.lib',
        ],
    ]
    with (work / 'native.log').open('xb') as log:
        for step in steps:
            run = subprocess.run(
                step,
                cwd=work,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
            )
            if run.returncode:
                raise RuntimeError(f'{step[0].name} failed. See native.log.')
    return work / EXE


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', required=True, type=Path)
    print(build(parser.parse_args().work))

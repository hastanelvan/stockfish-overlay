"""Process-local x64 build tools. Never run an installer or change global PATH."""

from __future__ import annotations

import os
import sys
from pathlib import Path

TOOLSET = '14.52.37025'
SDK = '10.0.26100.0'

# Signed x64 files in the VS 2026 redistributable directory (14.52.37029.0).
# Keep these in step with the compiler and review updates before changing pins.
REDIST = {
    'concrt140.dll': '8efda0374a4b4df975feeefbea3d86cafdd36802a0144c3d261295bd268071c7',
    'msvcp140_1.dll': '1c6522f4d005539109aa040f063659704bfda94a224142f50942573cfbcf7ec9',
    'msvcp140_2.dll': '56318c983acc3914f8523be61f6b1f1c91e6c1ae4b6c531169882aa59baaec6b',
    'msvcp140.dll': '59d325227321d52b9a523ea401ce6787a5d59f78229a0ff3a6f124e5d3445685',
    'vcruntime140_1.dll': 'a14b4a42a2c6df04d6d53a8340816023d953406f7f3d94996c7cab30c414ff63',
    'vcruntime140.dll': 'eb1ee979bf02324712346e5bdbfc59c785388bc50d18cc2688aae4b0734915a0',
}


def redistributables() -> Path:
    base = Path(os.environ['ProgramFiles(x86)'])
    return base / 'Microsoft Visual Studio/18/BuildTools/VC/Redist/MSVC' / TOOLSET / 'x64/Microsoft.VC145.CRT'


def environment(temp: Path) -> dict[str, str]:
    if sys.platform != 'win32':
        raise RuntimeError('Windows x64 required.')
    programs = Path(os.environ['ProgramFiles(x86)'])
    vc = programs / 'Microsoft Visual Studio/18/BuildTools/VC/Tools/MSVC' / TOOLSET
    kits = programs / 'Windows Kits/10'
    binary = vc / 'bin/Hostx64/x64'
    resources = kits / 'bin' / SDK / 'x64'
    includes = [vc / 'include', *(kits / 'Include' / SDK / key for key in ('ucrt', 'shared', 'um', 'winrt'))]
    libs = [vc / 'lib/x64', *(kits / 'Lib' / SDK / key / 'x64' for key in ('ucrt', 'um'))]
    for folder in includes + libs:
        if not folder.is_dir():
            raise FileNotFoundError(folder)
    for path in (
        binary / 'nmake.exe',
        binary / 'cl.exe',
        binary / 'link.exe',
        resources / 'rc.exe',
        resources / 'mt.exe',
    ):
        if not path.is_file():
            raise FileNotFoundError(path)
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper()
        in (
            'COMSPEC',
            'SYSTEMROOT',
            'WINDIR',
            'SYSTEMDRIVE',
            'HOMEDRIVE',
            'HOMEPATH',
            'PROGRAMFILES',
            'PROGRAMFILES(X86)',
            'PROGRAMW6432',
            'PROGRAMDATA',
            'LOCALAPPDATA',
            'APPDATA',
            'USERPROFILE',
            'NUMBER_OF_PROCESSORS',
            'PATHEXT',
            'PROCESSOR_ARCHITECTURE',
        )
    }
    win = Path(env['SYSTEMROOT'])
    env.update(
        INCLUDE=os.pathsep.join(map(str, includes)),
        LIB=os.pathsep.join(map(str, libs)),
        PATH=os.pathsep.join(map(str, (binary, resources, win / 'System32', win))),
        PYTHONNOUSERSITE='1',
        PYTHONDONTWRITEBYTECODE='1',
        PYTHONUTF8='1',
        TEMP=str(temp),
        TMP=str(temp),
        VSCMD_SKIP_SENDTELEMETRY='1',
        DOTNET_CLI_TELEMETRY_OPTOUT='1',
    )
    return env

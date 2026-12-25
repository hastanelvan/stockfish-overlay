"""Process-local x64 build tools. Never run an installer or change global PATH."""

from __future__ import annotations

import os
import sys
from pathlib import Path

TOOLSET = '14.52.37025'
SDK = '10.0.26100.0'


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

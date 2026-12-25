"""Check packaged PE imports against the private runtime and the Windows platform."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path, PurePosixPath

from tools.msvc import environment
from tools.package_inputs import new_folder

# Keep this explicit. A Visual Studio runtime installed on the build machine
# must not satisfy a dependency that would fail on a clean Windows host.
SYSTEM = {
    name + '.dll'
    for name in """
    advapi32 authz bcrypt comdlg32 crypt32 d3d11 d3d12 d3d9 dwmapi dwrite dxgi
    gdi32 icuuc imm32 iphlpapi kernel32 mpr mscms msvcrt netapi32 ntdll ole32
    oleaut32 propsys rpcrt4 setupapi shell32 shlwapi uiautomationcore user32
    userenv uxtheme version winmm ws2_32 wtsapi32
""".split()
}
SITE = 'runtime/lib/site-packages/'
IMAGE = re.compile(r'(?i)[\w+.-]+\.(?:dll|pyd|drv|exe)')


def imports(text: str, filename: str) -> list[str]:
    entries = set()
    for line in text.splitlines():
        line = line.strip().lower()
        if IMAGE.fullmatch(line):
            entries.add(line)
        elif line.endswith(('.dll', '.pyd', '.drv', '.exe')) and not line.replace('\\', '/').endswith(
            filename.casefold()
        ):
            raise ValueError(f'Unrecognized dependency in {filename}: {line!r}')
    # Stable ABI forwarding shim. No ordinary imports in the PSF build.
    if not entries and filename.casefold() != 'runtime/python3.dll':
        raise ValueError(f'No import metadata for {filename}.')
    return sorted(entries)


def validate(records: dict[str, list[str]]):
    present = {name.casefold() for name in records}
    missing = []
    for original, modules in records.items():
        name = original.casefold()
        folders = {str(PurePosixPath(name).parent)}
        if name.startswith('runtime/'):
            folders.add('runtime')
        if name.startswith(SITE):
            folders.update((SITE + 'pyside6', SITE + 'shiboken6'))
            if name.startswith((SITE + 'numpy/', SITE + 'numpy.libs/')):
                folders.add(SITE + 'numpy.libs')
        for entry in modules:
            lib = entry.casefold()
            if lib in SYSTEM or lib.startswith(('api-ms-win-', 'ext-ms-win-')):
                continue
            if not any((PurePosixPath(folder) / lib).as_posix() in present for folder in folders):
                missing.append((original, lib))
    if missing:
        raise ValueError(f'Unresolved package imports: {missing}')


def inspect(directory: Path, files, scratch: Path):
    env = environment(new_folder(scratch / 'pe'))
    dumpbin = Path(env['PATH'].split(os.pathsep)[0]) / 'dumpbin.exe'
    records = {}
    with (scratch / 'imports.log').open('xb') as log:
        for filename in sorted(files):
            if Path(filename).suffix.lower() not in ('.dll', '.exe', '.pyd'):
                continue
            image = directory / filename
            result = subprocess.run(
                [dumpbin, '/NOLOGO', '/DEPENDENTS', image],
                cwd=env['TEMP'],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=30,
                check=False,
            )
            log.write(result.stdout)
            result.check_returncode()
            records[filename] = imports(result.stdout.decode('utf-8', errors='replace'), filename)
    with (scratch / 'imports.json').open('x', encoding='utf-8') as output:
        json.dump(records, output, indent=2, sort_keys=True)
    validate(records)
    return len(records)

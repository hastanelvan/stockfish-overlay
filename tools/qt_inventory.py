"""Compare the pinned PySide payload with Qt's independent Windows SDK and source inventories.

Optional, read-only with respect to the caches. Uses the Windows inbox tar and
Windows SDK SignTool. SDK artifacts are reference data only and are never loaded.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.msvc import SDK  # noqa: E402
from tools.package_inputs import Input, clean_name, digest, manifest, new_folder  # noqa: E402
from tools.windows_runtime import QT, SHIBOKEN  # noqa: E402

ARCHIVES = {
    'qtbase': '7e96dac9569f350c4e328be9f4a53ed18175ebfeec3e997cdd16832582ceb71e',
    'qtsvg': 'a45551f4e5876ad1b2cd8d969967f78f5040f3c31cf9991892a3da130b8ee739',
    'qtimageformats': '5f757033000aba6f7e60b0886333c2baf8fd81b94be0f4d7bd48e4732b094612',
}
SDK_URL = 'https://download.qt.io/online/qtsdkrepository/windows_x86/desktop/qt6_6121/qt6_6121_msvc2022_64/'
NATIVE = {name for name in QT | SHIBOKEN if name.endswith(('.pyd', '.dll'))}


def kit(module):
    path = 'addons.qtimageformats.' if module == 'qtimageformats' else ''
    name = f'6.12.1-0-202611180427{module}-Windows-Windows_11_24H2-MSVC2022-Windows-Windows_11_24H2-X86_64.7z'
    url = SDK_URL + 'qt.qt6.6121.' + path + 'win64_msvc2022_64/' + name
    return Input(name, ARCHIVES[module], url, 'build')


def signed_hash(log: bytes) -> str:
    """Read the publisher at the leaf of the *signing* chain, before timestamps."""
    chain, _, _ = log.partition(b'The signature is timestamped')
    issuers = re.findall(rb'Issued to: ([^\r\n]+)', chain)
    values = re.findall(rb'Hash of file \(sha256\): ([0-9a-fA-F]{64})\s', chain)
    if len(values) != 1 or not issuers or issuers[-1].strip().lower() != b'the qt company oy':
        raise ValueError('Review unexpected Qt publisher or SignTool output.')
    return values[0].lower().decode('ascii')


def verify(data: bytes, work: Path, label: str):
    # Authenticode and whole-file hashes are separate evidence. Retain both.
    target = work / clean_name(label)
    with target.open('xb') as file:
        file.write(data)
    tool = Path(os.environ['ProgramFiles(x86)'], 'Windows Kits/10/bin', SDK, 'x64/signtool.exe')
    log = work / (label + '.log')
    with log.open('xb') as stream:
        subprocess.run(
            [tool, 'verify', '/pa', '/v', target],
            stdin=subprocess.DEVNULL,
            stdout=stream,
            stderr=subprocess.STDOUT,
            timeout=60,
            check=True,
        )
    expected = hashlib.sha256(data).hexdigest()
    if digest(target) != expected:
        raise ValueError(f'File changed during signing check: {label}')
    return expected, signed_hash(log.read_bytes())


def member(archive: Path, name: str):
    # Only a new private copy of a SHA-256 pinned kit may reach this function.
    tar = Path(os.environ['SystemRoot'], 'System32/tar.exe')
    return subprocess.run(
        [tar, '-xOf', archive, clean_name(name)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        timeout=90,
        check=True,
    ).stdout


def compare_sources(text: str, archive: tarfile.TarFile):
    # Qt publishes SHA-1 per file in SPDX 2.1. These are secondary comparisons
    # only. Both complete input archives are verified independently by SHA-256.
    pairs = re.findall(r'(?m)^FileName: \./(.+?)\r?\nSPDXID: [^\n]+\nFileChecksum: SHA1: ([a-f0-9]{40})', text)
    files = {name.replace('\\', '/'): value for name, value in pairs}
    if not pairs or len(files) != len(pairs) or len(files) != text.count('FileName:'):
        raise ValueError('Missing or duplicate Qt file inventory entries.')
    mismatched = []
    extra = Counter()
    unlisted = []
    exact = translated = 0
    tag = None
    for entry in archive:
        relative = entry.name.partition('/')[2]
        if not entry.isfile():
            continue
        if relative not in files:
            filename = PurePosixPath(relative).name
            if not entry.size:
                extra['empty'] += 1
            elif (
                relative.startswith('LICENSES/')
                or filename.endswith(('REUSE.toml', '.license'))
                or (re.match('COPYING|COPYRIGHT|LICENSE|LICENCE|NOTICE', filename, re.I))
            ):
                extra['notices'] += 1
            else:
                unlisted.append(relative)
            continue
        with archive.extractfile(entry) as source:
            data = source.read()
        if relative == '.tag':
            tag = data.decode('ascii').strip()
        expected = files.pop(relative)
        if hashlib.sha1(data).hexdigest() == expected:
            exact += 1
        elif hashlib.sha1(data.replace(b'\n', b'\r\n')).hexdigest() == expected:
            translated += 1
        else:
            mismatched.append(relative)
    return dict(
        tag=tag,
        exact=exact,
        crlf=translated,
        changed=sorted(mismatched),
        absent=sorted(files),
        extra=dict(extra),
        unlisted=sorted(unlisted),
    )


def inspect(cache: Path, sdk: Path, work: Path):
    inputs = manifest()
    binaries, sources, wheels = {}, {}, {}
    refs = {}
    work = new_folder(work)
    for package in ('pyside6_essentials', 'shiboken6'):
        item = inputs[package + '-6.12.1-cp310-abi3-win_amd64.whl']
        wheels[item.filename] = item.sha256
        with item.open(cache) as stream, zipfile.ZipFile(stream) as archive:
            for name in sorted(NATIVE.intersection(archive.namelist())):
                sha, signature = verify(archive.read(name), work, 'wheel-' + Path(name).name)
                binaries[name] = dict(wheel_sha256=sha, authenticode_sha256=signature)
            if package == 'pyside6_essentials':
                name = package + '-6.12.1.dist-info/sboms/pyside6-essentials-6.12.1.spdx.json'
                for ref in json.loads(archive.read(name))['externalDocumentRefs']:
                    refs[ref['spdxDocument']] = ref['checksum']
    if set(binaries) != NATIVE:
        raise ValueError('Missing Qt or binding binary.')
    for module in ARCHIVES:
        item = kit(module)
        path = work / (module + '.7z')
        with item.open(sdk) as src, path.open('xb') as out:
            shutil.copyfileobj(src, out)
        if digest(path) != item.sha256:
            raise ValueError('Kit copy differs from the public digest.')
        index = f'sbom/{module}-6.12.1.'
        report = json.loads(member(path, index + 'spdx.json'))
        namespace = report['documentNamespace']
        if module != 'qtimageformats':
            expected = hashlib.sha1(member(path, index + 'spdx')).hexdigest()
            if refs.get(namespace) != dict(algorithm='SHA1', checksumValue=expected):
                raise ValueError(f'Missing PySide component inventory reference: {module}')
        source = inputs[f'{module}-everywhere-src-6.12.1.tar.xz']
        text = member(path, index + 'source.spdx').decode('utf-8')
        with source.open(cache) as stream, tarfile.open(fileobj=stream, mode='r|*') as archive:
            compared = compare_sources(text, archive)
        package = report['packages'][0]
        if (
            package['name'] != module
            or (module != 'qtimageformats' and package['downloadLocation'].split('@')[-1] != compared['tag'])
            or (module == 'qtimageformats' and package['versionInfo'] != '6.12.1')
        ):
            raise ValueError(f'Unexpected revision in the SDK for {module}.')
        sources[module] = dict(
            kit_url=item.url,
            kit_sha256=item.sha256,
            source_sha256=source.sha256,
            sdk_version=package['versionInfo'],
            spdx=namespace,
            files=compared,
        )
        for row in report['files']:
            relative = row['fileName'].removeprefix('./')
            name = 'PySide6/' + relative.removeprefix('bin/')
            if name not in binaries:
                continue
            sha, signature = verify(member(path, relative), work, 'sdk-' + Path(name).name)
            if signature != binaries[name]['authenticode_sha256']:
                raise ValueError(f'Signed content differs for {name}.')
            binaries[name].update(kit_sha256=sha, module=module)
        print(
            module,
            compared['exact'],
            compared['crlf'],
            len(compared['changed']),
            len(compared['absent']),
            flush=True,
        )
    for name, row in binaries.items():
        if name.startswith('PySide6/') and name.endswith('.dll') and name != 'PySide6/pyside6.abi3.dll':
            if 'module' not in row:
                raise ValueError(f'No SDK match for {name}.')
    return dict(wheels=wheels, libraries=binaries, modules=sources, windows_sdk=SDK)


def check_exceptions(module, files):
    """Reject unexpected source changes. List reviewed metadata differences in the report."""
    if (
        not re.fullmatch('[a-f0-9]{40}', files['tag'] or '')
        or files['changed'] != ([] if module == 'qtimageformats' else ['.tag'])
        or any(PurePosixPath(name).name not in ('.gitignore', '.gitattributes') for name in files['absent'])
    ):
        raise ValueError(f'Unexpected source difference for {module}.')
    extras = []
    if module == 'qtbase':
        extras = ['.release-timestamp']
        for sub in ('subproj1', 'subproj2'):
            root = 'tests/auto/cmake/RunCMake/Sbom/subprojects/' + sub + '/'
            extras.extend([root + 'CMakeLists.txt', root + sub + '_helper.cpp'])
    if files['unlisted'] != extras:
        raise ValueError(f'Unexpected source file outside the inventory for {module}.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True, help='Existing Windows package cache')
    parser.add_argument('--sdk', type=Path, required=True, help='Directory containing all three .7z files')
    parser.add_argument('--work', type=Path, required=True, help='New absolute private output folder')
    args = parser.parse_args()
    report = inspect(args.cache, args.sdk, args.work)
    with (args.work / 'observed.json').open('x', encoding='utf-8') as output:
        json.dump(report, output, indent=2, sort_keys=True)
        output.write('\n')
    for module, document in report['modules'].items():
        check_exceptions(module, document['files'])
    print('Verified signatures and compared source inventories. Review exceptions in observed.json.')


if __name__ == '__main__':
    main()

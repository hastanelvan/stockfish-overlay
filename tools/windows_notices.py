"""Collect native attribution from the same locked sources used for the Windows build.

Read text in memory. Never execute a build script or materialize a vendor-supplied path.
"""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
import tarfile
from collections.abc import Callable
from pathlib import Path

from tools.package_inputs import MIB, ROOT, Destination, Input, clean_name, manifest, reparse
from tools.windows_runtime import text_file
from tools.windows_vision import SOURCE

OPENCV = {
    'LICENSE.txt',
    'opencv/LICENSE',
    'opencv/COPYRIGHT',
    'opencv/3rdparty/zlib/LICENSE',
    'opencv/3rdparty/dlpack/LICENSE',
    'opencv/modules/core/3rdparty/SoftFloat/COPYING.txt',
}
QT_MODULES = {'qtbase', 'qtimageformats', 'qtsvg', 'pyside-setup'}
PYTHON_TEXTS = {
    'Python-3.15.3.tar.xz': {
        'LICENSE',
        'Doc/license.rst',
        'Doc/copyright.rst',
        'Modules/expat/COPYING',
        'Modules/_hacl/Hacl_Hash_MD5.c',
        'Modules/_hacl/include/krml/FStar_UInt128_Verified.h',
        'Lib/ctypes/macholib/README.ctypes',
    },
    'expat-2.11.0.tar.gz': {'COPYING', 'AUTHORS'},
    'bzip2-1.0.8.tar.gz': {'LICENSE'},
    'libffi-3.4.4.tar.gz': {'LICENSE'},
    'mpdecimal-4.0.0.tar.gz': {'COPYRIGHT.txt'},
    'openssl-3.5.10.tar.gz': {'LICENSE.txt'},
    'xz-5.8.1.1.tar.gz': {'COPYING', 'COPYING.0BSD', 'AUTHORS'},
    'zlib-ng-2.2.5.tar.gz': {'LICENSE.md'},
    'zstd-1.6.0.tar.gz': {'COPYING', 'LICENSE'},
}
QT_EXCLUDE = (
    'src/3rdparty/android/',
    'src/3rdparty/gradle/',
    'src/3rdparty/wayland/',
    'src/3rdparty/xcb/',
    'src/3rdparty/wasm/',
    'src/3rdparty/sqlite/',
    'src/3rdparty/libtiff/',
    'src/3rdparty/forkfd/',
)
LICENSE_NAME = re.compile(
    r'(?i)(?:.*licen[cs]e.*|copying.*|copyright.*|notice\.?\w*|patents|authors|PSF-3\.7\.0\.txt|bufferprocs_py37\.h|qt_attribution\.json)'
)


def texts(archive: tarfile.TarFile, select: Callable[[str], bool]):
    """Limit cumulative decompressed text even for authenticated sources."""
    total = 0
    collected = {}
    for member in archive:
        path = member.name.partition('/')[2]
        if member.isdir() or not select(path):
            continue
        clean_name(path)
        total += member.size
        if (
            not member.isfile()
            or member.issparse()
            or member.size > 2 * MIB
            or total > 12 * MIB
            or len(collected) >= 500
            or path in collected
        ):
            raise ValueError(f'Unexpected notice file {path!r}.')
        stream = archive.extractfile(member)
        if stream is None:
            raise ValueError(f'Unreadable notice file {path!r}.')
        with stream:
            content = stream.read(member.size + 1)
        if len(content) != member.size or b'\0' in content:
            raise ValueError(f'Unexpected notice data {path!r}.')
        try:
            text = content.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = content.decode('latin1')
        collected[path] = text.replace('\r\n', '\n')
    return collected


def collect(item: Input, cache: Path, select: Callable[[str], bool]):
    with item.open(cache) as file, tarfile.open(fileobj=file, mode='r|*') as src:
        return texts(src, select)


def combine(item: Input, materials: dict[str, str]):
    if not materials:
        raise ValueError(f'Missing attribution for {item.filename}.')
    return f'Source: {item.filename}\nSHA-256: {item.sha256}\n{item.url}\n' + ''.join(
        f'\n{"=" * 72}\n{path}\n{"=" * 72}\n\n{content}\n' for path, content in sorted(materials.items())
    )


# Line numbers are inclusive and 1-based. The archive lock and independent
# LF-text hashes keep an upstream edit from silently truncating a notice.
NUMPY_EMBEDDED = {
    'numpy/_core/src/multiarray/stringdtype/utf8_utils.c': (
        154,
        173,
        '700eaf80cd09ac871f25482ade0a52432fd6e210714cf366b5d880d2e5652144',
    ),
    'numpy/_core/src/npymath/npy_math_complex.c.src': (
        1,
        33,
        'd4be9e7e378f92dc053ae48d33fa534f2dfdf9d16749aedaef91cfcdb23f44fd',
    ),
    'numpy/_core/src/npymath/npy_math_private.h': (
        1,
        11,
        '60e28c40580838d2683f27d597c01e10eff377dde3cbf7f924b69a95481ba6aa',
    ),
    'numpy/_core/src/npymath/npy_math_internal.h.src': (
        44,
        55,
        'f036f0539ff83c7b1f34e5bc375cf13c38825133e5b50e53d9df413ccaabc5e7',
    ),
    'numpy/random/bit_generator.pyx': (
        12,
        33,
        'a11ee42261d1f21442889f8596f716b62e3d63d4e6e29416f3829a4a14b4cccd',
    ),
}
PYSIDE_TEXTS = {'sources/pyside6/COPYING', 'sources/pyside6/PySide6/licensecomment.txt'}
KHRONOS = 'e20c2db28d16f7330ef5b0bc605660e9afd3a8c7833781842480a56d556fdd6e'
QT_EMBEDDED = {
    'src/gui/opengl/qopengles2ext.h': (27, 48, KHRONOS),
    'src/gui/opengl/qopenglext.h': (14, 35, KHRONOS),
}
LIBF2C_SHA256 = '44561c447e91203ddc747beeca5cc2794d95ee982c17c578670e4f0408bc3904'


def embedded_texts(files, sections):
    result = {}
    for name, (first, last, expected) in sections.items():
        lines = files.get(name, '').splitlines()
        text = '\n'.join(lines[first - 1 : last]) + '\n'
        if len(lines) < last or hashlib.sha256(text.encode()).hexdigest() != expected:
            raise ValueError(f'Missing or changed embedded notice in {name}.')
        result[f'{name} (lines {first}-{last})'] = text
    return result


def libf2c_notice():
    # Netlib distributes this documentation separately from the source
    # fragments used in NumPy's LAPACK-lite backend. Preserve its exact text.
    path = ROOT / 'windows/libf2c.txt'
    if reparse(path):
        raise ValueError('Unexpected link for libf2c notice.')
    # Restore the Netlib archive's final blank line after Git normalization.
    text = path.read_text(encoding='utf-8') + '\n'
    if hashlib.sha256(text.encode()).hexdigest() != LIBF2C_SHA256:
        raise ValueError('Unexpected libf2c notice.')
    return text


def qt_notice(path: str) -> bool:
    if path in PYSIDE_TEXTS or path in QT_EMBEDDED:
        return True
    if path.startswith('LICENSES/'):
        return path.endswith('.txt')
    return (
        path.startswith(('src/3rdparty/', 'src/gui/', 'src/corelib/', 'sources/shiboken6/'))
        and not path.startswith(QT_EXCLUDE)
        and LICENSE_NAME.fullmatch(posixpath.basename(path)) is not None
    )


def check_references(files: dict[str, str], *, pyside: bool = False):
    """All files named by the selected Qt attribution metadata must be present."""
    needed = {'LICENSES/LGPL-3.0-only.txt', 'LICENSES/GPL-3.0-only.txt'}
    if pyside:
        needed.update(PYSIDE_TEXTS)
    for name, text in files.items():
        if name.endswith('/qt_attribution.json'):
            records = json.loads(text, strict=False)
            for entry in records if isinstance(records, list) else [records]:
                if referenced := entry.get('LicenseFile'):
                    full = posixpath.join(posixpath.dirname(name), referenced)
                    needed.add(clean_name(posixpath.normpath(full)))
    if missing := {key for key in needed if not files.get(key, '').strip()}:
        raise ValueError(f'Missing Qt license texts: {sorted(missing)}')


def numpy_licenses(files: dict[str, str]) -> dict[str, str]:
    """Bind the notices to the sdist, including the bundled LAPACK and FFT code."""
    records = files['PKG-INFO'].split('\n\n', 1)[0].splitlines()
    names = [
        clean_name(line.removeprefix('License-File: ')) for line in records if line.startswith('License-File: ')
    ]
    required = {
        'LICENSE.txt',
        'numpy/linalg/lapack_lite/LICENSE.txt',
        'numpy/fft/pocketfft/LICENSE.md',
        'numpy/_core/src/highway/LICENSE',
        'numpy/random/LICENSE.md',
    }
    if (
        len(set(names)) != len(names)
        or len(names) != 17
        or not required.issubset(names)
        or not all(files.get(key, '').strip() for key in names)
    ):
        raise ValueError('Missing or unexpected NumPy license texts.')
    return {name: files[name] for name in names}


def numeric_notices(output: Destination, cache: Path, inputs: dict[str, Input]):
    numpy = inputs['numpy-2.5.5.tar.gz']
    files = collect(
        numpy,
        cache,
        lambda path: (
            path in ('LICENSE.txt', 'PKG-INFO')
            or path in NUMPY_EMBEDDED
            or (path.startswith('numpy/') and LICENSE_NAME.fullmatch(posixpath.basename(path)) is not None)
        ),
    )
    materials = numpy_licenses(files) | embedded_texts(files, NUMPY_EMBEDDED)
    text_file(output, 'licenses/numpy.txt', combine(numpy, materials))
    text_file(output, 'licenses/libf2c.txt', libf2c_notice())
    cython = inputs['cython-3.3.2.tar.gz']
    expected = {'COPYING.txt', 'LICENSE.txt'}
    files = collect(cython, cache, expected.__contains__)
    if set(files) != expected:
        raise ValueError('Missing Cython license texts.')
    text_file(output, 'licenses/cython.txt', combine(cython, files))


def python_notices(output: Destination, cache: Path, inputs: dict[str, Input]):
    runtime = 'python-3.15.3-embed-amd64.zip'
    with inputs[runtime + '.spdx.json'].open(cache) as verified:
        sbom = verified.read().decode('utf-8')
    known = {
        (package['downloadLocation'], check['checksumValue'])
        for package in json.loads(sbom)['packages']
        for check in package['checksums']
        if check['algorithm'] == 'SHA256'
    }
    for name in [runtime, *PYTHON_TEXTS]:
        if name.startswith('Python-'):
            continue  # Standalone source has its own PSF release checksum.
        item = inputs[name]
        if (item.url, item.sha256) not in known:
            raise ValueError(f'CPython inventory disagrees for {name}.')
    text_file(output, 'licenses/python/windows-embed.spdx.json', sbom)
    for name, expected in PYTHON_TEXTS.items():
        item = inputs[name]
        content = collect(item, cache, expected.__contains__)
        if set(content) != expected:
            raise ValueError(f'Incomplete notices for {name}.')
        for path in content:
            if path.startswith('Modules/_hacl/'):
                notice, closing, _ = content[path].partition('*/')
                if not closing or not notice.startswith('/*') or 'Copyright' not in notice:
                    raise ValueError(f'Check upstream notice {path}.')
                content[path] = notice + closing + '\n'
        if name.startswith('Python-'):
            for required in ('HACL* Contributors', 'Permission is hereby granted', 'Bob Ippolito'):
                if not any(required in notice for notice in content.values()):
                    raise ValueError(f'Incomplete CPython credit: {required}.')
        title = name.removesuffix('.tar.gz').removesuffix('.tar.xz')
        text_file(output, 'licenses/python/' + title + '.txt', combine(item, content))


def notices(output: Destination, cache: Path):
    inputs = manifest()
    python_notices(output, cache, inputs)
    numeric_notices(output, cache, inputs)
    cv = inputs[SOURCE + '.tar.gz']
    files = collect(cv, cache, OPENCV.__contains__)
    if set(files) != OPENCV:
        raise ValueError('Incomplete OpenCV credits.')
    text_file(output, 'licenses/opencv.txt', combine(cv, files))
    for module in sorted(QT_MODULES):
        item = inputs[f'{module}-everywhere-src-6.12.1.tar.xz']
        files = collect(item, cache, qt_notice)
        check_references(files, pyside=module == 'pyside-setup')
        if module == 'qtbase':
            header_notices = embedded_texts(files, QT_EMBEDDED)
            files = {k: v for k, v in files.items() if k not in QT_EMBEDDED} | header_notices
            for license_name in ('GPL-3.0-only.txt', 'LGPL-3.0-only.txt'):
                text_file(output, 'licenses/qt/' + license_name, files['LICENSES/' + license_name])
        text_file(output, 'licenses/qt/' + module + '.txt', combine(item, files))

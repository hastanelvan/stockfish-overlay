"""Allow-listed portable payload. Only the public study and practice entry points are included."""

from __future__ import annotations

import hashlib
import io
import json
import re
from pathlib import Path

from release_info import VERSION
from tools import stockfish_archive
from tools.msvc import REDIST, redistributables
from tools.package_inputs import ROOT, Destination, Input, clean_name, digest, manifest, reparse
from tools.windows_integrity import INVENTORY, inventory
from tools.windows_launcher import EXE
from tools.windows_qt_inputs import QT, SHIBOKEN
from tools.windows_vision import KIT, NUMPY_HEADERS, SOURCE

SITE = 'runtime/Lib/site-packages/'
PTH = 'python315.zip\n.\nLib\\site-packages\n..\\app\n'
# No site initialization, user scripts, writeable directory or current-working-directory entry.
EMBED = set(
    """
    python.exe pythonw.exe python315.dll python3.dll python315.zip
    LICENSE.txt
    pyexpat.pyd select.pyd unicodedata.pyd _asyncio.pyd _bz2.pyd _ctypes.pyd _decimal.pyd
    _elementtree.pyd _hashlib.pyd _lzma.pyd _multiprocessing.pyd _overlapped.pyd _queue.pyd
    _socket.pyd _ssl.pyd _uuid.pyd _wmi.pyd _zoneinfo.pyd _zstd.pyd
    libcrypto-3.dll libffi-8.dll libssl-3.dll
""".split()
)
MODULES = """
    analysis app auto_app board_layout board_locator board_view board_visibility desktop engine game_history i18n
    notation piece_templates positions preferences recognition release_info storage study study_app
    study_engine study_files study_import study_style study_widgets study_workspace tracker
""".split()
RESOURCES = (
    'assets/overlay.svg',
    'assets/chevron-down.svg',
    'assets/chevron-up.svg',
    'examples/italian-game.pgn',
)
PROJECT_FILES = {
    'LICENSE': 'LICENSE',
    'THIRD_PARTY_NOTICES.md': 'THIRD_PARTY_NOTICES.md',
    'README.txt': 'windows/README.txt',
    'licenses/input-lock.json': 'windows/inputs.json',
    'app/desktop_start.py': 'windows/desktop_start.py',
    **{'app/' + name: name for name in [*(module + '.py' for module in MODULES), *RESOURCES]},
}


def member(name: str, item: Input) -> str | None:
    file = item.filename
    if item.role != 'runtime' or file.endswith('.whl'):
        return None
    if file.startswith('python-'):
        return 'runtime/' + name if name in EMBED else None
    if file.startswith('chess-'):
        if name == 'chess-1.11.2/LICENSE.txt':
            return 'licenses/chess/GPL-3.0.txt'
        if name == 'chess-1.11.2/docs/svg.rst':
            return 'licenses/chess/artwork.rst'
        if re.fullmatch(r'chess-1\.11\.2/chess/[a-z_]+\.py', name):
            return SITE + name.split('/', 1)[1]
        return None
    return None


def text_file(output: Destination, name: str, content: str):
    encoded = content.encode('utf-8')
    return output.write(name, len(encoded), io.BytesIO(encoded))


def copy_file(output: Destination, name: str, source: Path, expected: str | None = None):
    if reparse(source) or not source.is_file():
        raise ValueError(f'Unexpected input for {name}')
    with source.open('rb') as data:
        target = output.write(name, source.stat().st_size, data)
    if expected is not None and digest(target) != expected:
        raise ValueError(f'Copy verification failed for {name}')
    return target


def copy_source(output: Destination, name: str, source: Path):
    if reparse(source):
        raise ValueError(f'Unexpected link for {name}')
    return text_file(output, name, source.read_text(encoding='utf-8'))


# Reviewed native receipts bind the exact tool, inputs, options, names and bytes.
# Include every file not checked against the project, including the compiled
# launcher, Python, the CRT, configuration, engine, credits and native receipts.
NATIVE = {
    'numpy': '8ed169a005243cc4504e6dfe3017d70d7d7031add2228625ca5cd2bae34146d8',
    'qt': '6ab0685d1aa2c031ea0e513eece0647a8a1a398f035e539461b899334dd6b0f1',
}
# The compiled launcher embeds VERSION. Review both pins together on each release.
RUNTIME_VERSION = '1.0.0-rc.3'
RUNTIME_SHA256 = '13a42ae9eef0e70f6f7a0c6982fc4c1492cd9592ddc311d182aeb10bb56b4379'


def native(output: Destination, work: Path, component: str):
    """Copy a reviewed compiler output without trusting a caller-supplied hash."""
    if not work.is_absolute() or work.resolve(strict=True) != work or reparse(work) or component not in NATIVE:
        raise ValueError('Use a direct, absolute native build folder.')
    path = work / (component + '.json')
    if reparse(path) or not path.is_file() or path.stat().st_size > 256 * 1024:
        raise ValueError('Invalid native build receipt.')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != NATIVE[component]:
        raise ValueError(f'Unreviewed {component} build fingerprint.')
    data = json.loads(raw)
    locked = manifest()
    if (
        data['component'] != component
        or not data['inputs']
        or any(k not in locked or locked[k].sha256 != value for k, value in data['inputs'].items())
    ):
        raise ValueError('Native input lock mismatch.')
    files = data['files']
    if component == 'qt':
        if set(files) != (QT | SHIBOKEN):
            raise ValueError('Unexpected Qt build contents.')
    elif len(files) != 165 or any(not k.startswith('numpy/') or not k.endswith(('.py', '.pyd')) for k in files):
        raise ValueError('Unexpected NumPy build contents.')
    for name, info in files.items():
        file = work / clean_name(info['file'])
        if (
            file.resolve(strict=True) != file
            or not file.is_relative_to(work)
            or file.stat().st_size != info['size']
            or file.suffix != Path(name).suffix
        ):
            raise ValueError(f'Invalid compiled module {name}.')
        copy_file(output, SITE + clean_name(name), file, info['sha256'])
    output.write(f'licenses/native/{component}.json', len(raw), io.BytesIO(raw))


def runtime_fingerprint(files: dict[str, str]) -> str:
    return hashlib.sha256(
        inventory(
            {
                name: sha
                for name, sha in files.items()
                if name not in PROJECT_FILES and name not in (INVENTORY, 'REVISION')
            }
        )
    ).hexdigest()


def check_runtime(files: dict[str, str]):
    if VERSION != RUNTIME_VERSION:
        raise ValueError('Review the launcher version and runtime fingerprint before packaging.')
    if not PROJECT_FILES.keys() <= files.keys():
        raise ValueError('Missing a required project file.')
    if runtime_fingerprint(files) != RUNTIME_SHA256:
        raise ValueError('The runtime differs from the reviewed Windows build.')
    for key, expected in NATIVE.items():
        if not expected or files.get(f'licenses/native/{key}.json') != expected:
            raise ValueError(f'Missing or incorrect {key} receipt.')


def runtime(output: Destination, cache: Path, qt: Path, numpy: Path):
    for item in manifest().values():
        if item.role == 'runtime':
            output.archive(item, cache, lambda path, item=item: member(path, item))
    native(output, qt, 'qt')
    native(output, numpy, 'numpy')
    text_file(output, 'runtime/python315._pth', PTH)
    text_file(output, 'runtime/qt.conf', '[Paths]\nPrefix = Lib/site-packages/PySide6\nPlugins = plugins\n')
    for name, checksum in REDIST.items():
        copy_file(output, 'runtime/' + name, redistributables() / name, checksum)
    required = {'runtime/' + name for name in EMBED | REDIST.keys()}
    required.update(SITE + name for name in QT | SHIBOKEN)
    required.update(
        (
            SITE + 'chess/__init__.py',
            'licenses/chess/GPL-3.0.txt',
            'licenses/chess/artwork.rst',
            SITE + 'numpy/__init__.py',
        )
    )
    missing = sorted(name for name in required if not (output.base / name).is_file())
    if missing:
        raise ValueError(f'Incomplete runtime: {missing}')


def vision(output: Destination, work: Path):
    # A locally built extension is executable code. Only take it from the
    # caller's build directory and check both the source pin and output hash.
    receipt = work / 'opencv.json'
    if (
        not work.is_absolute()
        or work.resolve(strict=True) != work
        or reparse(work)
        or reparse(receipt)
        or not receipt.is_file()
        or receipt.stat().st_size > 4096
    ):
        raise ValueError('Unexpected OpenCV receipt.')
    data = json.loads(receipt.read_bytes())
    if not isinstance(data, dict) or set(data) != {'file', 'input', 'sha256', 'size', 'cmake', 'numpy_headers'}:
        raise ValueError('Unexpected OpenCV receipt fields.')
    if not isinstance(data['file'], str) or not isinstance(data['sha256'], str):
        raise ValueError('Unexpected OpenCV receipt value types.')
    file = clean_name(data['file'])
    inputs = manifest()
    if (
        file != 'build/lib/python3/cv2.cp315-win_amd64.pyd'
        or data['input'] != inputs[SOURCE + '.tar.gz'].sha256
        or data['cmake'] != inputs[KIT + '.zip'].sha256
        or data['numpy_headers'] != NUMPY_HEADERS
    ):
        raise ValueError('Unexpected vision module or input.')
    path = work / file
    if path.resolve(strict=True) != path or reparse(path):
        raise ValueError('Vision module outside work directory.')
    if (
        type(data['size']) is not int
        or path.stat().st_size != data['size']
        or not re.fullmatch('[0-9a-f]{64}', data['sha256'])
    ):
        raise ValueError('Unexpected compiled vision module metadata.')
    copy_file(output, SITE + 'cv2.pyd', path, data['sha256'])
    text_file(output, 'licenses/native/opencv.json', json.dumps(data, indent=2, sort_keys=True) + '\n')


def engine(output: Destination, cache: Path, scratch: Path):
    archive = cache / stockfish_archive.ARCHIVE
    source = stockfish_archive.extract(archive, scratch / 'engine')
    copy_file(output, 'engine/stockfish.exe', source, stockfish_archive.ENGINE_SHA256)
    for filename in ('Copying.txt', 'AUTHORS', 'README.md'):
        copy_file(output, 'engine/' + filename, source.parent / filename)


def application(output: Destination, launcher: Path):
    for name in [*(module + '.py' for module in MODULES), *RESOURCES]:
        copy_source(output, 'app/' + name, ROOT / name)
    copy_source(output, 'app/desktop_start.py', ROOT / 'windows/desktop_start.py')
    copy_source(output, 'LICENSE', ROOT / 'LICENSE')
    copy_file(output, EXE, launcher)

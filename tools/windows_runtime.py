"""Allow-listed portable payload. Only the public study and practice entry points are included."""

from __future__ import annotations

import io
import json
import re
from pathlib import Path

from tools import stockfish_archive
from tools.package_inputs import ROOT, Destination, Input, clean_name, digest, manifest, reparse
from tools.windows_launcher import EXE
from tools.windows_vision import SOURCE

SITE = 'runtime/Lib/site-packages/'
PTH = 'python315.zip\n.\nLib\\site-packages\n..\\app\n'
# No site initialization, user scripts, writeable directory or current-working-directory entry.
EMBED = set(
    """
    python.exe pythonw.exe python315.dll python3.dll python315.zip
    vcruntime140.dll vcruntime140_1.dll LICENSE.txt
    pyexpat.pyd select.pyd unicodedata.pyd _asyncio.pyd _bz2.pyd _ctypes.pyd _decimal.pyd
    _elementtree.pyd _hashlib.pyd _lzma.pyd _multiprocessing.pyd _overlapped.pyd _queue.pyd
    _socket.pyd _ssl.pyd _uuid.pyd _wmi.pyd _zoneinfo.pyd _zstd.pyd
    libcrypto-3.dll libffi-8.dll libssl-3.dll libtommath.dll
""".split()
)
RUNTIME_CRT = {'msvcp140.dll', 'msvcp140_1.dll', 'msvcp140_2.dll'}
QT = {
    'PySide6/' + name
    for name in """
    Qt6Core.dll Qt6Gui.dll Qt6Widgets.dll Qt6Svg.dll QtCore.pyd QtGui.pyd QtWidgets.pyd QtSvg.pyd
    __init__.py _config.py _git_pyside_version.py pyside6.abi3.dll
    plugins/imageformats/qgif.dll plugins/imageformats/qico.dll plugins/imageformats/qjpeg.dll
    plugins/imageformats/qsvg.dll plugins/imageformats/qwebp.dll plugins/iconengines/qsvgicon.dll
    plugins/platforms/qwindows.dll plugins/platforms/qoffscreen.dll plugins/styles/qmodernwindowsstyle.dll
""".split()
}
SHIBOKEN = {
    'shiboken6/' + name
    for name in """
    Shiboken.pyd __init__.py _config.py _git_shiboken_module_version.py shiboken6.abi3.dll
""".split()
}
MODULES = """
    analysis app auto_app board_layout board_locator board_view desktop engine game_history i18n
    notation piece_templates positions preferences recognition release_info storage study study_app
    study_engine study_files study_import study_style study_widgets study_workspace tracker
""".split()
RESOURCES = (
    'assets/overlay.svg',
    'assets/chevron-down.svg',
    'assets/chevron-up.svg',
    'examples/italian-game.pgn',
)


def member(name: str, item: Input) -> str | None:
    file = item.filename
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
    if '.dist-info/' in name:
        _, rel = name.split('.dist-info/', 1)
        if rel.startswith(('licenses/', 'sboms/')) or rel in ('METADATA', 'WHEEL'):
            return 'licenses/wheels/' + name
        return None
    if file.startswith('numpy-'):
        if name.startswith('numpy.libs/') and name.endswith('.dll'):
            return SITE + name
        if (
            name.startswith('numpy/')
            and '/tests/' not in name
            and not name.startswith('numpy/f2py/')
            and name.endswith(('.py', '.pyd'))
            and '_tests.' not in name
        ):
            return SITE + name
        return None
    if file.startswith('pyside6_'):
        if name in QT:
            return SITE + name
        if name.startswith('PySide6/') and name.split('/', 1)[1] in RUNTIME_CRT:
            return 'runtime/' + name.split('/', 1)[1]
        return None
    if file.startswith('shiboken6-') and name in SHIBOKEN:
        return SITE + name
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


def runtime(output: Destination, cache: Path):
    for item in manifest().values():
        if item.role == 'runtime':
            output.archive(item, cache, lambda path, item=item: member(path, item))
    text_file(output, 'runtime/python315._pth', PTH)
    text_file(output, 'runtime/qt.conf', '[Paths]\nPrefix = Lib/site-packages/PySide6\nPlugins = plugins\n')
    required = {'runtime/' + name for name in EMBED | RUNTIME_CRT}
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
    data = json.loads((work / 'opencv.json').read_text(encoding='utf-8'))
    file = clean_name(data['file'])
    if (
        not re.fullmatch(r'build/(?:[A-Za-z0-9_.-]+/)*cv2(?:\.cp315-win_amd64)?\.pyd', file)
        or data['input'] != manifest()[SOURCE + '.tar.gz'].sha256
    ):
        raise ValueError('Unexpected vision module or input.')
    path = work / file
    if not path.resolve(strict=True).is_relative_to(work.resolve(strict=True)):
        raise ValueError('Vision module outside work directory.')
    if path.stat().st_size != data['size'] or not re.fullmatch('[0-9a-f]{64}', data['sha256']):
        raise ValueError('Unexpected compiled vision module metadata.')
    copy_file(output, SITE + 'cv2.pyd', path, data['sha256'])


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

"""Extract the pinned Qt sources and offline build tools into an empty private directory."""

from __future__ import annotations

from pathlib import Path

from tools.package_inputs import Destination, digest
from tools.windows_build import TOOL_INPUTS

VERSION = '6.12.1'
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
GENERATOR = f'shiboken6_generator-{VERSION}-cp310-abi3-win_amd64.whl'
PATCH = 'CVE-2026-124650-qtbase-6.12.diff'
MODULES = {'qtbase': 'base', 'qtsvg': 'svg', 'qtimageformats': 'image', 'pyside-setup': 'py'}
SOURCES = {name: f'{name}-everywhere-src-{VERSION}.tar.xz' for name in MODULES}
INPUTS = {*TOOL_INPUTS, GENERATOR, PATCH, *SOURCES.values()}

# Check all five production changes independently of the archive and patch pins.
PATCHED = {
    'src/gui/text/freetype/qfontengine_ft.cpp': 'c110a87db9e35c6faefc9ae1993a81e6947f8830c5c5808376bfc0ce17218c60',
    'src/gui/text/freetype/qfontengine_ft_p.h': '86356d40b0cab8f801afa07a300ff6b31593525ad7d6892442688731e12f5999',
    'src/gui/text/qfontengine_p.h': 'a3ef898e4c4e04ccb6fd1a515a396fa71b80354e66a99cce39a4098398176591',
    'src/gui/text/windows/qwindowsfontenginedirectwrite.cpp': 'c204d0fb59425e1498b8468e5fe413d50202a0be11719977e2b794d5bfc1f917',
    'src/gui/text/windows/qwindowsfontenginedirectwrite_p.h': '45af8b83b4c4a310e2e0a11514dc443f731f6618ef481d0c366e1b8f8449f59c',
}
GENERATOR_SHA256 = 'fd3ada118ae816a167ff157222bff94df1c8d6c4e4346d7ee9532dbf52dae1d3'


def generator_part(name: str) -> str | None:
    if not name.startswith('shiboken6_generator/'):
        return None
    path = name.partition('/')[2]
    return path if path == 'shiboken6.exe' or path.endswith(('.dll', '.cmake')) else None


def source_part(module: str, name: str) -> str | None:
    prefix = SOURCES[module].removesuffix('.tar.xz') + '/'
    if not name.startswith(prefix):
        return None
    path = name.removeprefix(prefix)
    if path.startswith('doc/'):
        # QtBase includes the documentation build definitions even with docs disabled.
        if (
            module != 'qtbase'
            or path.endswith('.js')
            or (path != 'doc/CMakeLists.txt' and not path.startswith(('doc/global/', 'doc/config/')))
        ):
            return None
    if path.startswith(
        (
            'tests/',
            'examples/',
            'docs/',
            'dist/',
            'coin/',
            '.github/',
            '.gitlab/',
            '.vscode/',
            'benchmark/',
            'testing/',
            'debian/',
            'sources/pyside6/tests/',
            'build_history/',
            'build_scripts/',
            'tools/',
            'wheel_artifacts/',
        )
    ):
        return None
    if module == 'pyside-setup' and path.endswith(('.sh', '.bat', '.ps1')):
        return None
    return path


def verify_patched(base: Path):
    for name, expected in PATCHED.items():
        if digest(base / name) != expected:
            raise ValueError(f'Qt text patch mismatch for {name}.')


def patch_qt(base: Path, git: Path, patch: Path, run):
    # Keep the original complete advisory diff in the source companion. The upstream
    # regression fixtures and test-only binaries are never extracted into the build.
    command = [git, 'apply', '--include=src/gui/text/*', '--whitespace=error-all']
    for options in (['--check'], [], ['--check', '--reverse']):
        run([*command, *options, patch], cwd=base)
    verify_patched(base)


# The upstream helper imports the packaging frontend to create its ZIP. Building
# the limited API needs only sources. Preserve Qt's headers and byte formatters,
# use a fixed timestamp and check the archive against all original source bytes.
EMBED = r"""# Private build adjustment. Keep the upstream formatters and the exact Python sources.
import base64
import io
import zipfile

def create_zipfile(use_pyc, quiet):
    if use_pyc or work_dir == embed_dir:
        raise RuntimeError("Use a separate limited API build")
    paths = source_dir / "shiboken6/shibokenmodule/files.dir"
    modules = sorted((paths / "shibokensupport").rglob("*.py"))
    bootstrap = embed_dir / "signature_bootstrap.py"
    if len(modules) != 13:
        raise RuntimeError("Check embedded support library")
    archive = work_dir / "signature.zip"
    files = {path.relative_to(paths).as_posix(): path.read_bytes() for path in modules}
    files[bootstrap.name] = bootstrap.read_bytes()
    with zipfile.ZipFile(archive, "w") as out:
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(name, (2026, 12, 1, 0, 0, 0))
            entry.create_system = 0
            entry.external_attr = 0x20
            out.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(archive) as check:
        if any(check.read(name) != data for name, data in files.items()):
            raise RuntimeError("Embedded files disagree")
    payload = io.StringIO(base64.encodebytes(archive.read_bytes()).decode("ascii"))
    with (work_dir / "signature_inc.h").open("w", encoding="ascii", newline="\n") as output:
        _embed_file(payload, output)
    with bootstrap.open("rb") as stream, (work_dir / "signature_bootstrap_inc.h").open(
        "w", encoding="utf8", newline="\n"
    ) as output:
        _embed_bytefile(stream, output, True)

"""


def prepare_embedding(sources: Path):
    helper = sources / 'shiboken6/libshiboken/embed/embedding_generator.py'
    if digest(helper) != '06f74f712d7d46ee06e126a0b926db3114c8968fa1bfac9ccdba2d2a5ff66f88':
        raise ValueError('Review the Shiboken embedding helper before adapting it.')
    original = helper.read_text(encoding='utf-8')
    start = original.index('build_script_dir = ')
    end = original.index('def _embed_file(')
    helper.write_text(original[:start] + EMBED + original[end:], encoding='utf-8', newline='\n')
    if digest(helper) != '1254bf56e5e70c864b376c373ff1ee49a70adbee5f48b30a0b768cf4df6054e4':
        raise ValueError('Unexpected generated embedding helper.')


def prepare(work: Path, cache: Path, git: Path, run, items):
    Destination(work / 'shiboken6_generator').archive(items[GENERATOR], cache, generator_part)
    if digest(work / 'shiboken6_generator/shiboken6.exe') != GENERATOR_SHA256:
        raise ValueError('Unexpected Shiboken generator.')
    for name, folder in MODULES.items():
        source = Destination(work / folder)
        source.archive(items[SOURCES[name]], cache, lambda path, name=name: source_part(name, path))
        print('Extracted', name, len(source.entries), flush=True)
    patch = work / PATCH
    with items[PATCH].open(cache) as stream, patch.open('xb') as out:
        out.write(stream.read())
    if digest(patch) != items[PATCH].sha256:
        raise ValueError('Qt patch copy verification failed.')
    patch_qt(work / 'base', git, patch, run)
    prepare_embedding(work / 'py/sources')

"""Verify the official Stockfish 19 archive and write only explicitly named files."""
from __future__ import annotations

import argparse
import hashlib
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path

RELEASE = 'https://github.com/official-stockfish/Stockfish/releases/download/sf_19/'
ARCHIVE = 'stockfish-windows-x86-64-universal.zip'
ARCHIVE_SHA256 = '3c8bf1f9ea66a09350a40df4f632288285ac206d99f33ab5842c408fc30b48a7'
ENGINE = 'stockfish-windows-x86-64-universal.exe'
ENGINE_SHA256 = '45bc8e4969147db9c2eb533810637994619bff0eacc81ccfd9854394901bcbd0'


def verify(stream, expected):
    if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
        raise ValueError('Unexpected Stockfish SHA-256')


def copy_member(archive, filename, output, maximum):
    entries = [i for i in archive.infolist() if i.filename == 'stockfish/' + filename]
    if len(entries) != 1:
        raise ValueError(f'Missing or duplicate archive member {filename}')
    info = entries[0]
    if (not 0 < info.file_size <= maximum or info.is_dir()
            or stat.S_ISLNK(info.external_attr >> 16) or info.flag_bits & 1):
        raise ValueError(f'Unsupported archive member {filename}')
    with archive.open(info) as source, output.open('xb') as target:
        shutil.copyfileobj(source, target)


def extract(path: Path, directory: Path) -> Path:
    """The destination must be new. Refuse partial or pre-existing installs."""
    with path.open('rb') as source:
        verify(source, ARCHIVE_SHA256)
        source.seek(0)
        directory.mkdir()
        exe = directory / ENGINE
        with zipfile.ZipFile(source) as archive:
            for name in ('Copying.txt', 'AUTHORS', 'README.md'):
                copy_member(archive, name, directory / name, 1024 * 1024)
            copy_member(archive, ENGINE, exe, 150 * 1024 * 1024)
    with exe.open('rb') as binary:
        verify(binary, ENGINE_SHA256)
    return exe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    args = parser.parse_args()
    base = Path(tempfile.mkdtemp(prefix='verified-stockfish-'))
    print(extract(args.archive, base / 'engine'))


if __name__ == '__main__':
    main()

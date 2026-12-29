"""Pinned Windows build inputs and explicit, bounded archive extraction."""

from __future__ import annotations

import hashlib
import json
import re
import stat
import tarfile
import zipfile
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / 'windows' / 'inputs.json'
ORIGINS = {'files.pythonhosted.org', 'www.python.org', 'github.com', 'download.qt.io'}
RESERVED = re.compile(r'(?i)(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)\s*(?:\..*)?')
BAD = re.compile(r'[\x00-\x1f\\<>:"|?*]')
MIB = 1024 * 1024


def digest(path: Path) -> str:
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def clean_name(value: str) -> str:
    """Return a slash-separated Windows relative path or reject it."""
    if not value or BAD.search(value):
        raise ValueError(f'Unsafe archive path {value!r}')
    for part in value.split('/'):
        if not part or part.endswith(('.', ' ')) or RESERVED.fullmatch(part) or len(part) > 255:
            raise ValueError(f'Unsafe archive path {value!r}')
    return value


def reparse(path: Path) -> bool:
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


@dataclass(frozen=True)
class Input:
    filename: str
    sha256: str
    url: str
    role: str

    def __post_init__(self):
        parts = urlsplit(self.url)
        if (
            not re.fullmatch(r'[A-Za-z0-9_.-]+', clean_name(self.filename))
            or not re.fullmatch(r'[a-f0-9]{64}', self.sha256)
            or parts.scheme != 'https'
            or parts.netloc not in ORIGINS
            or parts.query
            or parts.fragment
            or parts.path.split('/')[-1] != self.filename
            or self.role not in ('runtime', 'build', 'opencv', 'engine', 'source', 'reference')
        ):
            raise ValueError(f'Invalid input {self.filename!r}')

    @contextmanager
    def open(self, cache: Path):
        path = cache / self.filename
        if reparse(path) or not path.is_file() or path.stat().st_size > 300 * MIB:
            raise ValueError(f'Unexpected input type or size for {self.filename}')
        with path.open('rb') as file:
            if hashlib.file_digest(file, 'sha256').hexdigest() != self.sha256:
                raise ValueError(f'Input SHA-256 mismatch for {self.filename}')
            file.seek(0)
            yield file


def manifest(path: Path = LOCK) -> dict[str, Input]:
    items = [Input(**data) for data in json.loads(path.read_text(encoding='utf-8'))]
    if len({item.filename.casefold() for item in items}) != len(items):
        raise ValueError('Duplicate Windows input')
    return {item.filename: item for item in items}


def new_folder(path: Path) -> Path:
    """A build can create one new directory under a caller-selected existing parent."""
    if not path.is_absolute() or not path.name or clean_name(path.name) != path.name:
        raise ValueError('Use an absolute path to a new folder.')
    parent = path.parent.resolve(strict=True)
    path = parent / path.name
    path.mkdir()
    return path


class Destination:
    """No extractall, overwrite, archive permissions, link following, or name aliasing."""

    def __init__(self, base: Path, *, limit=1024 * MIB, file_limit=160 * MIB, count=25000):
        self.base = new_folder(base)
        self.remaining = limit
        self.maximum = file_limit
        self.count = count
        self.entries: set[str] = set()
        self.directories = {''}

    def write(self, name, size, source):
        relative = clean_name(name)
        key = relative.casefold()
        if key in self.entries:
            raise ValueError(f'Duplicate file {relative}')
        if not 0 <= size <= min(self.maximum, self.remaining) or self.count < 1:
            raise ValueError(f'Archive exceeds build limits at {relative}')
        self.entries.add(key)
        self.remaining -= size
        self.count -= 1
        target = self.base / relative
        path = self.base
        for part in relative.split('/')[:-1]:
            path /= part
            folder = path.relative_to(self.base).as_posix()
            if folder not in self.directories:
                path.mkdir()
                self.directories.add(folder)
            elif reparse(path):
                raise ValueError(f'Unexpected directory link at {folder}')
        with target.open('xb') as file:
            left = size
            while left > 0:
                block = source.read(min(left, MIB))
                if not block or len(block) > left:
                    raise ValueError(f'Archive member size mismatch for {relative}')
                file.write(block)
                left -= len(block)
            if source.read(1):
                raise ValueError(f'Archive member size mismatch for {relative}')
        return target

    def archive(self, item: Input, cache: Path, choose: Callable[[str], str | None]):
        """Only the caller's explicit payload can be materialized under the new root."""
        with item.open(cache) as data:
            if item.filename.endswith('.tar.gz') or item.filename.endswith('.tar.xz'):
                self._tar(data, choose)
            else:
                self._zip(data, choose)

    def _zip(self, data, choose):
        with zipfile.ZipFile(data) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                name = choose(info.orig_filename)
                if name is None:
                    continue
                clean_name(info.orig_filename)
                mode = stat.S_IFMT(info.external_attr >> 16)
                if (
                    info.flag_bits & 1
                    or mode not in (0, stat.S_IFREG)
                    or info.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT
                ):
                    raise ValueError(f'Unsupported ZIP entry {info.orig_filename!r}')
                with archive.open(info) as source:
                    self.write(name, info.file_size, source)

    def _tar(self, data, choose):
        with tarfile.open(fileobj=data, mode='r|*') as archive:
            for entry in archive:
                if entry.isdir():
                    continue
                name = choose(entry.name)
                if name is None:
                    continue
                clean_name(entry.name)
                if not entry.isfile() or entry.issparse():
                    raise ValueError(f'Unsupported tar entry {entry.name!r}')
                source = archive.extractfile(entry)
                if source is None:
                    raise ValueError(f'Missing tar entry {entry.name!r}')
                with source:
                    self.write(name, entry.size, source)

"""Reproducible ZIP archives with a complete file inventory and bounded verification."""

from __future__ import annotations

import hashlib
import re
import shutil
import stat
import zipfile
from pathlib import Path

from tools.package_inputs import MIB, clean_name, digest, reparse

INVENTORY = 'SHA256SUMS'
MAX_COUNT = 3000
MAX_FILE = 300 * MIB
MAX_TOTAL = 1536 * MIB
MAX_INVENTORY = MIB


def tree(directory: Path) -> dict[str, Path]:
    """Never follow a link, even if it currently resolves inside the staging area."""
    files = {}
    keys = set()
    total = 0

    def visit(current):
        nonlocal total
        for child in current.iterdir():
            name = clean_name(child.relative_to(directory).as_posix())
            if name.casefold() in keys or len(keys) >= MAX_COUNT or reparse(child):
                raise ValueError(f'Unexpected staging entry {name!r}')
            keys.add(name.casefold())
            if child.is_dir():
                visit(child)
            else:
                size = child.stat().st_size
                total += size
                if not child.is_file() or size > MAX_FILE or total > MAX_TOTAL:
                    raise ValueError(f'Invalid staging file {name!r}')
                files[name] = child

    if reparse(directory) or not directory.is_dir():
        raise ValueError('Expected a staging folder.')
    visit(directory)
    return dict(sorted(files.items()))


def inventory(entries: dict[str, str]) -> bytes:
    return ''.join(f'{checksum}  {name}\n' for name, checksum in sorted(entries.items())).encode('utf-8')


def parse_inventory(raw: bytes) -> dict[str, str]:
    if not raw or len(raw) > MAX_INVENTORY:
        raise ValueError('Missing or oversized file inventory.')
    result = {}
    seen = {INVENTORY.casefold()}
    folders = {}
    for line in raw.decode('utf-8').splitlines():
        match = re.fullmatch(r'([a-f0-9]{64})  (.+)', line)
        if not match:
            raise ValueError('Invalid SHA-256 record.')
        name = clean_name(match[2])
        if name.casefold() in seen or name.casefold() in folders:
            raise ValueError(f'Duplicate file in inventory {name!r}')
        parts = name.split('/')
        for i in range(1, len(parts)):
            parent = '/'.join(parts[:i])
            key = parent.casefold()
            if key in seen or folders.setdefault(key, parent) != parent:
                raise ValueError(f'Ambiguous inventory path {name!r}')
        seen.add(name.casefold())
        result[name] = match[1]
    if inventory(result) != raw:
        raise ValueError('Unexpected inventory encoding or order.')
    return result


def seal(directory: Path):
    entries = tree(directory)
    if not entries or INVENTORY in entries:
        raise ValueError('Need a new, populated staging folder.')
    data = inventory({name: digest(path) for name, path in entries.items()})
    parse_inventory(data)
    with (directory / INVENTORY).open('xb') as output:
        output.write(data)


def verify_tree(directory: Path) -> dict[str, str]:
    files = tree(directory)
    listing = files.get(INVENTORY)
    if not listing or listing.stat().st_size > MAX_INVENTORY:
        raise ValueError('Missing or oversized file inventory.')
    expected = parse_inventory(listing.read_bytes())
    expected[INVENTORY] = digest(listing)
    if set(expected) != set(files):
        raise ValueError('Unexpected or missing files.')
    for name, path in files.items():
        if digest(path) != expected[name]:
            raise ValueError(f'File verification failed for {name!r}.')
    return expected


def archive(directory: Path, target: Path):
    """Write a deterministic archive using the pinned builder's zlib."""
    expected = verify_tree(directory)
    with zipfile.ZipFile(target, 'x', allowZip64=False) as output:
        for name in sorted(expected):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            with (directory / name).open('rb') as src, output.open(info, 'w') as dst:
                shutil.copyfileobj(src, dst, MIB)
    if verify_archive(target) != expected:
        raise ValueError('Archive and input inventories differ.')


def verify_archive(path: Path) -> dict[str, str]:
    if reparse(path) or not path.is_file() or path.stat().st_size > MAX_TOTAL + 16 * MIB:
        raise ValueError('Unexpected archive.')
    with zipfile.ZipFile(path) as package:
        infos = package.infolist()
        if not 2 <= len(infos) <= MAX_COUNT:
            raise ValueError('Unexpected ZIP member count.')
        total = 0
        members = {}
        seen = set()
        for info in infos:
            name = clean_name(info.orig_filename)
            total += info.file_size
            if (
                name.casefold() in seen
                or info.is_dir()
                or info.flag_bits & 1
                or info.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
                or info.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED)
                or info.file_size > MAX_FILE
                or total > MAX_TOTAL
            ):
                raise ValueError(f'Unexpected ZIP member {name!r}')
            seen.add(name.casefold())
            members[name] = info
        listing = members.get(INVENTORY)
        if not listing or listing.file_size > MAX_INVENTORY:
            raise ValueError('Missing or oversized file inventory.')
        raw = package.read(listing)
        expected = parse_inventory(raw)
        expected[INVENTORY] = hashlib.sha256(raw).hexdigest()
        if set(members) != set(expected):
            raise ValueError('Unexpected or missing ZIP members.')
        for name, info in members.items():
            with package.open(info) as entry:
                if hashlib.file_digest(entry, 'sha256').hexdigest() != expected[name]:
                    raise ValueError(f'ZIP verification failed for {name!r}.')
        return expected

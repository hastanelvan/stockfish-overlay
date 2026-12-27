"""Opt-in preparation of a Windows build cache. Fetch data only. Never install or execute it."""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.package_inputs import MIB, Input, manifest, new_folder, reparse


class SecureRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urlsplit(newurl)
        if parts.scheme != 'https' or not parts.hostname or parts.username is not None:
            raise ValueError('Unexpected download redirect.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(item: Input, cache: Path, opener):
    target = cache / item.filename
    if target.exists() or target.is_symlink():
        with item.open(cache):
            return 'verified'
    request = urllib.request.Request(item.url, headers={'User-Agent': 'Stockfish-Overlay-build/1.0'})
    pending = None
    try:
        with tempfile.NamedTemporaryFile(dir=cache, suffix='.partial', delete=False) as scratch:
            pending = Path(scratch.name)
            size = 0
            with opener.open(request, timeout=60) as response:
                if response.status != 200 or urlsplit(response.geturl()).scheme != 'https':
                    raise ValueError('Expected a complete HTTPS response.')
                while block := response.read(MIB):
                    size += len(block)
                    if size > 300 * MIB:
                        raise ValueError(f'Oversized input {item.filename}')
                    scratch.write(block)
            scratch.flush()
            os.fsync(scratch.fileno())
            scratch.seek(0)
            if hashlib.file_digest(scratch, 'sha256').hexdigest() != item.sha256:
                raise ValueError(f'Digest mismatch for {item.filename}.')
        # Windows rename is atomic within the volume and fails if a competing
        # writer has already claimed the final name. Never replace their file.
        if os.name == 'nt':
            pending.rename(target)
            pending = None
        else:
            os.link(pending, target)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)
    with item.open(cache):
        return 'downloaded'


def prepare(cache: Path, *, references=False):
    if not cache.exists():
        cache = new_folder(cache)
    if not cache.is_absolute() or reparse(cache) or not cache.is_dir():
        raise ValueError('Use an absolute path to a dedicated local cache.')
    opener = urllib.request.build_opener(SecureRedirect())
    for item in manifest().values():
        if item.role == 'reference' and not references:
            continue
        print(item.filename, fetch(item, cache, opener), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument(
        '--references', action='store_true', help='Also verify the optional development wheels.'
    )
    args = parser.parse_args()
    prepare(args.cache, references=args.references)

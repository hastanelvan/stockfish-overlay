"""Opt-in startup for one authorized display and one explicitly selected Windows engine."""
from __future__ import annotations

import ctypes as c
import json
import sys
from dataclasses import replace
from pathlib import Path

from content_digest import file_sha256
from release_info import selected_engine


class _Blob(c.Structure):
    _fields_ = [('length', c.c_uint32), ('data', c.c_void_p)]


def _user_data(data: bytes, *, protect: bool) -> bytes:
    """Windows per-user DPAPI, no prompts. Never execute a plain settings path."""
    if sys.platform != 'win32':
        raise OSError('Windows required')
    crypt = c.WinDLL('crypt32', winmode=0x800)
    operation = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    ptr = c.POINTER(_Blob)
    operation.argtypes = (ptr, c.c_void_p, ptr, c.c_void_p, c.c_void_p, c.c_uint32, ptr)
    operation.restype = c.c_int
    free = c.WinDLL('kernel32', winmode=0x800).LocalFree
    free.argtypes = (c.c_void_p,)
    free.restype = c.c_void_p
    raw = c.create_string_buffer(data)
    context = c.create_string_buffer(b'Stockfish Overlay / practice startup / 1')
    source = _Blob(len(data), c.addressof(raw))
    entropy = _Blob(c.sizeof(context), c.addressof(context))
    result = _Blob()
    if not operation(c.byref(source), None, c.byref(entropy), None, None, 1, c.byref(result)):
        raise OSError('Practice startup unavailable')
    try:
        return c.string_at(result.data, result.length)
    finally:
        free(result.data)


def _identity(display):
    return [display.name(), display.manufacturer(), display.model(), display.serialNumber(),
            list(display.geometry().getRect()), display.devicePixelRatio()]


def _local_exe(path):
    if not path.is_absolute() or path.drive.startswith('\\') or path.suffix.lower() != '.exe':
        raise ValueError('Select a trusted Windows executable (.exe).')
    resolved = path.resolve(strict=True)
    if resolved.drive.startswith('\\') or not resolved.is_file() or resolved.suffix.lower() != '.exe':
        raise ValueError('Select a trusted Windows executable (.exe).')
    return resolved


def authorize_startup(engine, display):
    """Bind the path, file contents and display together at explicit selection."""
    path = _local_exe(engine.path)
    with path.open('rb') as source:
        digest = file_sha256(source)
    if engine.expected_sha256 is not None and engine.expected_sha256 != digest:
        raise ValueError('Engine path changed. Select the engine again for verification.')
    record = json.dumps([str(path), digest, _identity(display)]).encode()
    return _user_data(record, protect=True).hex(), replace(engine, expected_sha256=digest)


def restore_startup(token, displays):
    """Reject an edited record, a missing or ambiguous display, or a changed file."""
    if not isinstance(token, str) or not 0 < len(token) <= 65536:
        return None
    try:
        name, digest, identity = json.loads(_user_data(bytes.fromhex(token), protect=False))
        matches = [s for s in displays if _identity(s) == identity]
        if len(matches) != 1 or not isinstance(name, str) or not isinstance(digest, str) or len(digest) != 64:
            return None
        path = _local_exe(Path(name))
        if str(path) != name:
            return None
        engine = selected_engine(path)
        if engine.expected_sha256 is not None and engine.expected_sha256 != digest:
            return None
        # Check before scanning and retain the pin for the worker's process launch.
        engine = replace(engine, expected_sha256=digest)
        engine.command()
        return engine, matches[0]
    except (ValueError, TypeError, OSError, RuntimeError):
        return None

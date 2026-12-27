"""SHA-256 for engine verification and the full-frame recognition cache."""

from __future__ import annotations

import ctypes as c
import hashlib
import os
from collections.abc import Iterable
from typing import BinaryIO

from release_info import bundled_root

# Windows 10+ bcrypt.h. This predefined algorithm handle is never closed.
_SHA256 = 0x41
_SYSTEM32 = 0x800
_MAX_BLOCK = (1 << 32) - 1


def _check(status: int) -> None:
    if status != 0:
        raise OSError(f'Windows SHA-256 failed (0x{status & 0xFFFFFFFF:08X}).')


class _WindowsSHA256:
    """Use the Windows provider in the portable build, which omits OpenSSL."""

    def __init__(self):
        dll = c.WinDLL('bcrypt.dll', winmode=_SYSTEM32)
        ptr, size = c.c_void_p, c.c_uint32

        def bind(name, *args):
            function = getattr(dll, 'BCrypt' + name)
            function.argtypes = args
            function.restype = c.c_int32
            return function

        self.create = bind('CreateHash', ptr, c.POINTER(ptr), ptr, size, ptr, size, size)
        self.update = bind('HashData', ptr, ptr, size, size)
        self.finish = bind('FinishHash', ptr, ptr, size, size)
        self.destroy = bind('DestroyHash', ptr)

    def digest(self, blocks: Iterable[memoryview]) -> bytes:
        handle = c.c_void_p()
        output = c.create_string_buffer(32)
        _check(self.create(_SHA256, c.byref(handle), None, 0, None, 0, 0))
        try:
            for block in blocks:
                if block.nbytes > _MAX_BLOCK:
                    raise OverflowError('SHA-256 input block exceeds the Windows size limit.')
                if block.nbytes:
                    first = c.c_ubyte.from_buffer(block)
                    _check(self.update(handle, c.byref(first), block.nbytes, 0))
            _check(self.finish(handle, output, len(output), 0))
            return output.raw
        finally:
            _check(self.destroy(handle))


_native = _WindowsSHA256() if os.name == 'nt' and bundled_root() is not None else None


def provider() -> str:
    return 'Windows CNG' if _native is not None else 'hashlib'


def _blocks(source: BinaryIO):
    view = memoryview(bytearray(256 * 1024))
    while True:
        count = source.readinto(view)
        if count is None or not 0 <= count <= view.nbytes:
            raise OSError('Could not read the engine file.')
        if not count:
            return
        yield view[:count]


def file_sha256(source: BinaryIO) -> str:
    """Read from the current position to EOF using the same bounded reads."""
    if _native is not None:
        return _native.digest(_blocks(source)).hex()
    digest = hashlib.sha256()
    for block in _blocks(source):
        digest.update(block)
    return digest.hexdigest()


def frame_sha256(pixels) -> bytes:
    """Hash a contiguous frame without keeping another copy of its contents."""
    data = memoryview(pixels)
    if _native is None or data.readonly or data.nbytes > _MAX_BLOCK:
        return hashlib.sha256(data).digest()
    return _native.digest((data,))

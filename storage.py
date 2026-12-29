"""Bounded UTF-8 reads and atomic replacement for user-owned files."""

from __future__ import annotations

import stat
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile


def read_text(path: Path, limit: int) -> str:
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError('File unavailable or too large.')
    with path.open('rb') as file:
        contents = file.read(limit + 1)
    if len(contents) > limit:
        raise ValueError('File unavailable or too large.')
    try:
        return contents.decode('utf-8-sig')
    except UnicodeDecodeError as error:
        raise ValueError('Choose a UTF-8 text file.') from error


def atomic_write(path: Path, text: str):
    """Leave the previous version intact on failure, including OneDrive lock errors."""
    data = text.encode('utf-8')
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        entry = path.lstat()
    except FileNotFoundError:
        pass
    else:
        if (
            not stat.S_ISREG(entry.st_mode)
            or getattr(entry, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise OSError('Choose a regular file without links.')
    output = QSaveFile(str(path))
    output.setDirectWriteFallback(False)
    if not output.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(output.errorString())
    if output.write(data) != len(data):
        reason = output.errorString()
        output.cancelWriting()
        raise OSError(reason)
    if not output.commit():
        raise OSError(output.errorString())

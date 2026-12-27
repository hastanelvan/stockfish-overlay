"""Shared review-build metadata. No update checks or remote version lookup."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from engine import EngineBinary

VERSION = '1.0.0-rc.8'
ENGINE_DIGEST = '45bc8e4969147db9c2eb533810637994619bff0eacc81ccfd9854394901bcbd0'


def bundled_root() -> Path | None:
    application = Path(__file__).resolve().parent
    runtime = Path(sys.executable).resolve().parent
    if application.name == 'app' and runtime == application.parent / 'runtime':
        return application.parent
    return None


def bundled_engine() -> EngineBinary | None:
    from engine import EngineBinary

    root = bundled_root()
    return None if root is None else EngineBinary(root / 'engine' / 'stockfish.exe', ENGINE_DIGEST)


def selected_engine(path: str | Path) -> EngineBinary:
    """Retain verification even if the user reselects the bundled path."""
    from engine import EngineBinary

    bundled = bundled_engine()
    selected = Path(path)
    if bundled is None:
        return EngineBinary(selected)
    if Path(os.path.abspath(path)) == bundled.path:
        return bundled
    try:
        # Preserve the pinned choice on restart, even if the alias changes.
        if selected.samefile(bundled.path):
            return bundled
    except OSError:
        # The engine or an optional package component may be missing.
        # Check again in the worker, which reports access errors to the UI.
        pass
    return EngineBinary(selected, bundled_path=bundled.path)

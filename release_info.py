"""Shared review-build metadata. No update checks or remote version lookup."""

import os
import sys
from pathlib import Path

from engine import EngineBinary

VERSION = '1.0.0-rc.1'
ENGINE_DIGEST = '45bc8e4969147db9c2eb533810637994619bff0eacc81ccfd9854394901bcbd0'


def bundled_engine() -> EngineBinary | None:
    application = Path(__file__).resolve().parent
    runtime = Path(sys.executable).resolve().parent
    if application.name == 'app' and runtime == application.parent / 'runtime':
        return EngineBinary(application.parent / 'engine' / 'stockfish.exe', ENGINE_DIGEST)
    return None


def selected_engine(path: str | Path) -> EngineBinary:
    """Retain verification even if the user reselects the bundled path."""
    bundled = bundled_engine()
    if bundled and Path(os.path.abspath(path)) == bundled.path:
        return bundled
    return EngineBinary(Path(path))

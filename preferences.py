"""Typed, bounded local preferences. No executable selection or automatic capture is persisted."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from storage import atomic_write, read_text

LIMITS = {
    'bar_width': (34, 72),
    'candidate_count': (1, 3),
    'indicator_width': (3, 18),
    'opacity': (25, 100),
    'label_size': (10, 20),
    'time_ms': (100, 30_000),
    'depth': (0, 64),
    'threads': (1, 16),
    'hash_mb': (1, 512),
}


@dataclass(frozen=True, slots=True)
class Options:
    language: str = 'en'
    dark: bool = True
    bar_visible: bool = True
    bar_right: bool = False
    bar_width: int = 46
    candidates_visible: bool = True
    candidate_count: int = 3
    indicator_width: int = 9
    opacity: int = 85
    label_size: int = 13
    alternative_colors: bool = False
    time_ms: int = 700
    depth: int = 0
    threads: int = 1
    hash_mb: int = 32

    def __post_init__(self):
        for field, value in asdict(self).items():
            if field in LIMITS:
                low, high = LIMITS[field]
                valid = type(value) is int and low <= value <= high
            elif field == 'language':
                valid = value in ('en', 'tr')
            else:
                valid = type(value) is bool
            if not valid:
                raise ValueError('Invalid settings.')

    @property
    def colors(self):
        # Ranks are also displayed as numbers. The second palette uses the
        # blue, orange and reddish purple hues from the Okabe–Ito palette.
        if self.alternative_colors:
            return ('#56b4e9', '#e69f00', '#cc79a7')
        return ('#27ca78', '#ff982c', '#f4535f')

    @property
    def search_limits(self):
        return self.candidate_count, self.time_ms, self.depth, self.threads, self.hash_mb

    def save(self, path: Path):
        atomic_write(path, json.dumps(asdict(self), indent=2, sort_keys=True) + '\n')

    @classmethod
    def load(cls, path: Path) -> Options:
        if not path.exists():
            return cls()
        try:
            raw = json.loads(read_text(path, 16_384))
            if type(raw) is not dict:
                raise ValueError
            return cls(**raw)
        except (TypeError, ValueError, RecursionError) as error:
            raise ValueError('Invalid settings.') from error

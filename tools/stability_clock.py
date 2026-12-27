"""Keep elapsed wall time distinct from continuous event-loop observations."""

from __future__ import annotations

import time
from collections.abc import Callable


class StabilityClock:
    """A Qt timer samples without raising. Verify in the test driver, including after the last wait."""

    LIMIT = 15
    SAMPLE_MS = 2000

    def __init__(self, now: Callable[[], float] = time.monotonic):
        self.now = now
        self.previous = now()
        self.largest_gap = 0.0
        self.observations = 0

    def sample(self) -> None:
        current = self.now()
        self.largest_gap = max(self.largest_gap, current - self.previous)
        self.previous = current
        self.observations += 1

    def verify(self) -> None:
        self.sample()
        if self.largest_gap > self.LIMIT:
            raise RuntimeError(f'Unobserved interval of {self.largest_gap:.6f} s exceeds {self.LIMIT} s')

    def summary(self) -> dict[str, float]:
        return dict(
            observations=self.observations, largest_gap_s=round(self.largest_gap, 6), limit_s=self.LIMIT
        )

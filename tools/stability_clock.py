"""Check continuity and engine ownership in both endurance drivers."""

from __future__ import annotations

import time
from collections.abc import Callable


def engine_child(parent, engine):
    """Use the same observation to check ownership and sample process resources."""
    children = parent.children()
    if len(children) != 1 or children[0].pid != engine.transport.get_pid():
        raise RuntimeError('Unexpected child ownership during analysis')
    return children[0]


class EventPump:
    """Process offscreen Qt events without creating a signal connection per wait."""

    def __init__(self):
        from PySide6.QtCore import QEventLoop, Qt, QTimer

        self.loop = QEventLoop()
        self.timer = QTimer(self.loop)
        self.timer.setSingleShot(True)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.loop.quit)

    def wait_ms(self, milliseconds: int) -> None:
        if self.loop.isRunning():
            raise RuntimeError('Nested verification wait')
        self.timer.start(max(1, milliseconds))
        try:
            if not self.timer.isActive():
                raise RuntimeError('Could not start verification timer')
            if self.loop.exec() or self.timer.isActive():
                raise RuntimeError('Verification wait was interrupted')
        finally:
            self.timer.stop()

    def wait_for(self, condition, label, timeout=15, *, poll_ms=30):
        deadline = time.monotonic() + timeout
        while True:
            ready = condition()
            remaining = deadline - time.monotonic()
            if ready and remaining >= 0:
                return
            if remaining <= 0:
                raise RuntimeError(f'Timed out during {label}')
            self.wait_ms(min(poll_ms, max(1, round(remaining * 1000))))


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

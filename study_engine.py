"""Serialize study searches and session retirement without blocking the Qt event loop."""

from __future__ import annotations

from enum import Enum

import chess
from PySide6.QtCore import QObject, QTimer, Signal

from analysis import Snapshot
from engine import Analyzer, EngineBinary, EngineMonitor, EngineSession
from engine import EngineCloser as _Retire
from positions import validate_transition
from preferences import Options


class Phase(Enum):
    MISSING = 'Choose an engine'
    UNAVAILABLE = 'Position unavailable'
    PAUSED = 'Analysis paused.'
    WORKING = 'Analyzing…'
    READY = 'Ready'
    TERMINAL = 'Game over.'
    ERROR = 'Engine unavailable'
    STOPPING = 'Finishing analysis…'


class StudyEngine(QObject):
    changed = Signal()
    drained = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.session = EngineSession()
        self._monitor = EngineMonitor(self.session, self)
        self._monitor.lost.connect(self._engine_lost)
        self.binary: EngineBinary | None = None
        self.options = Options()
        self.worker: Analyzer | None = None
        self.closer: _Retire | None = None
        self.serial = 0
        self._pending = False
        self._retire = False
        self._stopping = False
        self._delay = QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.setInterval(125)
        self._delay.timeout.connect(self._drive)
        self.phase = Phase.MISSING
        self.error = None
        self.board: chess.Board | None = None
        self.snapshot: Snapshot | None = None

    def request(
        self, board: chess.Board | None, binary: EngineBinary | None, options: Options, *, paused=False
    ):
        if self._stopping:
            return
        self._cancel()
        try:
            if board is not None:
                validate_transition(board, self.board)
            snapshot = Snapshot.terminal(board) if board is not None else None
        except ValueError:
            board = None
            snapshot = None
        self._retire |= binary != self.binary or paused or binary is None or board is None
        self.binary, self.options = binary, options
        self.board = board.copy() if board is not None else None
        self.snapshot = snapshot
        self.error = None
        if board is None:
            self.phase = Phase.UNAVAILABLE
        elif self.snapshot is not None:
            self._retire = True
            self.phase = Phase.TERMINAL
        elif binary is None:
            self.phase = Phase.MISSING
        elif paused:
            self.phase = Phase.PAUSED
        else:
            self.phase = Phase.WORKING
            self._pending = True
            self._delay.start()
        self.changed.emit()
        self._drive()

    def _cancel(self):
        self.serial += 1
        self._pending = False
        self._delay.stop()
        if self.worker is not None:
            self.worker.requestInterruption()

    def _drive(self):
        if self.worker is not None or self.closer is not None:
            return
        if self._retire:
            self._retire = False
            if self.session.engine is not None:
                self.closer = _Retire(self.session)
                self.closer.finished.connect(self._retired)
                self.closer.start()
                return
        if self._stopping:
            self.drained.emit()
            return
        if not self._pending or self._delay.isActive():
            return
        self._pending = False
        opt = self.options
        self.worker = Analyzer(
            self.board,
            self.binary,
            opt.time_ms / 1000,
            self.session,
            multipv=opt.candidate_count,
            depth=opt.depth or None,
            threads=opt.threads,
            hash_mb=opt.hash_mb,
        )
        self.worker.generation = self.serial
        self.worker.snapshot.connect(self._result)
        self.worker.failure.connect(self._failed)
        self.worker.finished.connect(self._finished)
        self.worker.start()

    def _current(self):
        return (
            self.worker is not None
            and self.worker is self.sender()
            and self.serial == self.worker.generation
            and not self._stopping
        )

    def _result(self, snapshot):
        # The engine uses legal-only en passant FEN. Document export preserves
        # literal double-push targets and must not be used as the comparison key.
        if self._current() and self.board is not None and snapshot.fen == self.board.fen():
            if self._monitor.has_exited():
                self._set_error('The engine closed unexpectedly.')
                return
            self.snapshot = snapshot
            self.phase = Phase.READY
            self.changed.emit()

    def _engine_lost(self):
        if self.phase == Phase.READY:
            self._set_error('The engine closed unexpectedly.')

    def _failed(self, reason):
        if self._current():
            self._set_error(reason)

    def _set_error(self, reason):
        self.snapshot = None
        self._pending = False
        self._stopping = False
        self.phase = Phase.ERROR
        self.error = reason
        self.changed.emit()

    def _finished(self):
        if self.sender() is self.worker:
            if self._current() and self.phase == Phase.WORKING:
                self._set_error('No analysis returned.')
            self.worker = None
            self._drive()

    def _retired(self):
        if self.sender() is self.closer:
            error = self.closer.error
            self.closer = None
            if error is not None:
                # Retain ownership and retry cleanup before another search.
                # A delayed error cannot invalidate a rules-based result.
                self._retire = True
                if self.phase == Phase.TERMINAL:
                    self.error = error
                    self.changed.emit()
                else:
                    self._set_error(error)
                return
            self._drive()

    @property
    def idle(self) -> bool:
        return not (self.worker or self.closer or self.session.engine or self._pending)

    def shutdown(self) -> bool:
        """Return immediately. A window awaiting cleanup closes on drained."""
        if self.idle:
            self._delay.stop()
            return True
        self._stopping = True
        self._cancel()
        self._retire = True
        self.phase = Phase.STOPPING
        self.snapshot = self.error = None
        self.changed.emit()
        self._drive()
        return self.idle

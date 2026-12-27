"""One UCI process per session. Only the owning worker performs synchronous searches."""
from __future__ import annotations

import asyncio
import hashlib
import math
import os
import subprocess
import weakref
from dataclasses import dataclass
from pathlib import Path
from threading import Event, Thread
from time import monotonic

import chess
import chess.engine
from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot

from analysis import Iteration, Line
from i18n import Message, message_value
from positions import game_outcome, parse_fen, validate_position


@dataclass(frozen=True)
class EngineBinary:
    path: Path
    expected_sha256: str | None = None
    bundled_path: Path | None = None

    def command(self) -> str:
        """Check the selected program on the worker, before every new process."""
        path = self.path.resolve()
        if os.name == 'nt' and path.suffix.lower() != '.exe':
            raise ValueError('Select a trusted Windows executable (.exe).')
        # A custom selection may have become a hard link to the packaged
        # engine. Never silently switch a selection between trust policies.
        if self.bundled_path is not None:
            selected = path.stat()
            try:
                installed = self.bundled_path.stat()
            except FileNotFoundError:
                pass  # A separately selected engine can run without the bundled one.
            else:
                if os.path.samestat(selected, installed):
                    raise ValueError('Engine path changed. Select the engine again for verification.')
        if self.expected_sha256 is not None:
            with path.open('rb') as source:
                actual = hashlib.file_digest(source, 'sha256').hexdigest()
            if actual != self.expected_sha256:
                raise ValueError('Bundled engine verification failed. Reinstall from a verified package.')
        return str(path)


def strength_options(engine, elo):
    options = engine.options
    rating = options.get("UCI_Elo")
    can_limit = rating is not None and "UCI_LimitStrength" in options
    if elo is not None and can_limit and rating.min <= elo <= rating.max:
        return {"UCI_LimitStrength": True, "UCI_Elo": elo}, f"{elo} Elo"
    if elo not in (None, 3500):
        if can_limit:
            raise ValueError(Message('This engine supports {}–{} Elo.', rating.min, rating.max))
        raise ValueError('This engine does not support Elo settings.')
    full = {}
    if "UCI_LimitStrength" in options:
        full["UCI_LimitStrength"] = False
    if "Skill Level" in options:
        full["Skill Level"] = options["Skill Level"].max
    label = 'Full strength'
    if elo is not None:
        if can_limit and elo > rating.max:
            label = Message('Full strength (engine Elo limit {})', rating.max)
        else:
            label = Message('Full strength (engine does not support {} Elo)', elo)
    return full, label


def last_capture(board):
    if board.move_stack:
        previous = board.copy(stack=1)
        move = previous.pop()
        if previous.is_capture(move):
            return move
    return None


def natural_move_priority(board, move, last_move):
    if board.is_castling(move):
        return 4
    if last_move is not None and move.to_square == last_move.to_square and board.is_capture(move):
        return 3
    home_rank = 0 if board.turn == chess.WHITE else 7
    piece = board.piece_type_at(move.from_square)
    if piece in (chess.KNIGHT, chess.BISHOP) and chess.square_rank(move.from_square) == home_rank:
        if chess.square_rank(move.to_square) != home_rank:
            return 2
    if piece == chess.PAWN and move.to_square in (chess.D4, chess.E4, chess.D5, chess.E5):
        return 1
    return int(board.gives_check(move))


def human_move(board, selected, scores, last_move=None):
    """Break small evaluation ties around Stockfish's strength-adjusted choice."""
    anchor_score = scores.get(selected)
    if anchor_score is None or anchor_score.is_mate():
        return selected
    anchor = anchor_score.pov(board.turn).score()
    preference = (natural_move_priority(board, selected, last_move), 0)
    result = selected
    for move, score in scores.items():
        if score is None or score.is_mate():
            continue
        cp = score.pov(board.turn).score()
        # Stay within 15 centipawns of the selected move, including at limited Elo.
        # Preserve a non-losing evaluation and a clear (one-pawn) advantage.
        if abs(cp - anchor) > 15 or (anchor >= 0 > cp) or (anchor >= 100 > cp):
            continue
        candidate = (natural_move_priority(board, move, last_move), -abs(cp - anchor))
        if candidate > preference:
            result, preference = move, candidate
    return result


class UciProtocol(chess.engine.UciProtocol):
    """Reap failed handshakes before SimpleEngine shuts down its asyncio loop."""

    async def initialize(self):
        try:
            await super().initialize()
        except (asyncio.CancelledError, Exception):
            if self.transport is not None:
                self.transport.close()
                await asyncio.wait_for(asyncio.shield(self.returncode), 2.0)
            raise


class EngineSession:
    """Serial access only. Close after joining any active worker."""

    def __init__(self, timeout=5.0):
        self.engine = None
        self.path = None
        self.timeout = timeout
        self.closing = False

    def get(self, path, *, cancelled: Event | None = None):
        """Reuse the session or start a verified engine unless the request was withdrawn."""
        if self.closing or self.engine is None or self.path != path or self.engine.returncode.done():
            self.close()
            if cancelled is not None and cancelled.is_set():
                return None
            # No shell, no PATH search for a relative selection. Lists support test peers.
            if isinstance(path, list):
                command = path
            else:
                binary = path if isinstance(path, EngineBinary) else EngineBinary(Path(path))
                command = binary.command()
            # Reading and hashing an executable can outlast the position.
            if cancelled is not None and cancelled.is_set():
                return None
            self.engine = chess.engine.SimpleEngine.popen(
                UciProtocol, command, timeout=self.timeout,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            )
            self.path = path
        return self.engine

    def close(self):
        engine = self.engine
        if engine is None:
            return
        self.closing = True
        engine.timeout = 0.75
        try:
            engine.quit()
        except Exception:
            engine.close()
        # close() schedules transport shutdown. Wait for the actual child exit.
        engine.returncode.result(timeout=2.0)
        self.engine = self.path = None
        self.closing = False


class EngineMonitor(QObject):
    """Observe an idle peer without polling or holding its window open."""

    lost = Signal()
    _completed = Signal(object)

    def __init__(self, session: EngineSession, parent: QObject):
        super().__init__(parent)
        self._session = session
        self._watched = None
        self._completed.connect(self._deliver, Qt.ConnectionType.QueuedConnection)

    def has_exited(self) -> bool:
        """Check before displaying a result and subscribe once per child."""
        engine = self._session.engine
        if engine is None:
            return False
        status = engine.returncode
        if status is not self._watched:
            self._watched = status
            owner = weakref.ref(self)

            def notify(finished):
                # python-chess may complete this future on its own thread.
                watch = owner()
                if watch is not None:
                    try:
                        watch._completed.emit(finished)
                    except RuntimeError:
                        # Its C++ parent was already destroyed.
                        pass

            status.add_done_callback(notify)
        return status.done()

    @Slot(object)
    def _deliver(self, finished):
        if self._watched is not finished:
            return
        self._watched = None
        engine = self._session.engine
        if not self._session.closing and engine is not None and engine.returncode is finished:
            self.lost.emit()


class EngineCloser(QThread):
    """Retire an idle session off the GUI thread. The owner retains it on failure."""

    def __init__(self, session):
        super().__init__()
        self.session = session
        self.error = None

    def run(self):
        try:
            self.session.close()
        except Exception as error:
            self.error = Message('Engine shutdown error: {}', error)


def resource_options(engine, threads, hash_mb):
    result = {}
    for key, setting, limit in (('Threads', threads, 16), ('Hash', hash_mb, 512)):
        if setting is None:
            continue
        option = engine.options.get(key)
        if (not option or not 1 <= setting <= limit or
                option.min is not None and setting < option.min or
                option.max is not None and setting > option.max):
            raise ValueError(Message('Unsupported engine setting: {}', key))
        result[key] = setting
    return result


def display_line(line: Line):
    value = line.evaluation
    score = 'No evaluation'
    if value is not None:
        if value.mate is not None:
            score = Message('Mate {}', f'{value.mate:+d}')
        elif value.cp is not None:
            score = f'{value.cp / 100:+.2f}'
        else:
            score = value.text
    return dict(uci=line.uci, san=line.san, score=score)


def _wait_until(event: Event, deadline: float) -> bool:
    # A Windows timed wait may return before the monotonic deadline.
    while (remaining := deadline - monotonic()) > 0:
        if event.wait(remaining):
            return True
    return event.is_set()


class Analyzer(QThread):
    success = Signal(str, str, object)
    failure = Signal(object)
    variations = Signal(object)  # Legacy practice view, selected bestmove first.
    snapshot = Signal(object)  # Immutable, ranked, White-perspective analysis.

    def __init__(self, fen: str | chess.Board, executable, seconds: float, session=None,
                 multipv=1, elo=None, human_like=False, last_move=None, *,
                 depth=None, threads=None, hash_mb=None):
        super().__init__()
        self.multipv = multipv
        self.elo = elo
        self.effective_strength_text = None
        self.human_like = human_like
        self.last_move = last_move
        self.session = session
        self._owns_session = session is None
        self.position = fen.copy() if isinstance(fen, chess.Board) else fen
        self.executable = executable
        self.seconds = seconds
        self.depth = depth
        self.threads = threads
        self.hash_mb = hash_mb
        self.cancelled = Event()
        self._wake = Event()
        self._expired = Event()

    def requestInterruption(self):
        """Wake the watchdog even if wait() is stuck waiting for bestmove."""
        self.cancelled.set()
        self._wake.set()
        super().requestInterruption()

    def _watch(self, engine, search, done, deadline):
        interrupted = _wait_until(self._wake, deadline)
        if done.is_set():
            return
        if not interrupted:
            self._expired.set()
        close_by = min(monotonic(), deadline) + 0.65
        try:
            search.stop()
        except (chess.engine.EngineError, RuntimeError):
            pass
        if not _wait_until(done, close_by):
            engine.close()

    def _collect(self, engine, search, board, lines):
        # SimpleEngine bounds starting a search. After that, both threads must
        # use the same deadline even when the watchdog is slow to start.
        timeout = getattr(engine, 'timeout', None)
        grace = min(2.0, timeout) if isinstance(timeout, (int, float)) and timeout > 0 else 2.0
        deadline = monotonic() + self.seconds + grace
        done = Event()
        watchdog = Thread(target=self._watch, args=(engine, search, done, deadline), name='UCI deadline')
        watchdog.start()
        try:
            iteration = Iteration(board, lines)
            streamed = False
            # python-chess aggregates fields with dict.update, so read complete
            # individual messages to keep each score, bound and PV together.
            for info in search:
                streamed = True
                iteration.add(info)
            selected = search.wait().move
            if monotonic() >= deadline:
                self._expired.set()
                raise TimeoutError
        finally:
            done.set()
            self._wake.set()
            watchdog.join()
        if not streamed:
            # Adapters without streaming may provide one final set of rows.
            for rank, info in enumerate(search.multipv, 1):
                iteration.add({'multipv': rank, **info})
        iteration.finish(selected)
        return selected, iteration

    def _analyse(self, session):
        if self.cancelled.is_set():
            return
        board = parse_fen(self.position) if isinstance(self.position, str) else validate_position(self.position)
        if game_outcome(board):
            raise ValueError('The game is over. There are no moves to suggest.')
        if (not math.isfinite(self.seconds) or not 0 < self.seconds <= 60 or
                not 1 <= self.multipv <= 3 or self.depth is not None and not 1 <= self.depth <= 64):
            raise ValueError('Invalid search limits.')
        if self.cancelled.is_set():
            return
        engine = session.get(self.executable, cancelled=self.cancelled)
        if self.cancelled.is_set():
            return
        count = min(self.multipv, board.legal_moves.count())
        options, self.effective_strength_text = strength_options(engine, self.elo)
        if self.cancelled.is_set():
            return
        options.update(resource_options(engine, self.threads, self.hash_mb))
        alternatives = self.human_like or options.get("UCI_LimitStrength")
        lines = min(board.legal_moves.count(), 4) if alternatives else count
        limit = chess.engine.Limit(time=self.seconds, depth=self.depth)
        if self.cancelled.is_set():
            return
        with engine.analysis(board, limit, multipv=lines, options=options) as search:
            selected, iteration = self._collect(engine, search, board, lines)
        if self.cancelled.is_set():
            return
        if self._expired.is_set():
            raise TimeoutError
        if selected is None or selected not in board.legal_moves:
            raise ValueError('Stockfish did not return a legal move.')
        if self.human_like:
            selected = human_move(board, selected, iteration.scores(), self.last_move)
        result = iteration.snapshot(selected, count)
        ranked = iteration.ranked(selected, count, result)
        if self.cancelled.is_set():
            return
        self.snapshot.emit(ranked)
        # Existing Elo and training modes may intentionally select a lower-ranked line.
        practice = [result.recommended, *(line for line in result.lines if line != result.recommended)]
        results = [display_line(line) for line in practice[:count]]
        if self.cancelled.is_set():
            return
        self.variations.emit(results)
        if self.cancelled.is_set():
            return
        first = results[0]
        self.success.emit(first['uci'], first['san'], first['score'])

    def run(self):
        # A failed close must not discard the last reference to a live child.
        if self.session is None:
            self.session = EngineSession()
        session = self.session
        failed = False
        try:
            self._analyse(session)
        except Exception as error:
            failed = True
            if not self.cancelled.is_set():
                if self._expired.is_set() or isinstance(error, TimeoutError):
                    self.failure.emit('Engine response timed out.')
                elif isinstance(error, (OSError, chess.engine.EngineError, ValueError)):
                    self.failure.emit(message_value(error))
                else:
                    self.failure.emit(Message('Unexpected error: {}', error))
        finally:
            if self._owns_session or failed:
                try:
                    session.close()
                except (OSError, RuntimeError, TimeoutError) as error:
                    if not self.cancelled.is_set():
                        self.failure.emit(Message('Engine shutdown error: {}', error))

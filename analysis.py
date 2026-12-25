"""Immutable chess analysis shared by the offline board, lines and evaluation bar."""
from __future__ import annotations

from dataclasses import dataclass
from math import tanh

import chess
import chess.engine

from positions import INVALID, game_outcome, valid_diagram, validate_position


@dataclass(frozen=True, slots=True)
class Evaluation:
    """Signed from White's perspective. Mate zero means White is already mated."""

    cp: int | None = None
    mate: int | None = None
    result: str | None = None

    def __post_init__(self):
        if sum(value is not None for value in (self.cp, self.mate, self.result)) != 1:
            raise ValueError('Provide exactly one evaluation.')
        if self.result is not None and self.result not in ('1-0', '0-1', '1/2-1/2'):
            raise ValueError('Invalid game result.')

    @classmethod
    def from_score(cls, score: chess.engine.PovScore) -> Evaluation:
        white = score.white()
        if white.is_mate():
            if white.mate() == 0:
                return cls(result='1-0' if white == chess.engine.MateGiven else '0-1')
            return cls(mate=white.mate())
        return cls(cp=white.score())

    @property
    def text(self) -> str:
        if self.result is not None:
            return self.result
        if self.mate is not None:
            return f"{'-' if self.mate < 0 else ''}M{abs(self.mate)}"
        if not self.cp:
            return '0.0'
        return f'{self.cp / 100:+.2f}' if abs(self.cp) < 10 else f'{self.cp / 100:+.1f}'

    @property
    def white_fraction(self) -> float:
        """Bounded display scale. This is not a probability."""
        if self.result:
            return {'1-0': 1.0, '0-1': 0.0, '1/2-1/2': 0.5}[self.result]
        if self.mate is not None:
            return 1.0 if self.mate > 0 else 0.0
        return 0.5 + 0.48 * tanh((self.cp or 0) / 400)


@dataclass(frozen=True, slots=True)
class Line:
    uci: str
    san: str
    evaluation: Evaluation | None
    pv: tuple[str, ...]
    depth: int | None = None


@dataclass(frozen=True, slots=True)
class Snapshot:
    fen: str
    lines: tuple[Line, ...]
    recommended: Line | None
    outcome: chess.Outcome | None = None

    @property
    def evaluation(self) -> Evaluation | None:
        if self.outcome is not None:
            return Evaluation(result=self.outcome.result())
        return self.lines[0].evaluation if self.lines else None

    @classmethod
    def terminal(cls, board: chess.Board, *, verify_history=False) -> Snapshot | None:
        """Classify a diagram. Repetition always needs a verified history.

        Study also rejects moves beyond an earlier forced outcome. Diagram
        exploration can still classify hypothetical continuations of a dead board.
        """
        if not valid_diagram(board):
            raise ValueError(INVALID)
        outcome = game_outcome(board)
        if outcome is None:
            return None
        if board.move_stack and (verify_history or outcome.termination == chess.Termination.FIVEFOLD_REPETITION):
            validate_position(board)
        return cls(board.fen(), (), None, outcome)


class Iteration:
    """Collect individual UCI records without merging unrelated PV and score fields.

    Keep the last complete sweep for interrupted deeper searches. A new root
    at the same depth can also start a fresh MultiPV sweep.
    """

    def __init__(self, board: chess.Board, capacity: int):
        self.board = board
        self.capacity = capacity
        self.depth = -1
        self.rows: dict[int, chess.engine.InfoDict] = {}
        self.complete: dict[int, chess.engine.InfoDict] = {}

    def add(self, info: chess.engine.InfoDict):
        pv = info.get('pv')
        if not pv or pv[0] not in self.board.legal_moves:
            return
        depth = info.get('depth', 0)
        rank = info.get('multipv', 1)
        if depth < self.depth or not 1 <= rank <= self.capacity:
            return
        if depth > self.depth or rank == 1:
            self.rows.clear()
            self.depth = depth
        self.rows[rank] = info
        if len(self.rows) == self.capacity:
            exact = {move for move, score, _ in self.records() if score is not None}
            if len(exact) == self.capacity:
                self.complete = self.rows.copy()

    def finish(self, selected: chess.Move):
        """Prefer one fully scored depth to a mixture of earlier and later lines."""
        if self.capacity == 1 or not self.complete:
            return
        complete_moves = {row['pv'][0] for row in self.complete.values()}
        # A new bestmove may only occur in the partial iteration. In that
        # case report fewer choices rather than associating older alternatives.
        if selected in complete_moves or selected not in self.scores():
            self.rows = self.complete
            self.depth = self.rows[1].get('depth', 0)

    def records(self):
        seen = set()
        for rank in range(1, len(self.rows) + 1):
            info = self.rows.get(rank)
            if not info:
                break
            move = info['pv'][0]
            if move in seen:
                continue
            seen.add(move)
            score = None if info.get('lowerbound') or info.get('upperbound') else info.get('score')
            yield move, score, info

    def scores(self):
        return {move: score for move, score, _ in self.records()}

    def _candidate_score(self, move: chess.Move, score: chess.engine.PovScore | None):
        # A terminal first ply is already known. It takes precedence over
        # estimates, including bound-only lines and missing UCI scores.
        after = self.board.copy()
        after.push(move)
        result = game_outcome(after)
        if not result:
            return score
        if result.winner is None:
            return chess.engine.PovScore(chess.engine.Cp(0), self.board.turn)
        return chess.engine.PovScore(chess.engine.Mate(1), result.winner)

    def snapshot(self, selected: chess.Move, count: int) -> Snapshot:
        terminal = Snapshot.terminal(self.board)
        if terminal is not None:
            return terminal
        if selected not in self.board.legal_moves:
            raise ValueError('Stockfish did not return a legal move.')
        # Sort exact scores from the mover's perspective. A bound or missing
        # score is incomparable, so preserve that sweep's reported MultiPV ranks.
        ranked = [(move, self._candidate_score(move, score), info) for move, score, info in self.records()]
        if all(score is not None for _, score, _ in ranked):
            ranked.sort(key=lambda row: row[1].pov(self.board.turn), reverse=True)
        lines = []
        recommended = None
        for move, score, info in ranked:
            replay = self.board.copy()
            pv = []
            for ply in info['pv'][:24]:
                if game_outcome(replay) or ply not in replay.legal_moves:
                    break
                pv.append(replay.san_and_push(ply))
            evaluation = Evaluation.from_score(score) if score is not None else None
            line = Line(move.uci(), pv[0], evaluation, tuple(pv), info.get('depth'))
            if move == selected:
                recommended = line
            lines.append(line)
        if recommended is None:
            san = self.board.san(selected)
            score = self._candidate_score(selected, None)
            recommended = Line(selected.uci(), san, Evaluation.from_score(score) if score else None, (san,))
            if not lines:
                lines.append(recommended)
        return Snapshot(self.board.fen(), tuple(lines[:count]), recommended)

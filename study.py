"""Offline game trees and navigation, independent of the engine and GUI."""

from __future__ import annotations

import json
from collections.abc import Iterator

import chess
import chess.pgn

from notation import (
    MAX_DEPTH,
    MAX_GAMES,
    MAX_MOVES,
    MAX_PLIES,
    export_pgn,
    new_game,
    parse_pgn,
    update_mainline,
)
from positions import game_result, legal_move, validate_position

FORMAT = 'stockfish-overlay.study/1'


def _valid_index(value, count):
    return type(value) is int and 0 <= value < count


def _count_moves(games):
    pending = list(games)
    count = -len(games)
    while pending:
        count += 1
        if count > MAX_MOVES:
            raise ValueError('Game exceeds the supported move limit.')
        node = pending.pop()
        pending.extend(node.variations)
    return count


def _game_for_position(board):
    validate_position(board)
    if len(board.move_stack) > MAX_PLIES:
        raise ValueError('Game exceeds the supported move limit.')
    game = new_game(board.root())
    game.add_line(board.move_stack)
    game.headers['Result'] = game_result(board)
    return game


def _unique_fields(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError('Invalid saved study.')
    return data


class Study:
    """Preserve imported games while navigating and adding legal side variations."""

    def __init__(self, games: list[chess.pgn.Game] | None = None):
        self.games = [new_game(chess.Board())] if games is None else list(games)
        if not 1 <= len(self.games) <= MAX_GAMES:
            raise ValueError('Invalid game collection.')
        self.move_count = _count_moves(self.games)
        self.flipped = False
        self.dirty = False
        self.select(0)

    @classmethod
    def from_board(cls, board: chess.Board) -> Study:
        study = cls([_game_for_position(board)])
        study.end()
        return study

    @property
    def game(self):
        return self.games[self.index]

    @property
    def fen(self):
        return self.board.fen(en_passant='fen')

    @property
    def cursor(self):
        return len(self.board.move_stack)

    def select(self, index: int):
        if not _valid_index(index, len(self.games)):
            raise ValueError('Invalid game selection.')
        self.index = index
        self.route: list[int] = []
        self.begin()

    def begin(self):
        self.node: chess.pgn.GameNode = self.game
        self.board = self.game.board()

    def end(self):
        while self.next():
            pass

    def previous(self) -> bool:
        if self.node.parent is None:
            return False
        self.node = self.node.parent
        self.board.pop()
        return True

    @property
    def chosen(self):
        return self.route[self.cursor] if self.cursor < len(self.route) else 0

    def next(self, branch: int | None = None) -> bool:
        if not self.node.variations:
            return False
        if branch is None:
            branch = self.chosen
        if not _valid_index(branch, len(self.node.variations)):
            raise ValueError('Invalid variation selection.')
        if self.cursor == len(self.route) or branch != self.chosen:
            self.route[self.cursor :] = [branch]
        self.node = self.node.variations[branch]
        self.board.push(self.node.move)
        return True

    def seek(self, ply: int):
        if not _valid_index(ply, MAX_PLIES + 1):
            raise ValueError('Invalid move selection.')
        # Check the entire proposed jump before changing the active position.
        node = self.game
        for offset in range(ply):
            if not node.variations:
                raise ValueError('Invalid move selection.')
            node = node.variations[self.route[offset] if offset < len(self.route) else 0]
        while self.cursor > ply:
            self.previous()
        while self.cursor < ply:
            self.next()

    def line(self) -> Iterator[tuple[int, str]]:
        """Yield clickable ply numbers and SAN for the chosen continuation."""
        board = self.game.board()
        node = self.game
        ply = 0
        while node.variations:
            selected = self.route[ply] if ply < len(self.route) else 0
            node = node.variations[selected]
            prefix = (
                f'{board.fullmove_number}. '
                if board.turn
                else (f'{board.fullmove_number}... ' if not ply else '')
            )
            ply += 1
            yield ply, prefix + board.san_and_push(node.move)

    def play(self, token: str) -> chess.Move:
        """Follow a known move or create a variation, never replace a recorded result."""
        move = legal_move(self.board, token)
        if self.node.variations and self.node.variations[self.chosen].move == move:
            self.next()
            return move
        for branch, node in enumerate(self.node.variations):
            if node.move == move:
                self.next(branch)
                return move
        if self.cursor >= MAX_PLIES:
            raise ValueError('Game exceeds the supported move limit.')
        if self.node.variations and sum(bool(i) for i in self.route[: self.cursor]) >= MAX_DEPTH:
            raise ValueError('Too many nested PGN variations.')
        fork = self.node.is_end() and self.node.is_mainline() and self.game.headers['Result'] != '*'
        extra = 1 + (self.cursor if fork else 0)
        if self.move_count + extra > MAX_MOVES:
            raise ValueError('Game exceeds the supported move limit.')
        if fork:
            if len(self.games) >= MAX_GAMES:
                raise ValueError('Too many games.')
            # A resignation or agreed draw ends the record even though legal
            # moves remain. Keep it intact and continue a separate study line.
            self.games.append(_game_for_position(self.board))
            self.select(len(self.games) - 1)
            self.end()
        self.node.add_variation(move)
        self.next(len(self.node.variations) - 1)
        if self.node.is_mainline():
            update_mainline(self.game, self.board, game_result(self.board))
        self.move_count += extra
        self.dirty = True
        return move

    def pgn(self) -> str:
        return export_pgn(self.games)

    def session(self) -> str:
        data = {
            'format': FORMAT,
            'pgn': self.pgn(),
            'game': self.index,
            'route': self.route,
            'cursor': self.cursor,
            'flipped': self.flipped,
        }
        return json.dumps(data, ensure_ascii=False) + '\n'

    @classmethod
    def from_session(cls, text: str) -> Study:
        try:
            data = json.loads(text, object_pairs_hook=_unique_fields)
        except (ValueError, RecursionError) as error:
            raise ValueError('Invalid saved study.') from error
        fields = {'format', 'pgn', 'game', 'route', 'cursor', 'flipped'}
        if (
            type(data) is not dict
            or set(data) != fields
            or data['format'] != FORMAT
            or type(data['pgn']) is not str
            or type(data['flipped']) is not bool
            or type(data['route']) is not list
            or len(data['route']) > MAX_PLIES
            or not _valid_index(data['cursor'], len(data['route']) + 1)
        ):
            raise ValueError('Invalid saved study.')
        study = cls(parse_pgn(data['pgn']))
        study.select(data['game'])
        for choice in data['route']:
            if not _valid_index(choice, len(study.node.variations)):
                raise ValueError('Invalid saved study.')
            study.next(choice)
        study.seek(data['cursor'])
        study.flipped = data['flipped']
        return study

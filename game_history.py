"""Confirmed moves from one tracking session, including discontinuous board reads."""

import hashlib
import re
from datetime import datetime
from uuid import uuid4

from notation import MAX_BYTES, parse_history
from positions import MAX_COUNTER, game_outcome, parse_fen, validate_position, validate_transition
from storage import atomic_write, read_text


class GameHistory:
    def __init__(self):
        self.text = ''
        self.end_section()
        self.path = None
        self.unsaved = False

    def end_section(self):
        self.last_position = None
        self._paused = None

    def pause(self):
        """Suspend appending until a reread has a usable image and valid answers."""
        if self.last_position is not None:
            self._paused = self.last_position
            self.last_position = None

    @staticmethod
    def _same_game(previous, board):
        return (previous is not None and previous.move_stack == board.move_stack
                and previous.root().fen(en_passant='fen') == board.root().fen(en_passant='fen')
                and previous.fen(en_passant='fen') == board.fen(en_passant='fen'))

    def resume(self, board):
        """Resume a verified stack, never just a visually identical diagram."""
        previous = self._paused
        self._paused = None
        if self._same_game(previous, board):
            self.last_position = previous

    def matches_position(self, board):
        # The first four FEN fields include legal en passant and castling rights.
        # A screen read cannot recover the halfmove and fullmove counters.
        return (
            self.last_position is not None
            and self.last_position.fen().rsplit(' ', 2)[0] == board.fen().rsplit(' ', 2)[0]
        )

    def checkpoint(self, board):
        """Link a verified position to the exact saved SAN log, including earlier sections."""
        if self.unsaved or (board.move_stack and not self._same_game(self.last_position, board)):
            raise ValueError('Unverified history')
        name = self.path.name if self.path else None
        digest = hashlib.sha256(self.text.encode('utf-8')).hexdigest()
        return name, digest, len(board.move_stack), board.fen(en_passant='fen')

    @classmethod
    def from_checkpoint(cls, directory, record):
        """Replay the log rather than rebuilding a repeated position from a final FEN."""
        name, digest, plies, fen = record
        history = cls()
        if name is not None:
            if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{2}-[0-9]{2}-[0-9]{2}_[a-f0-9]{32}\.txt', name):
                raise ValueError('Invalid history name')
            path = directory / name
            if path.is_symlink() or path.resolve().parent != directory.resolve():
                raise ValueError('Invalid history path')
            history.text = read_text(path, MAX_BYTES).removesuffix('\n')
            history.path = path
        if hashlib.sha256(history.text.encode('utf-8')).hexdigest() != digest:
            raise ValueError('History changed')
        if plies:
            board = parse_history(history.text)[-1].end().board()
            history.last_position = board.copy()
        else:
            # A manual confirmation can start a new section before its first move.
            board = parse_fen(fen)
        if len(board.move_stack) != plies or board.fen(en_passant='fen') != fen:
            raise ValueError('Position changed')
        return history, board

    def record(self, board, move_count, directory):
        # Confirm the supplied history before isolating the observed move(s).
        if type(move_count) is not int or not 1 <= move_count <= len(board.move_stack):
            raise ValueError('Invalid history move count.')
        if len(board.move_stack) > move_count:
            validate_transition(board, self.last_position)
        tail = validate_position(board.copy(stack=move_count))
        observed = tail.root()
        continuous = self.matches_position(observed)
        # A visual reread can lose the entire repetition stack and both clocks.
        # Prefer the previous record, provided the entire observation can follow
        # it. A draw on the first ply can invalidate the second one.
        if continuous:
            verified = self.last_position.copy()
            for move in tail.move_stack:
                if (game_outcome(verified) or not verified.is_legal(move)
                        or (not verified.turn and verified.fullmove_number >= MAX_COUNTER)):
                    # A fresh observation may form a new section. Never split
                    # a known illegal history to make the moves appear valid.
                    validate_position(board)
                    continuous = False
                    break
                verified.push(move)
        before = self.last_position.copy() if continuous else observed
        text = self.text
        if not continuous:
            if text:
                text += '\n\n'
            fen = before.fen(en_passant='fen')
            if text or fen != before.starting_fen:
                text += f'FEN: {fen}\n'

        for index, move in enumerate(tail.move_stack):
            prefix = ''
            if before.turn:
                prefix = f'{before.fullmove_number}. '
            elif not continuous and index == 0:
                prefix = f'{before.fullmove_number}...'
            if text and not text.endswith('\n'):
                text += ' '
            text += prefix + before.san_and_push(move)
        self.text = text
        self._paused = None
        self.last_position = before
        if self.path is None:
            stamp = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
            self.path = directory / f'{stamp}_{uuid4().hex}.txt'
        self.unsaved = True

    def save(self):
        if not self.unsaved:
            return
        atomic_write(self.path, self.text + '\n')
        self.unsaved = False

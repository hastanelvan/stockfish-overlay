"""Confirmed moves from one tracking session, including discontinuous board reads."""

from datetime import datetime
from uuid import uuid4

from positions import MAX_COUNTER, game_outcome, validate_position, validate_transition
from storage import atomic_write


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

    def resume(self, board):
        """Resume a verified stack, never just a visually identical diagram."""
        previous = self._paused
        self._paused = None
        if (previous is not None and previous.move_stack == board.move_stack
                and previous.root().fen(en_passant='fen') == board.root().fen(en_passant='fen')
                and previous.fen(en_passant='fen') == board.fen(en_passant='fen')):
            self.last_position = previous

    def matches_position(self, board):
        # The first four FEN fields include legal en passant and castling rights.
        # A screen read cannot recover the halfmove and fullmove counters.
        return (
            self.last_position is not None
            and self.last_position.fen().rsplit(' ', 2)[0] == board.fen().rsplit(' ', 2)[0]
        )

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

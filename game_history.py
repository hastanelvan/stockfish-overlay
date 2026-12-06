"""Confirmed moves from one tracking session, including discontinuous board reads."""
from datetime import datetime
from uuid import uuid4

from PySide6.QtCore import QIODevice, QSaveFile


class GameHistory:
    def __init__(self):
        self.text = ''
        self.last_position = None
        self.path = None
        self.unsaved = False

    def record(self, board, move_count, directory):
        # A confirmed observation can contain two moves. Replay just those moves.
        tail = board.copy(stack=move_count)
        before = tail.root()
        previous = self.last_position
        continuous = (previous is not None and previous.turn == before.turn
                      and previous.board_fen() == before.board_fen())
        if continuous:
            before.fullmove_number = previous.fullmove_number
        else:
            if self.text:
                self.text += '\n\n'
            if self.text or before.fen() != before.starting_fen:
                self.text += f'FEN: {before.fen()}\n'

        for index, move in enumerate(tail.move_stack):
            prefix = ''
            if before.turn:
                prefix = f'{before.fullmove_number}. '
            elif not continuous and index == 0:
                prefix = f'{before.fullmove_number}...'
            if self.text and not self.text.endswith('\n'):
                self.text += ' '
            self.text += prefix + before.san_and_push(move)
        self.last_position = before.copy(stack=False)
        if self.path is None:
            stamp = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
            self.path = directory / f'{stamp}_{uuid4().hex}.txt'
        self.unsaved = True

    def save(self):
        if not self.unsaved:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        output = QSaveFile(str(self.path))
        if not output.open(QIODevice.OpenModeFlag.WriteOnly):
            raise OSError(output.errorString())
        data = (self.text + '\n').encode('utf-8')
        if output.write(data) != len(data) or not output.commit():
            raise OSError(output.errorString())
        self.unsaved = False

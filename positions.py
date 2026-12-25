"""Validation at the text, move and engine boundaries for orthodox chess."""
from __future__ import annotations

import re

import chess


INVALID = 'The FEN position is invalid.'
RIGHTS = re.compile(r'(?:-|(?=[KQkq])K?Q?k?q?)')
# Keep imported numbers well inside the integer range of a UCI engine.
MAX_COUNTER = 1_000_000


def valid_castling(text: str) -> bool:
    return RIGHTS.fullmatch(text) is not None


def validate_position(board: chess.Board) -> chess.Board:
    """Check structural validity. This cannot prove historical reachability."""
    if (
        type(board) is not chess.Board
        or board.chess960
        or not board.is_valid()
        or not 1 <= board.fullmove_number <= MAX_COUNTER
        or not 0 <= board.halfmove_clock <= MAX_COUNTER
        or (board.ep_square is not None and board.halfmove_clock != 0)
    ):
        raise ValueError(INVALID)
    return board


def parse_fen(text: str) -> chess.Board:
    """Require all six fields. python-chess also accepts abbreviated and variant FEN."""
    fields = text.split()
    if len(fields) != 6:
        raise ValueError('Enter a complete six-field FEN.')
    pieces, turn, rights, target, halfmove, fullmove = fields
    if (
        not re.fullmatch(r'[pnbrqkPNBRQK1-8/]{15,71}', pieces)
        or turn not in ('w', 'b')
        or not valid_castling(rights)
        or not re.fullmatch(r'-|[a-h][36]', target)
        or not re.fullmatch(r'[0-9]{1,7}', halfmove)
        or not re.fullmatch(r'[1-9][0-9]{0,6}', fullmove)
    ):
        raise ValueError(INVALID)
    try:
        board = chess.Board(' '.join(fields))
    except ValueError as exc:
        raise ValueError(INVALID) from exc
    return validate_position(board)


def legal_move(board: chess.Board, text: str) -> chess.Move:
    """Accept a legal UCI move or SAN, never a null move or play after a forced outcome."""
    if board.is_game_over():
        raise ValueError('The game is over. There are no moves to suggest.')
    token = text.strip()
    try:
        if re.fullmatch(r'[a-h][1-8][a-h][1-8][nbrq]?', token.lower()):
            move = board.parse_uci(token.lower())
        else:
            move = board.parse_san(token)
        if move and board.is_legal(move):
            return move
    except ValueError:
        pass
    raise ValueError('This move is illegal in the current position.')

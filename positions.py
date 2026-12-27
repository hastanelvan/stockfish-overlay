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


def _possible_material(board: chess.Board, color: chess.Color) -> bool:
    # Each surviving extra officer needed a pawn. Bishops never change the
    # colour of their square. A missing original piece cannot justify a third
    # rook, knight or same-colour bishop without a promotion.
    side = board.occupied_co[color]
    remaining = (side & board.pawns).bit_count()
    for pieces, allowance in (
        (board.rooks, 2), (board.knights, 2), (board.queens, 1),
        (board.bishops & chess.BB_LIGHT_SQUARES, 1),
        (board.bishops & chess.BB_DARK_SQUARES, 1),
    ):
        remaining += max(0, (side & pieces).bit_count() - allowance)
    return remaining <= 8


def _possible_pawn_files(board: chess.Board, color: chess.Color) -> bool:
    pawns = board.pawns & board.occupied_co[color]
    # With distinct files each pawn can be assigned its own starting file.
    if not any((pawns & file).bit_count() > 1 for file in chess.BB_FILES):
        return True
    captures = 16 - board.occupied_co[not color].bit_count()
    if captures == 0:
        return False
    options = []
    for square in chess.scan_forward(pawns):
        rank = chess.square_rank(square)
        advance = rank - 1 if color else 6 - rank
        if color != board.turn and board.ep_square == square - (8 if color else -8):
            advance = 0  # This pawn has just moved two squares straight ahead.
        at = chess.square_file(square)
        reach = min(advance, captures)
        files = range(max(0, at - reach), min(8, at + reach + 1))
        options.append([(1 << start, abs(start - at)) for start in files])

    # A file change requires a capture and at least one rank of progress.
    # Keep the cheapest assignment for each subset of the eight starting
    # files. Greedily taking the nearest file could strand a different pawn.
    costs = {0: 0}
    for choices in sorted(options, key=len):
        following = {}
        for used, cost in costs.items():
            for origin, distance in choices:
                total = cost + distance
                if not used & origin and total <= captures:
                    mask = used | origin
                    if total < following.get(mask, captures + 1):
                        following[mask] = total
        if not following:
            return False
        costs = following
    return True


def possible_pawn_origins(board: chess.Board) -> bool:
    """Necessary conditions for surviving pawns, independent of castling rights."""
    if board.occupied.bit_count() == 32:
        # No captures means no pawn could change files, pass its opponent
        # or reach the promotion rank. This also helps disambiguate images.
        for file in chess.BB_FILES:
            white = board.pawns & board.occupied_co[chess.WHITE] & file
            black = board.pawns & board.occupied_co[chess.BLACK] & file
            if white.bit_count() != 1 or black.bit_count() != 1 or white > black:
                return False
        return True
    return all(_possible_pawn_files(board, color) for color in chess.COLORS)


def _possible_double_push(board: chess.Board) -> bool:
    # is_valid() checks the target and the adjacent pawn, but the two-square
    # move must also have had a legal predecessor, e.g. no opposite check.
    if board.ep_square is None:
        return True
    if board.halfmove_clock:
        return False
    step = 8 if board.turn == chess.BLACK else -8
    move = chess.Move(board.ep_square - step, board.ep_square + step)
    previous = board.copy(stack=False)
    previous.turn = not board.turn
    previous.ep_square = None
    previous.remove_piece_at(move.to_square)
    previous.set_piece_at(move.from_square, chess.Piece(chess.PAWN, previous.turn))
    return previous.is_valid() and previous.is_legal(move)


def locked_pawns(board: chess.Board) -> bool:
    """Prove a dead king-and-pawn position. Other fortresses remain unclassified."""
    pawns = board.pawns
    if not pawns or board.occupied != (pawns | board.kings) or board.is_check():
        return False
    # If a pawn could advance, capture, or be captured, the wall might change.
    # Overestimate both kings' reach by ignoring the other king completely.
    # Before the first possible pawn move or capture all pawn attacks are fixed.
    if board.has_legal_en_passant():
        return False
    for color in chess.COLORS:
        own = pawns & board.occupied_co[color]
        enemy = pawns ^ own
        advance = own << 8 if color else own >> 8
        if advance & ~pawns:
            return False
        attacks = 0
        for square in chess.scan_forward(enemy):
            attacks |= chess.BB_PAWN_ATTACKS[not color][square]
        if attacks & own:
            return False
        reached = board.kings & board.occupied_co[color]
        frontier = reached
        while frontier:
            adjacent = 0
            for square in chess.scan_forward(frontier):
                adjacent |= chess.BB_KING_ATTACKS[square]
            frontier = adjacent & ~(attacks | own | reached)
            if frontier & enemy:
                return False
            reached |= frontier
    return True


def game_outcome(board: chess.Board) -> chess.Outcome | None:
    """Forced outcomes only. Optional claims remain available to the player."""
    outcome = board.outcome()
    if outcome is None and locked_pawns(board):
        return chess.Outcome(chess.Termination.INSUFFICIENT_MATERIAL, None)
    return outcome


def game_result(board: chess.Board) -> str:
    outcome = game_outcome(board)
    return outcome.result() if outcome else '*'


def valid_diagram(board: chess.Board) -> bool:
    """Check necessary conditions even when the move history is unknown."""
    return (
        type(board) is chess.Board
        and not board.chess960
        and board.is_valid()
        and 1 <= board.fullmove_number <= MAX_COUNTER
        and 0 <= board.halfmove_clock <= MAX_COUNTER
        and _possible_double_push(board)
        and all(_possible_material(board, color) for color in chess.COLORS)
        and possible_pawn_origins(board)
    )


def possible_ep_targets(board: chess.Board) -> tuple[str, ...]:
    """Which unknown last double pushes would change the side's legal moves?"""
    candidate = board.copy(stack=False)
    rank = 5 if board.turn else 2
    targets = []
    for file in range(8):
        candidate.ep_square = chess.square(file, rank)
        if candidate.has_legal_en_passant() and valid_diagram(candidate):
            targets.append(chess.square_name(candidate.ep_square))
    return tuple(targets)


def _state(board):
    return board.fen(en_passant='fen', promoted=True)


def _verify_moves(board, replay, moves):
    for move in moves:
        if game_outcome(replay) or move not in replay.generate_legal_moves():
            raise ValueError(INVALID)
        replay.push(move)
    if _state(replay) != _state(board):
        raise ValueError(INVALID)
    return board


def validate_position(board: chess.Board) -> chess.Board:
    """Check structural validity. This cannot prove historical reachability."""
    if not valid_diagram(board):
        raise ValueError(INVALID)
    if board.move_stack:
        # Board.push is deliberately unchecked. UCI replays the history from
        # the root, so a plausible final diagram alone is insufficient.
        replay = validate_position(board.root())
        return _verify_moves(board, replay, board.move_stack)
    return board


def validate_transition(board: chess.Board, previous: chess.Board | None) -> chess.Board:
    """Reuse an internally verified position for adjacent navigation and tracking.

    Only an identical root and move prefix can share validation. A screen reread,
    branch change or jump to an unrelated game starts from its own evidence.
    """
    if previous is None or not board.move_stack:
        return validate_position(board)
    if not valid_diagram(board):
        raise ValueError(INVALID)
    current = board.move_stack
    known = previous.move_stack
    delta = len(current) - len(known)
    common = min(len(current), len(known))
    # FEN normalizes invalid castling flags. Check the raw root before
    # comparing representations of two otherwise identical histories.
    root = validate_position(board.root())
    if (
        not -1 <= delta <= 2
        or current[:common] != known[:common]
        or _state(root) != _state(previous.root())
    ):
        return validate_position(board)
    if delta == -1:
        replay = previous.copy(stack=1)
        replay.pop()
    else:
        replay = previous.copy() if delta else previous
    return _verify_moves(board, replay, current[common:])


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
    if game_outcome(board):
        raise ValueError('The game is over. There are no moves to suggest.')
    if board.fullmove_number >= MAX_COUNTER and board.turn == chess.BLACK:
        raise ValueError('Game exceeds the supported move limit.')
    token = text.strip()
    try:
        if re.fullmatch(r'[a-h][1-8][a-h][1-8][nbrqNBRQ]?', token):
            # Case matters. B1c3 can be a bishop's SAN, while b1c3 is UCI.
            # Parsing the literal coordinates also excludes Chess960 castling.
            move = chess.Move.from_uci(token.lower())
        else:
            move = board.parse_san(token)
            if ('x' in token) != board.is_capture(move):
                raise ValueError
            if token.endswith(('+', '#')) and not board.san(move).endswith(token[-1]):
                raise ValueError
        if move and move in board.generate_legal_moves():
            return move
    except ValueError:
        pass
    raise ValueError('This move is illegal in the current position.')

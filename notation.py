"""Bounded, loss-aware import for orthodox PGN and the original SAN history format."""

from __future__ import annotations

import re

import chess
import chess.pgn

from positions import game_outcome, game_result, legal_move, parse_fen, validate_position

MAX_BYTES = 2 * 1024 * 1024
MAX_MOVES = 12_000
MAX_PLIES = 2_048
MAX_GAMES = 256
MAX_DEPTH = 32
MAX_COMMENT = 16_384
RESULTS = ('*', '1-0', '0-1', '1/2-1/2')
ANNOTATIONS = {'!': 1, '?': 2, '!!': 3, '??': 4, '!?': 5, '?!': 6}
TOKEN = re.compile(
    r'(?P<space>[ \t\n]+|^%[^\n]*)'
    r'|(?P<tag>\[[ \t]*[A-Za-z0-9][A-Za-z0-9_]{0,63}[ \t]+"(?:[^"\\\n]|\\["\\]){0,510}"[ \t]*\])'
    r'|(?P<comment>\{[^}]*\}|;[^\n]*)'
    r'|(?P<result>(?:1/2-1/2|1-0|0-1)(?=$|[\s{;\[])|\*)'
    r'|(?P<number>[1-9][0-9]{0,6}\.(?:\.\.)?)'
    r'|(?P<open>\()|(?P<close>\))'
    r'|(?P<nag>\$[0-9]{1,3}|[!?]{1,2})'
    r'|(?P<move>[^][(){};\s$!?*]+)',
    re.MULTILINE,
)


def bounded(text: str) -> str:
    if len(text.encode('utf-8')) > MAX_BYTES:
        raise ValueError('Study file is too large.')
    if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', text):
        raise ValueError('Invalid study text.')
    return text.removeprefix('\ufeff').replace('\r\n', '\n').replace('\r', '\n')


def new_game(board: chess.Board) -> chess.pgn.Game:
    """Keep even an uncapturable en passant target in an imported starting FEN."""
    validate_position(board)
    game = chess.pgn.Game()
    fen = board.fen(en_passant='fen')
    if fen != chess.STARTING_FEN:
        game.headers['FEN'] = fen
        game.headers['SetUp'] = '1'
    game.headers['Result'] = game_result(board)
    return game


def update_mainline(game: chess.pgn.Game, board: chess.Board, result: str) -> None:
    """Refresh supplied PGN tags after a new mainline move or a forced finish."""
    headers = game.headers
    headers['Result'] = result
    if 'PlyCount' in headers:
        # A custom FEN can start on Black's turn at any move number.
        headers['PlyCount'] = str(len(board.move_stack))
    if result != '*' and headers.get('Termination', '').strip().casefold() == 'unterminated':
        headers['Termination'] = 'normal'


def _tokens(text):
    offset = 0
    while offset < len(text):
        match = TOKEN.match(text, offset)
        if not match:
            raise ValueError('Malformed PGN token.')
        offset = match.end()
        if match.lastgroup != 'space':
            yield match.lastgroup, match.group()


def _add_tag(tags, token):
    key, raw = token[1:-1].strip().split(None, 1)
    value = re.sub(r'\\(["\\])', r'\1', raw[1:-1])
    if key in tags or len(tags) >= 128 or len(value) > 255:
        raise ValueError('Duplicate or oversized PGN tag.')
    tags[key] = value


def _join_comment(prior, text):
    comment = f'{prior} {text}'.strip()
    if len(comment) > MAX_COMMENT or '}' in comment:
        raise ValueError('Invalid or oversized PGN comment.')
    return comment


class _Reader:
    """Build a game tree and validate each branch against its own move stack."""

    def __init__(self, tags):
        if tags.get('Variant', 'Standard').lower() not in ('standard', 'chess', 'normal', 'orthodox'):
            raise ValueError('Only standard chess is supported.')
        if tags.get('SetUp', '1' if 'FEN' in tags else '0') != ('1' if 'FEN' in tags else '0'):
            raise ValueError('Inconsistent PGN starting position.')
        self.board = parse_fen(tags['FEN']) if 'FEN' in tags else chess.Board()
        self.game = new_game(self.board)
        for key, value in tags.items():
            if key not in ('FEN', 'SetUp'):
                self.game.headers[key] = 'Standard' if key == 'Variant' else value
        if len(self.game.headers) > 128:
            raise ValueError('Duplicate or oversized PGN tag.')
        self.result = tags.get('Result')
        self.node: chess.pgn.GameNode = self.game
        self.resume: list[chess.pgn.ChildNode] = []
        self.awaiting_move = False
        self.starting_comment = ''

    @property
    def just_opened(self):
        return bool(self.resume and self.node is self.resume[-1].parent)

    def accept(self, kind, token):
        if kind == 'number':
            expected = str(self.board.fullmove_number) + ('.' if self.board.turn else '...')
            if token != expected or self.awaiting_move:
                raise ValueError('PGN move number or turn does not match the position.')
            self.awaiting_move = True
        elif kind == 'move':
            self._play(token)
        elif kind == 'comment':
            text = token[1:-1] if token.startswith('{') else token[1:]
            if self.just_opened:
                self.starting_comment = _join_comment(self.starting_comment, text)
            else:
                self.node.comment = _join_comment(self.node.comment, text)
        elif self.node is self.game or self.awaiting_move or self.just_opened:
            raise ValueError('Missing move before a PGN annotation or variation.')
        elif kind == 'nag':
            nag = int(token[1:]) if token.startswith('$') else ANNOTATIONS[token]
            if not 0 <= nag <= 255:
                raise ValueError('Invalid PGN annotation.')
            self.node.nags.add(nag)
        elif kind == 'open':
            if len(self.resume) >= MAX_DEPTH:
                raise ValueError('Too many nested PGN variations.')
            self.resume.append(self.node)
            self.node = self.node.parent
            self.board.pop()
        elif kind == 'close':
            if not self.resume:
                raise ValueError('Unmatched PGN variation.')
            previous = self.resume.pop()
            while self.node is not previous.parent:
                self.node = self.node.parent
                self.board.pop()
            self.node = previous
            self.board.push(previous.move)

    def _play(self, token):
        if len(self.board.move_stack) >= MAX_PLIES:
            raise ValueError('Game exceeds the supported move limit.')
        if len(token) > 12:
            raise ValueError('Invalid PGN move.')
        token = token.replace('0', 'O')
        token = re.sub(r'([18])([NBRQ])', r'\1=\2', token)
        move = legal_move(self.board, token)
        san = self.board.san(move)
        # Accept omitted check marks but never a fabricated capture, check or mate.
        if token not in (san, san.rstrip('+#')):
            raise ValueError('Invalid standard algebraic notation.')
        self.node = self.node.add_variation(move, starting_comment=self.starting_comment)
        self.board.push(move)
        self.starting_comment = ''
        self.awaiting_move = False

    def finish(self, marker):
        if self.resume or self.awaiting_move:
            raise ValueError('Unfinished PGN move or variation.')
        if self.result is not None and marker is not None and self.result != marker:
            raise ValueError('PGN result contradicts the recorded game.')
        result = marker or self.result or '*'
        outcome = game_outcome(self.board)
        if result not in RESULTS or (outcome and result not in ('*', outcome.result())):
            raise ValueError('PGN result contradicts the recorded game.')
        if outcome:
            update_mainline(self.game, self.board, outcome.result())
        else:
            self.game.headers['Result'] = result
        return self.game


def parse_pgn(text: str) -> list[chess.pgn.Game]:
    games, tags = [], {}
    current = None
    moves = 0
    for kind, token in _tokens(bounded(text)):
        if len(games) >= MAX_GAMES:
            raise ValueError('Too many games.')
        if kind == 'tag':
            if current is not None:
                raise ValueError('Missing result between PGN games.')
            _add_tag(tags, token)
            continue
        if current is None:
            current = _Reader(tags)
            tags = {}
        if kind == 'result':
            games.append(current.finish(token))
            current = None
        else:
            if kind == 'move':
                moves += 1
                if moves > MAX_MOVES:
                    raise ValueError('Game exceeds the supported move limit.')
            current.accept(kind, token)
    if current is not None and current.game.variations:
        games.append(current.finish(None))
    elif current is not None or tags or not games:
        raise ValueError('No complete game found.')
    return games


def parse_history(text: str) -> list[chess.pgn.Game]:
    """Each explicit reset in an existing history file is a separate game."""
    sections = re.split(r'\n[ \t]*\n+', bounded(text).strip())
    parts = []
    if len(sections) > MAX_GAMES:
        raise ValueError('Too many games.')
    for section in sections:
        if section.startswith('FEN:'):
            fen, _, section = section.partition('\n')
            board = parse_fen(fen[4:].strip())
            parts.append(f'[SetUp "1"]\n[FEN "{board.fen(en_passant="fen")}"]')
        if not section.strip() or any(char in section for char in '[]*{};()$'):
            raise ValueError('Invalid history section.')
        parts.append(section.strip() + ' *')
    games = parse_pgn('\n'.join(parts))
    if len(games) != len(sections) or any(not game.variations for game in games):
        raise ValueError('Invalid history section.')
    return games


class _Exporter(chess.pgn.StringExporter):
    def visit_header(self, tagname, tagvalue):
        # The upstream 1.11 exporter interpolates header values literally.
        super().visit_header(tagname, tagvalue.replace('\\', '\\\\').replace('"', '\\"'))


def export_pgn(games: list[chess.pgn.Game]) -> str:
    if not games or len(games) > MAX_GAMES:
        raise ValueError('Invalid game collection.')
    return bounded('\n\n'.join(game.accept(_Exporter(columns=80)) for game in games) + '\n')

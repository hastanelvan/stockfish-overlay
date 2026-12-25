"""Document formats are selected explicitly. A study can never select an executable."""

from pathlib import Path

from notation import MAX_BYTES, export_pgn, parse_history, parse_pgn
from positions import parse_fen
from storage import atomic_write, read_text
from study import Study

LIMITS = {'.pgn': MAX_BYTES, '.fen': 256, '.txt': MAX_BYTES, '.sfo': MAX_BYTES * 3}


def open_study(path: Path) -> Study:
    suffix = path.suffix.lower()
    if suffix not in LIMITS:
        raise ValueError('Choose a FEN, PGN, history or saved study file.')
    text = read_text(path, LIMITS[suffix])
    if suffix == '.fen':
        return Study.from_board(parse_fen(text))
    if suffix == '.sfo':
        return Study.from_session(text)
    if suffix == '.txt':
        return Study(parse_history(text))
    return Study(parse_pgn(text))


def save_study(study: Study, path: Path):
    suffix = path.suffix.lower()
    if suffix == '.fen':
        text = study.fen + '\n'
    elif suffix == '.pgn':
        text = study.pgn()
    elif suffix == '.sfo':
        text = study.session()
    else:
        raise ValueError('Save with a .sfo, .pgn or .fen extension.')
    if len(text.encode('utf-8')) > LIMITS[suffix]:
        raise ValueError('Study file is too large.')
    # Verify the exact outgoing document before replacing a user's last copy.
    if suffix == '.sfo':
        restored = Study.from_session(text)
        if restored.fen != study.fen or restored.session() != text:
            raise ValueError('The saved study could not be verified.')
    elif suffix == '.pgn' and export_pgn(parse_pgn(text)) != text:
        raise ValueError('The saved study could not be verified.')
    elif suffix == '.fen':
        parse_fen(text)
    atomic_write(path, text)
    if suffix != '.fen':
        study.dirty = False

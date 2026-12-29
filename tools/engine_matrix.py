"""Offline release check for the pinned Windows Stockfish on ten standard positions."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import chess
import chess.engine
from PySide6.QtCore import QCoreApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analysis import Evaluation, Snapshot  # noqa: E402
from engine import Analyzer, EngineBinary, EngineSession  # noqa: E402
from positions import parse_fen  # noqa: E402
from release_info import ENGINE_DIGEST  # noqa: E402
from tools.benchmark import machine, summary  # noqa: E402


def cases():
    yield 'start', chess.Board()
    italian = chess.Board()
    for move in 'e4 e5 Nf3 Nc6 Bc4'.split():
        italian.push_san(move)
    yield 'italian', italian
    yield 'ep', parse_fen('4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 14')
    yield 'castling', parse_fen('r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 5 17')
    yield 'mate-white', parse_fen('7k/8/5KQ1/8/8/8/8/8 w - - 0 50')
    yield 'mate-black', parse_fen('8/8/8/8/8/5kq1/8/7K b - - 0 50')
    yield 'only', parse_fen('8/8/8/8/8/r1k5/8/K7 w - - 0 1')
    yield 'promotion', parse_fen('6k1/P7/8/8/8/8/8/6K1 w - - 0 43')
    yield 'draw-clock', parse_fen('7k/8/8/8/8/8/RP6/K7 w - - 149 80')
    sicilian = chess.Board()
    for move in 'e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6'.split():
        sicilian.push_san(move)
    yield 'sicilian', sicilian


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def mover(score: Evaluation, white: bool):
    # Compare mate distances and exact centipawns, never rounded display strings.
    value = chess.engine.Mate(score.mate) if score.mate is not None else chess.engine.Cp(score.cp)
    return value if white else -value


def check(board: chess.Board, result: Snapshot):
    lines = result.lines
    require(result.fen == board.fen() and result.recommended is not None, 'Stale or missing choice')
    require(len(lines) == min(3, board.legal_moves.count()), 'Missing candidates')
    require(len({line.uci for line in lines}) == len(lines), 'Duplicate candidates')
    require(len({line.depth for line in lines if line.depth is not None}) <= 1, 'Mixed depths')
    require(result.evaluation == lines[0].evaluation, 'Top line and score disagree')
    require(all(line.evaluation is not None for line in lines), 'Incomplete scores')
    scores = [mover(line.evaluation, board.turn) for line in lines]
    require(scores == sorted(scores, reverse=True), 'Incorrect rank for the player to move')
    for line in (*lines, result.recommended):
        require(board.parse_san(line.san).uci() == line.uci, 'SAN and UCI disagree')
        require(line.pv and line.pv[0] == line.san, 'PV and first move disagree')
        replay = board.copy()
        for san in line.pv:
            require(not replay.is_game_over(), 'PV outlived the game')
            move = replay.parse_san(san)
            require(move in replay.legal_moves and replay.san(move) == san, 'Illegal or ambiguous PV')
            replay.push(move)


def sweep(stream):
    binary = EngineBinary(Path(os.environ['STOCKFISH_TEST_ENGINE']), ENGINE_DIGEST)
    counts = Counter()
    output = dict(engine_sha256=ENGINE_DIGEST, machine=machine(), threads=1, hash_mb=16)
    stream.write('{\n"config": ' + json.dumps(output) + ',\n"cases": [\n')
    session = EngineSession()
    started = time.perf_counter()
    try:
        for seconds in (0.125, 0.200, 0.275):
            for name, board in cases():
                for elo in (None, 2500, 3500):
                    snapshots, errors = [], []
                    worker = Analyzer(
                        board, binary, seconds, session, multipv=3, elo=elo, threads=1, hash_mb=16
                    )
                    worker.snapshot.connect(snapshots.append)
                    worker.failure.connect(errors.append)
                    start = time.perf_counter()
                    worker.run()
                    elapsed = round((time.perf_counter() - start) * 1000, 3)
                    require(not errors and len(snapshots) == 1, f'{name} {elo} {seconds} {errors}')
                    result = snapshots[0]
                    row = dict(
                        case=name,
                        elo=elo,
                        seconds=seconds,
                        elapsed_ms=elapsed,
                        lines=[
                            [line.uci, line.depth, line.evaluation.text if line.evaluation else None, line.pv]
                            for line in result.lines
                        ],
                        choice=result.recommended.uci if result.recommended else None,
                    )
                    stream.write((',\n' if counts else '') + json.dumps(row, separators=(',', ':')))
                    stream.flush()
                    check(board, result)
                    if name.startswith('mate-') and elo is None:
                        require(result.evaluation.mate == (1 if board.turn else -1), 'Mate in one missed')
                    counts[len(result.lines)] += 1
        child = session.engine
    finally:
        session.close()
    code = child.returncode.result(timeout=3)
    require(code == 0 and counts == {1: 9, 3: 81}, 'Wrong sample count or shutdown failure')
    summary = dict(engine_exit=code, seconds=round(time.perf_counter() - started, 3), counts=dict(counts))
    stream.write('\n],\n"summary": ' + json.dumps(summary) + '\n}\n')
    print(summary)


def timings(stream, count):
    """Time a warm UCI session. Only observe messages on this worker's protocol."""
    import psutil

    binary = EngineBinary(Path(os.environ['STOCKFISH_TEST_ENGINE']), ENGINE_DIGEST)
    config = dict(
        engine_sha256=ENGINE_DIGEST, machine=machine(), requested_ms=100, multipv=3, warm_session=True
    )
    board = chess.Board()
    board.push_san('e4')
    config['fen'] = board.fen()
    stream.write('{\n"config": ' + json.dumps(config) + ',\n"cases": [\n')
    session = EngineSession()
    rows = []
    stamps = {}

    def cpu_seconds(process):
        times = process.cpu_times()
        return times.user + times.system

    try:
        engine = session.get(binary)
        protocol = engine.protocol
        child = psutil.Process(engine.transport.get_pid())
        require(child.ppid() == os.getpid(), 'Expected our UCI child')
        send, receive = protocol.send_line, protocol.line_received

        def sent(line):
            if line.startswith('go '):
                stamps['go'] = time.perf_counter()
            send(line)

        def received(line):
            if line.startswith('bestmove '):
                stamps['reply'] = time.perf_counter()
            elif line.startswith('info ') and (m := re.search(r'\btime (\d+)\b', line)):
                stamps['report'] = int(m[1])
            receive(line)

        with patch.object(protocol, 'send_line', sent), patch.object(protocol, 'line_received', received):
            for _ in range(count):
                stamps.clear()
                snapshots, errors = [], []
                worker = Analyzer(board, binary, 0.1, session, multipv=3)
                worker.snapshot.connect(snapshots.append)
                worker.failure.connect(errors.append)
                cpu = cpu_seconds(child)
                parent = time.process_time()
                start = time.perf_counter()
                worker.run()
                finish = time.perf_counter()
                parent = time.process_time() - parent
                cpu = cpu_seconds(child) - cpu
                require(not errors and len(snapshots) == 1, f'No valid snapshot {errors}')
                require(start <= stamps['go'] < stamps['reply'] <= finish, 'Incomplete UCI event timing')
                row = dict(
                    total_ms=round(1000 * (finish - start), 4),
                    before_go_ms=round(1000 * (stamps['go'] - start), 4),
                    until_reply_ms=round(1000 * (stamps['reply'] - stamps['go']), 4),
                    after_reply_ms=round(1000 * (finish - stamps['reply']), 4),
                    reported_ms=stamps['report'],
                    engine_cpu_ms=round(1000 * cpu, 4),
                    app_cpu_ms=round(1000 * parent, 4),
                )
                stream.write((',\n' if rows else '') + json.dumps(row))
                stream.flush()
                rows.append(row)
                check(board, snapshots[0])
    finally:
        session.close()
    code = engine.returncode.result(timeout=3)
    require(code == 0, 'UCI child did not exit cleanly')
    stats = {name: summary([row[name] for row in rows]) for name in rows[0]}
    result = {name: {k: v for k, v in values.items() if k != 'raw_ms'} for name, values in stats.items()}
    result.update(engine_exit=code, count=len(rows))
    stream.write('\n],\n"summary": ' + json.dumps(result) + '\n}\n')
    print(result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument(
        '--timings', type=int, help='Trace 3 to 500 identical 100 ms searches instead of a sweep'
    )
    args = parser.parse_args()
    if args.timings is not None and not 3 <= args.timings <= 500:
        parser.error('Choose between 3 and 500 timing samples.')
    app = QCoreApplication([])
    with args.output.open('x', encoding='utf-8') as file:
        if args.timings:
            timings(file, args.timings)
        else:
            sweep(file)

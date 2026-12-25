"""Deterministic, deliberately imperfect UCI peer. Used only as a test child."""
import os
from pathlib import Path
import sys


def emit(text):
    print(text, flush=True)


def run(mode, signal_path):
    for line in sys.stdin:
        command = line.strip()
        if command == 'uci':
            if mode == 'startup_stall':
                continue
            emit('id name Offline test fixture')
            emit('option name MultiPV type spin default 1 min 1 max 5')
            emit('option name Threads type spin default 1 min 1 max 4')
            emit('option name Hash type spin default 16 min 1 max 512')
            emit('uciok')
        elif command == 'isready':
            emit('readyok')
        elif command.startswith('go'):
            if signal_path:
                Path(signal_path).write_text(str(os.getpid()), encoding='ascii')
            if mode == 'crash':
                return 44
            if mode in ('stall', 'stop'):
                continue
            bound = ' upperbound' if mode == 'bound' else ''
            emit(f'info depth 1 multipv 1 score cp 90{bound} pv e2e4 e7e5')
            if mode == 'partial':
                emit('info depth 2 multipv 1 pv d2d4')
            elif mode == 'bound':
                emit('info depth 2 multipv 1 score cp 10 pv d2d4')
            elif mode == 'mixed':
                emit('info depth 1 multipv 2 score cp 60 pv d2d4')
                emit('info depth 1 multipv 3 score cp 40 pv c2c4')
                emit('info depth 2 multipv 1 score cp 20 pv g1f3')
                emit('bestmove g1f3')
                continue
            else:
                emit('bestmove e2e4')
                continue
            emit('bestmove d2d4')
        elif command == 'stop' and mode == 'stop':
            emit('bestmove e2e4')
        elif command == 'quit' and mode != 'quit_stall':
            return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(run(sys.argv[1], sys.argv[2]))

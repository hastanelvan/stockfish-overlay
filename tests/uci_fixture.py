"""Deterministic, deliberately imperfect UCI peer. Used only as a test child."""
import os
import sys
import time
from pathlib import Path


def emit(text):
    print(text, flush=True)


def run(mode, signal_path):
    for line in sys.stdin:
        command = line.strip()
        if command == 'uci':
            if mode == 'startup_stall':
                Path(signal_path).write_text('uci', encoding='ascii')
                continue
            emit('id name Offline test fixture')
            emit('option name MultiPV type spin default 1 min 1 max 5')
            emit('option name Threads type spin default 1 min 1 max 4')
            emit('option name Hash type spin default 16 min 1 max 512')
            emit('uciok')
        elif command == 'isready':
            if mode == 'ready_stall':
                Path(signal_path).write_text('isready', encoding='ascii')
                continue
            emit('readyok')
        elif command.startswith('go'):
            if signal_path:
                marker = 'go' if mode == 'stall' else str(os.getpid())
                Path(signal_path).write_text(marker, encoding='ascii')
            if mode == 'crash':
                return 44
            if mode in ('stall', 'stop'):
                continue
            if mode == 'impossible_mate':
                emit('info depth 11 multipv 1 score mate 1 pv e2e4')
                emit('bestmove e2e4')
                continue
            if mode == 'mate_outside_pv':
                emit('info depth 10 multipv 1 score cp 30 pv g6f5')
                emit('bestmove g6g7')
                continue
            if mode == 'sicilian_cutoff':
                emit('info depth 12 multipv 1 score cp 28 pv c1g5 e7e6')
                emit('info depth 12 multipv 2 score cp 23 pv d4b3 e7e6')
                emit('info depth 12 multipv 3 score cp 21 pv h2h3 e7e5')
                emit('info depth 13 multipv 1 score cp 41 pv c1e3 e7e5')
                emit('info depth 13 multipv 2 score cp 28 pv h2h3 e7e5')
                emit('info depth 12 multipv 3 score cp 28 pv c1g5 e7e6')
                emit('bestmove c1e3')
                continue
            if mode == 'broken_sweep':
                emit('info depth 10 multipv 1 score cp 20 pv e2e4')
                emit('info depth 10 multipv 2 score cp 10 pv d2d4')
                emit('info depth 10 multipv 3 score cp 0 pv c2c4')
                emit('info depth 10 multipv 1 score cp 100')
                emit('info depth 10 multipv 2 score cp 90 pv g1f3')
                emit('info depth 10 multipv 3 score cp 80 pv g2g3')
                emit('bestmove e2e4')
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
    if sys.argv[1] == 'silent_start':
        time.sleep(30)
        raise SystemExit(2)
    if sys.argv[3:] == ['--notify']:
        # This is a test-fixture startup signal only. UCI remains on stdout.
        print('fixture-online', file=sys.stderr, flush=True)
    raise SystemExit(run(sys.argv[1], sys.argv[2]))

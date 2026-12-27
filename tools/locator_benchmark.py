"""Time cold board localization on deterministic synthetic frames without starting an engine."""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
import sys
import time
from pathlib import Path

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.path.append(str(Path(__file__).resolve().parents[1] / 'tests'))

import chess
import cv2
import numpy as np
import PySide6
from PySide6.QtWidgets import QApplication
from test_tracker import render_svg

import board_locator
import content_digest
from board_locator import BoardLocator, configure_vision
from tools.benchmark import machine, summary


def frames():
    rng = np.random.default_rng(2705)
    board = chess.Board()
    board.push_san('e4')
    for title, width, height, size in (
        ('standard', 1920, 1080, 480),
        ('center', 1366, 768, 648),
        ('large', 3840, 2160, 720),
        ('odd', 1920, 1080, 477),
        ('corner', 1456, 910, 512),
        ('busy', 1920, 1080, 480),
        ('noisy', 1440, 810, 480),
        ('full', 512, 512, 512),
        ('empty', 1920, 1080, 0),
        ('two', 2560, 1440, 480),
    ):
        image = np.full((height, width, 3), 40, np.uint8)
        if title == 'noisy':
            image[:] = rng.integers(0, 255, size=image.shape, dtype=np.uint8)
        if title == 'busy':
            for _ in range(60):
                x, y = rng.integers(0, width), rng.integers(0, height)
                image[y : y + 18, x : x + 220] = rng.choice([40, 42, 45, 80, 114, 144, 200, 230, 240])
        if size:
            x, y = (width - size) // 2, (height - size) // 2
            if title == 'standard':
                x, y = 480, 160
            if title == 'odd':
                x, y = 231, 239
            if title == 'corner':
                x, y = width - size, height - size
            if title == 'two':
                x = 60
            image[y : y + size, x : x + size] = cv2.resize(
                render_svg(board, flipped=title == 'corner'), (size, size), interpolation=cv2.INTER_AREA
            )
            if title == 'two':
                image[210:690, 1540:2020] = render_svg(board, flipped=True)
        expected = (
            (x, y, size, 1.0, False)
            if title not in ('empty', 'two')
            else (None, None, None, None, title == 'two')
        )
        yield title, image, expected


def locate(screen):
    locator = BoardLocator()
    found = locator.find(screen)
    if found:
        return found.x, found.y, found.size, found.confidence, locator.ambiguous
    return None, None, None, None, locator.ambiguous


def run(count):
    """Measure one full search per sample, interleaved by case."""
    configure_vision()
    cases = list(frames())
    raw = {}
    for label, screen, expected in cases:
        if locate(screen) != expected:
            raise RuntimeError(f'Unexpected initial geometry or ambiguity for {label}')
        raw[label] = dict(
            shape=screen.shape, image=hashlib.sha256(screen).hexdigest(), geometry=expected, wall=[], process=[]
        )
    gc.collect()
    for _ in range(count):
        for label, screen, expected in cases:
            start = time.perf_counter_ns()
            cpu = time.process_time_ns()
            observed = locate(screen)
            elapsed = time.process_time_ns() - cpu
            duration = time.perf_counter_ns() - start
            if observed != expected:
                raise RuntimeError(f'Inconsistent geometry or ambiguity for {label}')
            raw[label]['wall'].append(duration / 1e6)
            raw[label]['process'].append(elapsed / 1e6)
    for item in raw.values():
        for key in ('wall', 'process'):
            item[key] = summary(item[key])
    normalized = Path(board_locator.__file__).read_bytes().replace(b'\r\n', b'\n')
    helper = Path(content_digest.__file__).read_bytes().replace(b'\r\n', b'\n')
    versions = dict(
        chess=chess.__version__, numpy=np.__version__, cv2=cv2.__version__, PySide6=PySide6.__version__
    )
    return dict(
        machine=machine(versions=versions),
        threads=cv2.getNumThreads(),
        samples=count,
        locator_sha256=hashlib.sha256(normalized).hexdigest(),
        content_digest_sha256=hashlib.sha256(helper).hexdigest(),
        sha256_provider=content_digest.provider(),
        results=raw,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=int, default=12)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.samples <= 500 or args.output.exists():
        parser.error('Use 1 to 500 samples and a new output path.')
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    app = QApplication.instance() or QApplication([])
    if app.platformName() != 'offscreen':
        raise RuntimeError('The offscreen Qt platform is required.')
    data = run(args.samples)
    with args.output.open('x', encoding='utf-8') as file:
        json.dump(data, file, indent=2, allow_nan=False)
        file.write('\n')


if __name__ == '__main__':
    main()

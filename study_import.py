"""Read a single selected offline document or raster. No desktop capture or network client."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import chess
from PySide6.QtCore import QThread

from i18n import message_value
from study import Study
from study_files import open_study

IMAGE_TYPES = ('.png', '.jpg', '.jpeg', '.bmp', '.webp', '.gif')


@dataclass(frozen=True)
class PositionChoice:
    """A proposed diagram. Its orientation or turn may still need confirmation."""

    board: chess.Board
    flipped: bool
    unknown_turn: bool = False
    learned_start: bool = False


def recognize_file(path: Path, profile: Path) -> list[PositionChoice]:
    # Keep the native vision libraries out of the normal FEN/PGN startup path.
    from board_locator import configure_vision
    from recognition import load_image, locate_image
    from tracker import BoardTracker, CalibrationError, OrientationError

    configure_vision()
    crop = locate_image(load_image(path))

    def read(direction):
        return BoardTracker(
            crop.pixels, direction, profile_path=profile, trust_highlights=False, remember_theme=False
        )

    try:
        candidates = [read(None)]
    except OrientationError as error:
        candidates = []
        for flipped in (False, True):
            try:
                candidates.append(read(flipped))
            except CalibrationError:
                continue
        if not candidates:
            raise error
    return [
        PositionChoice(tracker.board.copy(), tracker.black_bottom, tracker.turn_assumed, tracker.learned_start)
        for tracker in candidates
    ]


class DocumentReader(QThread):
    """The GUI adopts an entire validated result after finished, or leaves its study intact."""

    def __init__(self, path: Path, profile: Path, *, reference=False, recalibrate=False):
        super().__init__()
        self.path = path
        self.profile = profile
        self.reference = reference
        self.recalibrate = recalibrate
        self.reference_sample = None
        self.error = None
        self.study: Study | None = None
        self.choices: list[PositionChoice] = []

    def run(self):
        try:
            if self.isInterruptionRequested():
                return
            if self.reference:
                from board_locator import configure_vision
                from piece_templates import read_reference_image

                configure_vision()
                # A user can correct a mislabeled first reference without
                # discarding it until a fresh calibration is confirmed.
                known = None if self.recalibrate else self.profile
                self.reference_sample = read_reference_image(self.path, profile_path=known)
            elif self.path.suffix.lower() in IMAGE_TYPES:
                self.choices = recognize_file(self.path, self.profile)
                if (
                    len(self.choices) == 1
                    and not self.choices[0].learned_start
                    and self.choices[0].board.fen() == chess.STARTING_FEN
                ):
                    self.study = Study()
                    self.study.flipped = self.choices[0].flipped
            else:
                self.study = open_study(self.path)
        except Exception as error:
            self.error = message_value(error)

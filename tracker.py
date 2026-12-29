"""Recognize the visible chess position and track subsequent legal moves."""
from __future__ import annotations

import hashlib
import tempfile
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

import chess
import cv2
import numpy as np

from board_visibility import (
    EMPTY_LIMIT,
    GridVisibility,
    PieceSamples,
    align_grid,
    colored_patch,
    inspect_grid,
    unique_crown_ink,
)
from i18n import Message
from positions import game_outcome, possible_ep_targets, possible_pawn_origins, valid_castling, valid_diagram

# This distinguishes a deliberate reference import from older inferred
# profiles. It is metadata, not authentication of a user-writable file.
REFERENCE_MARK = b'Stockfish Overlay: orientation-checked standard reference v2'

# In the weighted 24x24 feature distance, gaps smaller than this require
# additional evidence. A same-color match can use the detailed outline.
_SMALL_GAP = .012
_MIN_CONTRAST = 9
_CORNER_CHANGE = 15
_MARK_CONFLICT = 'Last-move marks conflict with the recording. Check the position and read again.'
_PATH_CONFLICT = 'An intermediate position conflicts with the move sequence. Check the recording and read again.'
_BAD_RIGHTS = 'Castling rights must follow KQkq order. Omit lost rights or enter - for none.'


class CalibrationError(ValueError):
    pass


class OrientationError(CalibrationError):
    pass


class InvalidCorrection(CalibrationError):
    """The submitted fields need an edit, not another frame."""


class LastMoveConflict(CalibrationError):
    """A correction contradicts the source. A faded highlight cannot resolve it."""


class CastlingConfirmation(CalibrationError):
    """The opening layout alone cannot restore rights in an existing game."""

    def __init__(self):
        super().__init__(
            'The pieces are back on their starting squares. Enter the remaining castling rights or - and read again.'
        )


class ObscuredFrame(CalibrationError):
    """Retry this theme when the obstruction clears. Do not adopt a new one."""


class _SquareError(CalibrationError):
    """A square name is meaningful only within one orientation and piece set."""


class _DetailError(_SquareError):
    """A distinctive piece matches in shape and colour but its ink moved or changed."""


@dataclass
class Recognition:
    board: chess.Board
    moves: list[str]
    message: str
    needs_confirmation: bool = False


class _SquareFeatures(list[np.ndarray]):
    """Keep visual evidence until the matching piece set is known."""

    visibility = GridVisibility.CLEAR


class BoardTracker:
    """Track one board. With remember_theme=False, use only explicit references.

    The low-level calibration API can retain inferred templates for callers
    with a known opening. Both application entry points disable that cache.
    """

    def _initialize(self, black_bottom, trust_highlights, require_metadata, fresh_game):
        self.auto_orientation = black_bottom is None
        self.trust_highlights = trust_highlights
        self.black_bottom = bool(black_bottom)
        self.board = chess.Board()
        self.streak = 0
        self.last_candidate = None
        self.missed = 0
        self.turn_assumed = False
        self.castling_options = ''
        self.ep_options = ()
        self.require_metadata = require_metadata
        self.fresh_game = fresh_game
        self.opening_pending = False
        self.partial_state = False
        self._rejected_frame = None
        self.transition_cache = {}
        self.last_position_matches = False

    def __init__(self, image: np.ndarray, black_bottom: bool | None = False, *, turn=None,
                 castling=None, en_passant=None, templates=None, profile_path=None, trust_highlights=True, remember_theme=True,
                 require_metadata=False, fresh_game=False, _reference=False):
        # An invalid answer cannot be resolved by changing orientation or theme.
        if castling is not None and not valid_castling(castling):
            raise InvalidCorrection(_BAD_RIGHTS)
        self._initialize(black_bottom, trust_highlights, require_metadata, fresh_game)
        features = self.features(image)
        from piece_templates import rank_orientation, template_sets
        saved = self.load_profile(profile_path, reference_only=not remember_theme)
        banks = (templates,) if templates is not None else template_sets(self.features)
        if saved:
            banks = (saved, *banks)
        matches = []
        known_start = False
        damaged_reference = False
        last_error = None
        orientations = (False, True) if self.auto_orientation else (self.black_bottom,)
        for bank in banks:
            self._set_templates(bank)
            # The identities are in image order. Test both square mappings
            # against one reading, never against a different frame or bank.
            reading = None
            for orientation in orientations:
                self.black_bottom = orientation
                try:
                    if reading is None:
                        reading = self._classify(features, image)
                    placement, error = self._placement(reading)
                    if turn is not None:
                        placement.turn = turn
                        if not placement.is_valid():
                            continue
                    if castling:
                        placement.set_castling_fen(castling)
                        if not placement.is_valid():
                            continue
                    standard = placement.board_fen() == chess.STARTING_BOARD_FEN
                    # Highlights can be stale or user-drawn. They cannot
                    # disambiguate two otherwise plausible orientations.
                    evidence = int(standard)
                    if (self.fresh_game and not standard and turn is None and castling is None
                            and en_passant is None and self._opening_successor(placement)):
                        evidence = 1
                    matches.append((evidence, error, placement, bank, orientation))
                except CalibrationError as exc:
                    last_error = exc
                # An unknown patch amid known pieces is not a new theme.
                costs = self.costs(features)
                start = chess.Board()
                similar = sum(costs[p.symbol()][i] < .025 for i in range(64)
                              if (p := start.piece_at(self.square_at(i))))
                known_start |= similar >= 20
            # Preserve the known-set refusal on an explicit reference import.
            # A damaged singleton can make a nearly readable opening fail, even
            # when the other pieces already contradict their proposed labels.
            if _reference and not matches and self._reference_conflict(features, orientations):
                damaged_reference = True
        learned = False
        if matches:
            if self.auto_orientation and len({m[4] for m in matches}) > 1:
                direction = rank_orientation(image)
                if direction is not None:
                    matches = [m for m in matches if m[4] == direction]
            matches.sort(key=lambda m: (-m[0], m[1]))
            evidence, error, placement, bank, self.black_bottom = matches[0]
            for other in matches[1:]:
                if other[0] == evidence and other[4] != self.black_bottom:
                    raise OrientationError('Orientation uncertain. Choose the bottom side.')
                if (other[0] == evidence and other[1] - error < .0015
                        and other[2].board_fen() != placement.board_fen()):
                    raise CalibrationError('Piece theme not recognized.')
            # Keep the prepared vectors if this is the last bank tested.
            # Always release the observation used to choose it.
            if bank is self.templates:
                self._cached_features = None
            else:
                self._set_templates(bank)
        else:
            may_learn = not known_start
            if _reference:
                may_learn = not damaged_reference and not unique_crown_ink(image)
            learned_banks = [] if not may_learn or templates is not None else [
                (direction, candidate) for direction in orientations
                if (candidate := self._learn_start(features, direction, explicit=_reference)) is not None]
            if len(learned_banks) != 1:
                if isinstance(last_error, _SquareError) and (self.auto_orientation or len(banks) > 1):
                    # The last rejected candidate may use the wrong side or theme.
                    raise CalibrationError('Some pieces are unclear. Check for obstructions and the piece set.')
                if last_error is not None:
                    raise last_error
                raise CalibrationError('Piece theme not recognized.')
            self.black_bottom, bank = learned_banks[0]
            self._set_templates(bank)
            placement = chess.Board()
            learned = True
        symbols = [p.symbol() if (p := placement.piece_at(self.square_at(i))) else None for i in range(64)]
        samples = self._piece_samples(image, symbols, features)
        if (not learned and self.fresh_game and evidence and placement.board_fen() != chess.STARTING_BOARD_FEN):
            # Standard opening mode or New game established the root, but the first move
            # may already be visible at the second locator sample. Let the
            # normal two timer votes and trusted marks verify the actual path.
            self._set_position(chess.Board(), None, None, partial=False)
            self.observe(image, preview=True)
        else:
            self._adopt(placement, image, turn, castling, en_passant, samples)
        self.fresh_game = False
        self.learned_start = learned
        if learned and remember_theme and saved is None:
            try:
                self.save_profile(profile_path, bank)
            except OSError:
                pass  # Continue tracking the current game if the cache is read-only.

    @staticmethod
    def _theme_id(bank):
        digest = hashlib.sha256()
        for symbol in sorted(bank):
            samples = np.asarray(bank[symbol], np.float32)
            digest.update(f'{symbol}{len(samples)}'.encode())
            digest.update(samples.tobytes())
        return digest.hexdigest()

    def checkpoint(self):
        if (self.learned_start or self.turn_assumed or self.castling_options or self.ep_options
                or self._conflict or self._possible_rewind or self._pending_frames):
            raise ValueError('Position needs confirmation')
        return (self.black_bottom, self.partial_state, self.trust_highlights,
                self._initial_mark.uci() if self._initial_mark else None, self._theme_id(self.templates))

    @classmethod
    def from_checkpoint(cls, board, record, profile_path):
        """Build a candidate without any cached pixels, votes or prior clearance to analyze."""
        from piece_templates import template_sets

        flipped, partial, trust, mark, theme = record
        if any(type(field) is not bool for field in (flipped, partial, trust)):
            raise ValueError('Invalid tracking state')
        saved = cls.load_profile(profile_path, reference_only=True)
        banks = (saved, *template_sets(cls.features))
        bank = next((b for b in banks if b and cls._theme_id(b) == theme), None)
        if bank is None:
            raise ValueError('Reference changed')
        tracker = cls.__new__(cls)
        tracker._initialize(flipped, trust, True, False)
        tracker.auto_orientation = True
        tracker._set_templates(bank)
        tracker.learned_start = False
        tracker._set_position(board, chess.Move.from_uci(mark) if mark else None, None, partial=partial)
        tracker.interrupt()
        return tracker

    def _set_templates(self, bank):
        self.templates = bank
        self._verified_pieces = None
        self._builtin = None
        self._cached_features = None
        self.__dict__.pop('_template_vectors', None)

    def _same_templates(self, bank):
        """Compare all glyphs at the precision used for classification and storage."""
        return self.templates is bank or (
            self.templates.keys() == bank.keys()
            and all(np.array_equal(np.asarray(self.templates[s], np.float32), np.asarray(v, np.float32))
                    for s, v in bank.items())
        )

    def _uses_builtin(self):
        if self._builtin is None:
            from piece_templates import template_sets

            # A confirmed reference can be the built-in bank round-tripped
            # through the float32 profile format. Match the entire set exactly.
            self._builtin = self._same_templates(template_sets(self.features)[0])
        return self._builtin

    def change_templates(self, bank):
        """Validate future frames against a new theme without rebuilding the game."""
        # Re-selecting the same artwork cannot erase a visible obstruction.
        if not self._same_templates(bank):
            self._set_templates(bank)
        self.interrupt()

    @staticmethod
    def load_profile(path, *, reference_only=False):
        if path is None:
            return None
        try:
            if Path(path).stat().st_size > 1024 * 1024:
                return None
            # Validate dimensions before allocating an array from an untrusted header.
            # The writer produces only small C-contiguous float32 NPY v1 records.
            with zipfile.ZipFile(path) as data:
                if reference_only and data.comment != REFERENCE_MARK:
                    return None
                symbols = 'pnbrqkPNBRQK'
                if sorted(data.namelist()) != sorted(s + '.npy' for s in symbols):
                    return None
                # Preflight every entry. NumPy saves stored or Deflate members.
                # Skip other codecs before they allocate a decoder or read data.
                if any(entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                       or entry.file_size > 48 * 1024 for entry in data.infolist()):
                    return None
                bank = {}
                for symbol in symbols:
                    entry = data.getinfo(symbol + '.npy')
                    with data.open(entry) as stream:
                        if np.lib.format.read_magic(stream) != (1, 0):
                            return None
                        shape, fortran, dtype = np.lib.format.read_array_header_1_0(stream)
                        if (fortran or dtype != np.dtype('float32') or len(shape) != 4
                                or not 1 <= shape[0] <= 8 or shape[1:] != (24, 24, 2)):
                            return None
                        a = np.frombuffer(stream.read(), dtype=dtype).reshape(shape)
                        if not np.isfinite(a).all() or a.min() < 0 or a.max() > 1.00001:
                            return None
                        bank[symbol] = a
                return bank
        except (OSError, ValueError, EOFError, zipfile.BadZipFile, zlib.error, RuntimeError):
            pass
        return None

    @staticmethod
    def save_profile(path, bank, *, reference=False):
        if path is None:
            return
        path = Path(path)
        temporary = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
                temporary = Path(f.name)
                np.savez_compressed(f, **{s: np.asarray(items, dtype=np.float32)
                                         for s, items in bank.items()})
                if reference:
                    with zipfile.ZipFile(f, 'a') as saved:
                        saved.comment = REFERENCE_MARK
            temporary.replace(path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    @classmethod
    def learn_reference(cls, image, black_bottom=False, *, profile_path=None):
        """Learn a custom theme from an explicitly supplied starting-board image."""
        bank, inferred = cls.propose_reference(image, black_bottom, profile_path=profile_path)
        if inferred is not None:
            raise OrientationError('Orientation uncertain. Choose the bottom side.')
        return bank

    @classmethod
    def propose_reference(cls, image, black_bottom=None, *, profile_path=None):
        """Return the templates and any orientation that needs independent confirmation."""
        # Keep placement, ambiguity and prior-theme checks in the same read
        # even when a caller explicitly offers to supply a new piece set.
        try:
            sample = cls(image, black_bottom, profile_path=profile_path, trust_highlights=False,
                         remember_theme=False, _reference=True)
        except CalibrationError as exc:
            raise CalibrationError(
                'The reference pieces do not match the selected orientation and starting position.'
            ) from exc
        if sample.board.board_fen() != chess.STARTING_BOARD_FEN:
            raise CalibrationError('The reference pieces do not match the selected orientation and starting position.')
        # Brightness alone cannot identify which army the user calls White.
        confirm = sample.black_bottom if sample.learned_start and black_bottom is None else None
        return sample.templates, confirm

    @classmethod
    def _learn_start(cls, features, black_bottom, *, explicit=False):
        # Unknown themes can be learned from an intact starting formation.
        # Require the pawn rows, repeated back-rank pieces and colors to agree.
        standard = chess.Board()
        bank = {}
        for i, feature in enumerate(features):
            square = cls._image_square(i, black_bottom)
            piece = standard.piece_at(square)
            coverage = feature[:, :, 0].mean()
            if (piece and coverage <= .06) or (not piece and coverage > EMPTY_LIMIT):
                return None
            if piece:
                bank.setdefault(piece.symbol(), []).append(feature)
        if np.mean([cls.brightness(f) for f in bank['P']]) <= np.mean([cls.brightness(f) for f in bank['p']]):
            return None
        for symbol, samples in bank.items():
            rivals = [f for other, items in bank.items() if other != symbol for f in items]
            for n, feature in enumerate(samples):
                unusual = False
                if len(samples) == 1:
                    # Kings and queens have no second same-color example.
                    mask = feature[:, :, 0] > .5
                    y, x = np.nonzero(mask)
                    if not len(x) or len(x) >= .94 * (1 + np.ptp(x)) * (1 + np.ptp(y)):
                        return None
                    # Same-palette or repeated badges evade a global colour
                    # check. A locally extended outline still disagrees with
                    # the other army's corresponding piece.
                    opposite_piece = bank[symbol.swapcase()][0]
                    difference = feature[:, :, 0] - opposite_piece[:, :, 0]
                    if cv2.blur(difference**2, (3, 3)).max() > .20:
                        return None
                    light = symbol.isupper()
                    pawns = bank['P' if light else 'p']
                    tone = cls.brightness(feature)
                    delta = abs(tone - np.median([cls.brightness(p) for p in pawns]))
                    unusual = delta > .25
                    if unusual:
                        # A decorated crown can have more dark ink than a pawn.
                        # Require independent color and silhouette evidence.
                        opposing = bank['p' if light else 'P']
                        opposite = np.median([cls.brightness(p) for p in opposing])
                        twin = cls.brightness(opposite_piece)
                        if delta >= abs(tone - opposite) or (tone - twin if light else twin - tone) <= .15:
                            return None
                if not explicit or unusual:
                    # A full back rank can have exchanged pairs of rooks
                    # and knights. A novel set needs independent agreement
                    # between the corresponding white and black silhouettes.
                    def shape_error(other, sample=feature):
                        return float(np.mean((sample[:, :, 0] - other[:, :, 0]) ** 2))

                    same = min(map(shape_error, bank[symbol.swapcase()]))
                    other = min(shape_error(f) for key, items in bank.items()
                                if key.isupper() != symbol.isupper() and key != symbol.swapcase()
                                for f in items)
                    if same + .0015 >= other:
                        return None
                    if unusual and (same > .04 or other - same < _SMALL_GAP):
                        return None
                other_type = min(cls.distance(feature, rival) for rival in rivals)
                if other_type < .0015:
                    return None
                if len(samples) > 1:
                    own_type = min(cls.distance(feature, other) for j, other in enumerate(samples) if j != n)
                    if own_type > other_type + .001:
                        return None
        return bank

    @staticmethod
    def _image_square(index, black_bottom):
        row, col = divmod(index, 8)
        if black_bottom:
            return chess.square(7 - col, row)
        return chess.square(col, 7 - row)

    def square_at(self, index: int) -> chess.Square:
        return self._image_square(index, self.black_bottom)

    def expected(self, board: chess.Board) -> tuple[bool, ...]:
        return tuple(board.piece_at(self.square_at(i)) is not None for i in range(64))

    def read(self, image: np.ndarray) -> tuple[bool, ...]:
        return self.occupancy(self.features(image))

    @staticmethod
    def _weighted_vectors(data):
        if data.ndim != 4 or data.shape[1:] != (24, 24, 2):
            raise CalibrationError('Expected 24x24 silhouettes and brightness samples.')
        # Multiply in double precision as in the original distance formula.
        # Writing the two channels separately avoids a full float64 copy.
        weighted = np.empty_like(data)
        for channel, weight in enumerate(np.sqrt([.60, .25])):
            np.multiply(data[..., channel], weight, dtype=np.float64, out=weighted[..., channel])
        return weighted.reshape(len(data), -1)

    def _prepare_templates(self):
        pairs = [(symbol, t) for symbol, samples in self.templates.items() for t in samples]
        self._template_symbols = [symbol for symbol, _ in pairs]
        templates = np.stack([t for _, t in pairs], dtype=np.float32)
        vectors = self._weighted_vectors(templates)
        self._template_brightness = np.array([self.brightness(t) for t in templates], dtype=np.float32)
        self._template_columns = {}
        self._ink_limits = {}
        self._outline_limits = {}
        start = 0
        for symbol, samples in self.templates.items():
            stop = start + len(samples)
            columns = slice(start, stop)
            self._template_columns[symbol] = columns
            bank = templates[columns]
            ink = self._central_ink(bank)
            self._ink_limits[symbol] = (ink.min(axis=0), ink.max(axis=0))
            outline = bank[..., 0]
            self._outline_limits[symbol] = (outline.min(axis=0), outline.max(axis=0))
            start = stop
        self._template_norms = np.sum(vectors ** 2, axis=1)
        self._template_vectors = vectors

    def costs(self, features):
        if features is None:
            raise CalibrationError('Missing board features.')
        if self._cached_features is features:
            return self._cached_costs
        if not hasattr(self, '_template_vectors'):
            self._prepare_templates()

        # Stack preserves the established summation order for strided tiles.
        data = np.stack(features, dtype=np.float32)
        vectors = self._weighted_vectors(data)
        matrix = (
            np.sum(vectors * vectors, axis=1)[:, None] + self._template_norms[None, :]
            - 2 * np.einsum('ik,jk->ij', vectors, self._template_vectors)
        ) / 576
        brightness = data[..., 1].sum(axis=(1, 2)) / np.maximum(data[..., 0].sum(axis=(1, 2)), 1.)
        self._brightness = brightness
        matrix += .35 * (brightness[:, None] - self._template_brightness[None, :]) ** 2
        costs = {symbol: matrix[:, columns].min(axis=1) for symbol, columns in self._template_columns.items()}
        self._cached_features = features
        self._cached_costs = costs
        return costs

    def occupancy(self, features):
        costs=self.costs(features)
        occupied=np.stack(list(costs.values())).min(axis=0)
        data=np.stack(features)
        empty=np.mean(data**2,axis=(1,2,3))
        return tuple(bool(v) for v in ((data[:,:,:,0].mean(axis=(1,2))>.06)&(occupied<empty)))

    @staticmethod
    def brightness(feature):
        mask = feature[:,:,0]
        return float(feature[:,:,1].sum()/max(mask.sum(),1.))

    @classmethod
    def distance(cls, feature, template):
        silhouette = float(np.mean((feature[:,:,0]-template[:,:,0])**2))
        intensity = float(np.mean((feature[:,:,1]-template[:,:,1])**2))
        # Silhouettes alone cannot separate otherwise identical white/black pieces.
        color = (cls.brightness(feature)-cls.brightness(template))**2
        return .60*silhouette + .25*intensity + .35*color

    @staticmethod
    def _edge_colors(tiles):
        """Median RGB over the corners and edge midpoints of each cell."""
        h, w = tiles.shape[-3:-1]
        edge = max(2, int(min(h, w) * .08))
        y, x = h // 2, w // 2

        def median(*areas):
            # Reduce the pixels of each tile independently, including both
            # middle values for an even sample count.
            samples = [area.reshape(*area.shape[:-3], -1, 3) for area in areas]
            return np.median(np.concatenate(samples, axis=-2).astype(float, copy=False), axis=-2)

        corners = median(tiles[..., :edge, :edge, :], tiles[..., :edge, -edge:, :],
                         tiles[..., -edge:, :edge, :], tiles[..., -edge:, -edge:, :])
        sides = median(tiles[..., :edge, x-edge:x+edge, :], tiles[..., -edge:, x-edge:x+edge, :],
                       tiles[..., y-edge:y+edge, :edge, :], tiles[..., y-edge:y+edge, -edge:, :])
        return corners, sides

    @staticmethod
    def _flat_interior(tile, background, side, my, mx):
        """Rule out foreground in a tile before building its floating-point masks."""
        if tile.dtype != np.uint8 or cv2.norm(background, side, cv2.NORM_INF) > _CORNER_CHANGE:
            return False
        # The retained rectangle contains the contrast probe. A quiet
        # interior cannot reach the mask threshold or enable pale fill.
        # Reserve one level for rounding half-integral medians to bytes.
        middle = tile[my:-my, mx:-mx]
        limit = _MIN_CONTRAST - 1
        close = cv2.inRange(middle, background - limit, background + limit)
        return cv2.countNonZero(close) == close.size

    @staticmethod
    def _foreground(tile, background, side):
        h, w = tile.shape[:2]
        # A capture destination tints only the four corners. Recover the base
        # from the edge midpoints when the two colors fit Chessground's overlay.
        if np.max(np.abs(side-background)) > _CORNER_CHANGE:
            for tint, opacity in ((np.array([20,85,0]), .3), (np.array([20,30,85]), .2)):
                if np.max(np.abs(side*(1-opacity) + tint*opacity - background)) < 9:
                    background = side
                    break

        # A fixed cut-off erases pale pieces and changes the apparent silhouette
        # of a resampled piece as it crosses from a light square to a dark one.
        # Estimate contrast inside the cell, away from grid lines and labels.
        red_channel, green, blue = (tile[:, :, i] for i in range(3))
        contrast = np.maximum(np.abs(red_channel - background[0]), np.abs(green - background[1]))
        np.maximum(contrast, np.abs(blue - background[2]), out=contrast)
        peak = contrast[h//6:-h//6, w//6:-w//6].max()
        mask = contrast > max(_MIN_CONTRAST, min(22, peak * .16))
        # Use fractional foreground coverage at antialiased edges. Keep a
        # noise floor and cap the influence of a high-contrast outline.
        alpha = np.clip((contrast / max(18, min(peak, 170)) - .13) / .47, 0, 1)
        # A white piece on a nearly white square can have invisible fill.
        # Follow the exterior from the border. Restore only bright
        # pixels enclosed by a dark outline, preserving interior dark marks.
        pale = background.min()
        if pale >= 220 and peak >= 60:
            levels = np.minimum(np.minimum(red_channel, green), blue)
            # Even an antialiased stroke must be darker than the noise
            # floor, without requiring the fully opaque outline color.
            dark = (levels < .90 * pale).astype(np.uint8)
            # Never use the grid itself as a closed outline. Leave a path
            # around the outer edge even when a cell has a dark border.
            rim = max(1, round(min(h, w) * .04))
            dark[:rim] = dark[-rim:] = 0
            dark[:, :rim] = dark[:, -rim:] = 0
            cv2.floodFill(dark, None, (0, 0), 2)
            inside = (dark == 0) & (levels >= 200)
            mask |= inside
            alpha[inside] = 1.
        # A red check halo extends past both sides of the king. Remove red
        # background pixels only on tiles with this symmetric color signature.
        red = ((red_channel - green > max(18, background[0]-background[1]+12))
               & (green < background[1]-6) & (blue < background[2]-6))
        band = red[round(.42*h):round(.58*h)]
        if (band[:,round(.02*w):round(.08*w)].mean() > .65 and
                band[:,round(.92*w):round(.98*w)].mean() > .65):
            mask &= ~red

        return mask.astype(np.uint8), background, alpha

    @staticmethod
    def features(image, *, reference_sheet=False):
        """Background-independent silhouettes and foreground brightness, 24x24."""
        if image.ndim != 3 or image.shape[2] < 3:
            raise CalibrationError('The screenshot must be RGB.')
        h, w = image.shape[:2]
        if min(h, w) < 160 or abs(w - h) > max(w, h) * .10:
            raise CalibrationError('The board image must be square and at least 160 pixels wide.')
        # Templates use 64 px cells. Very large DPI-scaled pieces otherwise
        # lose their pale interiors to the foreground threshold and can look
        # like the opposite colour. Area resampling restores comparable edges.
        if max(h, w) > 512:
            h = w = 512
            image = cv2.resize(image, (w, h), interpolation=cv2.INTER_AREA)
        original = image
        if max(h, w) < 480 and (h % 8 or w % 8):
            # Rounding each cell separately can shift repeated silhouettes
            # by a pixel at odd sizes. Resample the whole grid just once.
            h = w = 480
            image = cv2.resize(image, (w, h), interpolation=cv2.INTER_CUBIC)
        features = _SquareFeatures()
        backgrounds = []
        uniform = h % 8 == 0 and w % 8 == 0
        if uniform:
            grid = image[:, :, :3].reshape(8, h // 8, 8, w // 8, 3).swapaxes(1, 2)
            # Cubic enlargement mixes neighbouring cells at the boundary.
            # Estimate the same colours just inside the interpolated rim.
            sample = grid if image is original else grid[:, :, 2:-2, 2:-2]
            corners, sides = BoardTracker._edge_colors(sample)
        for row in range(8):
            for col in range(8):
                tile = image[round(row*h/8):round((row+1)*h/8),
                             round(col*w/8):round((col+1)*w/8), :3]
                th, tw = tile.shape[:2]
                if uniform:
                    background, side = corners[row, col], sides[row, col]
                else:
                    background, side = BoardTracker._edge_colors(tile)
                margin_y, margin_x = max(2,round(th*.12)), max(2,round(tw*.12))
                if BoardTracker._flat_interior(tile, background, side, margin_y, margin_x):
                    backgrounds.append(background)
                    features.append(np.zeros((24, 24, 2)))
                    continue
                tile = tile.astype(float)
                mask_full, background, alpha = BoardTracker._foreground(tile, background, side)
                backgrounds.append(background)
                mask_full[:margin_y] = mask_full[-margin_y:] = 0
                mask_full[:,:margin_x] = mask_full[:,-margin_x:] = 0
                # If even the union cannot meet the component area threshold,
                # every foreground component would be discarded below.
                if cv2.countNonZero(mask_full) < th * tw * .012:
                    features.append(np.zeros((24, 24, 2)))
                    continue
                n, labels, stats, centers = cv2.connectedComponentsWithStats(mask_full, connectivity=8)
                keep = np.zeros(n, dtype=np.uint8)
                for label in range(1,n):
                    _, _, width, height, area = stats[label]
                    if area < th*tw*.012:
                        continue
                    cx, cy = centers[label]
                    if (abs(cx/tw-.5) < .04 and abs(cy/th-.5) < .04
                            and .24 <= width/tw <= .35 and .24 <= height/th <= .35
                            and .68 <= area/(width*height) <= .88):
                        # Chessground legal (green) and premove (blue) dots.
                        center = tile[round(cy), round(cx)]
                        if any(np.max(np.abs(center-(background+tint)*.5)) < 10
                               for tint in (np.array([20,85,30]), np.array([20,30,85]))):
                            continue
                    keep[label] = 1
                mask_full = keep[labels] * alpha
                mask = cv2.resize(mask_full,(24,24),interpolation=cv2.INTER_AREA)
                intensity = (tile[:, :, 0] + tile[:, :, 1] + tile[:, :, 2]) / 3
                brightness = cv2.resize(mask_full*intensity/255,(24,24),interpolation=cv2.INTER_AREA)
                features.append(np.stack([mask,brightness],axis=-1))
        if not reference_sheet:
            features.visibility = inspect_grid(original, np.asarray(backgrounds), features)
            if features.visibility is GridVisibility.OBSCURED:
                raise CalibrationError('Image unclear. Waiting for the pieces to settle.')
        return features

    def appearance_error(self, board, features):
        costs=self.costs(features)
        total = 0.
        for i,feature in enumerate(features):
            piece=board.piece_at(self.square_at(i))
            total += float(costs[piece.symbol()][i]) if piece else float(np.mean(feature**2))
        return total

    def _matching_transitions(self, occupancy, depth, turn):
        # Reuse transitions while animations produce different intermediate frames.
        key = (depth, turn)
        if key not in self.transition_cache:
            indexed = {}
            def walk(board, moves, remaining):
                if remaining == 0:
                    indexed.setdefault(board.occupied, []).append(tuple(moves))
                    return
                if game_outcome(board):
                    return
                for move in list(board.legal_moves):
                    board.push(move)
                    walk(board, moves + [move], remaining - 1)
                    board.pop()
            base = self.board.copy()
            base.turn = turn
            walk(base, [], depth)
            self.transition_cache[key] = indexed
        result = []
        mask = sum(chess.BB_SQUARES[self.square_at(i)] for i, occupied in enumerate(occupancy) if occupied)
        for moves in self.transition_cache[key].get(mask, []):
            board = self.board.copy()
            board.turn = turn
            for move in moves:
                board.push(move)
            result.append((moves, board))
        return result

    def _opening_successor(self, placement):
        """Only a configured standard opening can supply the missing root."""
        if placement.occupied.bit_count() != 32 or (placement.occupied ^ self.board.occupied).bit_count() > 4:
            return False
        occupancy = self.expected(placement)
        return any(candidate.piece_map() == placement.piece_map()
                   for depth in (1, 2)
                   for _, candidate in self._matching_transitions(occupancy, depth, chess.WHITE))

    @staticmethod
    def _central_ink(features):
        """Foreground coverage times darkness, in the central half of a 24x24 tile."""
        # A pale interior can blend into the square. Its dark lines are
        # more stable across backgrounds, even when the silhouette is lost.
        center = features[..., 6:18, 6:18, :]
        return center[..., 0] - center[..., 1]

    def _ink_error(self, feature, symbol):
        # A badge can use the piece's own color. Measure unexplained ink
        # outside the per-pixel range seen across the reference scales.
        low, high = self._ink_limits[symbol]
        ink = self._central_ink(feature)
        residual = np.maximum(0, np.maximum(low - ink, ink - high))
        return residual**2

    def _detail_obscured(self, feature, symbol, gap):
        ink = self._ink_error(feature, symbol)
        # Ink matching the piece color can cover a local detail while
        # leaving the mean over the entire center almost unchanged.
        if np.mean(ink) > .02 or cv2.blur(ink, (5, 5)).max() > .08:
            return True
        if gap >= _SMALL_GAP:
            return False
        # Very similar pieces may differ only at their edges. A small dot
        # can change the nearest symbol without matching its full outline.
        # Require agreement in every 2x2 neighborhood for these close calls.
        low, high = self._outline_limits[symbol]
        mask = feature[:, :, 0]
        residual = np.maximum(0, np.maximum(low - mask, mask - high))
        return cv2.blur(residual**2, (2, 2)).max() > .08

    def _compact_match(self, feature, symbol, best, runner_up, ink_limit):
        """Corroborate the same piece independently at a lower rendering scale."""
        from piece_templates import template_sets

        small = template_sets(self.features, compact=True)[0]
        measured = [(self.distance(feature, sample), key, sample)
                    for key, samples in small.items() for sample in samples]
        error, winner, sample = min(measured, key=lambda item: item[0])
        # No change of identity, no relaxed gap. Require at least a twofold
        # improvement and separation from every rival in both renderings.
        if winner != symbol or error * 2 > min(best, _SMALL_GAP):
            return False
        if abs(self.brightness(feature) - self.brightness(sample)) > ink_limit:
            return False
        rival = min(cost for cost, other, _ in measured if other != symbol)
        if min(runner_up, rival) - error < _SMALL_GAP:
            return False
        # A change of scale cannot justify a local patch of unexplained ink.
        residual = (self._central_ink(feature) - self._central_ink(sample)) ** 2
        return cv2.blur(residual, (3, 3)).max() <= .02

    def _matches_ink(self, feature, symbol):
        # An overlay can turn a black piece into a plausible white one if
        # each stroke is compared with a different drawing. Require at
        # least one complete reference for this piece and color.
        from piece_templates import ink_patterns

        ink = feature[..., 0] - feature[..., 1]
        for compact in (False, True):
            examples = ink_patterns(self.features, compact=compact)[symbol]
            if np.square(examples - ink).mean(axis=(1, 2)).min() <= .02:
                return True
        return False

    def _clearer_strokes(self, symbol, old, new, *, factor):
        """A cold read might contain a mark. Allow demonstrable recovery."""
        from piece_templates import ink_patterns

        if self._uses_builtin():
            references = np.concatenate([ink_patterns(self.features, compact=c)[symbol] for c in (False, True)])
        else:
            patterns = np.stack(self.templates[symbol])
            references = patterns[..., 0] - patterns[..., 1]

        def errors(ink):
            difference = (references - ink) ** 2
            return (difference.mean(axis=(1, 2)).min(), min(cv2.blur(d, (5, 5)).max() for d in difference))

        mean, worst = errors(new)
        previous, peak = errors(old)
        return factor * mean < previous and factor * worst < peak

    def _piece_samples(self, image, symbols, features):
        samples = PieceSamples(image, symbols, features)
        # A learned set may include a unique accent or alternate drawings.
        if self._uses_builtin() and (
            features.visibility is GridVisibility.EXTRA_INK or samples.inconsistent_copies()
        ):
            raise ObscuredFrame('Image unclear. Waiting for the pieces to settle.')
        return samples

    def _check_visible(self, image, features):
        reading = self._classify(features, image)
        samples = self._piece_samples(image, reading[0], features)
        for symbol, old, new in samples.patches(self._verified_pieces):
            # Resampling can improve stroke scores under a patch. Across
            # scales, permit recovery only on the same diagram with more
            # pixels and at least a twofold improvement in both errors.
            prior = self._verified_pieces.shape
            resized = samples.shape != prior
            if resized:
                # Permit a sharper copy of the same layout in either enabled
                # orientation. The normal two-frame check still owns the flip.
                same = self._matches(self.board, reading[0], self.black_bottom)
                if not same and self.auto_orientation:
                    same = self._matches(self.board, reading[0], not self.black_bottom)
                if min(samples.shape) <= max(prior) or not same:
                    raise ObscuredFrame('Image unclear. Waiting for the pieces to settle.')
            if not self._clearer_strokes(symbol, old, new, factor=2 if resized else 1):
                raise ObscuredFrame('Image unclear. Waiting for the pieces to settle.')
        return reading, samples

    def _piece(self, features, costs, i, *, check_detail=True, compact=False):
        ranked = sorted((values[i], symbol) for symbol, values in costs.items())
        best, symbol = ranked[0]
        runner_up = ranked[1][0]
        own_color = symbol.isupper()
        opposite = min(error for error, other in ranked if other.isupper() != own_color)
        # A round badge may preserve the silhouette and nearest symbol
        # while replacing the piece's ink. Light artwork picks up more
        # background color at its antialiased edges than dark artwork.
        ink = self._brightness[i]
        deviation = min(abs(ink - v) for kind, v in zip(
            self._template_symbols, self._template_brightness, strict=True
        ) if kind == symbol)
        ink_limit = .18 if own_color else .09
        unclear = deviation > ink_limit or opposite - best < _SMALL_GAP
        if unclear or best > (.04 if own_color else .03):
            if not compact or not self._compact_match(features[i], symbol, best, runner_up, ink_limit):
                reason = ('{}: unclear piece color. Retrying.' if unclear
                          else '{}: piece not recognized. Read the board again.')
                raise _SquareError(Message(reason, chess.square_name(self.square_at(i))))
        # A legal promotion does not resolve which piece was drawn.
        # Require separation even when both candidates are poor matches.
        if runner_up - best < .0015 or best > .68 * runner_up:
            raise _SquareError(Message('{}: piece not recognized. Read the board again.', chess.square_name(self.square_at(i))))
        # For the winning sample, weighted Cauchy bounds the full ink MSE
        # by (1/.60 + 1/.25) * best. Below .003 this is at most .017,
        # safely inside .02 even with float32 error. Always check local ink.
        check_strokes = self._builtin and best >= .003
        if check_detail and (self._detail_obscured(features[i], symbol, runner_up - best)
                             or check_strokes and not self._matches_ink(features[i], symbol)):
            raise _DetailError(Message('{}: piece not recognized. Read the board again.', chess.square_name(self.square_at(i))))
        return symbol, best

    def _reference_conflict(self, features, orientations):
        # Only used for reference images. The 28 repeated pieces in an
        # opening already suffice to identify a familiar set. Count matches
        # independently of the assumed placement and the requested side.
        costs = self.costs(features)
        recognized = {}
        for i in (*range(16), *range(48, 64)):
            if features[i][:, :, 0].mean() <= .06:
                continue
            try:
                recognized[i], _ = self._piece(features, costs, i)
            except _SquareError:
                continue
        if len(recognized) >= 28:
            return True
        if len(recognized) < 16:
            return False
        # When at least half the army is independently recognizable,
        # one allowed orientation must agree with every recognized piece.
        opening = chess.Board()
        return not any(
            all(opening.piece_at(self._image_square(i, side)).symbol() == symbol
                for i, symbol in recognized.items())
            for side in orientations
        )

    def _classify(self, features, image=None):
        try:
            builtin = image is not None and self._uses_builtin()
            compact = (builtin and 192 <= min(image.shape[:2])
                       and max(image.shape[:2]) <= 320 and any(n % 8 for n in image.shape[:2]))
            symbols, errors = self._read_symbols(features, compact=compact)
            if builtin and colored_patch(image, symbols):
                raise CalibrationError('Image unclear. Waiting for the pieces to settle.')
            return symbols, errors
        except _DetailError:
            # A single opening reference has no bank of rendering scales.
            # Avoid moving small, ambiguous, sparse or built-in diagrams.
            if image is None or min(image.shape[:2]) < 384 or len(self.templates.get('K', ())) != 1:
                raise
            expected, before = self._read_symbols(features, check_detail=False)
            if len(before) < 8 or len(set(expected) - {None}) < 4 or max(before) > .02:
                raise
            costs = self.costs(features)
            pairs = []
            for i, symbol in enumerate(expected):
                if not symbol:
                    continue
                other = min(values[i] for key, values in costs.items() if key != symbol)
                if other - costs[symbol][i] < _SMALL_GAP:
                    raise
                glyph = features[i]
                sample = min(self.templates[symbol], key=lambda ref, f=glyph: self.distance(f, ref))
                pairs.append((glyph, sample))
            aligned = align_grid(image, pairs)
            if aligned is None:
                raise
            # Never use alignment to choose a different identity, colour
            # or occupied square. Re-run every visibility and detail check.
            adjusted = self.features(aligned)
            symbols, errors = self._read_symbols(adjusted)
            # A real grid displacement should remove much of the error
            # across the board, not just rescue one unrecognizable tile.
            if (symbols != expected or max(errors) > _SMALL_GAP
                    or sum(errors) * 2 > sum(before)
                    or np.count_nonzero(np.less(errors, before)) * 4 < 3 * len(before)):
                raise
            # Improvement across many pieces cannot explain a localized
            # change to one of them. Inspect each neighbourhood again.
            for i, symbol in enumerate(symbols):
                if symbol and cv2.blur(self._ink_error(adjusted[i], symbol), (3, 3)).max() > .08:
                    raise
            return symbols, errors

    def _read_symbols(self, features, *, check_detail=True, compact=False):
        occupancy = self.occupancy(features)
        costs = self.costs(features)
        symbols = []
        errors = []
        for i, occupied in enumerate(occupancy):
            if not occupied:
                if features[i][:,:,0].mean() > EMPTY_LIMIT:
                    raise _SquareError(Message('{}: unclear piece or marker.', chess.square_name(self.square_at(i))))
                symbols.append(None)
                continue
            symbol, best = self._piece(features, costs, i, check_detail=check_detail, compact=compact)
            symbols.append(symbol)
            errors.append(best)
        return tuple(symbols), errors

    def _piece_board(self, symbols):
        board = chess.Board(None)
        for i, symbol in enumerate(symbols):
            if symbol:
                board.set_piece_at(self.square_at(i), chess.Piece.from_symbol(symbol))
        return board

    def _placement(self, reading, *, reverse=False):
        symbols, errors = reading
        board = self._piece_board(symbols[::-1] if reverse else symbols)
        if board.occupied.bit_count() == 32 and not possible_pawn_origins(board):
            raise OrientationError('Orientation uncertain. Choose the bottom side.')
        for turn in (chess.WHITE, chess.BLACK):
            board.turn = turn
            if valid_diagram(board):
                return board, float(np.mean(errors))
        raise CalibrationError('Invalid position. Check board orientation and piece theme.')

    @staticmethod
    def _highlighted_cells(image):
        """Keep the image coordinates until the board orientation is known."""
        h, w = image.shape[:2]
        backgrounds = []
        for row in range(8):
            for col in range(8):
                tile = image[round(row*h/8):round((row+1)*h/8),
                             round(col*w/8):round((col+1)*w/8), :3]
                n = max(2, round(min(tile.shape[:2]) * .08))
                corners = [tile[:n,:n], tile[-n:,:n], tile[:n,-n:], tile[-n:,-n:]]
                backgrounds.append(np.median(np.concatenate(corners).reshape(-1,3), axis=0))
        backgrounds = np.asarray(backgrounds)
        parity = np.indices((8,8)).sum(axis=0).ravel() % 2
        colors = np.stack([np.median(backgrounds[parity == i], axis=0) for i in (0, 1)])
        marked = np.flatnonzero(np.abs(backgrounds - colors[parity]).max(axis=1) > 24)
        return tuple(map(int, marked)) if len(marked) == 2 else None

    @classmethod
    def _move_from_marks(cls, marked, board, orientation):
        """Check a possible last move independently of the old hidden state."""
        if not marked:
            return None
        source, target = [cls._image_square(i, orientation) for i in marked]
        if board.piece_at(source):
            source, target = target, source
        piece = board.piece_at(target)
        if board.piece_at(source) or not piece:
            return None
        before = board.copy(stack=False)
        # A different last move can invalidate both of these fields. Using
        # them to validate the marks would hide precisely that conflict.
        before.ep_square = None
        before.castling_rights = chess.BB_EMPTY
        before.turn = piece.color
        before.remove_piece_at(target)
        before.set_piece_at(source, piece)
        move = chess.Move(source, target)
        home_rank = 0 if piece.color else 7
        if (piece.piece_type == chess.KING and source == chess.square(4, home_rank)
                and target in (chess.square(2, home_rank), chess.square(6, home_rank))):
            kingside = chess.square_file(target) == 6
            rook_home = chess.square(7 if kingside else 0, home_rank)
            rook_target = chess.square(5 if kingside else 3, home_rank)
            rook = chess.Piece(chess.ROOK, piece.color)
            if before.piece_at(rook_home) is None and before.piece_at(rook_target) == rook:
                before.remove_piece_at(rook_target)
                before.set_piece_at(rook_home, rook)
                before.castling_rights = chess.BB_SQUARES[rook_home]
        if before.is_valid() and before.is_legal(move):
            return move
        # A capture can have blocked a check in the prior position.
        before.set_piece_at(target, chess.Piece(chess.KNIGHT, not piece.color))
        if before.is_valid() and before.is_legal(move):
            return move
        if (chess.square_rank(target) == 7 - home_rank and piece.piece_type in
                (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)):
            move = chess.Move(source, target, promotion=piece.piece_type)
            before.set_piece_at(source, chess.Piece(chess.PAWN, piece.color))
            if chess.square_file(source) == chess.square_file(target):
                before.remove_piece_at(target)
            if before.is_valid() and before.is_legal(move):
                return move
        return None

    def _marks(self, image):
        return self._highlighted_cells(image) if self.trust_highlights else None

    def _alternative(self, layout, marks, *, returning):
        """A plausible intervening diagram can lie outside our two-ply search."""
        if self._possible_rewind and self._earlier_layout(layout, (False, True)):
            if marks and not self._earlier_layout(layout, (False, True), marks):
                return True  # The same pieces arrived by a different move.
            if not returning:
                return False  # The rewind guard already blocks new moves.
            # A return to a repeated placement cannot establish which
            # occurrence, rights or clocks the recording now shows.
            current = self.board.board_fen()
            return any(p.board_fen() == current for p in self._prior_positions())
        for symbols in (layout, layout[::-1]):
            other = self._piece_board(symbols)
            if returning and (
                other.pawns != self.board.pawns or other.occupied.bit_count() != self.board.occupied.bit_count()
            ):
                # Captured material and advanced pawns cannot come back in a
                # forward game. A return here is a rewind or a transient frame.
                continue
            for turn in chess.COLORS:
                other.turn = turn
                if valid_diagram(other):
                    return True
        return False

    @classmethod
    def _castle_preview(cls, before, move, layout, side):
        """Match only the two castling pieces along an already legal castle."""
        if not before.is_castling(move):
            return False
        king = move.from_square
        direction = 1 if move.to_square > king else -1
        rook = king + (3 if direction > 0 else -4)
        # A renderer can lift either piece, move them in either order or
        # briefly put the king on the square it crosses. All other squares
        # must still have their original identities, including the opponent.
        moving = {
            before.piece_at(king).symbol(): range(king, move.to_square + direction, direction),
            before.piece_at(rook).symbol(): range(rook, king, -direction),
        }
        route = range(min(king, rook), max(king, rook) + 1)
        found = {}
        for i, symbol in enumerate(layout):
            square = cls._image_square(i, side)
            if square in route:
                if symbol is not None:
                    if symbol in found or square not in moving.get(symbol, ()):
                        return False
                    found[symbol] = square
            else:
                piece = before.piece_at(square)
                if symbol != (piece.symbol() if piece else None):
                    return False
        positions = tuple(found.get(symbol) for symbol in moving)
        return positions not in ((king, rook), (move.to_square, king + direction))

    @classmethod
    def _path_step(cls, path, layout):
        for step, position in enumerate(path):
            for side in (False, True):
                if cls._matches(position, layout, side):
                    return step, side, position
                if step and position.peek().promotion:
                    # The picker can briefly preview other promotion choices.
                    # Only the target piece may differ. Neither preview counts
                    # towards the two identical final readings.
                    square = position.peek().to_square
                    index = chess.square_mirror(square)
                    symbol = layout[63 - index if side else index]
                    if symbol and symbol in ('qrbn' if position.turn else 'QRBN'):
                        preview = position.copy(stack=False)
                        preview.set_piece_at(square, chess.Piece.from_symbol(symbol))
                        if cls._matches(preview, layout, side):
                            return step, side, preview
            if step + 1 < len(path):
                following = path[step + 1]
                for side in (False, True):
                    if cls._castle_preview(position, following.peek(), layout, side):
                        # During animation the old marks can still be on
                        # screen. Neither phase is a vote for the destination.
                        return step + 1, side, None
                # A dragged piece may be absent from its square. Treat only
                # that exact missing source as a preview of the proposed ply.
                lifted = position.copy(stack=False)
                lifted.remove_piece_at(path[step + 1].peek().from_square)
                for side in (False, True):
                    if cls._matches(lifted, layout, side):
                        return step, side, lifted
        return None

    def _expected_mark(self, board, move):
        # A promotion can resemble a move by the resulting piece. Only
        # the endpoints are evidence from the ink.
        expected = board.peek() if board.move_stack else self._initial_mark
        return expected is not None and (
            move.from_square == expected.from_square and move.to_square == expected.to_square
        )

    def _path_error(self, board, moves, symbols, orientation, marks):
        """One glimpse may veto a shortcut. It never confirms an extra move."""
        last = self._move_from_marks(marks, board, orientation)
        if last:
            if not self._expected_mark(board, last):
                return _MARK_CONFLICT
            if board is self.board and board.piece_type_at(last.to_square) == chess.PAWN:
                # A pawn cannot repeat the same push after a hidden cycle.
                # Returning rooks, kings and other pieces could repeat their
                # old marks while silently losing castling or draw rights.
                return None
        if self._conflict:
            return self._conflict
        if not self._pending_frames or self._pending_frames == [(symbols, marks)]:
            return None

        path = [self.board]
        if len(moves) == 2:
            middle = board.copy(stack=2)
            middle.pop()
            path.append(middle)
        if moves:
            path.append(board)

        reached = 0
        for layout, cells in self._pending_frames:
            match = self._path_step(path, layout)
            if match is None:
                if self._alternative(layout, cells, returning=not moves):
                    return _PATH_CONFLICT
                continue
            step, side, visible = match
            if step < reached:
                return _PATH_CONFLICT
            if visible is None:
                previous = path[step - 1]
                old = self._move_from_marks(cells, previous, side)
                if old and self._expected_mark(previous, old):
                    reached = step
                    continue
                visible = path[step]
            move = self._move_from_marks(cells, visible, side)
            if move and not self._expected_mark(path[step], move):
                return _MARK_CONFLICT
            reached = step
        return None

    def reject_continuity(self, reason):
        """Keep the verified game, but do not reuse it on placement alone."""
        self.interrupt()
        self._pending_frames.clear()
        self._conflict = reason

    def _confirm_evidence(self, image, reason):
        self.reject_continuity(reason)
        self._rejected_frame = image.copy()
        return Recognition(self.board.copy(), [], reason, needs_confirmation=True)

    def _adopt(self, board, image, turn, castling, en_passant, samples):
        standard = board.board_fen() == chess.STARTING_BOARD_FEN
        fresh = standard and (not self.require_metadata or self.fresh_game)
        unknown_rights = self.require_metadata and castling is None and not fresh
        last_move = self._move_from_marks(self._marks(image), board, self.black_bottom)
        if standard and last_move and castling is None:
            # Even at first sight, a trusted return is evidence of play.
            raise CastlingConfirmation()
        if castling is None:
            castling = 'KQkq' if fresh else '-'
        if not valid_castling(castling):
            raise InvalidCorrection(_BAD_RIGHTS)
        board.ep_square = None
        try:
            board.set_castling_fen(castling)
        except ValueError as exc:
            raise InvalidCorrection(_BAD_RIGHTS) from exc
        last_piece = board.piece_at(last_move.to_square) if last_move else None
        assumed = False
        if en_passant not in (None, '-'):
            if (not isinstance(en_passant, str) or len(en_passant) != 2
                    or en_passant[0] not in 'abcdefgh' or en_passant[1] not in '36'):
                raise InvalidCorrection('Enter an en passant target such as d6 or - for none.')
            required_turn = en_passant[1] == '6'
            if turn is not None and turn != required_turn:
                raise InvalidCorrection('The en passant target conflicts with the side to move.')
            turn = required_turn
            board.ep_square = chess.parse_square(en_passant)
        if turn is None:
            valid = []
            for color in (chess.WHITE, chess.BLACK):
                board.turn = color
                if board.is_valid():
                    valid.append(color)
            if len(valid) == 1:
                turn = valid[0]
            elif last_piece:
                turn = not last_piece.color
            else:
                turn = chess.WHITE
                assumed = not fresh
        board.turn = turn
        if last_piece:
            marked_ep = None
            if (last_piece.piece_type == chess.PAWN
                    and abs(last_move.from_square - last_move.to_square) == 16):
                marked_ep = (last_move.from_square + last_move.to_square) // 2
            # A king or rook back on its home square can pass diagram
            # validation. A trusted move onto that square rules out the
            # corresponding rights, even if the user supplied them.
            returned_king = (last_piece.piece_type == chess.KING
                             and board.has_castling_rights(last_piece.color))
            returned_rook = (last_piece.piece_type == chess.ROOK
                             and board.castling_rights & chess.BB_SQUARES[last_move.to_square])
            if (last_piece.color == turn or returned_king or returned_rook
                    or (en_passant is not None and board.ep_square != marked_ep)):
                raise LastMoveConflict('The correction conflicts with trusted last-move marks.')
            board.ep_square = marked_ep
        if not valid_diagram(board):
            if board.ep_square is not None:
                raise InvalidCorrection('This position cannot follow that double pawn move.')
            raise CalibrationError('Invalid position. Check the side to move and the image.')
        # Never infer mate, stalemate or a best line while a legal capture
        # depends on history missing from this single diagram.
        unknown_ep = en_passant is None and not last_piece and not assumed and not standard
        self.ep_options = possible_ep_targets(board) if unknown_ep else ()
        self.castling_options = ''
        if unknown_rights:
            # A home rook and king make the right possible, never certain.
            # A trusted return by either piece rules out the corresponding rights.
            possible = board.copy(stack=False)
            possible.castling_rights = chess.BB_CORNERS
            if last_piece and last_piece.piece_type == chess.KING:
                possible.castling_rights &= ~possible.occupied_co[last_piece.color]
            elif last_piece and last_piece.piece_type == chess.ROOK:
                possible.castling_rights &= ~chess.BB_SQUARES[last_move.to_square]
            self.castling_options = possible.castling_xfen().strip('-')
        self.opening_pending = standard and unknown_rights and not last_move
        self.turn_assumed = assumed
        partial = not fresh or bool(last_move) or board.fen() != chess.STARTING_FEN
        self._set_position(board, last_move, samples, partial=partial)
        return board.copy()

    def _set_position(self, board, last_move, samples, *, partial):
        self.board = board
        self._initial_mark = last_move
        self._conflict = None
        self._pending_frames = []
        self._interrupted = False
        self._possible_rewind = False
        self._confirmed_frame = self._rejected_frame = None
        self._verified_pieces = samples
        self.partial_state = partial
        self.last_observed = self.expected(board)
        self.last_position_matches = samples is not None
        self.missed = 0
        self.transition_cache.clear()
        self.streak = 0
        self.last_candidate = None

    def correction_key(self, image):
        """Identify the target of an interrupted reread, without accepting it."""
        symbols, _ = self._classify(self.features(image), image)
        return self.black_bottom, self.auto_orientation, symbols, self._marks(image)

    def matches_diagram(self, image):
        """Are pending user corrections still for these same visible pieces?"""
        try:
            symbols, _ = self._classify(self.features(image), image)
        except CalibrationError:
            return False
        sides = (False, True) if self.auto_orientation else (self.black_bottom,)
        return any(self._matches(self.board, symbols, side)
                   and not self._path_error(self.board, (), symbols, side, self._marks(image)) for side in sides)

    def check_reset_rights(self, board, castling):
        """Apply the same reset rule even when a different theme was recognized."""
        if castling is not None or board.board_fen() != chess.STARTING_BOARD_FEN:
            return
        if self.castling_options and self.board.board_fen() == chess.STARTING_BOARD_FEN:
            return  # Still unresolved. A partial answer must not restore any rights.
        # Allow a deliberate return to the recorded opening only if
        # its rights are still intact and no other position intervened.
        if (self.board.castling_rights != chess.BB_CORNERS or self._conflict
                or self.board.root().fen() != chess.STARTING_FEN):
            raise CastlingConfirmation()
        for layout, _ in self._pending_frames:
            if not any(self._matches(board, layout, side) for side in (False, True)):
                raise CastlingConfirmation()

    def resync(self, image, turn=None, castling=None, *, en_passant=None, orientation=None):
        """Rebuild from visible pieces and any available last-move evidence."""
        features = self.features(image)
        try:
            reading, samples = self._check_visible(image, features)
        except ObscuredFrame:
            self.interrupt()
            raise
        sides = (self.black_bottom, not self.black_bottom) if self.auto_orientation else (self.black_bottom,)
        direction = next((side for side in sides if self._matches(self.board, reading[0], side)), None)
        if direction is not None and not self._path_error(self.board, (), reading[0], direction, self._marks(image)):
            if (self.opening_pending and self.board.move_stack and castling is not None
                    and turn in (None, self.board.turn) and en_passant is None):
                # These observed plies are legal with every subset of the
                # starting rights. Commit the section only after confirmation.
                if not valid_castling(castling):
                    raise InvalidCorrection(_BAD_RIGHTS)
                root = self.board.root()
                root.set_castling_fen(castling)
                for move in self.board.move_stack:
                    root.push(move)
                self.black_bottom = direction
                self.castling_options = ''
                self.opening_pending = False
                self._set_position(root, None, samples, partial=True)
                return self.board.copy()
            if not self.turn_assumed and turn is None and castling is None and en_passant is None:
                # A view-only reread preserves the complete verified stack.
                self.set_orientation(direction, automatic=self.auto_orientation)
                self._verified_pieces = samples
                self._conflict = None
                self._pending_frames.clear()
                self.last_position_matches = True
                return self.board.copy()
            # An explicit correction starts a new section, but filling in
            # one field need not lose the others on this verified diagram.
            if self.require_metadata:
                if castling is None and not self.castling_options:
                    # An explicit reset of a played opening still needs the
                    # remaining rights. Completing a pending turn is different.
                    if not self.turn_assumed:
                        self.check_reset_rights(self.board, castling)
                    castling = self.board.castling_xfen()
                if not self.turn_assumed:
                    if turn is None:
                        turn = self.board.turn
                    if turn == self.board.turn and en_passant is None and not self.ep_options:
                        ep = self.board.ep_square
                        en_passant = chess.square_name(ep) if ep is not None else '-'
        if self.auto_orientation:
            candidate = BoardTracker(image, direction if direction is not None else orientation,
                                     turn=turn, castling=castling, templates=self.templates,
                                     en_passant=en_passant, trust_highlights=self.trust_highlights)
            board = candidate.board
        else:
            board, _ = self._placement(reading)
        self.check_reset_rights(board, castling)
        if self.auto_orientation:
            self.black_bottom = candidate.black_bottom
        return self._adopt(board, image, turn, castling, en_passant, samples)

    def _abandon_candidate(self):
        """Keep evidence of backward navigation even after one short-lived frame."""
        self._interrupted = True
        if self.last_candidate is not None and not self._possible_rewind:
            sides = (False, True) if self.auto_orientation else (self.black_bottom,)
            rotated = self.auto_orientation and self._matches(self.board, self.last_candidate, not self.black_bottom)
            self._possible_rewind = not rotated and self._earlier_layout(self.last_candidate, sides)
            if self._possible_rewind and self._could_advance(self.last_candidate, sides):
                # The first glimpse also fits a new continuation. It never
                # reached the two votes needed to establish a stable rewind.
                self._conflict = self._conflict or _PATH_CONFLICT
        self.last_candidate = None
        self.streak = 0

    def interrupt(self):
        self._abandon_candidate()
        self._confirmed_frame = self._rejected_frame = None
        self.missed = 0
        self.last_position_matches = False

    def set_orientation(self, black_bottom, *, automatic=False):
        """Rotate only the image mapping. Never reconstruct known chess state."""
        self.interrupt()
        self.black_bottom = black_bottom
        self.auto_orientation = automatic
        self.last_observed = self.expected(self.board)

    @classmethod
    def _matches(cls, board, symbols, orientation):
        for i, symbol in enumerate(symbols):
            piece = board.piece_at(cls._image_square(i, orientation))
            if (piece.symbol() if piece else None) != symbol:
                return False
        return True

    def _could_advance(self, symbols, orientations):
        """A past layout can also be the result of one move by each side."""
        for side in orientations:
            goal = self._piece_board(symbols if self.black_bottom == side else symbols[::-1])
            # A forward visit to an earlier placement cannot require a capture
            # or a pawn move. Each moving side vacates one square, or two for
            # castling. Check only moves between the changed squares.
            if self.board.pawns != goal.pawns or self.board.occupied.bit_count() != goal.occupied.bit_count():
                continue
            board = self.board.copy()
            for color in (board.turn, not board.turn):
                here, there = board.occupied_co[color], goal.occupied_co[color]
                left, entered = here & ~there, there & ~here
                if not left or not entered or game_outcome(board):
                    break
                castle = left.bit_count() == 2
                move = next((m for m in board.generate_legal_moves(from_mask=left)
                             if chess.BB_SQUARES[m.to_square] & entered and board.is_castling(m) == castle), None)
                if move is None:
                    break
                board.push(move)
                if self._matches(board, symbols, side):
                    return True
        return False

    def _prior_positions(self):
        # Replaying a recording may return the pieces to an earlier layout
        # without playing the reverse moves. Compare only visible pieces.
        # A capture or pawn move precludes a legal return across that ply.
        # Also check the last two plies for direct backward navigation.
        # Keep one more ply to check the oldest diagram's arrival move.
        limit = max(2, self.board.halfmove_clock)
        prior = self.board.copy(stack=limit + 1)
        for _ in range(min(limit, len(prior.move_stack))):
            prior.pop()
            yield prior

    def _earlier_layout(self, symbols, orientations, marks=None):
        for prior in self._prior_positions():
            for side in orientations:
                if self._matches(prior, symbols, side):
                    move = self._move_from_marks(marks, prior, side)
                    if not move or self._expected_mark(prior, move):
                        return True
        return False

    def _confirm_rewind(self, image):
        self._possible_rewind = True
        self._rejected_frame = image.copy()
        return Recognition(
            self.board.copy(), [],
            'Possible rewind. Return to the last verified position or read the board again.',
            needs_confirmation=True,
        )

    def observe(self, image: np.ndarray, *, preview=False) -> Recognition | None:
        """Return Recognition only when a *new* stable legal position is observed.

        Requires two consecutive matching captures; otherwise waits for animation
        to finish. Can catch up by two plies if screenshots skip both moves.
        A locator preview may veto a proposed sequence or interrupt the
        streak. It cannot confirm a move, restore visibility or certify a flip.
        """
        if self._confirmed_frame is not None and np.array_equal(image, self._confirmed_frame):
            if not preview:
                self._interrupted = self._possible_rewind = False
                self._conflict = None
                self._pending_frames.clear()
            return None
        if self._rejected_frame is not None and np.array_equal(image, self._rejected_frame):
            return None
        # A changed frame must pass recognition before repeats can use this shortcut.
        self._confirmed_frame = self._rejected_frame = None
        # Both frames must independently pass the piece, color and background
        # checks. A nearest-template guess from a bad frame is never a vote.
        try:
            features = self.features(image)
            (symbols, _), samples = self._check_visible(image, features)
        except CalibrationError:
            self.last_position_matches = False
            self._abandon_candidate()
            self.missed += 1
            if self.missed < 2:
                return None
            self._rejected_frame = image.copy()
            return Recognition(self.board.copy(), [], 'Image unclear. Waiting for the pieces to settle.')
        observed = tuple(s is not None for s in symbols)
        self.last_observed = observed

        if self.last_candidate is not None and symbols != self.last_candidate:
            self._abandon_candidate()
        matched_before = self.last_position_matches
        self.last_position_matches = self._matches(self.board, symbols, self.black_bottom)
        if self.last_position_matches:
            error = self._path_error(self.board, (), symbols, self.black_bottom, self._marks(image))
            if error:
                return self._confirm_evidence(image, error)
            if preview:
                self.last_position_matches = matched_before
                return None
            self._confirmed_frame = image.copy()
            self._verified_pieces = samples
            if matched_before:
                self._conflict = None
                self._interrupted = self._possible_rewind = False
                self._pending_frames.clear()
            self.streak = 0
            self.last_candidate = None
            self.missed = 0
            return None
        marks = self._marks(image)
        observation = symbols, marks
        if not self._pending_frames or self._pending_frames[-1] != observation:
            self._pending_frames.append(observation)
            # Bound memory even on a continuously changing, unverified source.
            if len(self._pending_frames) > 8:
                return self._confirm_evidence(image, _PATH_CONFLICT)
        if symbols != self.last_candidate:
            self.last_candidate = symbols
            self.streak = 0
            self.missed = 0
        if preview:
            return None
        self.streak += 1
        if self.streak < 2:
            return None
        # Rf8 during ...O-O (or Kd1 during O-O-O) can itself be legal.
        # Give competing layouts a short settling window. A standalone
        # move can settle after five ticks unless trusted marks disagree.
        castle_preview = False
        if self.board.castling_rights and not self.turn_assumed:
            sides = (self.black_bottom, not self.black_bottom) if self.auto_orientation else (self.black_bottom,)
            for castle in self.board.generate_castling_moves():
                for side in sides:
                    if not self._castle_preview(self.board, castle, symbols, side):
                        continue
                    castle_preview = True
                    if self.streak < 5:
                        return None
                    if marks:
                        cells = {self._image_square(i, side) for i in marks}
                        prior = self._move_from_marks(marks, self.board, side)
                        if (cells == {castle.from_square, castle.to_square}
                                or prior and self._expected_mark(self.board, prior)):
                            return None
        # Retry with fresh visual evidence while occupancy stays unchanged.
        # A failed animation frame must never permanently lock this position.
        if self.streak > 2 and self.streak % 3 != 2:
            return None
        # No king or rook can move on either side's first turn from the
        # opening layout. Those two plies do not depend on castling rights.
        waiting = self.castling_options and not (self.opening_pending and len(self.board.move_stack) < 2)
        if (self.ep_options or waiting) and not (
                self.auto_orientation and self._matches(self.board, symbols, not self.black_bottom)):
            self.interrupt()
            self._rejected_frame = image.copy()
            return Recognition(
                self.board.copy(), [],
                ('Confirm en passant on the previous position or read the new position again.'
                 if self.ep_options else 'Position changed. Check the recording and enter the correction again.'),
                needs_confirmation=True,
            )
        turns = [self.board.turn]
        if self.turn_assumed:
            turns.append(not self.board.turn)
        # After a flip the pieces remain upright but the mapping of image cells
        # to chess squares reverses. Compare both mappings before committing.
        original = self.black_bottom
        orientations = (original, not original) if self.auto_orientation else (original,)
        ranked = []
        try:
            for orientation in orientations:
                self.black_bottom = orientation
                if orientation != original and self._matches(self.board, symbols, orientation):
                    ranked.append((self.appearance_error(self.board, features), (), self.board, orientation))
                    continue
                for depth in (1, 2):
                    found = False
                    for turn in turns:
                        for moves, board in self._matching_transitions(observed, depth, turn):
                            if self._matches(board, symbols, orientation):
                                ranked.append((self.appearance_error(board, features), moves, board, orientation))
                                found = True
                    if found:
                        break
        finally:
            self.black_bottom = original
        if not ranked:
            if castle_preview:
                # Even a stalled king-only image is not a usable new
                # position for Re-detect. Wait for the rook to arrive.
                return None
            self._interrupted = True
            if self._possible_rewind or self._earlier_layout(symbols, orientations):
                return self._confirm_rewind(image)
            self.missed += 1
            if self.missed >= 2:
                self._rejected_frame = image.copy()
            return Recognition(self.board.copy(), [], 'Position mismatch. Check for animation or recognition errors.')
        # Compare piece identities as well as occupancy. In particular, captures
        # with the same source square can otherwise be indistinguishable.
        ranked.sort(key=lambda item: item[0])
        best = ranked[0]
        # Different legal sequences may end at exactly the same position, e.g.
        # when a promotion is captured before the next frame.
        if len(ranked) > 1 and ranked[1][0] - best[0] < .0015:
            self._interrupted = True
            self.missed += 1
            if self.missed >= 2:
                self._rejected_frame = image.copy()
            return Recognition(self.board.copy(), [], 'Image unclear. Waiting for the pieces to settle.')
        _, moves, candidate, orientation = best
        if self.opening_pending and len(candidate.move_stack) > 2:
            return self._confirm_evidence(image, _PATH_CONFLICT)
        error = self._path_error(candidate, moves, symbols, orientation, marks)
        if error:
            return self._confirm_evidence(image, error)
        # Preserve an uninterrupted repetition observed one ply at a time.
        # A skipped pair or an interruption removes that continuity evidence.
        if moves and (
            self._possible_rewind
            or (len(moves) == 2 or self._interrupted) and self._earlier_layout(symbols, (orientation,))
        ):
            if len(moves) == 1 and not self._possible_rewind:
                # A stable view can be the next move after a gap.
                return self._confirm_evidence(image, _PATH_CONFLICT)
            return self._confirm_rewind(image)
        self.board, self.black_bottom = candidate, orientation
        self._conflict = None
        self._pending_frames.clear()
        self._interrupted = self._possible_rewind = False
        self._confirmed_frame = image.copy()
        self._verified_pieces = samples
        self.last_position_matches = True
        self.streak = 0
        self.last_candidate = None
        self.missed = 0
        if not moves:
            return None
        self.turn_assumed = False
        self.transition_cache.clear()
        return Recognition(self.board.copy(), [m.uci() for m in moves], Message('Moves detected: {}.', len(moves)))

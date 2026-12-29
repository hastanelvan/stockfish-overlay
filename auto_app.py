"""Stockfish overlay for recognizing and following the visible chess position.

Designed for personal analysis and permitted engine-assisted practice.
Do not use as engine assistance in live competitive online chess.
"""
from __future__ import annotations

import ctypes
import sys
import time
from pathlib import Path

import chess
import numpy as np
from PySide6.QtCore import QRect, QSettings, QSignalBlocker, QStandardPaths, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import QDesktopServices, QImage
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app import Overlay, StrengthChooser
from board_locator import BoardLocator, DetectionWorker, configure_vision
from desktop import confirm_reference_side
from engine import Analyzer, EngineMonitor, EngineSession, last_capture
from game_history import GameHistory
from i18n import InterfaceLanguage, Message
from piece_templates import import_reference_image
from positions import game_outcome
from recognition import State, logical_board
from release_info import bundled_engine, selected_engine
from tracker import (
    BoardTracker,
    CalibrationError,
    CastlingConfirmation,
    LastMoveConflict,
    ObscuredFrame,
    OrientationError,
)

# At ten captures per second this allows ordinary scheduling jitter, but
# twenty missed ticks break the evidence for a continuous move sequence.
_CAPTURE_GAP = 2.0


def _exclude_from_capture(hwnd):
    """Keep this process's arrow window out of Windows screen grabs."""
    if QApplication.platformName() == 'offscreen':
        return True  # No native desktop or HWND.
    if sys.platform != 'win32' or sys.getwindowsversion().build < 19041:
        return False  # Earlier builds substitute a blank window.
    try:
        affinity = ctypes.WinDLL('user32').SetWindowDisplayAffinity
        affinity.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
        affinity.restype = ctypes.c_int
        return bool(affinity(hwnd, 0x11))  # WDA_EXCLUDEFROMCAPTURE
    except (AttributeError, OSError):
        return False


class AutoWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings('OverlayLab', 'StockfishOverlay')
        self.language = InterfaceLanguage(self.settings)
        self.language.bind(self.setWindowTitle, 'Stockfish Overlay — Automatic Training')
        self.setMinimumWidth(550)
        self.overlay = Overlay()
        self.excluded_hwnd = None
        self.picker = None
        self.detect_worker = None
        self.locator = BoardLocator()
        self.locator_generation = 0
        self.running = False
        self.resync_retry = False
        self.corrections_pending = False
        self.retry_target = None
        self.retry_answers = None
        self.correction_blocked = None
        self.opening_rights_pending = False
        self.board_visible = False
        self.region = None
        self.candidate_region = None
        self.candidate_count = 0
        self.last_detection = 0.
        self.last_tick = None
        self.detect_geometry = None
        self.accepted_display = None
        self.last_capture_ok = False
        self.tracker = None
        self.history = GameHistory()
        self.worker = None
        self.engine_session = EngineSession()
        self._engine_monitor = EngineMonitor(self.engine_session, self)
        self._engine_monitor.lost.connect(self._engine_lost)
        self.retiring_session = False
        self.retirement_error = None
        self.generation = 0
        self.last_analyzed_fen = None
        self.pending_analysis = False
        self.state = State.PAUSED
        self.revalidating = 0
        self.selected_display = QApplication.primaryScreen()
        self.busy_capture = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.setInterval(100)

        data_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
        self.profile_path = Path(data_dir) / 'OverlayLab' / 'StockfishOverlay' / 'piece-theme.npz'
        self.setMinimumWidth(580)
        self.resize(640, 870)
        self.setStyleSheet("""
            QMainWindow, QScrollArea, QWidget#canvas { background: #0e131c; color: #dbe4f0; }
            QWidget { font-family: 'Segoe UI'; font-size: 13px; color: #dbe4f0; }
            QLabel#title { font-size: 29px; font-weight: 700; color: #f4f8ff; }
            QLabel#eyebrow { color: #78dca7; font-size: 11px; font-weight: 700; }
            QLabel#muted { color: #8999af; }
            QFrame#card { background: #171f2c; border: 1px solid #28354a; border-radius: 14px; }
            QFrame#card QLabel { background: transparent; border: none; }
            QLabel#section { font-size: 15px; font-weight: 600; color: #f4f8ff; }
            QLineEdit, QComboBox, QDoubleSpinBox { background: #101824; border: 1px solid #34435b;
                border-radius: 7px; padding: 10px; selection-background-color: #286b50; }
            QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus { border-color: #78dca7; }
            QPushButton { background: #26344a; border: 1px solid #34435b; border-radius: 8px;
                padding: 11px 14px; font-weight: 600; }
            QPushButton:hover { background: #33465f; }
            QPushButton#primary { background: #78dca7; color: #10271d; border: none; }
            QPushButton#primary:hover { background: #98ebbf; }
            QPushButton:disabled { background: #1b2533; color: #56677e; border-color: #28354a; }
            QCheckBox { spacing: 9px; padding: 4px 0; }
            QCheckBox::indicator { width: 17px; height: 17px; border: 1px solid #53647d; border-radius: 4px; background: #101824; }
            QCheckBox::indicator:checked { background: #78dca7; border-color: #78dca7; }
            QGroupBox { border: 1px solid #28354a; border-radius: 10px; margin-top: 14px; padding-top: 16px; }
            QGroupBox::title { subcontrol-origin: margin; left: 14px; padding: 0 7px; }
            QScrollArea { border: none; }
            QScrollBar:vertical { background: #101824; width: 8px; }
            QScrollBar::handle:vertical { background: #34435b; border-radius: 4px; min-height: 24px; }
        """)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        w = QWidget()
        w.setObjectName('canvas')
        lay = QVBoxLayout(w)
        lay.setContentsMargins(26, 26, 26, 26)
        lay.setSpacing(18)

        def label(text, name='muted', wrap=True):
            item = self.language.widget(QLabel, text)
            item.setObjectName(name)
            item.setWordWrap(wrap)
            return item

        def card(title):
            frame = QFrame()
            frame.setObjectName('card')
            layout = QVBoxLayout(frame)
            layout.setContentsMargins(18, 18, 18, 18)
            layout.setSpacing(12)
            layout.addWidget(label(title, 'section'))
            lay.addWidget(frame)
            return layout

        header = QHBoxLayout()
        header.addWidget(label('STOCKFISH / ANALYSIS ASSISTANT', 'eyebrow'), 1)
        header.addWidget(self.language.toggle_button)
        lay.addLayout(header)
        lay.addWidget(label('Focus on the board.', 'title'))
        lay.addWidget(label('Automatic board tracking · Live analysis · Three suggested moves'))
        engine_card = card('01  Engine and tracking')
        # A settings value is only a suggestion for the file picker. Selecting
        # a practice source must never run a program named in mutable settings.
        self.bundled = bundled_engine()
        self.engine = QLineEdit(str(self.bundled.path) if self.bundled else '')
        self.language.bind(self.engine.setPlaceholderText, 'Choose the Stockfish executable…')
        self.browse = self.language.widget(QPushButton, 'Choose file')
        self.browse.clicked.connect(self.browse_engine)
        row = QHBoxLayout()
        row.addWidget(self.engine, 1)
        row.addWidget(self.browse)
        engine_card.addLayout(row)
        self.display_source = QComboBox()
        self.language.bind(self.display_source.setAccessibleName, 'Authorized practice display')
        self.refresh_displays()
        self.display_source.activated.connect(self.display_selected)
        QApplication.instance().screenAdded.connect(self.refresh_displays)
        QApplication.instance().screenRemoved.connect(self.refresh_displays)
        engine_card.addWidget(label('Choose a display only for offline or explicitly permitted practice.'))
        engine_card.addWidget(self.display_source)
        options = QFormLayout()
        self.strength = StrengthChooser(self.language)
        saved_elo = self.settings.value('elo', 0, type=int)
        if saved_elo and self.strength.findData(saved_elo) >= 0:
            self.strength.setCurrentIndex(self.strength.findData(saved_elo))
        self.strength.currentIndexChanged.connect(self.strength_changed)
        options.addRow(self.language.widget(QLabel, 'Engine strength'), self.strength)
        self.human_like = self.language.widget(QCheckBox, 'Human-like moves')
        self.language.bind(self.human_like.setToolTip, 'Favor development and castling when evaluations are close.')
        self.human_like.setChecked(self.settings.value('human_like', False, type=bool))
        self.human_like.toggled.connect(self.strength_changed)
        options.addRow(self.language.widget(QLabel, 'Playing style'), self.human_like)
        engine_card.addLayout(options)
        self.black_bottom = self.language.widget(QCheckBox, 'Black at the bottom')
        self.auto_orientation = self.language.widget(QCheckBox, 'Detect orientation automatically')
        self.auto_orientation.setChecked(True)
        self.auto_orientation.toggled.connect(self.auto_orientation_changed)
        self.black_bottom.toggled.connect(self.set_orientation)
        self.only_bottom = self.language.widget(QCheckBox, 'Show suggestions only on my turn')
        self.only_bottom.toggled.connect(self.sync_arrow_turn)
        engine_card.addWidget(self.auto_orientation)
        engine_card.addWidget(self.black_bottom)
        self.trust_highlights = self.language.widget(QCheckBox, 'Use this source’s last-move highlights for turn and en passant')
        self.language.bind(self.trust_highlights.setToolTip,
                           'Enable only for reliable last-move marks. Drawings or stale highlights can suggest the wrong turn.')
        engine_card.addWidget(self.trust_highlights)
        engine_card.addWidget(self.only_bottom)
        row = QHBoxLayout()
        row.addWidget(label('Analysis time per move'))
        self.seconds = QDoubleSpinBox()
        self.seconds.setRange(.1, 3.)
        self.seconds.setValue(.35)
        self.seconds.setSingleStep(.05)
        self.seconds.valueChanged.connect(self.search_changed)
        self.engine.textChanged.connect(self.search_changed)
        self.language.bind(self.seconds.setSuffix, ' s')
        row.addWidget(self.seconds)
        engine_card.addLayout(row)
        engine_card.addWidget(label('Keep the position you want to analyze visible. Tracking starts there.'))
        self.start_button = self.language.widget(QPushButton, 'Start automatic tracking')
        self.start_button.setObjectName('primary')
        self.start_button.clicked.connect(self.start_tracking)
        self.stop_button = self.language.widget(QPushButton, 'Stop')
        self.stop_button.clicked.connect(self.stop_tracking)
        self.stop_button.setEnabled(False)
        actions = QHBoxLayout()
        actions.addWidget(self.start_button, 1)
        actions.addWidget(self.stop_button)
        engine_card.addLayout(actions)

        live_card = card('02  Live status')
        legend = self.language.widget(QLabel, Message(
            '<span style="color:#78dca7">● {}</span> &nbsp; <span style="color:#f07883">● {}</span>',
            'Selected move', 'Second and third choices'))
        live_card.addWidget(legend)
        self.state_label = label(self.state.value)
        live_card.addWidget(self.state_label)
        self.turn_label = label('')
        live_card.addWidget(self.turn_label)
        self.status = self.language.widget(QLabel, 'Ready. Open a board and start automatic tracking.')
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(56)
        live_card.addWidget(self.status)
        self.capture_warning = label('Windows could not exclude arrows from capture. Suggestions are shown as text.')
        self.capture_warning.hide()
        live_card.addWidget(self.capture_warning)
        sides = QHBoxLayout()
        self.white_below = self.language.widget(QPushButton, 'White at the bottom')
        self.black_below = self.language.widget(QPushButton, 'Black at the bottom')
        for button, flipped in ((self.white_below, False), (self.black_below, True)):
            button.clicked.connect(lambda checked=False, side=flipped: self.choose_bottom(side))
            button.hide()
            sides.addWidget(button)
        live_card.addLayout(sides)
        self.retry_engine = self.language.widget(QPushButton, 'Retry engine')
        self.retry_engine.clicked.connect(self.retry_analysis)
        self.retry_engine.hide()
        live_card.addWidget(self.retry_engine)
        self.reference_needed = self.language.widget(QPushButton, 'Choose a piece theme image…')
        self.reference_needed.clicked.connect(self.choose_reference)
        self.reference_needed.hide()
        live_card.addWidget(self.reference_needed)
        history_header = QHBoxLayout()
        history_header.addWidget(label('Game history', 'section'), 1)
        open_folder = self.language.widget(QPushButton, 'Open history folder')
        open_folder.clicked.connect(self.open_history_folder)
        history_header.addWidget(open_folder)
        live_card.addLayout(history_header)
        self.move_history = QPlainTextEdit()
        self.move_history.setReadOnly(True)
        self.move_history.setMaximumHeight(120)
        self.move_history.setStyleSheet('background: #101824;')
        self.language.bind(self.move_history.setPlaceholderText, 'No confirmed moves yet.')
        live_card.addWidget(self.move_history)
        self.history_error = label('')
        self.history_error.hide()
        live_card.addWidget(self.history_error)
        live_card.addWidget(label('Arrows disappear when the board is hidden. If the image is unclear, tracking keeps the last confirmed position and retries.'))

        recovery = QGroupBox()
        self.recovery_panel = recovery
        self.language.bind(recovery.setTitle, 'Correct or reread the position')
        recovery.setCheckable(True)
        recovery.setChecked(False)
        recovery_layout = QVBoxLayout(recovery)
        body = QWidget()
        recovery_layout.addWidget(body)
        body_layout = QVBoxLayout(body)
        self.resync_turn = QComboBox()
        self.language.combo_item(self.resync_turn, 'Detect automatically', None)
        self.language.combo_item(self.resync_turn, 'White to move', True)
        self.language.combo_item(self.resync_turn, 'Black to move', False)
        self.castling = QLineEdit()
        self.language.bind(self.castling.setPlaceholderText, 'Auto / KQkq / -')
        self.en_passant = QLineEdit()
        self.language.bind(self.en_passant.setPlaceholderText, 'Auto / d6 / -')
        self.language.bind(self.en_passant.setAccessibleName, 'En passant target')
        self.language.bind(self.en_passant.setToolTip, 'Enter the square the pawn passed over, or - for none.')
        form = QFormLayout()
        form.addRow(self.language.widget(QLabel, 'Side to move'), self.resync_turn)
        form.addRow(self.language.widget(QLabel, 'Remaining castling rights'), self.castling)
        form.addRow(self.language.widget(QLabel, 'En passant target'), self.en_passant)
        body_layout.addLayout(form)
        self.resync_button = self.language.widget(QPushButton, 'Read again and resume')
        self.resync_button.clicked.connect(self.resync_position)
        body_layout.addWidget(self.resync_button)
        body_layout.addWidget(label('If the turn is unclear, select the side to move and read again. Enter castling rights if you know them.'))
        import_theme = self.language.widget(QPushButton, 'Choose a piece theme image…')
        import_theme.clicked.connect(self.choose_reference)
        body_layout.addWidget(import_theme)
        body_layout.addWidget(label('If pieces are not recognized, choose a separate image of this theme in the starting position. Your game can stay open.'))
        recovery.toggled.connect(body.setVisible)
        body.hide()
        lay.addWidget(recovery)
        lay.addStretch()
        scroll.setWidget(w)
        self.setCentralWidget(scroll)

    def set_state(self, state, *, needs_reference=False, needs_orientation=False):
        # Showing an already visible button preserves focus across repeated scans.
        self.reference_needed.setVisible(needs_reference)
        self.white_below.setVisible(needs_orientation)
        self.black_below.setVisible(needs_orientation)
        if self.state != state:
            self.state = state
            self.language.bind(self.state_label.setText, state.value)

    def refresh_displays(self):
        screens = QApplication.screens()
        if not any(screen is self.selected_display for screen in screens):
            if self.running:
                self.stop_tracking()
                self.language.bind(self.status.setText, 'Display disconnected. Choose a source again.')
            self.selected_display = None
        with QSignalBlocker(self.display_source):
            self.display_source.clear()
            for index, display in enumerate(screens):
                size = display.geometry().size()
                self.display_source.addItem(
                    f'{index+1} · {display.name()} · {size.width()} × {size.height()}', display)
            self.display_source.setCurrentIndex(
                next((i for i, s in enumerate(screens) if s is self.selected_display), -1))

    def display_selected(self, index):
        if not self.running:
            self.selected_display = self.display_source.itemData(index)
            if self.selected_display is not None and Path(self.engine.text().strip().strip('"')).is_file():
                self.start_tracking()

    def strength_changed(self):
        self.settings.setValue('elo', self.strength.currentData() or 0)
        self.settings.setValue('human_like', self.human_like.isChecked())
        self.search_changed()

    def search_changed(self):
        self.invalidate_analysis()
        self.request_analysis()

    def retry_analysis(self):
        if self.retiring_session and not self.retire_engine():
            return
        self.search_changed()

    def invalidate_analysis(self):
        if self.worker and self.worker.isRunning():
            self.worker.requestInterruption()
        self.retry_engine.setVisible(self.running and self.retirement_error is not None)
        self.generation += 1
        self.last_analyzed_fen = None
        self.pending_analysis = self.running and self.retirement_error is None
        self.overlay.set_move(None)
        self.overlay.hide()

    def update_position_labels(self):
        if self.tracker is None:
            self.language.bind(self.turn_label.setText, '')
            return
        board = self.tracker.board
        side = 'White' if board.turn else 'Black'
        hint = ' (assumed). Correct the turn below if needed.' if self.tracker.turn_assumed else ''
        label = Message('Side to move: {}{}', side, hint)
        if self.tracker.partial_state:
            label = Message('{} · Verify castling and en passant. Earlier moves and clocks are unknown.', label)
        elif not board.move_stack and board.board_fen() == chess.STARTING_BOARD_FEN:
            label = Message('{} · Starting layout. Verify the pieces and new game assumptions.', label)
        self.language.bind(self.turn_label.setText, label)
        if self.tracker.auto_orientation:
            with QSignalBlocker(self.black_bottom):
                self.black_bottom.setChecked(self.tracker.black_bottom)
            self.overlay.black_bottom = self.tracker.black_bottom

    @property
    def history_directory(self):
        return self.profile_path.parent / 'games'

    def open_history_folder(self):
        try:
            self.history_directory.mkdir(parents=True, exist_ok=True)
            opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.history_directory)))
        except OSError:
            opened = False
        if not opened:
            QMessageBox.warning(self, self.language.text('Game history'),
                                self.language.text('Could not open the history folder.'))

    def save_history(self):
        try:
            self.history.save()
        except OSError as error:
            self.language.bind(self.history_error.setText, Message('Could not save game history: {}', error))
            self.history_error.show()
            return False
        self.history_error.hide()
        return True

    def finish_history(self):
        if self.save_history():
            return True
        # Keep the in-memory game available for copying if the disk is unavailable.
        answer = QMessageBox.question(self, self.language.text('Game history'),
                                      self.language.text('Discard the unsaved moves?'),
                                      QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                                      QMessageBox.StandardButton.Cancel)
        return answer == QMessageBox.StandardButton.Discard

    def record_moves(self, move_count):
        self.history.record(self.tracker.board, move_count, self.history_directory)
        bar = self.move_history.verticalScrollBar()
        position = bar.value()
        at_end = position == bar.maximum()
        self.move_history.setPlainText(self.history.text)
        bar.setValue(bar.maximum() if at_end else position)
        self.save_history()

    def clear_corrections(self):
        self.resync_turn.setCurrentIndex(0)
        self.castling.clear()
        self.en_passant.clear()
        self.corrections_pending = False
        self.retry_target = None
        self.retry_answers = None

    def correction_values(self):
        return (self.resync_turn.currentData(), self.castling.text().strip() or None,
                self.en_passant.text().strip().lower() or None)

    def discard_initial_answers(self):
        # An unsuccessful first capture has no established diagram identity.
        # Do not consume preselected values or later edits on another board.
        self.clear_corrections()
        self.retry_answers = self.correction_values()

    def remember_retry(self, image=None):
        """Bind an unanswered correction to one diagram. Never retain the capture."""
        if self.tracker is None:
            if self.board_visible:
                self.discard_initial_answers()
            return
        if self.corrections_pending or self.retry_target is not None:
            return
        if image is not None:
            try:
                # Only a veto. A match must still pass the full obstruction
                # checks before any correction can change the position.
                self.retry_target = self.tracker.correction_key(image)
                return
            except CalibrationError:
                pass
        # During a capture gap only the last verified layout can be checked.
        self.corrections_pending = True

    def block_correction(self, message):
        self.history.end_section()
        if self.tracker:
            # A blank manual read after a conflict cannot prove that a
            # visually identical position kept its turn, rights or stack.
            self.tracker.reject_continuity(message)
        else:
            # On first acquisition there is no tracker to remember the
            # conflict. A faded highlight cannot establish a new game.
            self.opening_rights_pending = True
        self.clear_corrections()
        self.resync_retry = False
        self.correction_blocked = message
        self.recovery_panel.setChecked(True)
        self.last_capture_ok = False
        self.invalidate_analysis()
        self.show_correction_conflict()

    def read_position(self, image, *, automatic=False):
        if automatic and self.retry_answers is not None and self.correction_values() != self.retry_answers:
            self.block_correction('Settings changed during a retry. Check the position and enter the correction again.')
            return
        try:
            self._read_position(image)
        except CastlingConfirmation as exc:
            self.block_correction(str(exc))
        except LastMoveConflict:
            # Retrying against a later unmarked frame could silently accept
            # the very correction that the trusted source just ruled out.
            self.block_correction(
                'The correction conflicts with trusted last-move marks. Check the recording and read again.')
        finally:
            if self.tracker is None:
                self.discard_initial_answers()

    def show_correction_conflict(self):
        self.set_state(State.CONFIRM)
        self.language.bind(self.status.setText, self.correction_blocked)

    def _check_correction_target(self, image):
        """A changed diagram cancels an outstanding retry, even between attempts."""
        changed = False
        if self.retry_target is not None:
            changed = self.tracker is None or self.tracker.correction_key(image) != self.retry_target
        elif self.corrections_pending:
            changed = self.tracker is None or not self.tracker.matches_diagram(image)
        if changed and self.resync_retry:
            self.block_correction('Position changed. Check the recording and enter the correction again.')
            return False
        if changed:
            self.clear_corrections()
        return True

    def _read_position(self, image):
        if not self._check_correction_target(image):
            return
        turn, rights, ep = self.correction_values()
        tracker = self.tracker
        previous = tracker.board if tracker is not None else None
        if tracker is not None:
            try:
                tracker.resync(image, turn, rights, en_passant=ep)
            except (CastlingConfirmation, LastMoveConflict, ObscuredFrame):
                raise
            except CalibrationError:
                # The user may have switched to a different piece set.
                # Never reinterpret answers bound to the previous set.
                if self.retry_target is not None:
                    raise
                tracker = None
        if tracker is None:
            orientation = None if self.auto_orientation.isChecked() else self.black_bottom.isChecked()
            candidate = BoardTracker(image, black_bottom=orientation, turn=turn, castling=rights, en_passant=ep,
                                     profile_path=self.profile_path, remember_theme=False,
                                     trust_highlights=self.trust_highlights.isChecked())
            if candidate.learned_start:
                # Symmetric exchanges can have exactly the opening occupancy.
                # Never let these guesses replace a game or calibrate a later read.
                if self.tracker is not None:
                    self.tracker.interrupt()
                    self.resync_retry = True
                self.last_capture_ok = False
                if self.reference_needed.isHidden():
                    self.invalidate_analysis()
                self.set_state(State.CONFIRM, needs_reference=True)
                self.language.bind(self.turn_label.setText, '')
                self.language.bind(self.status.setText,
                                   'Unknown pieces. Choose a separate image of this set in the standard starting position.')
                return
            if self.tracker is not None:
                self.tracker.check_reset_rights(candidate.board, rights)
            elif (self.opening_rights_pending and rights is None
                  and candidate.board.board_fen() == chess.STARTING_BOARD_FEN):
                raise CastlingConfirmation()
            self.tracker = candidate
            self.opening_rights_pending = False
        self.retry_target = None
        self.retry_answers = None
        if self.resync_retry and self.tracker.board is previous and (turn, rights, ep) == (None, None, None):
            # Only a view change retains the tracker board and its verified stack.
            self.history.resume(previous)
        elif self.resync_retry or not self.history.matches_position(self.tracker.board):
            # Even a section with no moves can interrupt the preceding game.
            self.history.end_section()
        if self.tracker.turn_assumed or self.tracker.ep_options:
            # Even an automatic question with empty fields can receive
            # an answer after the recording has moved on.
            self.corrections_pending = True
            if previous is None:
                self.recovery_panel.setChecked(True)
        else:
            self.clear_corrections()
        self.resync_retry = False
        self.set_state(State.VALIDATING)
        self.invalidate_analysis()
        self.last_capture_ok = False
        self.update_position_labels()
        self.language.bind(self.status.setText, 'Position read. Tracking continues.')

    def resync_position(self):
        if self.running:
            self.correction_blocked = None
            self.resync_retry = True
            # Snapshot even blank answers before capture. Automatic retries
            # cannot submit later edits, including after a missing frame.
            self.retry_answers = self.correction_values()
            # A failed capture or invalid answer has not reset the game.
            # Decide continuity only when a read succeeds or is vetoed.
            self.history.pause()
            if self.expire_capture_gap():
                self.remember_retry()
                return
            self.last_capture_ok = False
            if self.board_visible:
                self.set_state(State.VALIDATING)
            self.invalidate_analysis()
        if not self.running or not self.board_visible:
            if self.running:
                self.remember_retry()
            self.language.bind(self.status.setText, 'The selected settings will be used when the board is found.')
            return
        self.try_reread()

    def try_reread(self, validated_frame=None, *, check_only=False):
        """Use the frame that passed the current visibility check, including on automatic retry."""
        automatic = validated_frame is not None
        try:
            if validated_frame is None:
                image = self._screenshot()
                if self.expire_capture_gap():
                    return
                if BoardLocator.confidence(image) < .88:
                    raise CalibrationError('Waiting for the board to become visible.')
                validated_frame = image
            if check_only:
                self._check_correction_target(validated_frame)
            else:
                self.read_position(validated_frame, automatic=automatic)
        except (CalibrationError, ValueError) as exc:
            self.language.bind(self.status.setText, Message('Waiting to read again: {}', exc))
        finally:
            if self.resync_retry:
                self.remember_retry(validated_frame)

    def browse_engine(self):
        saved = self.settings.value('engine', '')
        initial = ''
        if isinstance(saved, str) and '\0' not in saved:
            previous = Path(saved)
            if previous.is_absolute() and not previous.drive.startswith('\\') and previous.suffix.lower() == '.exe':
                initial = str(previous)
        path, _ = QFileDialog.getOpenFileName(self, self.language.text('Select a trusted Stockfish executable'),
                                              initial, self.language.text('Windows executables (*.exe)'))
        if path:
            self.engine.setText(path)
            self.settings.setValue('engine', path)

    def choose_reference(self):
        path, _ = QFileDialog.getOpenFileName(self, self.language.text('Choose a standard starting position'), '',
                                              self.language.text('Images (*.png *.jpg *.jpeg *.bmp *.webp *.gif)'))
        if not path:
            return
        try:
            # The reference may face either direction independently of the practice board.
            bank = import_reference_image(path, None, self.profile_path,
                                          choose_side=lambda image: confirm_reference_side(self, image))
            if bank is None:
                return
        except CalibrationError as exc:
            self.language.bind(self.status.setText, exc)
            return
        if self.tracker:
            self.tracker.change_templates(bank)
            self.revalidating = 2
        self.reference_needed.hide()
        if self.running:
            self.set_state(State.VALIDATING)
        self.update_position_labels()
        self.last_capture_ok = False
        self.invalidate_analysis()
        self.language.bind(self.status.setText, 'Piece theme saved. Ready to read this theme on screen.')

    def choose_bottom(self, is_flipped):
        # Lock only the view. The next detection must read a fresh crop.
        with QSignalBlocker(self.black_bottom):
            self.black_bottom.setChecked(is_flipped)
        self.set_orientation(is_flipped)

    def set_orientation(self, is_flipped):
        with QSignalBlocker(self.auto_orientation):
            self.auto_orientation.setChecked(False)
        self.orientation_changed(is_flipped)

    def auto_orientation_changed(self):
        self.orientation_changed(self.black_bottom.isChecked())

    def orientation_changed(self, is_flipped):
        self.overlay.black_bottom = is_flipped
        self.overlay.update()
        if self.running:
            if self.tracker:
                self.tracker.set_orientation(is_flipped, automatic=self.auto_orientation.isChecked())
            self.update_position_labels()
            self.last_capture_ok = False
            self.revalidating = 2
            self.set_state(State.VALIDATING)
            self.invalidate_analysis()
            self.language.bind(self.status.setText, 'Reading the new board orientation.')

    @staticmethod
    def _rgb(pix):
        if pix.isNull():
            raise CalibrationError('Could not capture the screen.')
        image = pix.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
        data = np.frombuffer(image.bits(), dtype=np.uint8).reshape(image.height(), image.bytesPerLine())
        return data[:, :image.width()*4].reshape(image.height(), image.width(), 4)[:, :, :3].copy()

    def _show_arrows(self):
        if self.overlay.moves and self.capture_warning.isHidden() and not self.overlay.isVisible():
            self.overlay.show()

    def _capture(self, whole=False):
        screen = self.selected_display
        if screen is None or not any(screen is d for d in QApplication.screens()):
            raise CalibrationError('Display disconnected. Choose a source again.')
        if self.overlay.isVisible():
            # Apply once per realized native window, including after recreation.
            hwnd = int(self.overlay.winId())
            if hwnd != self.excluded_hwnd:
                if _exclude_from_capture(hwnd):
                    self.excluded_hwnd = hwnd
                else:
                    # Never feed arrows into recognition or blink on every grab.
                    self.overlay.hide()
                    self.capture_warning.show()
        if whole:
            pix = screen.grabWindow(0)
        else:
            area = self.overlay.board_area
            if area is None:
                raise CalibrationError('Searching for the board.')
            geometry = screen.geometry()
            if (self.accepted_display != (geometry, screen.devicePixelRatio())
                    or not geometry.contains(area)):
                raise CalibrationError('Recovering board…')
            origin = geometry.topLeft()
            pix = screen.grabWindow(0, area.left()-origin.x(), area.top()-origin.y(), area.width(), area.height())
        pixels = self._rgb(pix)
        if self.expire_capture_gap():
            raise CalibrationError('Recovering board…')
        return pixels

    def begin_detection(self):
        if self.detect_worker is not None:
            return
        self.last_detection = time.monotonic()
        try:
            image = self._capture(whole=True)
        except CalibrationError as error:
            self.detection_failed(error, self.locator_generation)
            return
        if self.expire_capture_gap():
            return
        geometry = QRect(self.selected_display.geometry())
        self.detect_geometry = (geometry, image.shape[1], image.shape[0], self.selected_display.devicePixelRatio())
        worker = DetectionWorker(image, self.region, self.locator_generation, self, locator=self.locator)
        self.detect_worker = worker
        worker.found.connect(self.detection_done)
        worker.failed.connect(self.detection_failed)
        worker.finished.connect(self.detection_finished)
        worker.start()

    def detection_failed(self, error, generation):
        if generation == self.locator_generation and not self.expire_capture_gap():
            self.suspend_tracking()
            if error == 'Multiple possible boards. Select one board.':
                self.set_state(State.AMBIGUOUS)
            self.language.bind(self.status.setText, Message('Board detection error: {}', error))

    def expire_capture_gap(self):
        """Queued results can arrive before the next timer tick after a long pause."""
        if not self.running or self.last_tick is None or time.monotonic() - self.last_tick < _CAPTURE_GAP:
            return False
        self.last_tick = None
        self.last_detection = 0.
        self.locator_generation += 1
        self.locator = BoardLocator()
        self.suspend_tracking()
        return True

    def suspend_tracking(self):
        """Keep the verified chess state, discard transient visual and engine evidence."""
        if self.tracker is None and self.board_visible:
            self.discard_initial_answers()
        self.board_visible = self.last_capture_ok = False
        self.accepted_display = None
        self.revalidating = 2
        self.set_state(State.UNAVAILABLE)
        self.language.bind(self.status.setText, State.UNAVAILABLE.value)
        self.candidate_region = None
        self.candidate_count = 0
        self.invalidate_analysis()
        if self.tracker:
            self.tracker.interrupt()

    @Slot()
    def detection_finished(self):
        worker = self.detect_worker
        if worker is None or self.sender() is not worker:
            return
        self.detect_worker = None
        # The worker belongs to this thread. Schedule its deletion here to
        # avoid retaining a separate PySide native-slot binding on every scan.
        worker.deleteLater()

    def detection_done(self, region, generation):
        if generation != self.locator_generation or not self.running or self.expire_capture_gap():
            return
        if region is None:
            self.suspend_tracking()
            self.language.bind(self.status.setText, 'Board hidden. Waiting for it to reappear.')
            return
        old = self.candidate_region
        same = old is not None and max(abs(old.x-region.x), abs(old.y-region.y), abs(old.size-region.size)) <= 4
        self.candidate_count = self.candidate_count + 1 if same else 1
        self.candidate_region = region
        if self.candidate_count < 2:
            self.board_visible = False
            self.last_capture_ok = False
            self.invalidate_analysis()
            if self.tracker:
                self.tracker.interrupt()
            self.revalidating = 2
            self.set_state(State.RECOVERING if self.tracker else State.VALIDATING)
            self.language.bind(self.status.setText, 'Validating board…')
            return
        geometry, width, height, ratio = self.detect_geometry
        if (self.selected_display is None or geometry != self.selected_display.geometry()
                or ratio != self.selected_display.devicePixelRatio()):
            self.suspend_tracking()
            self.language.bind(self.status.setText, 'Recovering board…')
            return
        try:
            rect = logical_board(geometry, width, height, region)
        except CalibrationError as exc:
            self.suspend_tracking()
            self.language.bind(self.status.setText, exc)
            return
        moved = self.overlay.board_area != rect
        if moved:
            self.last_capture_ok = False
            self.revalidating = 2
            if self.tracker:
                self.tracker.interrupt()
            self.set_state(State.RECOVERING)
            self.invalidate_analysis()
        self.region = region
        self.accepted_display = (QRect(geometry), ratio)
        if moved:
            self.overlay.setGeometry(rect)
            self.overlay.set_board(rect)
        self.board_visible = True
        try:
            image = self._screenshot()
            if self.expire_capture_gap():
                return
            if BoardLocator.confidence(image) < .88:
                self.suspend_tracking()
                return
            if self.correction_blocked:
                self.show_correction_conflict()
            elif self.tracker is None:
                self.read_position(image, automatic=True)
            else:
                if moved:
                    self.language.bind(self.status.setText, 'Board found at its new location. Tracking continues.')
                self._track_crop(image, preview=True)
        except OrientationError as exc:
            # Two legal mappings of a visible board do not invalidate its
            # region. Resetting detection here obscures the prompt every scan.
            if self.tracker is not None:
                self.suspend_tracking()
            self.set_state(State.CONFIRM, needs_orientation=self.tracker is None)
            self.language.bind(self.status.setText, exc)
        except (CalibrationError, ValueError) as exc:
            self.suspend_tracking()
            self.language.bind(self.status.setText, Message('Reading position: {} If the piece theme differs, choose a reference image below.', exc))

    def _screenshot(self):
        return self._capture()

    def start_tracking(self):
        if self.selected_display is None:
            self.language.bind(self.status.setText, 'Display disconnected. Choose a source again.')
            return
        if not Path(self.engine.text().strip().strip('"')).is_file():
            QMessageBox.warning(self, self.language.text('Stockfish not found'), self.language.text('Select the Stockfish executable first.'))
            return
        if not self.finish_history():
            return
        if not self.stop_tracking():
            return
        self.history = GameHistory()
        self.move_history.clear()
        self.history_error.hide()
        self.running = True
        self.last_tick = time.monotonic()
        self.last_detection = 0.
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.engine.setEnabled(False)
        self.browse.setEnabled(False)
        self.display_source.setEnabled(False)
        self.trust_highlights.setEnabled(False)
        self.set_state(State.SEARCHING)
        self.language.bind(self.status.setText, 'Searching the screen for a board.')
        self.timer.start()
        self.begin_detection()

    def stop_tracking(self):
        self._pause_tracking()
        return self.retire_engine()

    def _pause_tracking(self):
        """Stop accepting work even when shutdown needs another attempt."""
        self.timer.stop()
        if self.running or self.corrections_pending or self.resync_retry:
            self.clear_corrections()
        self.locator = BoardLocator()
        self.locator_generation += 1
        self.running = False
        self.last_tick = None
        self.invalidate_analysis()
        self.last_capture_ok = False
        self.resync_retry = False
        self.correction_blocked = None
        self.opening_rights_pending = False
        self.board_visible = False
        self.accepted_display = None
        self.region = None
        self.candidate_region = None
        self.candidate_count = 0
        self.tracker = None
        self.update_position_labels()
        self.overlay.hide()
        self.overlay.set_move(None)
        self.capture_warning.hide()
        self.excluded_hwnd = None
        self.engine.setEnabled(True)
        self.browse.setEnabled(True)
        self.display_source.setEnabled(True)
        self.trust_highlights.setEnabled(True)
        self.start_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.pending_analysis = False
        self.last_analyzed_fen = None
        self.set_state(State.PAUSED)
        self.language.bind(self.status.setText, 'Analysis paused.')

    def retire_engine(self):
        """A rapid restart must still release the stopped session after the worker exits."""
        self.retiring_session = True
        if self.worker is not None and self.worker.isRunning():
            return True
        try:
            self.engine_session.close()
        except (OSError, RuntimeError, TimeoutError) as error:
            self.retirement_error = Message('Engine shutdown error: {}', error)
            self.pending_analysis = False
            self.language.bind(self.status.setText, self.retirement_error)
            self.retry_engine.setVisible(self.running)
            return False
        self.retiring_session = False
        self.retirement_error = None
        return True

    def current_player_is_bottom(self):
        if not self.tracker:
            return False
        bottom_color = not self.black_bottom.isChecked()  # bool True=white
        return self.tracker.board.turn == bottom_color

    def sync_arrow_turn(self):
        if self.tracker:
            self.invalidate_analysis()
            self.request_analysis()

    def tick(self):
        if self.busy_capture or not self.running:
            return
        self.expire_capture_gap()
        self.last_tick = time.monotonic()
        self.busy_capture = True
        try:
            if time.monotonic() - self.last_detection >= .65:
                self.begin_detection()
            if self.correction_blocked or self.tracker is None or not self.board_visible:
                return
            image = self._screenshot()
            if self.expire_capture_gap():
                return
            if BoardLocator.confidence(image) < .88:
                self.suspend_tracking()
                self.language.bind(self.status.setText, 'The board moved or closed. Searching again.')
                return
            self._track_crop(image)
        except (ValueError, CalibrationError) as exc:
            self.suspend_tracking()
            self.language.bind(self.status.setText, Message('Image error: {}', exc))
        finally:
            self.busy_capture = False

    def _track_crop(self, image, *, preview=False):
        """Process each fresh board crop once. Only timer ticks confirm a position."""
        if self.resync_retry:
            now = time.monotonic()
            if preview or now - getattr(self, 'last_resync_attempt', 0) < .5:
                # Throttle applying an answer, never checking its identity.
                self.try_reread(image, check_only=True)
            else:
                self.last_resync_attempt = now
                self.try_reread(image)
            return
        previous_orientation = self.tracker.black_bottom
        if preview:
            seen = self.tracker.observe(image, preview=True)
            if self.expire_capture_gap() or self.tracker.last_position_matches:
                return
        else:
            seen = self.tracker.observe(image)
        if self.tracker.black_bottom != previous_orientation:
            # Tracker confirmed the rotated mapping on two frames.
            self.revalidating = 0
            self.update_position_labels()
            self.invalidate_analysis()
        was_ok = self.last_capture_ok
        self.last_capture_ok = self.tracker.last_position_matches
        if not self.last_capture_ok:
            # Restart the count even when a second obstruction follows
            # one clear frame. A confirmed new move below has two votes.
            self.revalidating = 2
        if was_ok and not self.last_capture_ok:
            self.set_state(State.VALIDATING)
            self.invalidate_analysis()
            self.language.bind(self.status.setText, 'Validating board…')
        if seen is not None:
            if seen.moves:
                if self.corrections_pending:
                    self.clear_corrections()
                self.revalidating = 0
                self.record_moves(len(seen.moves))
                self.invalidate_analysis()
                self.update_position_labels()
                status = self.retirement_error or Message(
                    'Move detected: {}. Preparing the top three suggestions.', ', '.join(seen.moves))
                self.language.bind(self.status.setText, status)
            elif seen.needs_confirmation:
                self.set_state(State.CONFIRM)
                self.language.bind(self.status.setText, seen.message)
            elif self.tracker.missed >= 2:
                # A valid-looking placement is not proof that a new game
                # started. A notification can erase a piece just as easily.
                self.set_state(State.CONFIRM)
                self.language.bind(self.status.setText, 'Position changed or obscured. Clear the board or confirm a new position.')
            else:
                self.set_state(State.AMBIGUOUS)
                self.overlay.hide()
                self.language.bind(self.status.setText, seen.message)
        # Both votes may have been captured before a long delay during
        # recognition or persistence. Keep such a move with its history,
        # but never display its position until the source is fresh again.
        if self.expire_capture_gap():
            return
        if self.last_capture_ok:
            self.revalidating = max(0, self.revalidating - 1)
            if self.revalidating:
                self.last_capture_ok = False
                return
            uncertain = self.tracker.turn_assumed or self.tracker.ep_options
            self.set_state(State.CONFIRM if uncertain else State.READY)
            if not was_ok and self.retirement_error is not None:
                self.language.bind(self.status.setText, self.retirement_error)
        if self.pending_analysis and self.last_capture_ok:
            self.request_analysis()
        elif self.last_capture_ok and self.overlay.moves and self.last_analyzed_fen == self.tracker.board.fen():
            if not self.only_bottom.isChecked() or self.current_player_is_bottom():
                self._show_arrows()

    def request_analysis(self):
        if self.expire_capture_gap():
            return
        if self.running and self.retirement_error is not None:
            self.language.bind(self.status.setText, self.retirement_error)
            return
        if (self.retiring_session or not self.running or not self.tracker or not self.pending_analysis
                or not self.board_visible or not self.last_capture_ok):
            return
        if self.worker is not None and self.worker.isRunning():
            return
        board = self.tracker.board
        if self.tracker.turn_assumed:
            self.set_state(State.CONFIRM)
            self.pending_analysis = False
            self.language.bind(self.status.setText, 'Confirm the side to move or wait for a legal move.')
            return
        if self.tracker.ep_options:
            self.set_state(State.CONFIRM)
            self.pending_analysis = False
            self.overlay.hide()
            self.language.bind(self.status.setText, Message(
                'En passant may be legal. Enter a target ({}) or - for none, then read again.',
                ', '.join(self.tracker.ep_options)))
            return
        if game_outcome(board):
            self.pending_analysis = False
            self.language.bind(self.status.setText, 'Game over.')
            self.overlay.hide()
            return
        if self.only_bottom.isChecked() and not self.current_player_is_bottom():
            self.pending_analysis = False
            self.overlay.hide()
            self.language.bind(self.status.setText, 'Analysis paused.')
            return
        fen = board.fen()
        if fen == self.last_analyzed_fen:
            self.pending_analysis = False
            return
        self.worker = Analyzer(board, selected_engine(self.engine.text().strip().strip('"')), self.seconds.value(),
                               self.engine_session, multipv=3, elo=self.strength.currentData(),
                               human_like=self.human_like.isChecked(),
                               last_move=last_capture(board))
        self.worker.generation = self.generation
        self.worker.variations.connect(self.variations_ready)
        self.worker.failure.connect(self.engine_failed)
        self.worker.finished.connect(self.worker_finished)
        self.pending_analysis = False
        self.language.bind(self.status.setText, 'Stockfish is analyzing…')
        self.worker.start()

    def current_worker(self):
        return (self.sender() is self.worker and self.worker is not None
                and self.worker.generation == self.generation and self.running and not self.expire_capture_gap())

    def variations_ready(self, results):
        if self.current_worker():
            self.analysis_done(self.worker.position.fen(), results)

    def engine_failed(self, error):
        if self.current_worker():
            self._show_engine_error(error)

    def _engine_lost(self):
        if (
            self.running
            and not self.retiring_session
            and self.last_analyzed_fen is not None
            and not self.expire_capture_gap()
        ):
            self._show_engine_error('The engine closed unexpectedly.')

    def _show_engine_error(self, error):
        self.invalidate_analysis()
        self.pending_analysis = False
        self.retry_engine.show()
        self.language.bind(self.status.setText, Message('Engine error: {}', error))

    def analysis_done(self, analyzed_fen, results):
        if (not self.running or not self.board_visible or not self.last_capture_ok
                or not self.tracker or self.tracker.board.fen() != analyzed_fen):
            return  # Stale engine result from an earlier position.
        if self._engine_monitor.has_exited():
            self._show_engine_error('The engine closed unexpectedly.')
            return
        self.last_analyzed_fen = analyzed_fen
        if self.only_bottom.isChecked() and not self.current_player_is_bottom():
            self.overlay.hide()
            return
        self.overlay.set_moves([r['uci'] for r in results])
        if self.board_visible and self.last_capture_ok:
            self._show_arrows()
        lines = [Message('{}. {} ({})', i, r['san'], r['score']) for i, r in enumerate(results, 1)]
        suggestions = Message(' | '.join('{}' for _ in lines), *lines)
        strength = self.worker.effective_strength_text
        self.language.bind(self.status.setText, Message('{} · {}', strength, suggestions) if strength else suggestions)

    def worker_finished(self):
        if self.sender() is not self.worker:
            return
        if (self.retiring_session or not self.running) and not self.retire_engine():
            return
        if self.running and self.tracker and self.pending_analysis:
            QTimer.singleShot(0, self.request_analysis)

    def closeEvent(self, event):
        if not self.finish_history():
            event.ignore()
            return
        self._pause_tracking()
        self.overlay.close()
        if self.picker:
            self.picker.close()
        if self.worker and self.worker.isRunning():
            self.worker.wait(1800)
        if self.worker and self.worker.isRunning():
            event.ignore()
            self.language.bind(self.status.setText, 'The engine is shutting down. Try closing again in a few seconds.')
            return
        if self.detect_worker and self.detect_worker.isRunning() and not self.detect_worker.wait(1000):
            event.ignore()
            self.language.bind(self.status.setText, 'Board detection is finishing. Try closing again in a few seconds.')
            return
        if not self.retire_engine():
            event.ignore()
            return
        selected = self.engine.text().strip().strip('"')
        if selected and (not self.bundled or Path(selected) != self.bundled.path):
            self.settings.setValue('engine', selected)
        super().closeEvent(event)


def main():
    configure_vision()
    app = QApplication(sys.argv)
    window = AutoWindow()
    window.show()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())

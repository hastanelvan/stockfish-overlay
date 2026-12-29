"""Stockfish overlay for recognizing and following the visible chess position.

Designed for personal analysis and permitted engine-assisted practice.
Do not use as engine assistance in live competitive online chess.
"""
from __future__ import annotations

import ctypes
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import chess
import numpy as np
from PySide6.QtCore import QRect, QSettings, QSignalBlocker, QStandardPaths, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import QDesktopServices, QIcon, QImage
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
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from analysis import Snapshot
from app import StrengthChooser
from board_locator import BoardLocator, DetectionWorker, configure_vision
from desktop import confirm_reference_side, fit_window, prepare_fonts
from engine import Analyzer, EngineMonitor, EngineSession, last_capture
from game_history import GameHistory
from i18n import InterfaceLanguage, Message
from piece_templates import import_reference_image
from positions import game_outcome, possible_ep_targets
from practice_overlay import PracticeOverlay, source_window, window_identity
from practice_startup import GAME_KEY, authorize_startup, load_game, restore_startup, save_game
from recognition import State, logical_board
from release_info import bundled_engine, selected_engine
from tracker import (
    BoardTracker,
    CalibrationError,
    CastlingConfirmation,
    InvalidCorrection,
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


@dataclass
class PausedGame:
    """In-memory only. Retain the tracker, including its stack and continuity vetoes."""
    display: object
    window: int | None
    tracker: BoardTracker
    history: GameHistory
    recover: bool
    identity: list[int] | None


@dataclass
class Reconnecting:
    tracker: BoardTracker
    history: GameHistory
    votes: int = 0


class AutoWindow(QMainWindow):
    def __init__(self, *, settings=None, data_dir=None):
        prepare_fonts()
        super().__init__()
        self.settings = QSettings('OverlayLab', 'StockfishOverlay') if settings is None else settings
        self.language = InterfaceLanguage(self.settings)
        self.language.bind(self.setWindowTitle, 'Stockfish Overlay — Automatic Training')
        self.overlay = PracticeOverlay()
        self.board_window = None
        self.board_identity = None
        self.verified_board = None
        self.saved_game = self.settings.value(GAME_KEY)
        self.reconnecting = None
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
        self.retry_question = None
        self.correction_blocked = None
        self.reacquiring = False
        self.recovery_needed = False
        self.segment_target = None
        self.diagnostic_times = {}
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
        self.paused_game = None
        self.fresh_game = False
        self.configured_opening = False
        self.deliberately_paused = False
        self.initial_bottom = None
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
        self.turn_skipped = False
        self.state = State.PAUSED
        self.revalidating = 0
        self.selected_display = QApplication.primaryScreen()
        self.display_confirmed = False
        self.saved_engine = None
        self.busy_capture = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.setInterval(100)

        if data_dir is None:
            root = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
            data_dir = Path(root) / 'OverlayLab' / 'StockfishOverlay'
        self.profile_path = Path(data_dir) / 'piece-theme.npz'
        self.setMinimumWidth(352)
        self.setWindowIcon(QIcon(str(Path(__file__).with_name('assets') / 'overlay.svg')))
        self.setStyleSheet("""
            QMainWindow, QScrollArea, QWidget#canvas { background: #0e131c; color: #dbe4f0; }
            QWidget { font-family: 'Segoe UI'; font-size: 13px; color: #dbe4f0; }
            QLabel#title { font-size: 17px; font-weight: 600; color: #f4f8ff; }
            QLabel#state { font-weight: 600; color: #83e3bc; }
            QLabel#muted { color: #acbbcf; }
            QFrame#card { background: #171f2c; border: 1px solid #28354a; border-radius: 9px; }
            QFrame#card QLabel { background: transparent; border: none; }
            QLabel#section { font-size: 15px; font-weight: 600; color: #f4f8ff; }
            QLineEdit, QComboBox, QDoubleSpinBox { background: #101824; border: 1px solid #34435b;
                border-radius: 6px; padding: 6px; selection-background-color: #286b50; }
            QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus { border-color: #78dca7; }
            QPushButton { background: #26344a; border: 1px solid #34435b; border-radius: 8px;
                padding: 7px 10px; font-weight: 600; }
            QPushButton:hover, QPushButton:checked { background: #33465f; }
            QPushButton#primary:enabled { background: #78dca7; color: #10271d; border: none; }
            QPushButton#primary:hover { background: #98ebbf; }
            QPushButton:disabled { background: #1b2533; color: #56677e; border-color: #28354a; }
            QCheckBox { spacing: 7px; padding: 2px 0; }
            QCheckBox::indicator { width: 17px; height: 17px; border: 1px solid #53647d; border-radius: 4px; background: #101824; }
            QCheckBox::indicator:checked { background: #78dca7; border-color: #78dca7; image: url("CHECK_ICON"); }
            QGroupBox { border: 1px solid #28354a; border-radius: 10px; margin-top: 14px; padding-top: 16px; }
            QGroupBox::title { subcontrol-origin: margin; left: 14px; padding: 0 7px; }
            QScrollArea { border: none; }
            QScrollBar:vertical { background: #101824; width: 8px; }
            QScrollBar::handle:vertical { background: #34435b; border-radius: 4px; min-height: 24px; }
        """.replace('CHECK_ICON', (Path(__file__).parent / 'assets/check.svg').as_posix()))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        w = QWidget()
        w.setObjectName('canvas')
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        def label(text, name='muted', wrap=True):
            item = self.language.widget(QLabel, text)
            item.setObjectName(name)
            item.setWordWrap(wrap)
            return item

        def card(title=None):
            frame = QFrame()
            frame.setObjectName('card')
            layout = QVBoxLayout(frame)
            layout.setContentsMargins(11, 9, 11, 9)
            layout.setSpacing(6)
            if title:
                layout.addWidget(label(title, 'section'))
            lay.addWidget(frame)
            return layout

        header = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(self.windowIcon().pixmap(28))
        header.addWidget(icon)
        header.addWidget(label('Stockfish Overlay', 'title'), 1)
        self.settings_button = self.language.widget(QPushButton, 'Settings')
        self.settings_button.setCheckable(True)
        header.addWidget(self.settings_button)
        header.addWidget(self.language.toggle_button)
        lay.addLayout(header)
        engine_card = card()
        self.source_card = engine_card.parentWidget()
        # A plain settings path is only a file picker suggestion.
        self.bundled = bundled_engine()
        self.engine_picked = self.bundled is not None
        self.engine = QLineEdit(str(self.bundled.path) if self.bundled else '')
        self.language.bind(self.engine.setPlaceholderText, 'Choose the Stockfish executable…')
        self.browse = self.language.widget(QPushButton, 'Choose file')
        self.browse.clicked.connect(self.browse_engine)
        row = QHBoxLayout()
        row.addWidget(self.engine, 1)
        row.addWidget(self.browse)
        engine_card.addLayout(row)
        self.display_source = QComboBox()
        self.display_source.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.language.bind(self.display_source.setAccessibleName, 'Authorized practice display')
        self.display_source.activated.connect(self.display_selected)
        QApplication.instance().screenAdded.connect(self.refresh_displays)
        QApplication.instance().screenRemoved.connect(self.refresh_displays)
        engine_card.addWidget(label('Choose a display only for offline or explicitly permitted practice.'))
        engine_card.addWidget(self.display_source)
        self.standard_start = self.language.widget(QCheckBox, 'Standard opening · White starts with KQkq')
        self.standard_start.setChecked(self.settings.value('practice/standardStart', True, type=bool))
        self.standard_start.toggled.connect(lambda checked: self.settings.setValue('practice/standardStart', checked))
        self.language.bind(self.standard_start.setToolTip,
                           'Recognize the standard start or its first two half-moves. Turn off for a replay of an older position.')
        engine_card.addWidget(self.standard_start)
        self.evaluation_bar = self.language.widget(QCheckBox, 'Evaluation bar')
        self.evaluation_bar.setChecked(self.settings.value('practice/evaluationBar', True, type=bool))
        self.evaluation_bar.toggled.connect(self.toggle_bar)
        self.reopen = self.language.widget(QCheckBox, 'Start automatically on this display')
        self.language.bind(self.reopen.setToolTip,
                           'Remember this engine and display. Pause prevents automatic scanning on the next launch.')
        self.reopen.toggled.connect(self.startup_changed)
        engine_card.addWidget(self.reopen)
        self.startup_warning = label('Choose the trusted engine and display again to enable automatic startup.')
        self.startup_warning.hide()
        engine_card.addWidget(self.startup_warning)
        options = QFormLayout()
        options.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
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
        self.black_bottom = self.language.widget(QCheckBox, 'Black at the bottom')
        self.auto_orientation = self.language.widget(QCheckBox, 'Detect orientation automatically')
        self.auto_orientation.setChecked(True)
        self.auto_orientation.toggled.connect(self.auto_orientation_changed)
        self.black_bottom.toggled.connect(self.set_orientation)
        self.only_bottom = self.language.widget(QCheckBox, 'Show suggestions only on my turn')
        self.only_bottom.toggled.connect(self.sync_arrow_turn)
        self.trust_highlights = self.language.widget(QCheckBox, 'Trust last-move highlights')
        self.language.bind(self.trust_highlights.setToolTip,
                           'Enable only for reliable last-move marks. Drawings or stale highlights can suggest the wrong turn.')
        self.seconds = QDoubleSpinBox()
        self.seconds.setRange(.1, 3.)
        self.seconds.setValue(.35)
        self.seconds.setSingleStep(.05)
        self.seconds.valueChanged.connect(self.search_changed)
        self.engine.textChanged.connect(self.search_changed)
        self.engine.textEdited.connect(self.engine_edited)
        self.engine.returnPressed.connect(self.start_if_configured)
        self.language.bind(self.seconds.setSuffix, ' s')
        options.addRow(self.language.widget(QLabel, 'Analysis time per move'), self.seconds)
        self.start_button = self.language.widget(QPushButton, 'Start automatic tracking')
        self.start_button.setObjectName('primary')
        self.start_button.clicked.connect(self.start_tracking)
        self.stop_button = self.language.widget(QPushButton, 'Pause')
        self.stop_button.setObjectName('primary')
        self.stop_button.clicked.connect(self.stop_tracking)
        self.stop_button.setEnabled(False)
        self.redetect_button = self.language.widget(QPushButton, 'Re-detect')
        self.redetect_button.setEnabled(False)
        self.redetect_button.clicked.connect(self.redetect)
        actions = QHBoxLayout()
        actions.addWidget(self.start_button, 1)
        actions.addWidget(self.stop_button, 1)
        actions.addWidget(self.redetect_button)
        self.new_game_button = self.language.widget(QPushButton, 'New game')
        self.language.bind(self.new_game_button.setToolTip, 'Start a separate game and keep the previous move log.')
        self.new_game_button.clicked.connect(self.new_game)
        live_card = card()
        legend = label(Message(
            '<span style="color:#27ca78">● 1</span> &nbsp; <span style="color:#ff982c">● 2</span>'
            ' &nbsp; <span style="color:#f4535f">● 3</span> &nbsp; {}',
            'Rank for the player to move. Scores favor White (+) or Black (−).'))
        self.language.bind(legend.setToolTip,
                           '+M3 means White can mate in three moves. −M3 favors Black. The bar shows advantage, not odds.')
        summary = QHBoxLayout()
        self.state_label = label(self.state.value, 'state')
        summary.addWidget(self.state_label)
        self.turn_label = label('')
        self.turn_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        summary.addWidget(self.turn_label, 1)
        live_card.addLayout(summary)
        self.status = self.language.widget(QLabel, 'Ready. Open a board and start automatic tracking.')
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        live_card.addWidget(self.status)
        self.recovery_hint = label('Use Re-detect to analyze this position. Earlier moves stay in the log.')
        self.recovery_hint.hide()
        live_card.addWidget(self.recovery_hint)
        self.capture_warning = label('Windows could not exclude arrows from capture. Suggestions are shown as text.')
        self.capture_warning.hide()
        live_card.addWidget(self.capture_warning)
        self.bar_warning = label('Leave room beside the board for the evaluation bar.')
        self.bar_warning.hide()
        live_card.addWidget(self.bar_warning)
        sides = QHBoxLayout()
        self.white_below = self.language.widget(QPushButton, 'White at the bottom')
        self.black_below = self.language.widget(QPushButton, 'Black at the bottom')
        for button, flipped in ((self.white_below, False), (self.black_below, True)):
            button.clicked.connect(lambda checked=False, side=flipped: self.choose_bottom(side))
            button.hide()
            sides.addWidget(button)
        self.retry_engine = self.language.widget(QPushButton, 'Retry engine')
        self.retry_engine.clicked.connect(self.retry_analysis)
        self.retry_engine.hide()
        live_card.addWidget(self.retry_engine)
        self.reference_needed = self.language.widget(QPushButton, 'Choose a piece theme image…')
        self.reference_needed.clicked.connect(self.choose_reference)
        self.reference_needed.hide()
        live_card.addWidget(self.reference_needed)
        self.history_error = label('')
        self.history_error.hide()
        live_card.addWidget(self.history_error)
        lay.addLayout(actions)
        secondary = QHBoxLayout()
        secondary.addWidget(self.evaluation_bar, 1)
        secondary.addWidget(self.new_game_button)
        lay.addLayout(secondary)

        recovery = QGroupBox()
        self.recovery_panel = recovery
        self.language.bind(recovery.setTitle, 'Correct or reread the position')
        recovery.setCheckable(True)
        recovery.setChecked(False)
        recovery_layout = QVBoxLayout(recovery)
        recovery_layout.setContentsMargins(8, 8, 8, 8)
        body = QWidget()
        recovery_layout.addWidget(body)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.addLayout(sides)
        self.fields = QWidget()
        fields_layout = QVBoxLayout(self.fields)
        fields_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.addWidget(self.fields)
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
        self.correction_form = form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.addRow(self.language.widget(QLabel, 'Side to move'), self.resync_turn)
        form.addRow(self.language.widget(QLabel, 'Remaining castling rights'), self.castling)
        form.addRow(self.language.widget(QLabel, 'En passant target'), self.en_passant)
        fields_layout.addLayout(form)
        self.edit_all = self.language.widget(QCheckBox, 'Edit all fields')
        self.edit_all.toggled.connect(self._show_fields)
        self.resync_turn.currentIndexChanged.connect(self._show_fields)
        self.edit_all.hide()
        fields_layout.addWidget(self.edit_all)
        self.resync_button = self.language.widget(QPushButton, 'Read again and resume')
        self.resync_button.clicked.connect(self.resync_position)
        fields_layout.addWidget(self.resync_button)
        recovery.toggled.connect(body.setVisible)
        body.hide()
        lay.addWidget(recovery)
        settings_card = card('Analysis settings')
        self.advanced_card = settings_card.parentWidget()
        settings_card.addLayout(options)
        settings_card.addWidget(self.only_bottom)
        settings_card.addWidget(self.auto_orientation)
        settings_card.addWidget(self.black_bottom)
        settings_card.addWidget(self.trust_highlights)
        settings_card.addWidget(legend)
        import_theme = self.language.widget(QPushButton, 'Choose a piece theme image…')
        import_theme.clicked.connect(self.choose_reference)
        settings_card.addWidget(import_theme)
        settings_card.addWidget(label('If pieces are not recognized, choose a separate image of this theme in the starting position. Your game can stay open.'))
        settings_card.addWidget(label('Game history', 'section'))
        self.move_history = QPlainTextEdit()
        self.move_history.setReadOnly(True)
        self.move_history.setFixedHeight(80)
        self.move_history.setStyleSheet('background: #101824;')
        self.language.bind(self.move_history.setPlaceholderText, 'No confirmed moves yet.')
        settings_card.addWidget(self.move_history)
        folders = QHBoxLayout()
        open_folder = self.language.widget(QPushButton, 'Open history folder')
        open_folder.clicked.connect(self.open_history_folder)
        folders.addWidget(open_folder)
        diagnostics = self.language.widget(QPushButton, 'Diagnostics folder')
        diagnostics.clicked.connect(self.open_diagnostics)
        folders.addWidget(diagnostics)
        settings_card.addLayout(folders)
        lay.addStretch()
        scroll.setWidget(w)
        self.setCentralWidget(scroll)
        self.settings_button.toggled.connect(self.sync_controls)
        recovery.toggled.connect(self.sync_controls)
        self.refresh_displays()
        self.restore_configuration()
        self.sync_controls()

    def sync_controls(self):
        """Only deliberate settings, setup and correction transitions resize the controls."""
        advanced = self.settings_button.isChecked()
        correcting = self.recovery_panel.isChecked()
        setup = not self.running and not self.paused_game
        self.source_card.setVisible(advanced or setup)
        self.engine.setVisible(advanced or not self.bundled)
        self.browse.setVisible(advanced or not self.bundled)
        self.start_button.setVisible(not self.running)
        self.stop_button.setVisible(self.running)
        self.state_label.setVisible(self.running)
        self.turn_label.setVisible(self.running)
        self.redetect_button.setVisible(self.running)
        self.new_game_button.setVisible(advanced or correcting)
        self.recovery_panel.setVisible(advanced or correcting)
        self.advanced_card.setVisible(advanced)
        height = 344 if self.bundled else 380
        if advanced:
            height = 582
        elif correcting:
            height = 478
        elif not setup:
            height = 216
        fit_window(self, 416, height)
        if not advanced and not correcting:
            self.centralWidget().verticalScrollBar().setValue(0)

    def open_diagnostics(self):
        folder = self.profile_path.parent
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
                return
        except OSError:
            pass
        self.language.bind(self.status.setText, 'Could not open the diagnostics folder.')

    def restore_configuration(self):
        token = self.settings.value('practice/startup')
        if not token:
            return
        saved = restore_startup(token, QApplication.screens())
        if saved is None:
            self.startup_warning.show()
            return
        self.saved_engine, self.selected_display = saved
        self.display_confirmed = True
        self.refresh_displays()
        self.engine.setText(str(self.saved_engine.path))
        with QSignalBlocker(self.reopen):
            self.reopen.setChecked(True)
        self.deliberately_paused = self.settings.value('practice/paused', False, type=bool)
        if self.deliberately_paused:
            self.language.bind(self.status.setText, 'Analysis paused.')
        else:
            QTimer.singleShot(0, self.start_if_configured)

    def engine_edited(self):
        self.engine_picked = True
        self.saved_engine = None
        self.settings.remove('practice/startup')

    def engine_choice(self):
        path = self.engine.text().strip().strip('"')
        if self.saved_engine and self.saved_engine.path == Path(path):
            return self.saved_engine
        return selected_engine(path)

    def startup_changed(self, checked):
        # The user explicitly chose the displayed source, including when
        # there is just one monitor and the combo box never changed.
        if checked and self.selected_display is not None:
            self.display_confirmed = True
        self.configure_startup()
        if self.reopen.isChecked():
            QTimer.singleShot(0, self.start_if_configured)

    def configure_startup(self):
        self.startup_warning.hide()
        if not self.reopen.isChecked():
            self.settings.remove('practice/startup')
            return
        if not self.display_confirmed or self.selected_display is None or not self.engine.text():
            return
        try:
            token, self.saved_engine = authorize_startup(self.engine_choice(), self.selected_display)
        except (ValueError, OSError, RuntimeError):
            self.settings.remove('practice/startup')
            self.startup_warning.show()
            with QSignalBlocker(self.reopen):
                self.reopen.setChecked(False)
            return
        self.settings.setValue('practice/startup', token)
        self.settings.setValue('practice/paused', self.deliberately_paused)

    def start_if_configured(self):
        if (self.isVisible() and not self.running and not self.deliberately_paused and self.display_confirmed
                and self.selected_display is not None and Path(self.engine.text().strip().strip('"')).is_file()):
            self.start_tracking()

    def set_state(self, state, *, needs_reference=False, needs_orientation=False):
        # Showing an already visible button preserves focus across repeated scans.
        self.recovery_hint.setVisible(self.running and self.recovery_needed and not self.correction_blocked
                                      and state in (State.AMBIGUOUS, State.CONFIRM))
        self.reference_needed.setVisible(needs_reference)
        opening = needs_orientation and self.white_below.isHidden()
        self.white_below.setVisible(needs_orientation)
        self.black_below.setVisible(needs_orientation)
        self.fields.setVisible(not needs_orientation)
        if opening:
            self.show_correction_panel()
        if self.state != state:
            self.state = state
            self.language.bind(self.state_label.setText, state.value)
            if self.running and state != State.VALIDATING:
                self.diagnose(state.name)

    def diagnose(self, event):
        """Only fixed event names and counters. Never log images, paths, FENs or submitted text."""
        now = time.monotonic()
        if now - self.diagnostic_times.get(event, -60) < 10:
            return
        self.diagnostic_times[event] = now
        board = self.tracker.board if self.tracker else None
        turn = '-' if board is None or self.tracker.turn_assumed else 'w' if board.turn else 'b'
        line = (f'{datetime.now():%Y-%m-%d %H:%M:%S} {event} generation={self.generation} '
                f'visible={int(self.board_visible)} verified={int(self.last_capture_ok)} '
                f'ply={len(board.move_stack) if board is not None else "-"} turn={turn} '
                f'pending={int(self.pending_analysis)} overlay={int(self.overlay.isVisible())}\n')
        path = self.profile_path.with_name('tracking.log')
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.is_symlink():
                return
            if path.exists() and path.stat().st_size >= 65536:
                path.replace(path.with_suffix('.previous.log'))
            with path.open('a', encoding='utf-8') as log:
                log.write(line)
        except OSError:
            pass  # Diagnostics must never prevent recovery or shutdown.

    def refresh_displays(self):
        screens = QApplication.screens()
        if not any(screen is self.selected_display for screen in screens):
            if self.running:
                self.stop_tracking()
                self.language.bind(self.status.setText, 'Display disconnected. Choose a source again.')
            self.selected_display = None
            self.paused_game = None
            self.fresh_game = False
            self.display_confirmed = False
            self.recovery_panel.setEnabled(True)
            self.language.bind(self.start_button.setText, 'Start automatic tracking')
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
            display = self.display_source.itemData(index)
            if display is not self.selected_display:
                self.paused_game = None
                self.fresh_game = False
                self.recovery_panel.setEnabled(True)
                self.settings.remove('practice/startup')
                self.language.bind(self.start_button.setText, 'Start automatic tracking')
            self.selected_display = display
            self.display_confirmed = display is not None
            if (not self.deliberately_paused and display is not None
                    and Path(self.engine.text().strip().strip('"')).is_file()):
                self.start_tracking()

    def strength_changed(self):
        self.settings.setValue('elo', self.strength.currentData() or 0)
        self.settings.setValue('human_like', self.human_like.isChecked())
        self.search_changed()

    def search_changed(self):
        self.invalidate_analysis(keep_bar=self.last_capture_ok and self.overlay.isVisible())
        self.request_analysis()

    def retry_analysis(self):
        if self.retiring_session and not self.retire_engine():
            return
        self.search_changed()

    def invalidate_analysis(self, *, keep_bar=False):
        if self.worker and self.worker.isRunning():
            self.worker.requestInterruption()
        self.retry_engine.setVisible(self.running and self.retirement_error is not None)
        self.generation += 1
        if self.last_analyzed_fen and self.running and self.board_visible:
            self.language.bind(self.status.setText, 'Validating board…')
        self.last_analyzed_fen = None
        self.turn_skipped = False
        self.pending_analysis = self.running and self.retirement_error is None
        pending = keep_bar and self.board_visible and self.pending_analysis
        self.overlay.set_snapshot(None, pending=pending)
        self._sync_overlay()

    def update_position_labels(self):
        if self.tracker is None:
            self.language.bind(self.turn_label.setText, '')
            return
        board = self.tracker.board
        side = 'White' if board.turn else 'Black'
        label = ('Side to move unknown.' if self.tracker.turn_assumed else Message('Side to move: {}{}', side, ''))
        if self.tracker.partial_state:
            label = Message(('{} · Current segment. Previous moves kept separately.' if self.history.text
                             and not board.move_stack else '{} · Earlier moves and clocks are unknown.'), label)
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
        self.retry_question = None
        self.corrections_pending = False
        self.resync_turn.setCurrentIndex(0)
        self.castling.clear()
        self.en_passant.clear()
        self.retry_target = None
        self.retry_answers = None
        self.edit_all.setChecked(False)
        self._show_fields()

    def _show_fields(self):
        tracker = self.tracker
        missing = tracker is not None and self.corrections_pending and (
            tracker.turn_assumed or tracker.castling_options or tracker.ep_options)
        self.edit_all.setVisible(bool(missing))
        all_fields = not missing or self.edit_all.isChecked()
        self.correction_form.setRowVisible(self.resync_turn, all_fields or tracker.turn_assumed)
        self.correction_form.setRowVisible(self.castling, all_fields or bool(tracker.castling_options))
        targets = tracker.ep_options if missing else ()
        if missing and tracker.turn_assumed and self.resync_turn.currentData() is not None:
            # Offer a possible capture in the same submission as the turn.
            candidate = tracker.board.copy(stack=False)
            candidate.turn = self.resync_turn.currentData()
            targets = possible_ep_targets(candidate)
        if not all_fields and not targets and tracker.turn_assumed:
            self.en_passant.clear()
        self.correction_form.setRowVisible(self.en_passant, all_fields or bool(targets))
        self.language.bind(self.en_passant.setPlaceholderText,
                           Message('{} / -', ', '.join(targets)) if targets else 'Auto / d6 / -')

    def _prompt_missing_fields(self):
        tracker = self.tracker
        if tracker.turn_assumed or tracker.castling_options or tracker.ep_options:
            self.corrections_pending = True
            self._show_fields()
            self.show_correction_panel()
        else:
            self.clear_corrections()
            self.recovery_panel.setChecked(False)

    def show_correction_panel(self):
        self.recovery_panel.setChecked(True)
        if self.isVisible():
            QTimer.singleShot(0, self.reveal_correction)

    def reveal_correction(self):
        if self.running and self.recovery_panel.isChecked():
            self.centralWidget().ensureWidgetVisible(self.recovery_panel, 8, 12)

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
        self.fresh_game = False
        self.configured_opening = False
        self.initial_bottom = None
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
        self.recovery_needed = True
        self.diagnose('CORRECTION_BLOCKED')
        self.show_correction_panel()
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
        pending_opening = tracker is not None and tracker.opening_pending
        if tracker is not None:
            try:
                tracker.resync(image, turn, rights, en_passant=ep, orientation=self.initial_bottom)
            except (CastlingConfirmation, InvalidCorrection, LastMoveConflict, ObscuredFrame, OrientationError):
                raise
            except CalibrationError:
                # The user may have switched to a different piece set.
                # Never reinterpret answers bound to the previous set.
                if self.retry_target is not None or self.corrections_pending:
                    raise
                tracker = None
        if tracker is None:
            orientation = self.initial_bottom if self.auto_orientation.isChecked() else self.black_bottom.isChecked()
            candidate = BoardTracker(image, black_bottom=orientation, turn=turn, castling=rights, en_passant=ep,
                                     profile_path=self.profile_path, remember_theme=False,
                                     trust_highlights=self.trust_highlights.isChecked(), require_metadata=True,
                                     fresh_game=(self.fresh_game or self.configured_opening)
                                     and not self.opening_rights_pending)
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
            candidate.auto_orientation = self.auto_orientation.isChecked()
            self.fresh_game = False
            self.configured_opening = False
            self.tracker = candidate
            self.opening_rights_pending = False
        self.initial_bottom = None
        self.retry_target = None
        self.retry_answers = None
        if self.resync_retry and self.tracker.board is previous and (turn, rights, ep) == (None, None, None):
            # Only a view change retains the tracker board and its verified stack.
            self.history.resume(previous)
        elif self.resync_retry or not self.history.matches_position(self.tracker.board):
            # Even a section with no moves can interrupt the preceding game.
            self.history.end_section()
        if pending_opening and not self.tracker.opening_pending and self.tracker.board.move_stack:
            self.record_moves(len(self.tracker.board.move_stack))
        self._prompt_missing_fields()
        self.resync_retry = False
        self.set_state(State.VALIDATING)
        self.invalidate_analysis()
        self.last_capture_ok = False
        self.update_position_labels()
        if not self.tracker.last_position_matches:
            # The declared starting board is just the root of an early move
            # awaiting its two votes. It is not yet the visible turn.
            self.language.bind(self.turn_label.setText, '')
        self.language.bind(self.status.setText, 'Position read. Tracking continues.')

    def resync_position(self):
        if self.running:
            self.reacquiring = False
            self.segment_target = None
            self.retry_question = None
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
            if self.retry_question:
                # Keep checking the target, without resubmitting the same
                # invalid text or retrying an ambiguous orientation.
                if self._check_correction_target(validated_frame):
                    question, orientation = self.retry_question
                    self.set_state(State.CONFIRM, needs_orientation=orientation)
                    self.language.bind(self.status.setText, question)
            elif check_only:
                self._check_correction_target(validated_frame)
            else:
                self.read_position(validated_frame, automatic=automatic)
        except (InvalidCorrection, OrientationError) as exc:
            orientation = isinstance(exc, OrientationError)
            self.retry_question = (str(exc), orientation)
            self.set_state(State.CONFIRM, needs_orientation=orientation)
            self.language.bind(self.status.setText, exc)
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
            self.engine_edited()
            self.engine.setText(path)
            self.settings.setValue('engine', path)
            QTimer.singleShot(0, self.start_if_configured)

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
        elif self.paused_game:
            self.paused_game.tracker.change_templates(bank)
        self.reference_needed.hide()
        if self.running:
            self.set_state(State.VALIDATING)
        self.update_position_labels()
        self.last_capture_ok = False
        self.invalidate_analysis()
        self.language.bind(self.status.setText, 'Piece theme saved. Ready to read this theme on screen.')

    def choose_bottom(self, is_flipped):
        # One answer establishes the initial mapping. Later verified flips
        # can still be followed when automatic orientation is enabled.
        self.initial_bottom = is_flipped
        if self.tracker and self.resync_retry:
            # Recheck the bound image before changing the verified mapping.
            self.retry_question = None
            self.last_resync_attempt = 0
            self.set_state(State.VALIDATING)
            return
        with QSignalBlocker(self.black_bottom):
            self.black_bottom.setChecked(is_flipped)
        self.orientation_changed(is_flipped)

    def set_orientation(self, is_flipped):
        self.initial_bottom = None
        with QSignalBlocker(self.auto_orientation):
            self.auto_orientation.setChecked(False)
        self.orientation_changed(is_flipped)

    def auto_orientation_changed(self):
        self.initial_bottom = None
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

    def _sync_overlay(self):
        available = self.running and self.board_visible and self.capture_warning.isHidden()
        wants_bar = self.evaluation_bar.isChecked() and (self.overlay.pending or self.overlay.snapshot is not None)
        self.bar_warning.setVisible(available and wants_bar and self.overlay.bar.isEmpty())
        visible = available and (bool(self.overlay.moves) or (wants_bar and not self.overlay.bar.isEmpty()))
        if visible and not self.overlay.isVisible():
            self.overlay.show()
        elif not visible and self.overlay.isVisible():
            self.overlay.hide()

    def toggle_bar(self, checked):
        self.settings.setValue('practice/evaluationBar', checked)
        if self.board_visible and self.overlay.board_area is not None:
            self.place_overlay(self.overlay.board_area, self.board_window)
            self.sync_arrow_turn()

    def place_overlay(self, rect, source):
        avoid = self.frameGeometry() if self.isVisible() and not self.isMinimized() else QRect()
        enabled = self.evaluation_bar.isChecked()
        self.overlay.place(rect, self.selected_display, source, enabled, avoid)
        self._sync_overlay()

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
                    self.bar_warning.hide()
                    self.capture_warning.show()
                    self.diagnose('TEXT_ONLY')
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
            if self.board_window:
                source = source_window(screen, area.center())
                if self.overlay.isVisible() and source == int(self.overlay.winId()):
                    source = self.board_window
                if (source != self.board_window
                        or self.board_identity and window_identity(source) != self.board_identity):
                    raise CalibrationError('Return to the original board window or choose New game.')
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
        self.initial_bottom = None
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
        self._interrupt_observation()

    def _interrupt_observation(self):
        self.segment_target = None
        if self.tracker:
            self.tracker.interrupt()
        if self.reconnecting:
            self.reconnecting.tracker.interrupt()
            self.reconnecting.votes = 0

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
            self._interrupt_observation()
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
            self._interrupt_observation()
            self.set_state(State.RECOVERING)
            self.invalidate_analysis()
        self.region = region
        self.accepted_display = (QRect(geometry), ratio)
        source = source_window(self.selected_display, rect.center())
        expected = self.paused_game.window if self.paused_game else self.board_window
        if self.overlay.isVisible() and source == int(self.overlay.winId()):
            source = expected
        identity = window_identity(source)
        expected_identity = self.paused_game.identity if self.paused_game else self.board_identity
        if ((expected and source != expected) or (expected_identity and identity != expected_identity)
                or (source is None and QApplication.platformName() == 'windows')):
            self.suspend_tracking()
            self.language.bind(self.status.setText, 'Return to the original board window or choose New game.')
            return
        self.place_overlay(rect, source)
        self.board_visible = True
        try:
            image = self._screenshot()
            if self.expire_capture_gap():
                return
            if BoardLocator.confidence(image) < .88:
                self.suspend_tracking()
                return
            if self.paused_game is not None:
                self._restore_game()
            elif self.saved_game and self.tracker is None and self.reconnecting is None:
                self._begin_reconnect(identity)
            if self.correction_blocked:
                self.show_correction_conflict()
            elif self.tracker is None and self.reconnecting is None:
                self.read_position(image, automatic=True)
            else:
                if moved and self.reconnecting is None:
                    self.language.bind(self.status.setText, 'Board found at its new location. Tracking continues.')
                self._track_crop(image, preview=True)
            if self.tracker is not None or self.reconnecting is not None:
                self.board_window = source
                self.board_identity = identity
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
        if self.running or not self.retire_engine():
            return
        if self.selected_display is None:
            self.language.bind(self.status.setText, 'Display disconnected. Choose a source again.')
            return
        if not Path(self.engine.text().strip().strip('"')).is_file():
            QMessageBox.warning(self, self.language.text('Stockfish not found'), self.language.text('Select the Stockfish executable first.'))
            return
        resume = self.paused_game is not None and self.paused_game.display is self.selected_display
        if not resume and not self.finish_history():
            return
        if not resume:
            self.paused_game = None
            self.history = GameHistory()
            self.move_history.clear()
            # A configured source declares standard-start semantics once.
            # A resumption, unknown diagram, correction or previous game
            # must never acquire fresh rights from a mere repeat of pixels.
            self.configured_opening = ((self.display_confirmed or self.engine_picked)
                                       and self.standard_start.isChecked() and self.initial_bottom is None
                                       and self.correction_values() == (None, None, None))
        self.recovery_panel.setEnabled(not resume)
        if not self.history.unsaved:
            self.history_error.hide()
        self.deliberately_paused = False
        self.display_confirmed = True
        if self.reopen.isChecked():
            if not self.settings.contains('practice/startup'):
                self.configure_startup()
            self.settings.setValue('practice/paused', False)
        self.running = True
        self.last_tick = time.monotonic()
        self.last_detection = 0.
        self.start_button.setEnabled(False)
        self.language.bind(self.start_button.setText, 'Tracking')
        self.stop_button.setEnabled(True)
        self.redetect_button.setEnabled(True)
        self.engine.setEnabled(False)
        self.browse.setEnabled(False)
        self.display_source.setEnabled(False)
        self.standard_start.setEnabled(False)
        self.trust_highlights.setEnabled(False)
        self.sync_controls()
        self.set_state(State.SEARCHING)
        self.language.bind(self.status.setText, 'Searching the screen for a board.')
        self.timer.start()
        self.begin_detection()

    def _restore_game(self):
        # A stable locator and fresh crop authorize a comparison only. The
        # tracker still needs two timer frames before showing any analysis.
        saved, self.paused_game = self.paused_game, None
        self.recovery_panel.setEnabled(True)
        self.tracker = saved.tracker
        self.history = saved.history
        self.tracker.trust_highlights = self.trust_highlights.isChecked()
        self.tracker.set_orientation(self.black_bottom.isChecked(), automatic=self.auto_orientation.isChecked())
        # The tracker still owns every continuity veto. Never restore a UI
        # latch that prevents us from comparing the freshly captured board.
        self.reacquiring = self.reacquiring or saved.recover
        self._prompt_missing_fields()
        self.update_position_labels()
        self.revalidating = 2
        self.invalidate_analysis()

    def _forget_game(self):
        if self.saved_game and self.settings.value(GAME_KEY) == self.saved_game:
            self.settings.remove(GAME_KEY)
        self.saved_game = None
        self.reconnecting = None

    def _begin_reconnect(self, identity):
        # A saved game is never permission to capture. Examine it only once
        # the currently authorized display has yielded a fresh board crop.
        if (self.fresh_game or self.resync_retry or self.correction_blocked or self.initial_bottom is not None
                or any(v is not None for v in self.correction_values())):
            self._forget_game()
            return
        saved = load_game(self.saved_game, self.selected_display, identity, self.profile_path, self.history_directory)
        if not saved:
            self._forget_game()
            return
        self.reconnecting = Reconnecting(*saved)
        candidate = self.reconnecting.tracker
        # An ongoing verified session always takes priority. An incompatible
        # position in the same game cannot silently become a fresh opening.
        if game_outcome(candidate.board) is None:
            self.configured_opening = False
        candidate.trust_highlights |= self.trust_highlights.isChecked()
        if not self.auto_orientation.isChecked():
            candidate.set_orientation(self.black_bottom.isChecked())
        self.recovery_panel.setEnabled(False)
        self.set_state(State.VALIDATING)
        self.language.bind(self.status.setText, 'Checking the previous game…')

    def _validate_reconnect(self, image, seen, flipped, preview):
        candidate = self.reconnecting
        tracker = candidate.tracker
        if seen is not None and not seen.moves:
            if not seen.needs_confirmation and tracker.last_candidate is None:
                # A covered square is no evidence of a different session.
                self.suspend_tracking()
                return False
            # No legal match, an ambiguity, or a veto. Start a normal read
            # with no borrowed turn, rights, history or orientation.
            self._forget_game()
            self.recovery_panel.setEnabled(True)
            try:
                self.read_position(image, automatic=True)
            except OrientationError as exc:
                self.set_state(State.CONFIRM, needs_orientation=True)
                self.language.bind(self.status.setText, exc)
            return False
        if not tracker.last_position_matches:
            candidate.votes = 0
            return False
        if preview:
            return False
        candidate.votes += 1
        # A move or flip has already had two independent votes in observe().
        if candidate.votes < 2 and not (flipped or seen):
            return False
        self.tracker, self.history = tracker, candidate.history
        self.configured_opening = False
        self._forget_game()
        self.recovery_panel.setEnabled(True)
        self.trust_highlights.setChecked(tracker.trust_highlights)
        self.move_history.setPlainText(self.history.text)
        self.update_position_labels()
        self.revalidating = 0
        self.invalidate_analysis()
        return True

    def redetect(self):
        """Refresh acquisition without granting new-game rights or discarding the log."""
        if not self.running:
            return
        if self.tracker and self.resync_retry:
            self.history.resume(self.tracker.board)
        self.clear_corrections()
        self.correction_blocked = self.initial_bottom = None
        self.resync_retry = False
        self.reacquiring = True
        self.recovery_panel.setChecked(False)
        self.locator_generation += 1
        self.locator = BoardLocator()
        self.region = None
        self.last_detection = 0.
        self.last_tick = time.monotonic()
        self.suspend_tracking()
        if self.retiring_session and not self.retire_engine():
            return
        self.set_state(State.RECOVERING)
        self.language.bind(self.status.setText, 'Checking the current position…')
        self.diagnose('REDETECT')
        self.begin_detection()

    def _recover_segment(self, image):
        """Use the correction path after a stable, irreconcilable observation."""
        self.reacquiring = self.recovery_needed = False
        self.segment_target = self.verified_board = None
        self.clear_corrections()
        self.history.pause()
        self.resync_retry = True
        self.retry_answers = self.correction_values()
        self.last_capture_ok = False
        self.revalidating = 2
        self.invalidate_analysis()
        self.diagnose('CURRENT_POSITION')
        self.try_reread(image)

    def new_game(self):
        if not self.finish_history():
            return
        self._forget_game()
        restart = self.running
        self._pause_tracking()
        self.paused_game = None
        self.recovery_panel.setEnabled(True)
        self.fresh_game = True
        self.clear_corrections()
        self.history = GameHistory()
        self.move_history.clear()
        self.history_error.hide()
        self.language.bind(self.start_button.setText, 'Start automatic tracking')
        if restart:
            self.start_tracking()
        else:
            self.sync_controls()
            self.retire_engine()

    def stop_tracking(self):
        self.deliberately_paused = True
        if self.reopen.isChecked():
            self.settings.setValue('practice/paused', True)
        self._pause_tracking()
        return self.retire_engine()

    def _pause_tracking(self):
        """Stop accepting work even when shutdown needs another attempt."""
        self.timer.stop()
        if self.running and self.tracker is not None:
            recover = bool(self.recovery_needed or self.reacquiring or self.correction_blocked)
            verified = self.verified_board is self.tracker.board and not self.resync_retry and not recover
            self.tracker.interrupt()
            if self.resync_retry:
                self.history.resume(self.tracker.board)
            self.paused_game = PausedGame(self.selected_display, self.board_window, self.tracker,
                                          self.history, recover, self.board_identity if verified else None)
        self.reacquiring = self.recovery_needed = False
        self.segment_target = None
        self.reconnecting = None
        self.verified_board = None
        self.board_identity = None
        self.board_window = None
        self.initial_bottom = None
        self.fresh_game = False
        self.configured_opening = False
        if self.running or self.corrections_pending or self.resync_retry:
            self.clear_corrections()
        self.locator = BoardLocator()
        self.locator_generation += 1
        self.running = False
        self.recovery_panel.setChecked(False)
        self.recovery_panel.setEnabled(self.paused_game is None)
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
        self.capture_warning.hide()
        self.excluded_hwnd = None
        self.engine.setEnabled(True)
        self.browse.setEnabled(True)
        self.display_source.setEnabled(True)
        self.standard_start.setEnabled(True)
        self.trust_highlights.setEnabled(True)
        self.start_button.setEnabled(True)
        self.language.bind(self.start_button.setText, 'Resume' if self.paused_game else 'Start automatic tracking')
        self.stop_button.setEnabled(False)
        self.redetect_button.setEnabled(False)
        self.pending_analysis = False
        self.last_analyzed_fen = None
        self.set_state(State.PAUSED)
        self.sync_controls()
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
        bottom_color = not self.tracker.black_bottom
        return self.tracker.board.turn == bottom_color

    def show_candidates(self):
        return not self.only_bottom.isChecked() or self.current_player_is_bottom()

    def sync_arrow_turn(self):
        if not self.tracker or not self.last_capture_ok or self.expire_capture_gap():
            return
        # Changing arrow visibility must not invalidate a current evaluation.
        if self.turn_skipped and (self.show_candidates() or self.evaluation_bar.isChecked()):
            self.turn_skipped = False
            self.pending_analysis = True
            self.request_analysis()
        elif self.overlay.snapshot and self.overlay.snapshot.fen == self.last_analyzed_fen:
            self._present_result(self.overlay.snapshot)
        else:
            self._sync_overlay()

    def tick(self):
        if self.busy_capture or not self.running:
            return
        self.expire_capture_gap()
        self.last_tick = time.monotonic()
        self.busy_capture = True
        try:
            if time.monotonic() - self.last_detection >= .65:
                self.begin_detection()
            if self.correction_blocked or not self.board_visible or not (self.tracker or self.reconnecting):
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
        tracker = self.reconnecting.tracker if self.reconnecting else self.tracker
        previous_orientation = tracker.black_bottom
        seen = tracker.observe(image, preview=True) if preview else tracker.observe(image)
        if self.reconnecting:
            if self.expire_capture_gap() or not self._validate_reconnect(
                    image, seen, tracker.black_bottom != previous_orientation, preview):
                return
        elif preview and (self.expire_capture_gap() or tracker.last_position_matches):
            return
        if self.reacquiring and not preview and self.segment_target is not None:
            # A cached rejection is not a fresh vote. Recheck the visible
            # target and require two further timer frames after any reread.
            if not tracker.last_position_matches and tracker.correction_key(image) == self.segment_target:
                self._recover_segment(image)
                return
            self.segment_target = None
        if seen is not None and not seen.moves and (seen.needs_confirmation or tracker.last_candidate is not None):
            self.recovery_needed = True
            self.diagnose('CONTINUITY_VETO' if seen.needs_confirmation else 'NO_UNIQUE_PATH')
            if self.reacquiring:
                self.segment_target = tracker.correction_key(image)
        if self.tracker.black_bottom != previous_orientation:
            # Tracker confirmed the rotated mapping on two frames.
            self.revalidating = 0
            self.update_position_labels()
            self.invalidate_analysis(keep_bar=True)
        was_ok = self.last_capture_ok
        self.last_capture_ok = self.tracker.last_position_matches
        if not self.last_capture_ok:
            # Restart the count even when a second obstruction follows
            # one clear frame. A confirmed new move below has two votes.
            self.revalidating = 2
        if was_ok and not self.last_capture_ok:
            self.set_state(State.VALIDATING)
            self.invalidate_analysis(keep_bar=not self.corrections_pending)
            self.language.bind(self.status.setText, 'Validating board…')
        if seen is not None:
            if seen.moves:
                if self.corrections_pending:
                    self.clear_corrections()
                    self.recovery_panel.setChecked(False)
                self.revalidating = 0
                if self.tracker.opening_pending:
                    self._prompt_missing_fields()
                else:
                    self.record_moves(len(seen.moves))
                self.invalidate_analysis(keep_bar=not self.tracker.opening_pending)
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
                self.language.bind(self.status.setText, seen.message)
            if not seen.moves and not self.last_capture_ok:
                self.overlay.set_snapshot(None)
                self._sync_overlay()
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
            uncertain = self.tracker.turn_assumed or self.tracker.ep_options or self.tracker.castling_options
            self.reacquiring = self.recovery_needed = False
            self.segment_target = None
            self.set_state(State.CONFIRM if uncertain else State.READY)
            if not uncertain:
                self.verified_board = self.tracker.board
            if not was_ok and not self.turn_label.text():
                self.update_position_labels()
            if not was_ok and self.retirement_error is not None:
                self.language.bind(self.status.setText, self.retirement_error)
        if self.pending_analysis and self.last_capture_ok:
            self.request_analysis()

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
        if self.tracker.turn_assumed or self.tracker.ep_options or self.tracker.castling_options:
            if not self.corrections_pending:
                self._prompt_missing_fields()
            self.set_state(State.CONFIRM)
            self.pending_analysis = False
            self.overlay.set_snapshot(None)
            self._sync_overlay()
            questions = []
            if self.tracker.opening_pending and board.move_stack:
                questions.append(Message('Observed {}. Choose New game if this was the opening.',
                                         board.root().variation_san(board.move_stack)))
            elif board.board_fen() == chess.STARTING_BOARD_FEN:
                questions.append('Choose New game for a fresh start, or confirm the recording below.')
            if self.tracker.turn_assumed:
                questions.append('Confirm the side to move.')
            if self.tracker.castling_options:
                questions.append(Message('Enter remaining castling rights (possible: {}) or - for none.',
                                         self.tracker.castling_options))
            if self.tracker.ep_options:
                questions.append(Message('En passant may be legal. Enter a target ({}) or - for none, then read again.',
                                         ', '.join(self.tracker.ep_options)))
            self.language.bind(self.status.setText, Message(' '.join('{}' for _ in questions), *questions))
            return
        outcome = game_outcome(board)
        if outcome:
            self.pending_analysis = False
            self.language.bind(self.status.setText, 'Game over.')
            self.overlay.set_snapshot(Snapshot(board.fen(), (), None, outcome))
            self._sync_overlay()
            return
        if not self.show_candidates() and not self.evaluation_bar.isChecked():
            self.pending_analysis = False
            self.turn_skipped = True
            self.overlay.set_snapshot(None)
            self._sync_overlay()
            self.language.bind(self.status.setText, 'Analysis paused.')
            return
        fen = board.fen()
        if fen == self.last_analyzed_fen:
            self.pending_analysis = False
            return
        self.worker = Analyzer(board, self.engine_choice(), self.seconds.value(),
                               self.engine_session, multipv=3, elo=self.strength.currentData(),
                               human_like=self.human_like.isChecked(),
                               last_move=last_capture(board))
        self.worker.generation = self.generation
        self.worker.snapshot.connect(self.analysis_done)
        self.worker.failure.connect(self.engine_failed)
        self.worker.finished.connect(self.worker_finished)
        self.pending_analysis = False
        self.overlay.set_snapshot(None, pending=True)
        self._sync_overlay()
        self.language.bind(self.status.setText, 'Stockfish is analyzing…')
        self.diagnose('SEARCH_REQUESTED')
        self.worker.start()

    def current_worker(self):
        return (self.sender() is self.worker and self.worker is not None
                and self.worker.generation == self.generation and self.running and not self.expire_capture_gap())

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
        self.diagnose('ENGINE_ERROR')
        self.language.bind(self.status.setText, Message('Engine error: {}', error))

    @Slot(object)
    def analysis_done(self, snapshot: Snapshot):
        if (not self.current_worker() or not self.board_visible or not self.last_capture_ok
                or not self.tracker or snapshot.fen != self.worker.position.fen()
                or self.tracker.board.fen() != snapshot.fen):
            if self.running:
                self.diagnose('STALE_RESULT')
            return  # Stale engine result from an earlier position.
        if self._engine_monitor.has_exited():
            self._show_engine_error('The engine closed unexpectedly.')
            return
        if not snapshot.lines:
            self._show_engine_error('No evaluation')
            return
        self.last_analyzed_fen = snapshot.fen
        self._present_result(snapshot)
        self.diagnose('RESULT_PRESENTED')

    def _present_result(self, snapshot):
        candidates = self.show_candidates()
        self.overlay.set_snapshot(snapshot, candidates=candidates)
        self._sync_overlay()
        if not candidates:
            value = snapshot.evaluation
            status = (Message('Evaluation for White: {}', value.signed_text if value else 'No evaluation')
                      if self.evaluation_bar.isChecked() else 'Analysis paused.')
            self.language.bind(self.status.setText, status)
            return
        lines = [Message('{}. {} ({})', i, line.san,
                         line.evaluation.signed_text if line.evaluation else 'No evaluation')
                 for i, line in enumerate(snapshot.lines, 1)]
        suggestions = Message(' | '.join('{}' for _ in lines), *lines)
        if (self.worker.human_like or self.worker.elo) and snapshot.recommended:
            suggestions = Message('{} · Practice choice: {}', suggestions, snapshot.recommended.san)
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
        saved = self.paused_game
        if saved and saved.identity and saved.identity == window_identity(saved.window):
            save_game(self.settings, saved.display, saved.identity, saved.tracker, saved.history)
        self.paused_game = None
        selected = self.engine.text().strip().strip('"')
        if selected and (not self.bundled or Path(selected) != self.bundled.path):
            self.settings.setValue('engine', selected)
        super().closeEvent(event)


def main():
    configure_vision()
    app = QApplication(sys.argv)
    window = AutoWindow()
    fit_window(window, window.width(), window.height())
    window.show()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())

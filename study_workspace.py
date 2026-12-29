"""Desktop layout and projection of study and analysis state onto Qt controls."""

from __future__ import annotations

from html import escape

import chess
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from board_view import BoardView
from i18n import Message
from positions import game_outcome
from study_engine import Phase
from study_style import DARK, LIGHT, vector_icon
from study_widgets import LineButton, label


def row(spacing=8):
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    return layout


def panel():
    frame = QFrame()
    frame.setObjectName('panel')
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(17, 15, 17, 15)
    layout.setSpacing(9)
    return frame, layout


def button(kind=''):
    control = QPushButton()
    control.setObjectName(kind)
    control.setCursor(Qt.CursorShape.PointingHandCursor)
    control.setIconSize(QSize(18, 18))
    return control


class Moves(QTableWidget):
    """One row per full move, with a keyboard-accessible cell for each ply."""

    selected_ply = Signal(int)

    def __init__(self):
        super().__init__(0, 3)
        self.setMinimumHeight(88)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setShowGrid(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.setColumnWidth(0, 49)
        self.horizontalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(27)
        self.verticalHeader().hide()
        self.cellClicked.connect(self._go)
        self.cellActivated.connect(self._go)
        self._key = None
        self._current = None

    def _go(self, row, col):
        cell = self.item(row, col)
        if cell is not None and col:
            self.selected_ply.emit(cell.data(Qt.ItemDataRole.UserRole))

    def show_study(self, study, colors, tr):
        key = (study.game, study.move_count, tuple((n, i) for n, i in enumerate(study.route) if i), colors)
        if self._key != key:
            self._key = key
            self._current = None
            self.clearContents()
            root = study.game.board()
            moves = list(study.line())
            self.count = len(moves)
            self.offset = 0 if root.turn else 1
            self.setRowCount((self.count + self.offset + 1) // 2)
            self.setColumnWidth(
                0,
                max(44, self.fontMetrics().horizontalAdvance(str(root.fullmove_number + self.rowCount())) + 17),
            )
            for row in range(self.rowCount()):
                item = QTableWidgetItem(f'{row + root.fullmove_number}.')
                item.setForeground(QColor(colors.muted))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.setItem(row, 0, item)
            for ply, notation in moves:
                row, side = divmod(ply - 1 + self.offset, 2)
                item = QTableWidgetItem(notation.split()[-1])
                item.setData(Qt.ItemDataRole.UserRole, ply)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.setItem(row, 1 + side, item)
        self.setHorizontalHeaderLabels(['', tr('White'), tr('Black')])
        if self._current:
            self._current.setBackground(QColor(colors.panel))
            self._current.setForeground(QColor(colors.text))
            self._current = None
        if study.cursor:
            row, side = divmod(study.cursor - 1 + self.offset, 2)
            self._current = self.item(row, 1 + side)
            self._current.setBackground(QColor(colors.action))
            self._current.setForeground(QColor(colors.ink))
            self.setCurrentItem(self._current)
            self.scrollToItem(self._current)
        else:
            # A rewind must also clear the previous activation target. At
            # the root, Enter starts the line with the side actually to move.
            if self.count:
                self.setCurrentCell(0, 1 + self.offset)
            else:
                self.setCurrentCell(-1, -1)
            self.scrollToTop()


class Workspace(QWidget):
    """Persistent widgets. Localization and appearance changes never change the position."""

    def __init__(self, options, language):
        super().__init__()
        self.setObjectName('root')
        self.language = language
        self.options = options
        self._compact = False
        layout = QVBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)
        header = QFrame()
        header.setObjectName('header')
        toolbar = row(4)
        toolbar.setContentsMargins(21, 12, 20, 12)
        header.setLayout(toolbar)
        logo = label()
        logo.setPixmap(vector_icon('logo', '', 38).pixmap(QSize(38, 38), self.devicePixelRatioF()))
        toolbar.addWidget(logo)
        toolbar.addSpacing(5)
        toolbar.addWidget(label('Stockfish Overlay', 'brand'))
        toolbar.addStretch()
        self.new, self.open, self.save, self.fen, self.settings = [button('toolbar') for _ in range(5)]
        self.tools = [
            (self.new, 'new', 'New', 'New study', 'Ctrl+N'),
            (self.open, 'open', 'Open', 'Open study, game or image', 'Ctrl+O'),
            (self.save, 'save', 'Save', 'Save or export', 'Ctrl+S'),
            (self.fen, 'fen', 'FEN', 'Import FEN', 'Ctrl+I'),
            (self.settings, 'settings', 'Settings', 'Study settings', 'Ctrl+,'),
        ]
        for control, *_ in self.tools:
            toolbar.addWidget(control)
        toolbar.addSpacing(6)
        toolbar.addWidget(language.toggle_button)
        layout.addWidget(header)
        self.notice = label('', 'warning', True)
        self.notice.setContentsMargins(24, 8, 24, 0)
        self.notice.setMaximumHeight(56)
        self.notice.hide()
        layout.addWidget(self.notice)

        content = row(20)
        content.setContentsMargins(18, 18, 20, 18)
        layout.addLayout(content, 1)
        left = QVBoxLayout()
        left.setSpacing(9)
        content.addLayout(left, 1)
        headline = row()
        headline.setContentsMargins(5, 0, 4, 0)
        self.turn = label('', 'flag')
        self.game_title = label('', 'title')
        self.game_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.games = QComboBox()
        self.games.setMinimumContentsLength(5)
        self.games.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.copy, self.flip = button('toolbar'), button('toolbar')
        headline.addWidget(self.turn)
        headline.addWidget(self.game_title, 1)
        headline.addWidget(self.games, 1)
        headline.addWidget(self.copy)
        headline.addWidget(self.flip)
        left.addLayout(headline)
        self.board = BoardView(options)
        self.board.setMinimumHeight(232)
        left.addWidget(self.board, 1)
        footer = row(5)
        footer.setContentsMargins(4, 0, 4, 0)
        self.first, self.previous, self.next, self.last = [button() for _ in range(4)]
        self.navigation = [
            (self.first, 'first', 'Go to start', 'Alt+Home'),
            (self.previous, 'back', 'Previous position', 'Alt+Left'),
            (self.next, 'forward', 'Next position', 'Alt+Right'),
            (self.last, 'last', 'Go to end', 'Alt+End'),
        ]
        self.ply = label('', 'muted')
        self.ply.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ply.setMinimumWidth(48)
        for index, (control, *_) in enumerate(self.navigation):
            control.setFixedSize(36, 36)
            footer.addWidget(control)
            if index == 1:
                footer.addWidget(self.ply)
        footer.addSpacing(7)
        self.entry = QLineEdit()
        self.entry.setMaxLength(12)
        self.entry.setMinimumWidth(62)
        self.entry.setClearButtonEnabled(True)
        self.entry.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.play = button('action')
        footer.addWidget(self.entry, 1)
        footer.addWidget(self.play)
        left.addLayout(footer)

        self.scroll = QScrollArea()
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFixedWidth(352)
        body = QWidget()
        body.setObjectName('scroller')
        right = QVBoxLayout(body)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(14)
        analysis, column = panel()
        line = row()
        self.engine_title = label('', 'eyebrow')
        self.inspect = button('toolbar')
        self.analyze = button()
        line.addWidget(self.engine_title)
        line.addStretch()
        line.addWidget(self.inspect)
        line.addWidget(self.analyze)
        column.addLayout(line)
        line = row(12)
        self.value = label('—', 'value')
        line.addWidget(self.value)
        info = QVBoxLayout()
        info.setSpacing(0)
        self.status = label('', 'status', True)
        self.perspective = label('', 'muted', True)
        info.addWidget(self.status)
        info.addWidget(self.perspective)
        line.addLayout(info, 1)
        column.addLayout(line)
        self.candidates = [LineButton(i) for i in (1, 2, 3)]
        for choice in self.candidates:
            column.addWidget(choice)
        self.analysis_hint = label('', 'muted', True)
        self.analysis_hint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        column.addWidget(self.analysis_hint)
        right.addWidget(analysis)

        history, section = panel()
        line = row()
        self.history_title = label('', 'eyebrow')
        self.history_open = button('toolbar')
        line.addWidget(self.history_title)
        line.addStretch()
        line.addWidget(self.history_open)
        section.addLayout(line)
        self.movelist = Moves()
        section.addWidget(self.movelist, 1)
        self.empty_moves = label('', 'muted', True)
        self.empty_moves.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.example = button()
        section.addWidget(self.empty_moves, 1)
        section.addWidget(self.example)
        self.variations = QComboBox()
        section.addWidget(self.variations)
        self.comment = QPlainTextEdit()
        self.comment.setReadOnly(True)
        self.comment.setTabChangesFocus(True)
        self.comment.setFixedHeight(74)
        section.addWidget(self.comment)
        right.addWidget(history, 1)
        self.scroll.setWidget(body)
        content.addWidget(self.scroll)
        self.board.square_focused.connect(self.describe_square)
        self.appearance(options)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.scroll.setFixedWidth(max(294, min(392, round(self.width() * 0.338))))
        compact = self.width() < 940
        if compact != self._compact:
            self._compact = compact
            self._toolbar()

    def _toolbar(self):
        tr = self.language.text
        c = self.colors
        for control, icon, caption, name, shortcut in self.tools:
            control.setIcon(vector_icon(icon, c.text))
            control.setText('' if self._compact and icon in ('new', 'save', 'settings') else tr(caption))
            control.setToolTip(f'{tr(name)} ({shortcut})')
            control.setAccessibleName(tr(name))
        for control, icon, title, shortcut in self.navigation:
            control.setIcon(vector_icon(icon, c.text))
            control.setToolTip(f'{tr(title)} ({shortcut})')
            control.setAccessibleName(tr(title))
        self.flip.setIcon(vector_icon('flip', c.muted))
        self.copy.setIcon(vector_icon('copy', c.muted))
        self.copy.setText('' if self._compact else tr('Copy FEN'))
        self.flip.setText('' if self._compact else tr('Flip'))
        self.copy.setAccessibleName(tr('Copy FEN'))
        self.flip.setAccessibleName(tr('Flip the board'))
        self.copy.setToolTip(tr('Copy FEN') + ' (Ctrl+Shift+C)')
        self.flip.setToolTip(tr('Flip the board') + ' (Ctrl+F)')
        self.entry.setPlaceholderText(tr('Move') if self._compact else tr('Enter a move · Nf3 or g1f3'))

    def appearance(self, options):
        self.options = options
        self.colors = DARK if options.dark else LIGHT
        self.board.configure(options)
        self._toolbar()
        tr = self.language.text
        self.entry.setAccessibleName(tr('Enter a move · Nf3 or g1f3'))
        self.play.setText(tr('Play'))
        self.games.setAccessibleName(tr('Select game'))
        self.engine_title.setText(tr('ANALYSIS'))
        self.inspect.setText(tr('Lines'))
        self.inspect.setAccessibleName(tr('Explore lines'))
        self.inspect.setToolTip(tr('Explore lines') + ' (Ctrl+L, Alt+1–3)')
        self.comment.setAccessibleName(tr('Annotations'))
        self.perspective.setText(tr('From White’s perspective'))
        self.history_title.setText(tr('MOVES'))
        self.history_open.setText(tr('Open history'))
        self.example.setText(tr('Try the example games'))
        self.empty_moves.setText(tr('Click a piece and its destination, or enter a move below the board.'))
        self.movelist.setAccessibleName(tr('Move history'))
        self.variations.setAccessibleName(tr('Choose a continuation'))
        self.board.setAccessibleDescription(
            tr('Use the arrow keys and Space to select a piece and destination. Escape cancels.')
        )
        self.describe_square(self.board.cursor)

    def describe_square(self, square):
        piece = self.board.board.piece_at(square)
        name = (
            'Empty'
            if piece is None
            else ('White ' if piece.color else 'Black ') + chess.piece_name(piece.piece_type)
        )
        description = self.language.text(Message('Study board · {} · {}', chess.square_name(square), name))
        bottom = 'Black at the bottom' if self.board.flipped else 'White at the bottom'
        description += ' · ' + self.language.text(bottom)
        source = self.board.selected
        if source is not None:
            targets = sorted(
                {
                    chess.square_name(move.to_square)
                    for move in self.board.board.legal_moves
                    if move.from_square == source
                }
            )
            options = ', '.join(targets) or self.language.text('No legal moves')
            description += self.language.text(
                Message(' · Selected {} · Targets {}', chess.square_name(source), options)
            )
        self.board.setAccessibleName(description)

    def show_study(self, study, *, rebuild=False):
        tr = self.language.text
        if rebuild:
            self.games.clear()
            for i, game in enumerate(study.games):
                white, black = game.headers['White'], game.headers['Black']
                players = (white, black) not in (('?', '?'), ('White', 'Black'))
                title = f'{white} – {black}' if players else game.headers['Event']
                title = tr('Study') if title == '?' else title
                self.games.addItem(f'{i + 1} · {title}')
            self.games.setVisible(len(study.games) > 1)
            self.game_title.setVisible(len(study.games) == 1)
            self.game_title.setText(title)
            self.game_title.setToolTip(f'<span>{escape(title)}</span>')
        self.games.setCurrentIndex(study.index)
        outcome = game_outcome(study.board)
        self.turn.setText(
            outcome.result() if outcome else tr('White to move' if study.board.turn else 'Black to move')
        )
        self.entry.setEnabled(outcome is None)
        self.play.setEnabled(outcome is None)
        self.previous.setEnabled(study.cursor > 0)
        self.first.setEnabled(study.cursor > 0)
        self.next.setEnabled(bool(study.node.variations))
        self.last.setEnabled(bool(study.node.variations))
        self.variations.clear()
        for i, child in enumerate(study.node.variations):
            prefix = tr('Main line') if i == 0 else tr(Message('Variation {}', i))
            self.variations.addItem(f'{prefix} · {study.board.san(child.move)}')
        self.variations.setVisible(len(study.node.variations) > 1)
        self.variations.setCurrentIndex(study.chosen)
        symbols = {1: '!', 2: '?', 3: '!!', 4: '??', 5: '!?', 6: '?!'}
        marks = ' '.join(symbols.get(n, f'${n}') for n in sorted(study.node.nags))
        comment = ' '.join(filter(None, (marks, study.node.starting_comment, study.node.comment)))
        self.comment.setPlainText(comment)
        self.comment.setVisible(bool(comment))
        self._moves(study)

    def _moves(self, study):
        self.movelist.show_study(study, self.colors, self.language.text)
        empty = self.movelist.count == 0
        self.ply.setText(f'{study.cursor} / {self.movelist.count}')
        self.movelist.setVisible(not empty)
        self.empty_moves.setVisible(empty)
        self.example.setVisible(empty)

    def show_analysis(self, control):
        phase = control.phase
        tr = self.language.text
        c = self.colors
        snapshot = control.snapshot
        if self.board.snapshot is not snapshot:
            self.board.set_snapshot(snapshot)
        score = snapshot.evaluation if snapshot else None
        self.value.setText(score.text if score else '—')
        self.value.setAccessibleName(
            tr(Message('White evaluation · {}', score.text if score else 'No evaluation'))
        )
        lines = snapshot.lines if snapshot else ()
        self.inspect.setVisible(bool(lines))
        for i, button in enumerate(self.candidates):
            button.display(lines[i] if i < len(lines) else None, self.options, tr)
        status = tr(phase.value)
        if lines and lines[0].depth:
            status = tr(Message('Ready · Depth {}', lines[0].depth))
        self.status.setText(status)
        self.status.setStyleSheet(f'color: {c.danger if phase == Phase.ERROR else c.accent};')
        action, icon = 'Pause', 'pause'
        hint = ''
        if phase == Phase.MISSING:
            action, icon = 'Choose engine', 'open'
            hint = 'Select a trusted Stockfish executable for analysis. You can explore positions without an engine.'
        elif phase == Phase.PAUSED:
            action, icon = 'Resume', 'play'
        elif phase == Phase.ERROR:
            action, icon = 'Retry engine', 'play'
            hint = control.error or phase.value
        elif phase == Phase.UNAVAILABLE:
            action, icon = 'Resume', 'play'
            hint = 'Analysis is suspended. Resume to return to the last verified study.'
        elif phase == Phase.TERMINAL:
            hint = snapshot.outcome.termination.name.replace('_', ' ').capitalize()
            if hint == 'Insufficient material' and control.board.pawns:
                hint = 'Dead position'
            if control.error:
                hint = Message('{} · {}', hint, control.error)
        elif phase == Phase.READY:
            hint = 'Select a line to explore its first move.'
            if control.board.can_claim_draw():
                hint = 'A draw can be claimed. Play may continue.'
        self.analysis_hint.setText(tr(hint))
        self.analysis_hint.setVisible(bool(hint))
        self.analyze.setVisible(phase not in (Phase.TERMINAL, Phase.STOPPING))
        self.analyze.setText(tr(action))
        self.analyze.setIcon(vector_icon(icon, c.accent, 15))

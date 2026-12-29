"""Study-specific controls and modal editors. Nothing here can start an engine."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QRectF, QSignalBlocker, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from analysis import Line
from board_view import BoardView, font
from desktop import fit_window
from i18n import Message, translate
from positions import parse_fen, possible_ep_targets
from preferences import LIMITS, Options
from release_info import selected_engine
from study_style import DARK, LIGHT


def label(text='', kind='', wrap=False):
    widget = QLabel()
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(kind)
    widget.setWordWrap(wrap)
    if wrap:
        widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    widget.setText(text)
    return widget


def choose_engine(parent, tr):
    path, _ = QFileDialog.getOpenFileName(
        parent, tr('Select a trusted Stockfish executable'), '', tr('Windows executables (*.exe)')
    )
    if path:
        return selected_engine(path)
    return None


def dialog_buttons(dialog, tr, accept):
    buttons = QDialogButtonBox()
    ok = buttons.addButton(tr(accept), QDialogButtonBox.ButtonRole.AcceptRole)
    ok.setDefault(True)
    ok.setObjectName('action')
    buttons.addButton(tr('Cancel'), QDialogButtonBox.ButtonRole.RejectRole)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    return buttons, ok


class LineButton(QPushButton):
    """A ranked continuation. Clicking explores just its first move."""

    def __init__(self, rank):
        super().__init__()
        self.rank = rank
        self.line = None
        self.setObjectName('candidate')
        self.setFlat(True)
        self.setFixedHeight(63)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hide()

    def display(self, line: Line | None, options: Options, tr):
        self.line = line
        self.setVisible(line is not None)
        if line is None:
            self.setToolTip('')
            self.setAccessibleName('')
            return
        self.colors = DARK if options.dark else LIGHT
        self.rank_color = options.colors[self.rank - 1]
        self.score = line.evaluation.text if line.evaluation else '—'
        self.pv = '  '.join(line.pv[1:]) or tr('End of line')
        description = tr(
            Message(
                'Rank {} · {} · White {} · {}',
                self.rank,
                line.san,
                self.score if line.evaluation else 'No evaluation',
                ' '.join(line.pv),
            )
        )
        self.setAccessibleName(description)
        self.setToolTip(description + '\n' + tr('Play the first move on the study board.'))
        self.update()

    def paintEvent(self, event):
        if self.line is None:
            return
        c = self.colors
        align = Qt.AlignmentFlag
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            p.setPen(QPen(QColor(c.accent if self.hasFocus() else c.border), 2 if self.hasFocus() else 1))
            p.setBrush(QColor(c.hover if self.underMouse() else c.secondary))
            p.drawRoundedRect(rect, 10, 10)
            p.setBrush(QColor(self.rank_color))
            p.setPen(Qt.PenStyle.NoPen)
            chip = QRectF(12, 10, 23, 23)
            p.drawEllipse(chip)
            p.setPen(QColor('#0b171b'))
            p.setFont(font(13, weight=QFont.Weight.Bold))
            p.drawText(chip, align.AlignCenter, str(self.rank))
            primary = QRectF(44, 6, self.width() - 58, 28)
            p.setPen(QColor(c.text))
            p.setFont(font(17))
            p.drawText(primary, align.AlignLeft | align.AlignVCenter, self.line.san)
            p.drawText(primary, align.AlignRight | align.AlignVCenter, self.score)
            p.setFont(font(13))
            p.setPen(QColor(c.muted))
            text = p.fontMetrics().elidedText(self.pv, Qt.TextElideMode.ElideRight, self.width() - 58)
            p.drawText(QRectF(44, 33, self.width() - 58, 23), align.AlignLeft | align.AlignVCenter, text)


class LineDialog(QDialog):
    """Step through a single immutable search result without altering the study."""

    def __init__(self, parent, study, options, lines, index):
        super().__init__(parent)
        self.lines = lines
        self.root = study.board.copy()
        self.flipped = study.flipped
        self.language = options.language
        self.setWindowTitle(translate('Explore lines', self.language))
        body = QHBoxLayout(self)
        body.setContentsMargins(18, 16, 18, 16)
        body.setSpacing(18)
        self.preview = BoardView(replace(options, bar_visible=False, candidates_visible=False))
        self.preview.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.preview.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        body.addWidget(self.preview, 1)
        controls = QVBoxLayout()
        controls.setSpacing(9)
        controls.addWidget(label(translate('Explore lines', self.language), 'title'))
        self.ranks = QComboBox()
        self.ranks.setAccessibleName(translate('Choose a candidate move', self.language))
        for rank, line in enumerate(lines, 1):
            value = line.evaluation.text if line.evaluation else '—'
            self.ranks.addItem(f'{rank}  ·  {line.san}    {value}')
            if line.evaluation is None:
                self.ranks.setItemData(
                    rank - 1,
                    f'{rank} · {line.san} · ' + translate('No evaluation', self.language),
                    Qt.ItemDataRole.AccessibleTextRole,
                )
        self.ranks.setCurrentIndex(index)
        self.ranks.currentIndexChanged.connect(self.load_line)
        controls.addWidget(self.ranks)
        controls.addWidget(label(translate('From White’s perspective', self.language), 'muted'))
        self.moves = QListWidget()
        self.moves.setAccessibleName(translate('Principal variation', self.language))
        self.moves.currentRowChanged.connect(self.jump)
        self.moves.setFixedWidth(210)
        controls.addWidget(self.moves, 1)
        close = QPushButton(translate('Close', self.language))
        close.clicked.connect(self.accept)
        controls.addWidget(close)
        body.addLayout(controls)
        fit_window(self, 716, 446)
        self.load_line(index)
        self.moves.setFocus()

    def load_line(self, index):
        board = self.root.copy()
        self.positions = [board.copy(stack=False)]
        self.moves.clear()
        self.moves.addItem(translate('Current position', self.language))
        for san in self.lines[index].pv:
            prefix = '.' if board.turn else '...'
            self.moves.addItem(f'{board.fullmove_number}{prefix}  {san}')
            board.push_san(san)
            self.positions.append(board.copy(stack=1))
        self.moves.setCurrentRow(min(1, len(self.positions) - 1))

    def jump(self, row):
        if 0 <= row < len(self.positions):
            self.preview.set_position(self.positions[row], self.flipped)
            self.preview.setAccessibleName(self.positions[row].fen(en_passant='fen'))


class SettingsDialog(QDialog):
    def __init__(self, parent, options, binary, bundled):
        super().__init__(parent)
        self.options = options
        self.binary = binary
        self.bundled = bundled
        self.reference: Path | None = None
        self.controls = {}
        tr = self.tr_text
        self.setWindowTitle(tr('Study settings'))
        self.setMinimumSize(480, 336)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)
        tabs = QTabWidget()
        layout.addWidget(tabs)

        def page(name):
            widget = QWidget()
            widget.setObjectName('preference')
            form = QFormLayout(widget)
            form.setContentsMargins(20, 20, 20, 20)
            form.setVerticalSpacing(12)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(widget)
            tabs.addTab(scroll, tr(name))
            return form

        def flag(group, key, title):
            box = QCheckBox(tr(title))
            box.setChecked(getattr(options, key))
            self.controls[key] = box
            group.addRow(box)

        def number(group, key, title, suffix=''):
            edit = QSpinBox()
            edit.setRange(*LIMITS[key])
            edit.setValue(getattr(options, key))
            edit.setSuffix(suffix)
            edit.setAccessibleName(tr(title))
            self.controls[key] = edit
            group.addRow(tr(title), edit)
            return edit

        appearance = page('Board')
        flag(appearance, 'dark', 'Dark theme')
        flag(appearance, 'bar_visible', 'Show evaluation bar')
        flag(appearance, 'bar_right', 'Place the bar on the right')
        number(appearance, 'bar_width', 'Bar width', ' px')
        appearance.addRow(
            label(tr('White is positive. Bar height is a visual scale, not a win probability.'), 'muted', True)
        )
        candidates = page('Candidates')
        flag(candidates, 'candidates_visible', 'Show arrows and labels on the board')
        flag(candidates, 'alternative_colors', 'Use blue, orange and purple ranks')
        number(candidates, 'candidate_count', 'Candidate moves')
        number(candidates, 'indicator_width', 'Arrow width', ' px')
        number(candidates, 'opacity', 'Arrow opacity', '%')
        number(candidates, 'label_size', 'Label size', ' px')
        candidates.addRow(
            label(tr('Ranks compare moves for the side to move. Third place can still be good.'), 'muted', True)
        )
        resources = page('Engine')
        chooser = QHBoxLayout()
        self.path_label = label('', 'muted', True)
        self.path_label.setMaximumWidth(260)
        self.update_engine()
        chooser.addWidget(self.path_label, 1)
        browse = QPushButton(tr('Browse…'))
        browse.clicked.connect(self.browse)
        chooser.addWidget(browse)
        if bundled is not None:
            reset = QPushButton(tr('Bundled'))
            reset.clicked.connect(self.use_bundled)
            chooser.addWidget(reset)
        resources.addRow(chooser)
        seconds = QDoubleSpinBox()
        seconds.setRange(0.1, 30)
        seconds.setDecimals(2)
        seconds.setSingleStep(0.1)
        seconds.setValue(options.time_ms / 1000)
        seconds.setSuffix(tr(' s'))
        seconds.setAccessibleName(tr('Time limit'))
        self.controls['time_ms'] = seconds
        resources.addRow(tr('Time limit'), seconds)
        depth = number(resources, 'depth', 'Depth limit')
        depth.setSpecialValueText(tr('Time only'))
        number(resources, 'threads', 'Engine threads')
        number(resources, 'hash_mb', 'Hash memory', ' MB')
        resources.addRow(
            label(
                tr(
                    'Search stops at the first limit. Only run trusted programs. A custom engine is used for this session only.'
                ),
                'muted',
                True,
            )
        )
        images = page('Images')
        images.addRow(label(tr('Piece theme reference image'), 'title'))
        images.addRow(
            label(
                tr(
                    'For unfamiliar pieces, choose a separate picture of the standard starting position. Either side may face you.'
                ),
                'muted',
                True,
            )
        )
        self.reference_button = QPushButton(tr('Choose a piece theme image…'))
        self.reference_button.clicked.connect(self.choose_reference)
        images.addRow(self.reference_button)
        self.reference_name = label('', 'muted', True)
        images.addRow(self.reference_name)
        self.recalibrate = QCheckBox(tr('Relearn a mislabeled set from scratch'))
        self.recalibrate.hide()
        images.addRow(self.recalibrate)
        images.addRow(
            label(
                tr(
                    'Apply replaces the shared piece reference for study and tracking. Check every starting square first. The image is not saved.'
                ),
                'muted',
                True,
            )
        )
        buttons, _ = dialog_buttons(self, tr, 'Apply')
        layout.addWidget(buttons)
        fit_window(self, 512, 520)

    def tr_text(self, text):
        return translate(text, self.options.language)

    def update_engine(self):
        self.path_label.setText(self.binary.path.name if self.binary else self.tr_text('Choose an engine'))
        self.path_label.setToolTip(str(self.binary.path) if self.binary else '')

    def browse(self):
        choice = choose_engine(self, self.tr_text)
        if choice:
            self.binary = choice
            self.update_engine()

    def use_bundled(self):
        self.binary = self.bundled
        self.update_engine()

    def choose_reference(self):
        tr = self.tr_text
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr('Choose a standard starting position'),
            '',
            tr('Images (*.png *.jpg *.jpeg *.bmp *.webp *.gif)'),
        )
        if path:
            self.reference = Path(path)
            self.reference_name.setText(self.reference.name)
            self.recalibrate.setChecked(False)
            self.recalibrate.show()

    def values(self):
        changes = {}
        for key, widget in self.controls.items():
            if isinstance(widget, QCheckBox):
                changes[key] = widget.isChecked()
            elif key == 'time_ms':
                changes[key] = round(widget.value() * 1000)
            else:
                changes[key] = widget.value()
        return replace(self.options, **changes)


class PositionDialog(QDialog):
    """Validate a complete position before replacing a study. Never launch a search here."""

    def __init__(self, parent, options, choices, *, from_image=False):
        super().__init__(parent)
        self.options = options
        self.choices = choices
        self.from_image = from_image
        self._confirmed_no_ep = False
        self.result_board = None
        self.flipped = choices[0].flipped
        tr = self.tr_text
        self.setWindowTitle(tr('Verify position' if from_image else 'Import FEN'))
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        body = QHBoxLayout()
        self.preview = BoardView(replace(options, bar_visible=False, candidates_visible=False))
        self.preview.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.preview.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.preview_area = QStackedWidget()
        self.preview_area.setMaximumSize(390, 390)
        self.preview_area.addWidget(self.preview)
        self.unavailable = label(tr('Position unavailable'), 'panel', True)
        self.unavailable.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_area.addWidget(self.unavailable)
        body.addWidget(self.preview_area)
        form = QVBoxLayout()
        form.setSpacing(7)
        form.addWidget(label(tr('Verify position' if from_image else 'Import FEN'), 'title'))
        if from_image:
            form.addWidget(
                label(
                    tr(
                        'Check the pieces, orientation, side, rights and clocks. A picture cannot establish the full history.'
                    ),
                    'muted',
                    True,
                )
            )
        self.verified = QCheckBox(tr('I checked the position against the image.'))
        self.verified.toggled.connect(self.validate)
        self.assumption = label(
            tr(
                'Unfamiliar pieces. The preview assumes a standard opening. Verify every piece or correct the FEN.'
            ),
            'warning',
            True,
        )
        form.addWidget(self.assumption)
        self.orientation = QComboBox()
        self.orientation.setAccessibleName(tr('Orientation'))
        for choice in choices:
            self.orientation.addItem(tr('Black at the bottom' if choice.flipped else 'White at the bottom'))
        form.addWidget(self.orientation)
        self.orientation.setVisible(len(choices) > 1)
        if len(choices) > 1:
            self.orientation.setPlaceholderText(tr('Choose the bottom side'))
            self.orientation.setCurrentIndex(-1)
        self.orientation.currentIndexChanged.connect(self.load_choice)
        self.side = QComboBox()
        self.side.setAccessibleName(tr('Side to move'))
        self.side.addItems([tr('Choose the side to move'), tr('White to move'), tr('Black to move')])
        form.addWidget(self.side)
        self.side.currentIndexChanged.connect(self.set_turn)
        self.en_passant = QComboBox()
        self.en_passant.setAccessibleName(tr('En passant target'))
        self.en_passant.currentIndexChanged.connect(self.set_en_passant)
        self.en_passant.hide()
        form.addWidget(self.en_passant)
        form.addWidget(label(tr('Complete FEN'), 'eyebrow'))
        self.fen = QPlainTextEdit()
        self.fen.setAccessibleName(tr('Complete FEN'))
        self.fen.setTabChangesFocus(True)
        self.fen.setFixedHeight(92)
        self.fen.textChanged.connect(self.position_changed)
        form.addWidget(self.fen)
        form.addWidget(self.verified)
        self.warning = label('', 'warning', True)
        form.addWidget(self.warning)
        form.addStretch()
        body.addLayout(form, 1)
        root.addLayout(body)
        buttons, self.ok = dialog_buttons(self, tr, 'Use position')
        root.addWidget(buttons)
        fit_window(self, 772, 456)
        self.load_choice(self.orientation.currentIndex())
        if not from_image:
            self.fen.setFocus()
            self.fen.selectAll()

    def tr_text(self, text):
        return translate(text, self.options.language)

    def load_choice(self, index):
        self.side.setEnabled(index >= 0)
        self.fen.setEnabled(index >= 0)
        if index < 0:
            self.verified.hide()
            self.assumption.hide()
            self.fen.clear()
            self.validate()
            return
        choice = self.choices[index]
        self.verified.setVisible(choice.learned_start)
        self.assumption.setVisible(choice.learned_start)
        fields = choice.board.fen(en_passant='fen').split()
        if choice.unknown_turn:
            fields[1] = '?'
        self.flipped = choice.flipped
        self.fen.setPlainText(' '.join(fields))
        self.position_changed()

    def position_changed(self, *, confirmed_no_ep=False):
        self._confirmed_no_ep = confirmed_no_ep
        with QSignalBlocker(self.verified):
            self.verified.setChecked(False)
        self.validate()

    def set_turn(self, index):
        fields = self.fen.toPlainText().split()
        if len(fields) == 6:
            fields[1] = ('?', 'w', 'b')[index]
            # A valid double push can be recorded even without a capture.
            # It belongs to just one side, including when the picker is hidden.
            target = fields[3]
            if (
                self.from_image
                and len(target) == 2
                and target[0] in 'abcdefgh'
                and target[1] in '36'
                and target[1] != ('?', '6', '3')[index]
            ):
                fields[3] = '-'
            self.fen.setPlainText(' '.join(fields))
        self.validate()

    def set_en_passant(self, index):
        fields = self.fen.toPlainText().split()
        if self.en_passant.isHidden() or len(fields) != 6:
            return
        target = self.en_passant.itemData(index)
        fields[3] = target or '-'
        with QSignalBlocker(self.fen):
            self.fen.setPlainText(' '.join(fields))
        self.position_changed(confirmed_no_ep=target == '-')

    def needs_ep_confirmation(self, board, target):
        # A picture cannot distinguish an expired right from a double push.
        # A FEN supplied directly by the user already states the right.
        targets = possible_ep_targets(board) if self.from_image else ()
        if not targets or (target != '-' and target not in targets):
            self.en_passant.hide()
            return False
        with QSignalBlocker(self.en_passant):
            self.en_passant.clear()
            self.en_passant.addItem(self.tr_text('Confirm en passant'))
            self.en_passant.addItem(self.tr_text('No en passant capture'), '-')
            for square in targets:
                self.en_passant.addItem(f'{self.en_passant.accessibleName()} · {square}', square)
            if target != '-' or self._confirmed_no_ep:
                self.en_passant.setCurrentIndex(self.en_passant.findData(target))
        self.en_passant.show()
        return self.en_passant.currentIndex() == 0

    def validate(self):
        text = self.fen.toPlainText()
        fields = text.split()
        turn = fields[1] if len(fields) == 6 else ''
        with QSignalBlocker(self.side):
            self.side.setCurrentIndex({'w': 1, 'b': 2}.get(turn, 0))
        index = self.orientation.currentIndex()
        try:
            if index < 0:
                raise ValueError('Choose the bottom side')
            if turn == '?':
                raise ValueError('Choose the side to move')
            self.result_board = parse_fen(text)
        except ValueError as error:
            self.result_board = None
            self.en_passant.hide()
            self.warning.setText(self.tr_text(error))
            self.warning.show()
            # An image can establish the placement while the turn remains
            # undecided. Never present a previous edit as the current diagram.
            if index >= 0 and turn == '?' and fields[0] == self.choices[index].board.board_fen():
                choice = self.choices[index]
                self.preview.set_position(choice.board, self.flipped)
                self.preview.setAccessibleName(f'{fields[0]} · {self.warning.text()}')
                self.preview_area.setCurrentWidget(self.preview)
            else:
                self.preview_area.setCurrentWidget(self.unavailable)
        else:
            self.preview.set_position(self.result_board, self.flipped)
            self.preview.setAccessibleName(self.result_board.fen(en_passant='fen'))
            self.preview_area.setCurrentWidget(self.preview)
            self.warning.clear()
            self.warning.hide()
            if self.needs_ep_confirmation(self.result_board, fields[3]):
                self.result_board = None
                self.preview.setAccessibleName(f'{fields[0]} · {self.tr_text("Confirm en passant")}')
            if self.choices[index].learned_start and not self.verified.isChecked():
                self.result_board = None
        self.ok.setEnabled(self.result_board is not None)

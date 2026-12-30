"""The tester's Cues tab: which cue plays which scene, and what's playing.

The sound-mode grid has a cell per LOW × HIGH mode; the Dual toggle shows the
cues sent while dual mode is on instead (one with no scene of its own plays
its plain cell's, ASSUMPTION(Q41), shown greyed). Below it, a cell per
keyboard key. Each cell picks a scene or none, saved at once. The playing
cue's cell is highlighted live (a mode cue's in both views), and Blackout
darkens the show until the next cue (ASSUMPTION(Q50)).

The tab never overrides the output (it always sends (1, []): the show plays),
and never writes files: it emits the edited book and MainWindow saves it
(App.save_scenes), then hands the tab the new book. Design:
docs/design/d3-scenes.md (GUI); plan: docs/plans/task-20-cue-grid.md.
"""

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from ..core.cues import KEY_COUNT, MODES, KeyCue, ModeCue
from ..fixtures import SceneBook
from ..fixtures.scenes import parse_cue_key
from ..midi.key_map import KEY_NAMES
from . import theme
from .panel_style import label
from .scenes_tab import KEEP_LABELS
from .widgets import Card, ElidedComboBox, ElidedLabel, ProblemLine, fill_combo, scroll_safe_combo, set_props, set_role

NONE         = '—'          # a cell with no scene
KEY_COLUMNS  = 3            # 16 rows; four would leave a cell too narrow for most scene names
HEADER_W     = 40           # the LOW n row headers and the key labels (SPACE, ENTER)
MIN_CHARS    = 3            # a cell can shrink to this (it elides; the open list shows names whole)
STALL_TIP    = 'Also plays when the audio input stalls'
NO_DUAL_TIP  = 'The quiet cue has no dual variant: dual mode plays this cell'
DUAL_NOTE    = "Off: the plain cues. On: the cues sent while dual mode is on; one with no scene plays its plain cell's"
KEYS_NOTE    = 'Keys play while Sound Mode is off'
NOTHING_YET  = 'Nothing playing yet'


def mode_key(low: int, high: int, dual: bool) -> str:
    """The cue key a mode cell edits: 'L2H0', or 'L2H0D' in the dual view
    (the quiet cell is 'L0H0' in both: it has no dual variant)."""
    return f'L{low}H{high}' + ('D' if dual and (low, high) != (0, 0) else '')


def cell_name(low: int, high: int) -> str:
    return f'LOW {low} × HIGH {high}'


def key_label(index: int) -> str:
    """The key's name as the grid shows it: '1', 'Q', 'TAB', 'SPACE'."""
    return KEY_NAMES[index].upper()


class CuesTab(QWidget):
    """The Cues tab (see the module docstring). A tester tab:

        channels_changed(int, list) — always (1, []): it never overrides the show
        resend()                    — emit channels_changed
        reset()                     — Dual off, without emitting

    and an editor that never writes files:

        book_edited(SceneBook, str) — the edited book, and what changed (for the log)
        blackout_requested()        — Blackout was clicked

    set_book() gives it the scenes (again after each save); show_playing()
    the cue and scene playing; show_problem() why a save failed.
    """

    channels_changed   = pyqtSignal(int, list)
    book_edited        = pyqtSignal(object, str)
    blackout_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._book = SceneBook()
        self._playing = ''                                   # the key of the cue playing; '' for none
        self._mode_cells: dict[tuple[int, int], ElidedComboBox] = {}
        self._key_cells: list[ElidedComboBox] = []
        self._build()
        self._fill_all()

    # ── Layout ───────────────────────────────────────────────────────────

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(6)
        self._status = ElidedLabel(NOTHING_YET)
        set_role(self._status, 'status')
        top.addWidget(self._status, stretch=1)
        self._blackout = QPushButton('Blackout')
        self._blackout.setFixedHeight(22)
        set_role(self._blackout, 'small-button')
        self._blackout.setToolTip('Dark now, until the next cue')
        self._blackout.clicked.connect(self.blackout_requested)
        top.addWidget(self._blackout)
        root.addLayout(top)

        body_widget = QWidget()
        body = QVBoxLayout(body_widget)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(theme.GAP)
        scroll = QScrollArea()
        set_role(scroll, 'plain-scroll')
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(body_widget)
        root.addWidget(scroll, stretch=1)

        body.addWidget(self._mode_card())
        body.addWidget(self._keys_card())
        self._problem = ProblemLine()
        self._problem.hide()
        body.addWidget(self._problem)
        body.addStretch(1)

    def _mode_card(self) -> Card:
        card = Card('SOUND MODE', tone='dim')
        row = QHBoxLayout()
        row.setSpacing(6)
        self._dual = QPushButton('Dual')
        self._dual.setCheckable(True)
        self._dual.setFixedHeight(22)
        set_role(self._dual, 'small-button')
        self._dual.setToolTip('Show the cues sent while dual mode is on')
        self._dual.toggled.connect(lambda _on: self._fill_mode_cells())
        row.addWidget(self._dual)
        note = QLabel(DUAL_NOTE)
        note.setWordWrap(True)
        set_role(note, 'status')
        row.addWidget(note, stretch=1)
        card.addLayout(row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(4)
        for high in range(MODES):
            header = label(f'HIGH {high}')
            header.setAlignment(Qt.AlignCenter)
            grid.addWidget(header, 0, high + 1)
        for low in range(MODES):
            header = label(f'LOW {low}')
            header.setFixedWidth(HEADER_W)
            grid.addWidget(header, low + 1, 0)
            for high in range(MODES):
                combo = self._cell()
                combo.currentIndexChanged.connect(lambda _i, low=low, high=high: self._mode_chosen(low, high))
                self._mode_cells[low, high] = combo
                grid.addWidget(combo, low + 1, high + 1)
        for column in range(1, MODES + 1):
            grid.setColumnStretch(column, 1)
        card.addLayout(grid)
        return card

    def _keys_card(self) -> Card:
        card = Card('KEYS', tone='dim')
        note = QLabel(KEYS_NOTE)
        set_role(note, 'status')
        card.addWidget(note)
        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(4)
        self._key_labels: list[QLabel] = []
        rows = -(-KEY_COUNT // KEY_COLUMNS)
        for index in range(KEY_COUNT):
            column, row = divmod(index, rows)                  # cue order runs down each column
            name = label(key_label(index))
            name.setFixedWidth(HEADER_W)
            name.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            combo = self._cell()
            combo.currentIndexChanged.connect(lambda _i, index=index: self._key_chosen(index))
            self._key_labels.append(name)
            self._key_cells.append(combo)
            grid.addWidget(name, row, 2 * column)
            grid.addWidget(combo, row, 2 * column + 1)
        for column in range(KEY_COLUMNS):
            grid.setColumnStretch(2 * column + 1, 1)
        card.addLayout(grid)
        return card

    @staticmethod
    def _cell() -> ElidedComboBox:
        combo = scroll_safe_combo()
        combo.setMinimumContentsLength(MIN_CHARS)
        return combo

    # ── The book ─────────────────────────────────────────────────────────

    def set_book(self, book: SceneBook):
        """The scenes and their cues: every cell shows its cue's scene; a
        problem shown is hidden."""
        self._book = book
        self.show_problem('')

    def _fill_all(self):
        self._fill_mode_cells()
        for index, combo in enumerate(self._key_cells):
            self._fill(combo, f'K{index}', KeyCue(index))

    def _fill_mode_cells(self):
        dual = self._dual.isChecked()
        for (low, high), combo in self._mode_cells.items():
            quiet = (low, high) == (0, 0)
            self._fill(combo, mode_key(low, high, dual), ModeCue(low, high, dual and not quiet),
                       inherit=dual and not quiet)
            set_props(combo, quiet='true' if quiet else '')
            combo.setEnabled(not (dual and quiet))
            if quiet:
                combo.setToolTip(f'{combo.toolTip()}\n{NO_DUAL_TIP if dual else STALL_TIP}')

    def _fill(self, combo: ElidedComboBox, key: str, cue: ModeCue | KeyCue, inherit: bool = False):
        """Refill one cell for cue `key`: its scene, or none; `inherit`: a
        dual cell with none shows its plain cell's scene greyed (Q41)."""
        name = self._book.cues.get(key)
        fill_combo(combo, [(NONE, None)] + [(n, n) for n in self._book.names], current=name, fallback_row=0)
        tips = [self._cue_text(key, cue)]
        mark = ''
        if name is None and inherit:
            plain = self._book.for_cue(cue)
            if plain is not None:
                combo.setItemText(0, f'({plain.name})')
                combo.setItemData(0, QColor(theme.TEXT_MUTED), Qt.ForegroundRole)
                tips.append(f"No scene of its own: plays {cell_name(cue.low, cue.high)}'s")
                mark = 'inherited'
        elif name is not None:
            keep = self._book.scene(name).keep
            if keep != 'nothing':
                tips.append(f'{KEEP_LABELS[keep]}: a change on top of the look playing')
                mark = 'keep'
        combo.setToolTip('\n'.join(tips))
        set_props(combo, mark=mark, playing='true' if self._is_playing(cue) else '')

    @staticmethod
    def _cue_text(key: str, cue: ModeCue | KeyCue) -> str:
        if isinstance(cue, KeyCue):
            return f'{key}: the {key_label(cue.index)} key'
        return f'{key}: {cell_name(cue.low, cue.high)}{", dual mode" if cue.dual else ""}'

    # ── Choosing ─────────────────────────────────────────────────────────

    def _mode_chosen(self, low: int, high: int):
        self._chosen(self._mode_cells[low, high], mode_key(low, high, self._dual.isChecked()))

    def _key_chosen(self, index: int):
        self._chosen(self._key_cells[index], f'K{index}')

    def _chosen(self, combo: ElidedComboBox, key: str):
        name = combo.currentData()
        if name == self._book.cues.get(key):
            return                                  # e.g. none chosen on a cell with none (or inheriting)
        change = f'mapped {key} to "{name}"' if name is not None else f'cleared {key}'
        self.book_edited.emit(self._book.with_cue(key, name), change)

    def show_problem(self, text: str):
        """Show why something couldn't be done ('' hides it), e.g. a failed
        save; every cell shows the book's value again."""
        self._problem.setText(text)
        self._problem.setVisible(bool(text))
        self._fill_all()

    # ── What's playing ───────────────────────────────────────────────────

    def show_playing(self, cue_key: str, scene_name: str):
        """The cue and scene playing (App.scene_changed): the status line, and
        the cue's cell highlighted (a mode cue's LOW × HIGH cell in both
        views). ('', ''): dark."""
        self._playing = cue_key
        if scene_name:
            self._status.setText(f'Playing: {scene_name}' + (f' ({cue_key})' if cue_key else ''))
        else:
            self._status.setText('Dark')
        for (low, high), combo in self._mode_cells.items():
            set_props(combo, playing='true' if self._is_playing(ModeCue(low, high)) else '')
        for index, combo in enumerate(self._key_cells):
            set_props(combo, playing='true' if self._is_playing(KeyCue(index)) else '')

    def _is_playing(self, cue: ModeCue | KeyCue) -> bool:
        if not self._playing:
            return False
        playing = parse_cue_key(self._playing)
        if isinstance(cue, ModeCue):
            return isinstance(playing, ModeCue) and (playing.low, playing.high) == (cue.low, cue.high)
        return isinstance(playing, KeyCue) and playing.index == cue.index

    # ── The tester-tab protocol ──────────────────────────────────────────

    def resend(self):
        self.channels_changed.emit(1, [])

    def reset(self):
        """Dual off (the plain cues shown); emits nothing."""
        self._dual.blockSignals(True)
        self._dual.setChecked(False)
        self._dual.blockSignals(False)
        self._fill_mode_cells()

    # ── Read-backs (for tests) ───────────────────────────────────────────

    def mode_cell(self, low: int, high: int) -> ElidedComboBox:
        return self._mode_cells[low, high]

    def key_cell(self, index: int) -> ElidedComboBox:
        return self._key_cells[index]

    def key_labels(self) -> list[str]:
        return [name.text() for name in self._key_labels]

    def dual(self) -> bool:
        return self._dual.isChecked()

    def set_dual(self, on: bool):
        """Toggle Dual, as a click would."""
        self._dual.setChecked(on)

    def click_blackout(self):
        self._blackout.click()

    def playing_text(self) -> str:
        return self._status.text()

    def problem(self) -> str:
        return self._problem.text() if not self._problem.isHidden() else ''

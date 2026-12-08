"""The tester's Attributes tab: drive one patched fixture through its
binding, attribute by attribute, live.

Everything shown is built from the chosen fixture's renderer, so the tab
works the same for any laser: a row for each attribute it supports, one
column per layer it has, its own choices in each dropdown, its extras in
THIS LASER, and its own pattern channels in the untagged pattern picker.

Nothing is in a fixture's state until you touch it: an untouched control
shows '—' and the fixture keeps its default there. Untagged patterns (raw
pattern-channel values) are for testing only; content asks for patterns by
category and scales (see fixtures/renderer.py). The pattern cell (and its
untagged picker) is in pattern_cell.py.
"""

from dataclasses import dataclass, field
from typing import Any

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSlider, QSizePolicy, QVBoxLayout, QWidget,
)

from ..fixtures import AttrKey, Kind, Renderer, Rig, Vocabulary
from ..fixtures.attributes import DEFAULT_LAYER
from ..fixtures.mappings import OFF_CHOICES
from . import theme
from .panel_style import attribute_label, choice_label, label
from .pattern_cell import PatternCell
from .widgets import Card, SectionTitle, scroll_safe, scroll_safe_combo, select_data, set_props, set_role

LABEL_W   = 104     # the attribute names' column
READOUT_W = 56      # '+100%', 'ignored' in the mono font
GAP       = 12      # between the grid's columns
SNAP      = 3       # a bipolar slider within ±3 % of the centre snaps to it

# Where each core attribute goes; core attributes not listed go to MOTION,
# a binding's extras (x_…) to THIS LASER
CARDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ('SHAPE',    ('size', 'zoom', 'rot_x', 'rot_y', 'rot_z')),
    ('POSITION', ('pos_x', 'pos_y', 'move_x', 'move_y')),
    ('COLOUR',   ('color', 'color_effect', 'color_speed', 'gradient_speed')),
    ('MOTION',   ('spin_x', 'spin_y', 'spin_z', 'zoom_motion', 'zoom_style', 'wave_x', 'wave_y', 'strobe',
                  'draw_style', 'scan_speed')),
)
EXTRAS_CARD = 'THIS LASER'
TOP_ROW     = ('power',)            # shown as the Power toggle, not in the grid
NOT_SHOWN   = (Kind.EVENT,)         # events (blackout) are for scenes

_WARNING  = 'Values go out live. Keep the laser aimed safely before changing anything.'
_EMPTY    = 'No fixtures patched yet: add one in Settings → DMX.'
_IGNORED  = 'Ignored: another setting on the same channel wins (it comes first in the binding).'


# ── Cells: one attribute on one layer ───────────────────────────────────────

class _Cell(QWidget):
    """A control for one attribute on one layer. value() is None while unset.
    Cells take their column's width, so every layer's column is as wide."""

    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def value(self) -> Any:
        raise NotImplementedError

    def set_value(self, value: Any):
        """Show `value` (None: unset) without emitting."""
        raise NotImplementedError

    def set_ignored(self, ignored: bool):
        raise NotImplementedError


class _SliderCell(_Cell):
    """continuous: 0–100 %; bipolar: −100…+100 %, snapping to 0 near the centre."""

    def __init__(self, bipolar: bool, tip: str):
        super().__init__()
        self.bipolar = bipolar
        self._set = False
        self._ignored = False
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.slider = scroll_safe(QSlider(Qt.Horizontal))
        self.slider.setRange(-100 if bipolar else 0, 100)
        self.slider.setPageStep(10)
        self.slider.setToolTip(tip)
        self.slider.valueChanged.connect(self._moved)
        self.readout = QLabel()
        self.readout.setFixedWidth(READOUT_W)
        self.readout.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        set_role(self.readout, 'readout')
        row.addWidget(self.slider, stretch=1)
        row.addWidget(self.readout)
        self._show()

    def _moved(self, position: int):
        if self.bipolar and position != 0 and abs(position) <= SNAP:
            self.slider.blockSignals(True)
            self.slider.setValue(0)
            self.slider.blockSignals(False)
        self._set = True
        self._show()
        self.changed.emit()

    def value(self) -> float | None:
        return self.slider.value() / 100 if self._set else None

    def set_value(self, value: float | None):
        self.slider.blockSignals(True)
        self._set = value is not None
        self.slider.setValue(round(value * 100) if value is not None else 0)
        self.slider.blockSignals(False)
        self._show()

    def set_ignored(self, ignored: bool):
        if ignored != self._ignored:
            self._ignored = ignored
            self._show()

    def _show(self):
        position = self.slider.value()
        if self._ignored:
            text = 'ignored'
        elif not self._set:
            text = '—'
        elif self.bipolar and position:
            text = f'{position:+d}%'
        else:
            text = f'{position}%'
        self.readout.setText(text)
        self.readout.setToolTip(_IGNORED if self._ignored else '')
        set_props(self.readout, state='ignored' if self._ignored else '')


class _OptionCell(_Cell):
    """A dropdown: '—' (unset), then the choices this fixture offers."""

    def __init__(self, choices: list[str], tip: str):
        super().__init__()
        self._tip = tip
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.combo = scroll_safe_combo([('—', None)] + [(choice_label(c), c) for c in choices], tip)
        self.combo.currentIndexChanged.connect(lambda _index: self.changed.emit())
        row.addWidget(self.combo)

    def value(self) -> str | None:
        return self.combo.currentData()

    def set_value(self, value: str | None):
        select_data(self.combo, value, fallback_row=0, quiet=True)

    def set_ignored(self, ignored: bool):
        set_props(self.combo, state='ignored' if ignored else '')
        self.combo.setToolTip(_IGNORED if ignored else self._tip)


# ── The tab ─────────────────────────────────────────────────────────────────

@dataclass
class _FixtureState:
    """What's set on one fixture while the window is open."""

    type:   str
    values: dict[AttrKey, Any] = field(default_factory=dict)
    raw:    dict[str, dict[str, int]] = field(default_factory=dict)    # layer → untagged pattern


class AttributeTester(QWidget):
    """The Attributes tab (see the module docstring). A tester tab:

        channels_changed(int, list) — the chosen fixture's first channel and
                                      values; (1, []) when there's nothing to send
        resend()                    — emit channels_changed for what's shown
        reset()                     — every fixture back to unset, without emitting

    set_rig() gives it the patch and what renders it (and the pattern words);
    call it again whenever they change.
    """

    channels_changed = pyqtSignal(int, list)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._rig: Rig | None = None
        self._vocabulary = Vocabulary()
        self._states: dict[str, _FixtureState] = {}
        self._cells: dict[AttrKey, _Cell] = {}
        self._patterns: dict[str, PatternCell] = {}
        self._build()
        self._show_fixture(None)

    # ── Layout ───────────────────────────────────────────────────────────

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(6)
        self._fixture_label = label('Fixture')
        set_role(self._fixture_label, 'label', tone='light')
        top.addWidget(self._fixture_label)
        self._fixture = scroll_safe_combo([], 'Which patched fixture to drive (Settings → DMX)')
        self._fixture.setMinimumWidth(180)
        self._fixture.currentIndexChanged.connect(self._fixture_chosen)
        top.addWidget(self._fixture)
        top.addSpacing(8)
        self._power_label = label('Power')
        set_role(self._power_label, 'label', tone='light')
        top.addWidget(self._power_label)
        self._power = QPushButton('OFF')
        self._power.setCheckable(True)
        self._power.setFixedHeight(22)
        set_role(self._power, 'small-button')
        self._power.setToolTip('Laser output off or on')
        self._power.toggled.connect(self._power_toggled)
        top.addWidget(self._power)
        top.addStretch(1)
        self._reset_btn = QPushButton('Reset')
        set_role(self._reset_btn, 'small-button')
        self._reset_btn.setToolTip('Every attribute of this fixture back to unset (its defaults)')
        self._reset_btn.clicked.connect(self._reset_fixture)
        top.addWidget(self._reset_btn)
        root.addLayout(top)

        warning = QLabel(_WARNING)
        warning.setObjectName('Warning')
        set_role(warning, 'warning')
        warning.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        root.addWidget(warning)

        self._empty = QLabel(_EMPTY)
        set_role(self._empty, 'status')
        self._empty.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._empty.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)   # takes the grid's room
        root.addWidget(self._empty)

        self._header = QHBoxLayout()
        self._header.setSpacing(GAP)
        self._header_widget = QWidget()
        self._header_widget.setLayout(self._header)
        root.addWidget(self._header_widget)

        self._scroll = QScrollArea()
        set_role(self._scroll, 'plain-scroll')
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QScrollArea.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.verticalScrollBar().rangeChanged.connect(self._fit_header)
        root.addWidget(self._scroll, stretch=1)

    def _build_grid(self, renderer: Renderer, state: _FixtureState):
        """Cards of rows for `renderer`'s attributes, showing `state`."""
        self._cells, self._patterns = {}, {}
        content = QWidget()
        v = QVBoxLayout(content)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(theme.GAP)
        layers = renderer.layers

        if renderer.library is not None and any(renderer.supports(AttrKey('pattern', la)) for la in layers):
            grid = self._card(v, 'PATTERN', len(layers))
            self._row_label(grid, 0, 'Pattern', 'Which pattern each layer shows')
            for col, layer in enumerate(layers, start=1):
                cell = PatternCell(renderer, layer, self._vocabulary)
                cell.set_value((state.values.get(AttrKey('pattern', layer)), state.raw.get(layer)))
                cell.changed.connect(lambda layer=layer, cell=cell: self._pattern_changed(layer, cell))
                grid.addWidget(cell, 0, col, Qt.AlignTop)
                self._patterns[layer] = cell

        for title, names in self._card_rows(renderer):
            grid = self._card(v, title, len(layers))
            for row, name in enumerate(names):
                attribute = renderer.attributes[name]
                self._row_label(grid, row, attribute_label(name), attribute.description)
                for col, layer in enumerate(layers, start=1):
                    if not attribute.layered and layer != DEFAULT_LAYER:
                        continue
                    key = AttrKey(name, layer if attribute.layered else DEFAULT_LAYER)
                    if not renderer.supports(key):
                        dash = QLabel('—')
                        set_role(dash, 'status')
                        dash.setToolTip(f'Layer {layer.upper()} has no {attribute_label(name).lower()}')
                        grid.addWidget(dash, row, col)
                        continue
                    cell = self._make_cell(renderer, key)
                    cell.set_value(state.values.get(key))
                    cell.changed.connect(lambda key=key, cell=cell: self._cell_changed(key, cell))
                    grid.addWidget(cell, row, col)
                    self._cells[key] = cell
        v.addStretch(1)
        old = self._scroll.takeWidget()
        if old is not None:
            old.deleteLater()
        self._scroll.setWidget(content)

        self._fill_header(layers)

    def _card_rows(self, renderer: Renderer) -> list[tuple[str, list[str]]]:
        """(card title, attribute names) for every attribute some layer supports."""
        def shown(name: str) -> bool:
            attribute = renderer.attributes[name]
            return (name not in TOP_ROW and name != 'pattern' and attribute.kind not in NOT_SHOWN
                    and any(renderer.supports(AttrKey(name, layer)) for layer in renderer.layers))
        names = [a.name for a in renderer.attributes if shown(a.name)]
        placed = {name for _title, listed in CARDS for name in listed}
        cards = []
        for title, listed in CARDS:
            rows = [n for n in listed if n in names]
            if title == 'MOTION':
                rows += [n for n in names if n not in placed and not renderer.attributes[n].is_extra]
            if rows:
                cards.append((title, rows))
        extras = [n for n in names if renderer.attributes[n].is_extra]
        if extras:
            cards.append((EXTRAS_CARD, extras))
        return cards

    def _card(self, parent: QVBoxLayout, title: str, columns: int) -> QGridLayout:
        """A card whose grid has the label column and `columns` equal layer
        columns (the same in every card, so they line up down the page)."""
        grid = QGridLayout()
        grid.setHorizontalSpacing(GAP)
        grid.setVerticalSpacing(6)
        grid.setColumnMinimumWidth(0, LABEL_W)
        for column in range(1, columns + 1):
            grid.setColumnStretch(column, 1)
        card = Card(title, tone='dim')
        card.addLayout(grid)
        parent.addWidget(card)
        return grid

    def _row_label(self, grid: QGridLayout, row: int, text: str, tip: str):
        lbl = label(text)
        lbl.setFixedWidth(LABEL_W)
        lbl.setToolTip(tip)
        grid.addWidget(lbl, row, 0, Qt.AlignTop if text == 'Pattern' else Qt.AlignVCenter)

    def _make_cell(self, renderer: Renderer, key: AttrKey) -> _Cell:
        attribute = renderer.attributes[key.name]
        if attribute.kind == Kind.OPTION:
            offered = renderer.choices(key)
            choices = [o for o in attribute.options if o in offered or o in OFF_CHOICES]
            return _OptionCell(choices, attribute.description)
        return _SliderCell(attribute.kind == Kind.BIPOLAR, attribute.description)

    def _fill_header(self, layers: tuple[str, ...]):
        """Column titles over the layers' columns (they stay put while the grid scrolls)."""
        while self._header.count():
            item = self._header.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()                    # gone now, not when the deletion runs
                item.widget().deleteLater()
        self._header.addSpacing(LABEL_W + GAP)          # no spacing is added next to a spacer
        self._fit_header()
        self._layer_titles = []
        for layer in layers:
            title = SectionTitle(f'LAYER {layer.upper()}', tone='dim')
            self._header.addWidget(title, stretch=1)
            self._layer_titles.append(title)

    def _fit_header(self, *_range):
        """Line the column titles up with the cards' columns: a card's padding
        and border on each side, and room for the scroll bar while it shows."""
        pad = theme.CARD_PAD_X + 1
        bar = self._scroll.verticalScrollBar()
        self._header.setContentsMargins(pad, 0, pad + (bar.sizeHint().width() if bar.maximum() > 0 else 0), 0)

    # ── Fixtures ─────────────────────────────────────────────────────────

    def set_rig(self, rig: Rig, vocabulary: Vocabulary | None = None):
        """The patch and its renderers (and the pattern words). Fixtures that
        are gone or have a new type lose what was set on them."""
        self._rig = rig
        if vocabulary is not None:
            self._vocabulary = vocabulary
        for name in list(self._states):
            entry = rig.patch.entry(name)
            if entry is None or entry.name not in rig.usable or entry.type != self._states[name].type:
                del self._states[name]
        current = self.fixture()
        if current not in rig.usable:
            current = rig.usable[0] if rig.usable else None
        self._fixture.blockSignals(True)
        self._fixture.clear()
        for name in rig.usable:
            self._fixture.addItem(name, name)
        self._fixture.setCurrentIndex(self._fixture.findData(current))
        self._fixture.blockSignals(False)
        self._show_fixture(current)
        if self.isVisible():
            self.resend()

    def fixture(self) -> str | None:
        """The fixture being driven (None: nothing patched)."""
        return self._fixture.currentData()

    def _fixture_chosen(self, _index: int):
        self._show_fixture(self.fixture())
        self.resend()

    def _state(self, name: str) -> _FixtureState:
        if name not in self._states:
            self._states[name] = _FixtureState(self._rig.patch.entry(name).type)
        return self._states[name]

    def _show_fixture(self, name: str | None):
        has = name is not None and self._rig is not None
        for widget in (self._header_widget, self._scroll, self._reset_btn, self._fixture, self._fixture_label):
            widget.setVisible(has)
        self._empty.setVisible(not has)
        if not has:
            self._power_label.hide()
            self._power.hide()
            self._cells, self._patterns = {}, {}
            return
        renderer = self._rig.renderer(name)
        state = self._state(name)
        power = renderer.supports('power')
        self._power_label.setVisible(power)
        self._power.setVisible(power)
        self._power.blockSignals(True)
        self._power.setChecked(state.values.get(AttrKey('power')) == 'on')
        self._power.setText('ON' if self._power.isChecked() else 'OFF')
        self._power.blockSignals(False)
        self._build_grid(renderer, state)
        self._render()                                  # marks and matches show at once, nothing is sent

    # ── Edits ────────────────────────────────────────────────────────────

    def _set(self, key: AttrKey, value: Any):
        state = self._state(self.fixture())
        if value is None:
            state.values.pop(key, None)
        else:
            state.values[key] = value

    def _cell_changed(self, key: AttrKey, cell: _Cell):
        self._set(key, cell.value())
        self.resend()

    def _pattern_changed(self, layer: str, cell: PatternCell):
        request, raw = cell.value()
        self._set(AttrKey('pattern', layer), request)
        state = self._state(self.fixture())
        if raw is None:
            state.raw.pop(layer, None)
        else:
            state.raw[layer] = raw
        self.resend()

    def _power_toggled(self, on: bool):
        self._power.setText('ON' if on else 'OFF')
        self._set(AttrKey('power'), 'on' if on else 'off')
        self.resend()

    def _reset_fixture(self):
        name = self.fixture()
        if name is None:
            return
        self._states.pop(name, None)
        self._show_fixture(name)
        self.resend()

    # ── Tester-tab protocol ──────────────────────────────────────────────

    def resend(self):
        start, values = self._render()
        self.channels_changed.emit(start, values)

    def _render(self) -> tuple[int, list[int]]:
        """(first channel, values) for the chosen fixture, marking what's
        ignored and what each layer's pattern matched; (1, []) when there's
        nothing to send (that clears the override layer)."""
        name = self.fixture()
        if name is None or self._rig is None:
            return 1, []
        state = self._state(name)
        start, result = self._rig.render_fixture(name, state.values, state.raw)
        for key, cell in self._cells.items():
            cell.set_ignored(key in result.ignored)
        for layer, cell in self._patterns.items():
            cell.set_matched(result.patterns.get(layer))
        return start, list(result.values)

    def reset(self):
        self._states.clear()
        self._show_fixture(self.fixture() if self._rig is not None else None)

    # ── Read-backs (for tests) ───────────────────────────────────────────

    def cell(self, key: 'AttrKey | str') -> _Cell | None:
        return self._cells.get(AttrKey.parse(key))

    def pattern_cell(self, layer: str = DEFAULT_LAYER) -> PatternCell | None:
        return self._patterns.get(layer)

    def card_rows(self) -> dict[str, list[str]]:
        """{card title: attribute names}, as shown."""
        if self.fixture() is None:
            return {}
        rows = dict(self._card_rows(self._rig.renderer(self.fixture())))
        if self._patterns:
            rows = {'PATTERN': ['pattern'], **rows}
        return rows

    def state(self) -> dict[str, Any]:
        """The chosen fixture's attribute state, as {'size@b': 0.5, …}."""
        name = self.fixture()
        return {} if name is None else {str(k): v for k, v in self._state(name).values.items()}

    def raw_patterns(self) -> dict[str, dict[str, int]]:
        name = self.fixture()
        return {} if name is None else dict(self._state(name).raw)

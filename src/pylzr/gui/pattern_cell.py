"""One layer's pattern in the tester: none, a tagged request (by category and
scales, or by name), or an untagged pick of raw pattern-channel values.

RawPatternPicker, the untagged pick on its own, is also the Patterns tab's
browser. Untagged patterns are for testing and tagging only; content asks
for patterns by category and scales (see fixtures/renderer.py).
"""

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QAbstractSpinBox, QHBoxLayout, QLabel, QSizePolicy, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from ..fixtures import PatternEntry, PatternRequest, Renderer, Vocabulary
from ..fixtures.renderer import PatternChannel
from ..fixtures.vocabulary import LEVELS, level_value
from .panel_style import attribute_label, label
from .widgets import ElidedComboBox, scroll_safe, scroll_safe_combo, select_data, set_role

SOURCES = (('None', 'none'), ('By category', 'category'), ('By name', 'name'), ('Untagged', 'raw'))
NO_TAGS = 'No tagged patterns yet: see the Patterns tab.'


def default_raw(channels: tuple[PatternChannel, ...], none: dict[str, int]) -> dict[str, int]:
    """A first untagged pick that shows something: on each channel, the start of
    the first segment that isn't the "no pattern" value."""
    raw = {}
    for channel in channels:
        off = none.get(channel.name)
        segment = next((s for s in channel.segments if off is None or not s.contains(off)), channel.segments[0])
        raw[channel.name] = segment.start
    return raw


def _quiet_select(combo: ElidedComboBox, data):
    select_data(combo, data, fallback_row=0, quiet=True)


class RawPatternPicker(QWidget):
    """Raw values for a fixture's pattern channels: per channel, what part of
    it to use (a segment the profile describes) and the value within it, so
    only values the binding may send can be picked."""

    changed = pyqtSignal()

    def __init__(self, channels: tuple[PatternChannel, ...]):
        super().__init__()
        self._channels = channels
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        self.parts: dict[str, tuple[ElidedComboBox, QSpinBox]] = {}
        for channel in channels:
            segments = scroll_safe_combo(
                [(f'{s.label} · {s.start}–{s.end}' if s.end > s.start else f'{s.label} · {s.start}', i)
                 for i, s in enumerate(channel.segments)], f'What {channel.name} does')
            spin = scroll_safe(QSpinBox())
            spin.setButtonSymbols(QAbstractSpinBox.NoButtons)
            spin.setKeyboardTracking(False)
            spin.setFixedWidth(44)
            spin.setAlignment(Qt.AlignCenter)
            set_role(spin, 'input')
            spin.setToolTip(f'The DMX value sent on {channel.name}')
            segments.currentIndexChanged.connect(lambda _i, ch=channel: self._segment_chosen(ch))
            spin.valueChanged.connect(lambda _v: self.changed.emit())
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)
            row.addWidget(segments, stretch=1)
            row.addWidget(spin)
            v.addWidget(label(channel.name))
            v.addLayout(row)
            self.parts[channel.name] = (segments, spin)

    def values(self) -> dict[str, int]:
        return {name: spin.value() for name, (_segments, spin) in self.parts.items()}

    def set_values(self, values: dict[str, int]):
        """Show `values` (one per channel, each in an allowed segment) without emitting."""
        for channel in self._channels:
            segments, spin = self.parts[channel.name]
            value = values[channel.name]
            index = next(i for i, s in enumerate(channel.segments) if s.contains(value))
            segment = channel.segments[index]
            for widget in (segments, spin):
                widget.blockSignals(True)
            segments.setCurrentIndex(index)
            spin.setRange(segment.start, segment.end)
            spin.setValue(value)
            for widget in (segments, spin):
                widget.blockSignals(False)

    def _segment_chosen(self, channel: PatternChannel):
        segments, spin = self.parts[channel.name]
        segment = channel.segments[segments.currentData()]
        spin.blockSignals(True)
        spin.setRange(segment.start, segment.end)
        spin.setValue(segment.start)
        spin.blockSignals(False)
        self.changed.emit()


class PatternCell(QWidget):
    """One layer's pattern: none, a tagged request (by category and scales, or
    by name), or an untagged pick of raw pattern-channel values.
    value() is (request or None, raw values or None).

    The same interface as the tester's other cells (changed, value,
    set_value, set_ignored), and like them it takes its column's width."""

    changed = pyqtSignal()

    def __init__(self, renderer: Renderer, layer: str, vocabulary: Vocabulary):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._library = renderer.library
        self._channels = renderer.pattern_channels(layer)
        self._vocabulary = vocabulary
        tagged = bool(self._library.entries)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        self.source = scroll_safe_combo([(text, data) for text, data in SOURCES],
                                        'None: this layer is dark. By category or by name: a tagged pattern. '
                                        'Untagged: any pattern, by its channel values (for testing).')
        for i, (_text, data) in enumerate(SOURCES):
            if data in ('category', 'name') and not tagged:
                self.source.model().item(i).setEnabled(False)
                self.source.setItemData(i, NO_TAGS, Qt.ToolTipRole)
        self.source.currentIndexChanged.connect(self._source_changed)
        v.addWidget(self.source)

        self.raw = RawPatternPicker(self._channels)
        self.raw.changed.connect(self.changed)
        self.raw_parts = self.raw.parts
        self.pages = QStackedWidget()
        self.pages.addWidget(QWidget())                         # none
        self.pages.addWidget(self._category_page())
        self.pages.addWidget(self._name_page())
        self.pages.addWidget(self.raw)
        v.addWidget(self.pages)

        self.matched = QLabel()
        set_role(self.matched, 'status')
        self.matched.setWordWrap(True)
        v.addWidget(self.matched)
        self._show_page()

    # pages

    def _form_row(self, text: str, widget: QWidget, tip: str = '') -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        lbl = label(text)
        lbl.setFixedWidth(72)
        lbl.setToolTip(tip)
        row.addWidget(lbl)
        row.addWidget(widget, stretch=1)
        return row

    def _category_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        counts = {c: len(self._library.in_category(c)) for c in self._vocabulary.categories}
        self.category = scroll_safe_combo([(f'{c} ({counts[c]})', c) for c in self._vocabulary.categories],
                                          'Tagged patterns in each category, in brackets')
        self.category.currentIndexChanged.connect(lambda _i: self.changed.emit())
        v.addLayout(self._form_row('Category', self.category))
        self.levels: dict[str, ElidedComboBox] = {}
        for scale in self._vocabulary.scales:
            combo = scroll_safe_combo([('any', None)] + [(str(n), level_value(n)) for n in range(1, LEVELS + 1)],
                                      f'1 {scale.low} … {LEVELS} {scale.high}')
            combo.currentIndexChanged.connect(lambda _i: self.changed.emit())
            self.levels[scale.name] = combo
            v.addLayout(self._form_row(attribute_label(scale.name), combo, f'{scale.low} … {scale.high}'))
        return page

    def _name_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        self.entry = scroll_safe_combo([(f'{e.name} ({e.category})', e.name) for e in self._library.entries])
        self.entry.currentIndexChanged.connect(lambda _i: self.changed.emit())
        v.addLayout(self._form_row('Pattern', self.entry))
        return page

    # behaviour

    def _source(self) -> str:
        return self.source.currentData()

    def _source_changed(self, _index: int):
        if self._source() == 'raw':
            self.raw.set_values(default_raw(self._channels, dict(self._library.none)))
        self._show_page()
        self.changed.emit()

    def _show_page(self):
        self.pages.setCurrentIndex([data for _text, data in SOURCES].index(self._source()))
        self.pages.setVisible(self._source() != 'none')

    def value(self) -> tuple[PatternRequest | None, dict[str, int] | None]:
        source = self._source()
        if source == 'category' and self.category.count():
            scales = {name: combo.currentData() for name, combo in self.levels.items()
                      if combo.currentData() is not None}
            return PatternRequest.of(self.category.currentData(), **scales), None
        if source == 'name' and self.entry.count():
            return PatternRequest.entry(self.entry.currentData()), None
        if source == 'raw':
            return None, self.raw.values()
        return None, None

    def set_value(self, value: tuple[PatternRequest | None, dict[str, int] | None]):
        """Show `value` without emitting."""
        request, raw = value if value is not None else (None, None)
        if raw is not None:
            source = 'raw'
            self.raw.set_values(raw)
        elif request is not None and request.name:
            source = 'name'
            _quiet_select(self.entry, request.name)
        elif request is not None:
            source = 'category'
            _quiet_select(self.category, request.category)
            for name, combo in self.levels.items():
                _quiet_select(combo, request.scale_values.get(name))
        else:
            source = 'none'
        _quiet_select(self.source, source)
        self._show_page()

    def set_ignored(self, ignored: bool):
        pass                                        # a raw pick replaces the request on purpose

    def set_matched(self, entry: PatternEntry | None):
        source = self._source()
        if source == 'none':
            text = 'No pattern: this layer is dark.'
        elif source == 'raw':
            text = f'Tagged as {entry.name} ({entry.category})' if entry else 'Not tagged yet'
        elif entry is None:
            text = 'Nothing tagged in this category' if source == 'category' else 'Not found'
        else:
            text = f'Matched: {entry.name}'
        self.matched.setText(text)

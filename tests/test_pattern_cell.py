"""The tester's pattern cell and its untagged picker on their own
(gui/pattern_cell.py); the Attributes tab's tests drive them through the tab."""

import pytest
from shipped import GRUOLIN, renderer, tagged_gruolin

from pylzr.fixtures import PatternRequest, Vocabulary
from pylzr.fixtures.renderer import PatternChannel, Segment
from pylzr.gui.pattern_cell import PatternCell, RawPatternPicker, default_raw

GROUP, NUMBER = 'Pattern Group', 'Pattern Selection'


@pytest.fixture
def picker(qapp):
    widget = RawPatternPicker(renderer(GRUOLIN).pattern_channels('a'))
    widget.set_values({GROUP: 0, NUMBER: 1})
    yield widget
    widget.deleteLater()


def emitted(signal) -> list:
    got = []
    signal.connect(lambda: got.append(1))
    return got


def test_raw_picker_shows_values_without_emitting(picker):
    got = emitted(picker.changed)
    picker.set_values({GROUP: 40, NUMBER: 7})
    segments, spin = picker.parts[GROUP]
    assert segments.currentText() == 'Line patterns, folder 3 · 32–47'
    assert (spin.minimum(), spin.maximum()) == (32, 47)
    assert picker.values() == {GROUP: 40, NUMBER: 7}
    assert got == []


def test_choosing_a_segment_starts_at_its_first_value(picker):
    got = emitted(picker.changed)
    segments, spin = picker.parts[GROUP]
    segments.setCurrentIndex(segments.findText('Line patterns, folder 4 · 48–63'))
    assert spin.value() == 48 and (spin.minimum(), spin.maximum()) == (48, 63)
    assert picker.values()[GROUP] == 48 and got == [1]


def test_typing_a_value_emits_changed(picker):
    got = emitted(picker.changed)
    picker.parts[NUMBER][1].setValue(5)
    assert got == [1] and picker.values() == {GROUP: 0, NUMBER: 5}


def test_default_raw_skips_no_pattern():
    channels = renderer(GRUOLIN).pattern_channels('a')
    assert default_raw(channels, {NUMBER: 0}) == {GROUP: 0, NUMBER: 1}
    plain = (PatternChannel('Pattern', (Segment(10, 19, 'Off'), Segment(20, 255, 'Pattern'))),)
    assert default_raw(plain, {}) == {'Pattern': 10}                     # no "none": the first segment
    assert default_raw(plain, {'Pattern': 12}) == {'Pattern': 20}


@pytest.mark.parametrize('value, source', [
    ((None, None), 'none'),
    ((PatternRequest.of('tunnel', energy=0.8), None), 'category'),
    ((PatternRequest.entry('calm line'), None), 'name'),
    ((None, {GROUP: 64, NUMBER: 15}), 'raw'),
])
def test_pattern_cell_shows_what_it_is_given(qapp, value, source):
    cell = PatternCell(tagged_gruolin(), 'a', Vocabulary())
    got = emitted(cell.changed)
    cell.set_value(value)
    assert cell.value() == value
    assert cell.source.currentData() == source
    assert got == []
    cell.deleteLater()

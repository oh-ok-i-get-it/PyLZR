"""The reusable GUI building blocks (gui/widgets.py)."""

import pytest
from PyQt5.QtCore import QPoint, QPointF, Qt
from PyQt5.QtGui import QFont, QWheelEvent
from PyQt5.QtWidgets import QApplication, QComboBox, QHBoxLayout, QLabel, QSlider, QSpinBox

from pylzr.gui import panel_style, style, theme
from pylzr.gui.widgets import (
    Card, ElidedComboBox, ElidedLabel, IndicatorTile, PlainTextLabel, ProblemLine, SectionTitle, ValueLabel,
    fill_combo, scroll_safe, scroll_safe_combo, select_data, set_props,
)


def shown(label: QLabel) -> str:
    """What the label really displays (QLabel's own text, i.e. the rich text)."""
    return QLabel.text(label)


def test_plain_text_label_keeps_what_it_was_given(qapp):
    label = PlainTextLabel('a\nb')
    assert label.text() == 'a\nb'
    label.setText('c')
    assert label.text() == 'c' and shown(label) == 'c'


def test_text_is_escaped(qapp):
    label = ValueLabel('<b>Name</b>: 1 & 2')
    assert label.text() == '<b>Name</b>: 1 & 2'
    assert '&lt;b&gt;Name&lt;/b&gt;:' in shown(label) and '1 &amp; 2' in shown(label)


def test_indicator_tile_shows_label_over_value_in_its_tone(qapp):
    tile = IndicatorTile('LOW\n2', tone='low', value_size=20)
    assert tile.text() == 'LOW\n2'
    html = shown(tile)
    assert html.index('LOW') < html.index('<br>') < html.index('>2<')
    assert theme.LOW_BAND in html and 'font-size:20px' in html and theme.MONO_FONT in html
    tile.setText('LOW\n—')
    assert tile.text() == 'LOW\n—'
    assert tile.property('role') == 'tile' and tile.property('tone') == 'low'


def test_value_label_dims_the_name_and_brightens_the_value(qapp):
    label = ValueLabel('Quiet: 1200')
    html = shown(label)
    assert label.text() == 'Quiet: 1200'
    assert html.index('Quiet:') < html.index('1200')
    assert theme.TEXT_DIM in html and theme.TEXT in html and theme.MONO_FONT in html
    readout = ValueLabel('100%')                     # no name: all value
    assert readout.text() == '100%' and theme.TEXT_DIM not in shown(readout)


def test_section_title_is_letter_spaced(qapp):
    title = SectionTitle('AUDIO')
    assert title.font().letterSpacing() == theme.TRACKING
    assert title.font().letterSpacingType() == QFont.PercentageSpacing
    assert title.property('role') == 'section' and title.property('tone') == 'accent'
    assert SectionTitle('CONSOLE', tone='dim').property('tone') == 'dim'
    assert isinstance(panel_style.section('APP'), SectionTitle)


def test_card_puts_content_in_its_body(qapp):
    card = Card('LOW CUTOFFS')
    content = QLabel('x')
    card.addWidget(content)
    assert card.title.text() == 'LOW CUTOFFS'
    assert card.body.indexOf(content) == 0
    assert card.property('role') == 'card'

    row = Card(body=QHBoxLayout())                   # untitled, horizontal body
    assert row.title is None and isinstance(row.body, QHBoxLayout)


def test_every_role_has_rules():
    rules = style.role_rules()
    for role in ('section', 'card', 'tile', 'value', 'status', 'sound-mode', 'toolbar-button', 'log', 'label',
                 'detail', 'readout', 'input', 'small-button', 'popover', 'divider', 'meter', 'clip',
                 'warning', 'problem', 'plain-scroll'):
        assert f'[role="{role}"]' in rules, role
    assert rules in style.stylesheet()


def test_set_props_changes_only_what_differs(qapp):
    label = QLabel()
    set_props(label, state='off')
    assert label.property('state') == 'off'
    set_props(label, state='on')
    assert label.property('state') == 'on'
    assert panel_style.label('Gain').property('role') == 'label'


def test_elided_combo_shortens_only_what_does_not_fit(qapp):
    from PyQt5.QtCore import Qt
    combo = ElidedComboBox()
    combo.addItem('Focusrite USB Audio (Scarlett 2i2 4th Gen)')
    combo.setItemData(0, 'Focusrite USB Audio (Scarlett 2i2 4th Gen) — full', Qt.ToolTipRole)
    combo.addItem('Mic')
    combo.setFixedWidth(150)
    combo.show()
    assert combo.shown_text().endswith('…') and len(combo.shown_text()) < len(combo.currentText())
    assert combo.full_text().endswith('— full')                # the tooltip names it in full
    combo.setCurrentIndex(1)
    assert combo.shown_text() == 'Mic' == combo.full_text()   # fits: shown as is
    assert combo.sizeHint().width() < 150                     # a long name doesn't ask for more room


def test_elided_combo_shows_its_placeholder(qapp):
    combo = ElidedComboBox()
    combo.setPlaceholderText('No devices found')
    combo.setFixedWidth(200)
    combo.show()
    assert combo.currentIndex() == -1 and combo.shown_text() == 'No devices found'


def test_elided_label_shortens_only_what_does_not_fit(qapp):
    text = 'bindings/acme/laser.json: mappings[3].segment: no capability of "Colour" covers 300'
    label = ElidedLabel(text)
    label.setFixedWidth(120)
    label.show()
    assert label.text() == text == label.toolTip()
    assert label.shown_text().endswith('…') and len(label.shown_text()) < len(text)
    assert label.minimumSizeHint().width() == 0                # never widens its row
    label.setText('Short')
    assert label.shown_text() == 'Short' == label.text()
    label.setFixedWidth(2000)                                  # given room, the full text comes back
    label.setText(text)
    assert label.shown_text() == text


def test_problem_line_is_an_amber_triangle_and_text(qapp):
    line = ProblemLine('channels 30–65 overlap Laser L (1–36)')
    assert line.text() == 'channels 30–65 overlap Laser L (1–36)'
    assert line.label.property('role') == 'problem'
    assert line.icon.pixmap() is not None and not line.icon.pixmap().isNull()
    line.setText('x')
    assert line.text() == 'x'


# ── scroll_safe, fill_combo, select_data (I5, I6) ────────────────────────

def wheel(widget, delta=120) -> QWheelEvent:
    """A wheel step sent through Qt, as a real one would be (filters see it)."""
    event = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, delta), Qt.NoButton, Qt.NoModifier,
                        Qt.NoScrollPhase, False)
    QApplication.sendEvent(widget, event)
    return event


def control(kind):
    """(a scroll_safe control in the middle of its range, its value)."""
    if kind == 'slider':
        widget = scroll_safe(QSlider(Qt.Horizontal))
        widget.setRange(0, 100)
        widget.setValue(50)
        return widget, widget.value
    if kind == 'combo':
        widget = scroll_safe(ElidedComboBox())
        widget.addItems(['first', 'second'])
        widget.setCurrentIndex(1)                       # a wheel up moves it to the first
        return widget, widget.currentIndex
    widget = scroll_safe(QSpinBox())
    widget.setRange(0, 100)
    widget.setValue(50)
    return widget, widget.value


def captured(combo: QComboBox) -> list[int]:
    got = []
    combo.currentIndexChanged.connect(got.append)
    return got


@pytest.mark.parametrize('kind', ['slider', 'combo', 'spin'])
def test_an_unfocused_control_lets_the_wheel_through(qapp, kind):
    widget, value = control(kind)
    before = value()
    assert widget.focusPolicy() == Qt.StrongFocus
    event = wheel(widget)
    assert value() == before and not event.isAccepted()


@pytest.mark.parametrize('kind', ['slider', 'combo', 'spin'])
def test_a_focused_control_takes_the_wheel(qapp, monkeypatch, kind):
    widget, value = control(kind)
    before = value()
    monkeypatch.setattr(widget, 'hasFocus', lambda: True)
    wheel(widget)
    assert value() != before


def test_fill_combo_replaces_items_without_emitting(qapp):
    combo = QComboBox()
    combo.addItems(['old 1', 'old 2'])
    got = captured(combo)
    fill_combo(combo, [('A', 1), ('B', 2)], current=2)
    assert [combo.itemText(i) for i in range(combo.count())] == ['A', 'B']
    assert [combo.itemData(i) for i in range(combo.count())] == [1, 2]
    assert combo.currentIndex() == 1 and got == [] and not combo.signalsBlocked()


def test_fill_combo_selects_current_else_the_fallback(qapp):
    combo = QComboBox()
    items = [('A', 'a'), ('B', 'b'), ('C', 'c')]
    fill_combo(combo, items, current='c')
    assert combo.currentIndex() == 2
    fill_combo(combo, items, current='gone', fallback_row=1)
    assert combo.currentIndex() == 1
    fill_combo(combo, items, current='gone')
    assert combo.currentIndex() == -1
    fill_combo(combo, items)
    assert combo.currentIndex() == -1


def test_fill_combo_cuts_long_names_only_when_asked(qapp):
    combo = QComboBox()
    fill_combo(combo, [('X' * 40, 1), ('Mic', 2)], max_chars=32)
    assert combo.itemText(0) == 'X' * 30 + '…' and combo.itemData(0, Qt.ToolTipRole) == 'X' * 40
    assert combo.itemText(1) == 'Mic' and combo.itemData(1, Qt.ToolTipRole) == 'Mic'
    fill_combo(combo, [('X' * 40, 1)])
    assert combo.itemText(0) == 'X' * 40 and combo.itemData(0, Qt.ToolTipRole) is None


def test_select_data_emits_like_a_pick(qapp):
    combo = QComboBox()
    fill_combo(combo, [('A', 'a'), ('B', 'b')], fallback_row=0)
    got = captured(combo)
    select_data(combo, 'b')
    select_data(combo, 'b')                             # unchanged: no second emit
    select_data(combo, 'gone')                          # unknown: stays
    assert got == [1] and combo.currentIndex() == 1


def test_select_data_quietly_with_a_fallback(qapp):
    combo = QComboBox()
    fill_combo(combo, [('A', 'a'), ('B', 'b')], current='b')
    got = captured(combo)
    select_data(combo, 'a', quiet=True)
    assert combo.currentIndex() == 0
    select_data(combo, 'b', quiet=True)
    select_data(combo, 'gone', fallback_row=0, quiet=True)
    assert combo.currentIndex() == 0 and got == [] and not combo.signalsBlocked()


def test_scroll_safe_combo_is_filled_and_scroll_safe(qapp):
    combo = scroll_safe_combo([('A', 'a'), ('B', 'b')], 'What it does')
    assert isinstance(combo, ElidedComboBox)
    assert [combo.itemData(i) for i in range(combo.count())] == ['a', 'b']
    assert combo.currentIndex() == 0 and combo.toolTip() == 'What it does'
    assert combo.focusPolicy() == Qt.StrongFocus
    assert not wheel(combo, -120).isAccepted() and combo.currentIndex() == 0
    assert scroll_safe_combo().currentIndex() == -1

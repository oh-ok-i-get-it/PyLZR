"""The tester's Patterns tab (gui/pattern_library.py) on its own: browsing
goes out live, the form follows the browser, and edits are emitted as a new
binding (or vocabulary) for MainWindow to save. saved() plays MainWindow's
part: it compiles the emitted binding and hands the tab the new rig."""

import el400
import pytest
from PyQt5.QtWidgets import QMessageBox
from shipped import GRUOLIN, renderer, tagged_gruolin

from pylzr.fixtures import AttrKey, Patch, PatchEntry, PatternEntry, Rig, Scale, compile_fixture
from pylzr.fixtures.vocabulary import value_level
from pylzr.gui.pattern_library import (
    _EMPTY, _NO_PATTERN_TEXT, NEW_CATEGORY, LevelRow, PatternLibraryTab, delete_box,
)

GROUP, NUMBER = 'Pattern Group', 'Pattern Selection'
TYPE_NAME = 'Gruolin RGB Beam (36ch)'


def make_rig(*entries, renderers=None):
    renderers = renderers or {GRUOLIN: renderer(), el400.KEY: el400.renderer()}
    return Rig(Patch(tuple(PatchEntry(*e) for e in entries)), renderers)


def gruolin_with(*entries: PatternEntry):
    """The Gruolin with these tagged patterns."""
    base = renderer().resolved
    library = base.binding.patterns
    for entry in entries:
        library = library.with_entry(entry)
    return compile_fixture(base.binding.with_patterns(library), base.profile)


class Confirm:
    """A stand-in for the delete question: records the calls, answers from `answer`."""

    def __init__(self):
        self.answer, self.calls = True, []

    def __call__(self, parent, entry, type_name):
        self.calls.append((entry.name, type_name))
        return self.answer


@pytest.fixture
def confirm():
    return Confirm()


@pytest.fixture
def tab(qapp, confirm):
    widget = PatternLibraryTab(confirm_delete=confirm)
    yield widget
    widget.deleteLater()


def capture(signal):
    got = []
    signal.connect(lambda *args: got.append(args))
    return got


@pytest.fixture
def sent(tab):
    return capture(tab.channels_changed)


@pytest.fixture
def edits(tab):
    return capture(tab.binding_edited)


@pytest.fixture
def vocab_edits(tab):
    return capture(tab.vocabulary_edited)


@pytest.fixture
def gruolin(tab):
    rig = make_rig(('Laser', GRUOLIN, 1))
    tab.set_rig(rig)
    return rig


@pytest.fixture
def tagged(tab):
    rig = make_rig(('Laser', GRUOLIN, 1), renderers={GRUOLIN: tagged_gruolin()})
    tab.set_rig(rig)
    return rig


def saved(tab, edits, vocabulary=None) -> Rig:
    """Do what MainWindow does with the last emitted binding: use it from now on."""
    binding = edits[-1][0]
    rig = Rig(tab._rig.patch, {binding.key: compile_fixture(binding, renderer().resolved.profile)})
    tab.set_rig(rig, vocabulary)
    return rig


def browse(tab, group: int, number: int):
    """Pick a pattern the way a user would: each channel's segment, then its value."""
    channels = {channel.name: channel for channel in tab._channels}
    for name, value in ((GROUP, group), (NUMBER, number)):
        segments, spin = tab.picker().parts[name]
        segments.setCurrentIndex(next(i for i, s in enumerate(channels[name].segments) if s.contains(value)))
        spin.setValue(value)


def expected(rig, name, values, power='off'):
    start, result = rig.render_fixture(name, {AttrKey('power'): power}, {'a': values})
    return start, list(result.values)


# ── LevelRow and the delete question ─────────────────────────────────────

SCALE = Scale('energy', 'calm', 'intense')


def test_level_row_click_lights_one_and_again_clears(qapp):
    row = LevelRow(SCALE)
    got = capture(row.changed)
    row.buttons[3].click()
    assert row.value() == 0.8 and [b.isChecked() for b in row.buttons] == [False, False, False, True, False]
    row.buttons[1].click()
    assert row.value() == 0.4 and [b.isChecked() for b in row.buttons] == [False, True, False, False, False]
    row.buttons[1].click()
    assert row.value() is None and not any(b.isChecked() for b in row.buttons)
    assert len(got) == 3


def test_level_row_shows_a_stored_value_quietly(qapp):
    row = LevelRow(SCALE)
    got = capture(row.changed)
    row.set_value(0.6)
    assert row.level() == 3 and row.buttons[2].isChecked() and row.value() == 0.6
    row.set_value(None)
    assert row.level() is None and not any(b.isChecked() for b in row.buttons)
    assert got == [] and 'Unrated' in row.toolTip()


def test_level_row_keeps_an_untouched_odd_value(qapp):
    row = LevelRow(SCALE)
    row.set_value(0.5)
    assert row.value() == 0.5 and row.level() == value_level(0.5)
    row.buttons[4].click()
    assert row.value() == 1.0


def test_delete_box_defaults_to_cancel(qapp):
    entry = PatternEntry('tunnel 3', {GROUP: 64, NUMBER: 15}, 'tunnel')
    box, delete = delete_box(None, entry, TYPE_NAME)
    assert '"tunnel 3"' in box.text() and TYPE_NAME in box.informativeText()
    assert box.defaultButton() is box.button(QMessageBox.Cancel) is box.escapeButton()
    assert box.buttonRole(delete) == QMessageBox.DestructiveRole
    box.deleteLater()


# ── Fixture choice ───────────────────────────────────────────────────────

def test_only_fixtures_with_patterns_are_offered(tab):
    no_patterns = el400.renderer({k: v for k, v in el400.BINDING.items() if k != 'patterns'})
    rig = make_rig(('Laser', GRUOLIN, 1), ('Plain', el400.KEY, 40),
                   renderers={GRUOLIN: renderer(), el400.KEY: no_patterns})
    tab.set_rig(rig)
    assert [tab._fixture.itemText(i) for i in range(tab._fixture.count())] == ['Laser']


def test_nothing_to_tag(tab, sent):
    tab.set_rig(make_rig())
    assert tab.fixture() is None and not tab._empty.isHidden() and tab._scroll.isHidden()
    assert tab._empty.text() == _EMPTY
    tab.resend()
    assert sent[-1] == (1, [])


def test_the_type_note_names_the_type(tab, gruolin):
    assert TYPE_NAME in tab._type_note.text()


def test_each_fixture_keeps_its_power_and_position(tab, sent):
    rig = make_rig(('Laser L', GRUOLIN, 1), ('Laser R', GRUOLIN, 37))
    tab.set_rig(rig)
    tab._power.setChecked(True)
    browse(tab, 64, 15)
    tab._fixture.setCurrentIndex(1)
    assert not tab._power.isChecked() and tab.values() == {GROUP: 0, NUMBER: 1}
    assert sent[-1] == expected(rig, 'Laser R', {GROUP: 0, NUMBER: 1}) and sent[-1][0] == 37
    tab._fixture.setCurrentIndex(0)
    assert tab._power.isChecked() and tab.values() == {GROUP: 64, NUMBER: 15}
    assert sent[-1] == expected(rig, 'Laser L', {GROUP: 64, NUMBER: 15}, 'on')


def test_a_new_patch_drops_what_no_longer_fits(tab):
    tab.set_rig(make_rig(('Laser L', GRUOLIN, 1), ('Laser R', GRUOLIN, 37)))
    browse(tab, 64, 15)
    tab._fixture.setCurrentIndex(1)
    browse(tab, 0, 7)
    tab.set_rig(make_rig(('Laser R', GRUOLIN, 37)))                   # Laser L removed
    assert tab.fixture() == 'Laser R' and tab.values() == {GROUP: 0, NUMBER: 7}
    assert set(tab._views) == {'Laser R'}
    tab.set_rig(make_rig(('Laser R', el400.KEY, 37)))                 # retyped: starts over
    assert tab.values() == {'Mode': 50, 'Pattern Selection': 0}


# ── Browsing and output ──────────────────────────────────────────────────

def test_starts_dark_on_the_first_real_pattern(tab, gruolin, sent):
    tab.resend()                                                            # what the window does when shown
    assert tab.values() == {GROUP: 0, NUMBER: 1} and tab._power.text() == 'OFF'
    assert sent[-1] == expected(gruolin, 'Laser', {GROUP: 0, NUMBER: 1})
    assert sent[-1][1][0] == 0                                              # On/Off


def test_browsing_sends_exactly_the_renderers_frame(tab, gruolin, sent):
    tab._power.setChecked(True)
    browse(tab, 64, 15)
    start, values = sent[-1]
    assert (start, values) == expected(gruolin, 'Laser', {GROUP: 64, NUMBER: 15}, 'on')
    assert values[2:4] == [64, 15]                                          # layer A: the pattern
    assert values[19:21] == [0, 0]                                          # ASSUMPTION(Q23): layer B dark
    _start, defaults = gruolin.render_fixture('Laser', {AttrKey('power'): 'on'})
    rest = [i for i in range(len(values)) if i not in (2, 3)]
    assert [values[i] for i in rest] == [defaults.values[i] for i in rest]  # ASSUMPTION(Q24): all else default


def test_power_off_is_sent_even_when_the_fixture_defaults_to_on(tab, sent):
    """A binding whose base turns the laser on: the tab still starts dark."""
    from dataclasses import replace
    base = renderer().resolved
    lit = compile_fixture(replace(base.binding, base={**base.binding.base, 'On/Off': 255}), base.profile)
    assert lit.render({}).values[0] == 255                                  # unset power would be lit
    tab.set_rig(make_rig(('Laser', GRUOLIN, 1), renderers={GRUOLIN: lit}))
    tab.resend()
    assert sent[-1][1][0] == 0


def test_power_toggles_output(tab, gruolin, sent):
    tab._power.setChecked(True)
    assert sent[-1][1][0] == 255 and tab._power.text() == 'ON'
    tab._power.setChecked(False)
    assert sent[-1][1][0] == 0 and tab._power.text() == 'OFF'


def test_a_fixture_without_power_hides_the_toggle(tab, sent):
    rig = make_rig(('Laser', el400.KEY, 1))
    tab.set_rig(rig)
    tab.resend()
    assert tab._power.isHidden() and tab._power_label.isHidden()
    _start, result = rig.render_fixture('Laser', {}, {'a': tab.values()})
    assert sent[-1] == (1, list(result.values))


def test_set_rig_sends_only_while_shown(tab, sent):
    tab.set_rig(make_rig(('Laser', GRUOLIN, 1)))
    assert sent == []
    tab.show()
    tab.set_rig(make_rig(('Laser', GRUOLIN, 5)))
    assert sent[-1][0] == 5
    tab.hide()


def test_the_tagged_line(tab, tagged):
    assert tab._tagged_line.text() == 'Not tagged yet'
    browse(tab, 64, 15)
    assert tab._tagged_line.text() == 'Tagged as tunnel 3 (tunnel)'
    browse(tab, 0, 0)
    assert tab._tagged_line.text() == _NO_PATTERN_TEXT


# ── The form follows the browser (ASSUMPTION(Q25)) ───────────────────────

def test_browsing_to_a_tagged_pattern_loads_it(tab, tagged):
    browse(tab, 64, 15)
    assert tab.loaded() == 'tunnel 3' and tab._name.text() == 'tunnel 3'
    assert tab._category.currentData() == 'tunnel' and tab.level_rows()['energy'].level() == 4
    assert tab._save_btn.text() == 'Save changes' and tab._delete_btn.isEnabled()


def test_browsing_to_an_untagged_pattern_clears_only_the_name(tab, tagged):
    browse(tab, 64, 15)
    browse(tab, 0, 7)
    assert tab.loaded() is None and tab._name.text() == ''
    assert tab._category.currentData() == 'tunnel' and tab.level_rows()['energy'].level() == 4
    assert not tab._delete_btn.isEnabled() and tab._save_btn.text() == 'Save'


def test_no_pattern_cannot_be_saved(tab, gruolin, edits):
    browse(tab, 0, 0)
    assert not tab._save_btn.isEnabled()
    tab._name.setText('nothing')
    tab._name.returnPressed.emit()
    assert edits == [] and tab.problem() == ''                             # nothing happens, not even an error


def test_the_name_suggestion(tab):
    rig = make_rig(('Laser', GRUOLIN, 1), renderers={GRUOLIN: gruolin_with(
        PatternEntry('tunnel 1', {GROUP: 64, NUMBER: 1}, 'tunnel'),
        PatternEntry('tunnel 3', {GROUP: 64, NUMBER: 15}, 'tunnel'))})
    tab.set_rig(rig)
    tab._category.setCurrentIndex(tab._category.findData('tunnel'))
    assert tab._name.placeholderText() == 'tunnel 2'
    browse(tab, 64, 1)                                                      # loaded: its own number is free
    assert tab._name.placeholderText() == 'tunnel 1'
    tab._category.setCurrentIndex(tab._category.findData('star'))
    assert tab._name.placeholderText() == 'star 1'


# ── Save ─────────────────────────────────────────────────────────────────

def test_save_tags_a_new_pattern_at_the_end(tab, gruolin, edits):
    browse(tab, 0, 7)
    tab._name.setText('fan')
    tab._category.setCurrentIndex(tab._category.findData('line'))
    tab.level_rows()['energy'].buttons[1].click()
    tab._save_btn.click()
    binding, change = edits[-1]
    assert binding.key == GRUOLIN and change == 'tagged "fan"'
    (entry,) = binding.patterns.entries
    assert (entry.name, dict(entry.values), entry.category, dict(entry.scales)) == \
        ('fan', {GROUP: 0, NUMBER: 7}, 'line', {'energy': 0.4})


def test_save_with_no_name_uses_the_suggestion(tab, gruolin, edits):
    browse(tab, 0, 7)
    tab._category.setCurrentIndex(tab._category.findData('line'))
    tab._name.returnPressed.emit()
    assert edits[-1][0].patterns.entries[0].name == 'line 1'


def test_saving_changes_replaces_in_place(tab, tagged, edits):
    browse(tab, 64, 15)
    tab._name.setText('Big tunnel')
    tab.level_rows()['energy'].buttons[4].click()
    tab._save_btn.click()
    binding, change = edits[-1]
    assert [e.name for e in binding.patterns.entries] == ['Big tunnel', 'calm line']
    assert binding.patterns.entries[0].scales['energy'] == 1.0 and change == 'changed "Big tunnel"'


def test_a_duplicate_name_is_refused(tab, tagged, edits):
    browse(tab, 0, 7)
    tab._name.setText('Calm Line')
    tab._save_btn.click()
    assert edits == [] and 'already used' in tab.problem()


def test_after_the_save_the_form_shows_the_saved_tag(tab, gruolin, edits):
    browse(tab, 0, 7)
    tab._name.setText('fan')
    tab._save_btn.click()
    saved(tab, edits)
    assert tab.loaded() == 'fan' and tab._tagged_line.text().startswith('Tagged as fan')
    assert [row[0] for row in tab.list_rows()] == ['fan'] and tab._list.currentItem().text(0) == 'fan'


def test_a_failed_save_keeps_the_form(tab, gruolin, edits):
    browse(tab, 0, 7)
    tab._name.setText('fan')
    tab._category.setCurrentIndex(tab._category.findData('wave'))
    tab.level_rows()['sharpness'].buttons[2].click()
    tab._save_btn.click()
    tab.show_problem("Couldn't save: disk full")                            # what MainWindow does; no new rig
    assert tab.problem() == "Couldn't save: disk full"
    assert tab._name.text() == 'fan' and tab._category.currentData() == 'wave'
    assert tab.level_rows()['sharpness'].level() == 3 and tab.loaded() is None


def test_ratings_on_scales_not_shown_are_kept(tab, edits):
    entry = PatternEntry('warm one', {GROUP: 0, NUMBER: 7}, 'line', {'energy': 0.8, 'warmth': 0.4})
    tab.set_rig(make_rig(('Laser', GRUOLIN, 1), renderers={GRUOLIN: gruolin_with(entry)}))
    browse(tab, 0, 7)
    tab._name.setText('warm two')
    tab._save_btn.click()
    assert dict(edits[-1][0].patterns.entries[0].scales) == {'energy': 0.8, 'warmth': 0.4}
    assert 'warmth 2' in tab.list_rows()[0][2]


def test_a_hand_edited_rating_survives_saving_other_changes(tab, edits):
    entry = PatternEntry('odd', {GROUP: 0, NUMBER: 7}, 'line', {'energy': 0.5})
    tab.set_rig(make_rig(('Laser', GRUOLIN, 1), renderers={GRUOLIN: gruolin_with(entry)}))
    browse(tab, 0, 7)
    tab._name.setText('odd one')
    tab._save_btn.click()
    assert edits[-1][0].patterns.entries[0].scales['energy'] == 0.5


def test_a_category_not_in_your_list_is_kept(tab, edits):
    entry = PatternEntry('lost one', {GROUP: 0, NUMBER: 7}, 'lost')
    tab.set_rig(make_rig(('Laser', GRUOLIN, 1), renderers={GRUOLIN: gruolin_with(entry)}))
    browse(tab, 0, 7)
    assert tab._category.currentText() == 'lost (not in your list)'
    tab._save_btn.click()
    assert edits[-1][0].patterns.entries[0].category == 'lost'


# ── Delete (ASSUMPTION(Q26)) ─────────────────────────────────────────────

def test_delete_asks_and_cancel_keeps_it(tab, tagged, edits, confirm):
    confirm.answer = False
    browse(tab, 64, 15)
    tab._delete_btn.click()
    assert confirm.calls == [('tunnel 3', TYPE_NAME)] and edits == []


def test_delete_removes_the_entry(tab, tagged, edits, confirm):
    browse(tab, 64, 15)
    tab._delete_btn.click()
    binding, change = edits[-1]
    assert [e.name for e in binding.patterns.entries] == ['calm line'] and change == 'deleted "tunnel 3"'
    saved(tab, edits)
    assert tab.loaded() is None and tab._name.text() == '' and not tab._delete_btn.isEnabled()
    assert [row[0] for row in tab.list_rows()] == ['calm line']


# ── Categories and the list ──────────────────────────────────────────────

def choose_new_category(tab):
    tab._category.setCurrentIndex(tab._category.findData(NEW_CATEGORY))


def test_new_category_row_opens_and_cancel_restores(tab, gruolin):
    tab._category.setCurrentIndex(tab._category.findData('wave'))
    choose_new_category(tab)
    assert not tab._new_row.isHidden() and not tab._save_btn.isEnabled()
    tab._cancel_btn.click()
    assert tab._new_row.isHidden() and tab._category.currentData() == 'wave' and tab._save_btn.isEnabled()


def test_adding_a_category_emits_the_vocabulary(tab, gruolin, vocab_edits):
    choose_new_category(tab)
    tab._new_name.setText('  Line  Art ')
    tab._add_btn.click()
    vocabulary, text = vocab_edits[-1]
    assert vocabulary.own_categories == ('line art',) and text == 'line art'
    tab.set_rig(gruolin, vocabulary)                                        # MainWindow saved it
    assert tab._category.currentData() == 'line art' and tab._new_row.isHidden()
    assert tab._save_btn.isEnabled()


def test_an_existing_category_is_just_selected(tab, gruolin, vocab_edits):
    choose_new_category(tab)
    tab._new_name.setText('Tunnel')
    tab._new_name.returnPressed.emit()
    assert vocab_edits == [] and tab._category.currentData() == 'tunnel' and tab._new_row.isHidden()


def test_a_bad_category_name_shows_why(tab, gruolin, vocab_edits):
    choose_new_category(tab)
    tab._new_name.setText('line!')
    tab._add_btn.click()
    assert vocab_edits == [] and 'not a category name' in tab.problem()


def test_adding_a_category_keeps_unsaved_edits(tab, tagged, vocab_edits):
    browse(tab, 64, 15)
    tab._name.setText('renamed, not saved')
    choose_new_category(tab)
    tab._new_name.setText('spiral')
    tab._add_btn.click()
    tab.set_rig(tagged, vocab_edits[-1][0])
    assert tab._name.text() == 'renamed, not saved' and tab._category.currentData() == 'spiral'
    assert tab.loaded() == 'tunnel 3'


def test_the_list_shows_the_library(tab, tagged):
    assert tab.list_rows() == [('tunnel 3', 'tunnel', 'E4 S– C–', '64 · 15'), ('calm line', 'line', 'E– S– C–', '0 · 6')]
    assert tab._tagged_card.title.text() == 'TAGGED (2)'
    tip = tab._list.topLevelItem(0).toolTip(3)
    assert 'Pattern Group: Animation patterns (64)' in tip and 'Pattern Selection: Pattern (15)' in tip


def test_choosing_a_row_browses_to_it(tab, tagged, sent):
    tab._list.setCurrentItem(tab._list.topLevelItem(1))
    assert tab.values() == {GROUP: 0, NUMBER: 6} and tab.loaded() == 'calm line'
    assert tab.picker().values() == {GROUP: 0, NUMBER: 6}
    assert sent[-1] == expected(tagged, 'Laser', {GROUP: 0, NUMBER: 6})


def test_browsing_to_a_tagged_pattern_selects_its_row(tab, tagged, sent):
    browse(tab, 64, 15)                                                     # group, then number: two changes
    assert len(sent) == 2                                                   # selecting the row sent nothing more
    assert tab._list.currentItem().text(0) == 'tunnel 3'
    browse(tab, 0, 7)
    assert tab._list.currentItem() is None and not tab._list.selectedItems()
    assert len(sent) == 4


def test_an_empty_library_lists_nothing_tagged(tab, gruolin):
    assert tab.list_rows() == [] and tab._list.topLevelItemCount() == 1
    assert tab._list.topLevelItem(0).text(0) == 'Nothing tagged yet' and tab._tagged_card.title.text() == 'TAGGED (0)'


# ── Reset and layout ─────────────────────────────────────────────────────

def test_reset_puts_everything_back_without_sending(tab, tagged, sent):
    tab._power.setChecked(True)
    browse(tab, 64, 15)
    choose_new_category(tab)
    tab.show_problem('something')
    count = len(sent)
    tab.reset()
    assert len(sent) == count
    assert not tab._power.isChecked() and tab.values() == {GROUP: 0, NUMBER: 1}
    assert tab._name.text() == '' and tab.loaded() is None and tab._new_row.isHidden() and tab.problem() == ''
    assert tab._category.currentIndex() == 0 and all(r.level() is None for r in tab.level_rows().values())


def test_styled_tab_fits_the_tester_window(styled_app):
    from pylzr.gui import DMXTesterWindow
    window = DMXTesterWindow()
    tab = window.patterns
    tab.set_rig(make_rig(('Laser', GRUOLIN, 1), renderers={GRUOLIN: tagged_gruolin()}))
    window._tabs.setCurrentWidget(tab)
    window.show()
    styled_app.processEvents()
    inside = tab._scroll.viewport()
    assert tab._scroll.verticalScrollBar().maximum() == 0                   # the Gruolin's form needs no scrolling
    assert window.height() == 660
    for widget in (tab._save_btn, tab._delete_btn, tab._list):
        assert widget.isVisible()
        assert inside.rect().contains(widget.mapTo(inside, widget.rect().bottomRight()))
    assert tab._save_btn.width() < tab.width() // 3                         # not stretched across the row
    assert tab._list.height() >= 80
    for row in tab.level_rows().values():
        for button in row.buttons:
            assert row.rect().contains(button.geometry())
    window.close()
    window.deleteLater()

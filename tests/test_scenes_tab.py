"""The tester's Scenes tab (gui/scenes_tab.py) on its own: the list and the
form, capture from an Attributes tab, trimming, save and delete emitted as
a new book, a new book coming back, and Try. saved() plays MainWindow's
part: it hands the emitted book back to the tab."""

import pytest

from player_rigs import ACCENT, CALM, FADE_BOOK, GRUOLIN, MIXED, RED, TWO, rig
from pylzr.fixtures import PatternRequest, Scene
from pylzr.fixtures.scenes import STARTER
from pylzr.gui import AttributeTester
from pylzr.gui.scenes_tab import OWN, WHOLE, ScenesTab
from pylzr.gui.widgets import select_data
from pylzr.show import prepare_scene, render_look


class Confirm:
    """A stand-in for the delete question: records the calls, answers from `answer`."""

    def __init__(self):
        self.answer, self.calls = True, []

    def __call__(self, parent, scene, cues):
        self.calls.append((scene.name, cues))
        return self.answer


@pytest.fixture
def attributes(qapp):
    widget = AttributeTester()
    widget.set_rig(TWO)
    yield widget
    widget.deleteLater()


@pytest.fixture
def confirm():
    return Confirm()


@pytest.fixture
def playing():
    """What look_playing() returns: set playing['look'] in a test."""
    return {'look': {}}


@pytest.fixture
def tab(attributes, confirm, playing):
    widget = ScenesTab(attributes, lambda: playing['look'], confirm)
    widget.set_rig(TWO)
    widget.set_book(FADE_BOOK)
    yield widget
    widget.deleteLater()


@pytest.fixture
def sent(tab):
    got = []
    tab.channels_changed.connect(lambda start, values: got.append((start, values)))
    return got


@pytest.fixture
def edits(tab):
    got = []
    tab.book_edited.connect(lambda book, change: got.append((book, change)))
    return got


def saved(tab, edits):
    """MainWindow's part: the emitted book saved and handed back."""
    tab.set_book(edits[-1][0])


def span(r, look) -> tuple[int, list[int]]:
    values = render_look(r, look)
    first, last = min(values), max(values)
    return first, [values.get(c, 0) for c in range(first, last + 1)]


def power_on(attributes):
    attributes._power.setChecked(True)


def slide(attributes, key: str, percent: int):
    attributes.cell(key).slider.setValue(percent)


def capture(tab, target: str = '*'):
    select_data(tab._target, OWN if target != '*' else '*')
    tab._capture_btn.click()


# ── The list and the form ────────────────────────────────────────────────

def test_the_list_shows_every_scene_with_its_keep_fade_and_cues(tab):
    rows = {row[0]: row[1:] for row in tab.list_rows()}
    assert len(rows) == len(FADE_BOOK.scenes) and tab._scenes_card.title.text() == f'SCENES ({len(rows)})'
    assert rows['Red tunnel'] == ('Whole look', 'cut', 'L2H0')
    assert rows['Blue accent'] == ('Keep untouched layers', 'cut', 'K20')
    assert rows['All white'] == ('Keep everything unset', 'cut', 'K21')
    assert rows['Blackout'] == ('Whole look', 'cut', 'L0H0, K46')
    assert rows['Glide'][1] == '1 s' and rows['Flash'][1] == '0.5 s'


def test_choosing_a_scene_loads_the_form(tab):
    tab.choose('Red tunnel')
    assert tab.loaded() == 'Red tunnel' and tab._name.text() == 'Red tunnel'
    assert tab._fade.value() == 0 and tab._keep.currentData() == 'nothing'
    assert tab.contents() == [
        ('Every fixture', [('Whole fixture', [('Power', 'on')]),
                           ('Layer A', [('Pattern', 'tunnel (energy 80%)'), ('Color', 'red'), ('Size', '60%')])]),
        ('Laser R', [('Layer A', [('Color', 'blue')]), ('Layer B', [('Pos X', '-20%')])]),
    ]
    assert tab._save_btn.text() == 'Save changes' and tab._delete_btn.isEnabled()


def test_new_clears_the_form_and_suggests_a_name(tab):
    tab.choose('Calm')
    tab._new_btn.click()
    assert tab.loaded() is None and tab.draft() == {} and tab._name.text() == '' and tab.contents() == []
    assert tab._name.placeholderText() == 'Scene 1' and tab._save_btn.text() == 'Save'
    assert not tab._delete_btn.isEnabled()
    tab.set_book(FADE_BOOK.with_scene(Scene('scene 1')))
    assert tab._name.placeholderText() == 'Scene 2'


def test_whole_fixture_settings_group_apart_from_layers(tab):
    tab.choose('Blackout')
    assert tab.contents() == [('Every fixture', [('Whole fixture', [('Blackout', 'yes')])])]
    tab.choose('Blue accent')
    assert tab.contents() == [('Every fixture', [('Layer B', [('Pattern', 'line'), ('Color', 'blue')])])]


def test_wont_play_here_lists_what_the_patch_cant_use(tab):
    tab.set_rig(MIXED)
    tab.choose('Portable')
    text = tab.unsupported_text()
    assert text.startswith("Won't play here: ") and 'Laser Q: color' in text and 'x_other' in text
    tab.set_rig(TWO)
    tab.choose('Red tunnel')
    assert tab.unsupported_text() == ''


def test_a_fade_nobody_touched_is_saved_unchanged(tab, edits):
    tab.set_book(FADE_BOOK.with_scene(Scene('Slow', {'*': {'power': 'on'}}, fade=0.125)))
    tab.choose('Slow')
    tab._save_btn.click()
    assert edits[-1][0].scene('Slow').fade == 0.125


# ── Capture ──────────────────────────────────────────────────────────────

def test_capture_for_every_fixture_takes_the_attributes_state(tab, attributes):
    power_on(attributes)
    slide(attributes, 'size', 50)
    capture(tab)
    assert tab.draft() == {'*': {'power': 'on', 'size': 0.5}}
    assert tab._source.text() == 'From Attributes: Laser L'


def test_capture_for_one_fixture_goes_under_its_name(tab, attributes):
    power_on(attributes)
    capture(tab, 'own')
    assert tab.draft() == {'Laser L': {'power': 'on'}}


def test_capture_replaces_only_that_targets_state(tab, attributes):
    power_on(attributes)
    slide(attributes, 'size', 50)
    select_data(attributes.cell('color').combo, 'green')
    capture(tab)
    attributes._fixture.setCurrentIndex(1)                                  # Laser R
    power_on(attributes)
    select_data(attributes.cell('color').combo, 'blue')
    capture(tab, 'own')
    attributes._fixture.setCurrentIndex(0)                                  # Laser L again, as it was
    attributes._reset_btn.click()
    power_on(attributes)
    slide(attributes, 'size', 20)
    capture(tab)                                                            # no colour now: replaced, not merged
    assert tab.draft() == {'*': {'power': 'on', 'size': 0.2}, 'Laser R': {'power': 'on', 'color': 'blue'}}


def test_capture_keeps_a_tagged_pattern(tab, attributes):
    cell = attributes.pattern_cell('a')
    cell.source.setCurrentIndex(2)                                          # by name
    cell.entry.setCurrentIndex(cell.entry.findData('calm line'))
    capture(tab)
    assert tab.draft() == {'*': {'pattern': PatternRequest.entry('calm line')}}


def test_capture_refuses_an_untagged_pattern(tab, attributes):
    tab.choose('Calm')
    before = tab.draft()
    power_on(attributes)
    attributes.pattern_cell('a').source.setCurrentIndex(3)                  # untagged
    capture(tab)
    assert 'Layer A' in tab.problem() and 'Patterns tab' in tab.problem()  # ASSUMPTION(Q44)
    assert tab.draft() == before


def test_capture_with_nothing_set_says_so(tab):
    capture(tab)
    assert tab.problem() == 'Nothing is set for Laser L in Attributes yet' and tab.draft() == {}


# ── Trim ─────────────────────────────────────────────────────────────────

def test_remove_drops_a_key(tab):
    tab.choose('Red tunnel')
    tab.select_content('*', 'a', 'size')
    tab._remove_btn.click()
    assert 'size' not in tab.draft()['*'] and ('Size', '60%') not in tab.contents()[0][1][1][1]


def test_remove_drops_a_layer(tab):
    tab.choose('Red tunnel')
    tab.select_content('Laser R', 'b')
    tab._remove_btn.click()
    assert tab.draft()['Laser R'] == {'color': 'blue'}
    tab.select_content('*', 'a')                                            # pattern, color and size
    tab._remove_btn.click()
    assert tab.draft()['*'] == {'power': 'on'}
    tab.select_content('*', WHOLE)
    tab._remove_btn.click()
    assert '*' not in tab.draft()                                           # nothing left: the target goes


def test_remove_drops_a_target(tab):
    tab.choose('Red tunnel')
    tab.select_content('Laser R')
    tab._remove_btn.click()
    assert list(tab.draft()) == ['*'] and tab.draft()['*'] == {str(k): v for k, v in RED.states['*'].items()}


# ── Save and delete ──────────────────────────────────────────────────────

def test_save_adds_the_scene(tab, attributes, edits):
    power_on(attributes)
    capture(tab)
    tab._name.setText('Mine')
    tab._save_btn.click()
    assert edits == [(FADE_BOOK.with_scene(Scene('Mine', {'*': {'power': 'on'}})), 'added "Mine"')]


def test_save_changes_replaces_it_in_place(tab, edits):
    tab.choose('Calm')
    tab._fade.setValue(2.0)
    tab._save_btn.click()
    book, change = edits[-1]
    assert change == 'changed "Calm"' and book.names == FADE_BOOK.names and book.scene('Calm').fade == 2.0


def test_a_rename_keeps_its_cues(tab, edits):
    tab.choose('Red tunnel')
    tab._name.setText('Red')
    tab._save_btn.click()
    book, change = edits[-1]
    assert change == 'renamed "Red tunnel" to "Red"'
    assert book.cues['L2H0'] == 'Red' and book.scene('Red tunnel') is None
    assert book.names.index('Red') == FADE_BOOK.names.index('Red tunnel')


def test_an_empty_name_uses_the_suggestion(tab, attributes, edits):
    power_on(attributes)
    capture(tab)
    tab._save_btn.click()
    assert edits[-1][1] == 'added "Scene 1"'


def test_a_name_in_use_is_refused_in_the_tab(tab, attributes, edits):
    power_on(attributes)
    capture(tab)
    tab._name.setText('calm')
    tab._save_btn.click()
    assert 'already used' in tab.problem() and edits == []
    tab._name.setText('Other')
    tab._save_btn.click()
    assert tab.problem() == '' and edits[-1][1] == 'added "Other"'


def test_save_is_off_until_something_is_captured(tab, attributes, edits):
    assert not tab._save_btn.isEnabled()
    tab._name.setText('X')
    tab._name.returnPressed.emit()
    assert edits == []
    power_on(attributes)
    capture(tab)
    assert tab._save_btn.isEnabled()


@pytest.mark.parametrize('keep', ['nothing', 'layers', 'everything'])
def test_fade_and_keep_are_saved(tab, edits, keep):
    tab.choose('Calm')
    select_data(tab._keep, keep)
    tab._fade.setValue(1.5)
    tab._save_btn.click()
    scene = edits[-1][0].scene('Calm')
    assert (scene.keep, scene.fade) == (keep, 1.5)


def test_delete_asks_first_and_takes_its_cues_too(tab, edits, confirm):
    tab.choose('Blackout')
    confirm.answer = False
    tab._delete_btn.click()
    assert edits == [] and confirm.calls == [('Blackout', 2)]
    confirm.answer = True
    tab._delete_btn.click()
    assert edits == [(FADE_BOOK.without('Blackout'), 'deleted "Blackout"')]
    saved(tab, edits)
    assert tab.loaded() is None and tab.draft() == {} and 'Blackout' not in [row[0] for row in tab.list_rows()]


# ── A new book ───────────────────────────────────────────────────────────

def test_after_a_save_the_new_book_shows_the_saved_scene(tab, attributes, edits):
    power_on(attributes)
    capture(tab)
    tab._name.setText('Mine')
    tab._save_btn.click()
    saved(tab, edits)
    assert tab.loaded() == 'Mine' and tab._list.currentItem().text(0) == 'Mine'
    assert tab._save_btn.text() == 'Save changes'


def test_a_new_book_keeps_an_unsaved_draft(tab, attributes):
    power_on(attributes)
    capture(tab)
    tab._name.setText('Half done')
    tab.set_book(STARTER)
    assert tab.draft() == {'*': {'power': 'on'}} and tab._name.text() == 'Half done'


def test_a_scene_gone_from_the_book_makes_save_add(tab, edits):
    tab.choose('Calm')
    tab.set_book(FADE_BOOK.without('Calm'))
    assert tab.loaded() is None and tab._save_btn.text() == 'Save'
    tab._save_btn.click()
    assert edits[-1][1] == 'added "Calm"'


# ── Try ──────────────────────────────────────────────────────────────────

def test_not_trying_clears_the_override(tab, sent):
    tab.choose('Red tunnel')
    sent.clear()
    tab.resend()
    assert sent == [(1, [])]


def test_try_sends_the_scene_as_the_player_would(tab, sent):
    tab.choose('Red tunnel')
    tab._try.setChecked(True)
    assert tab.trying() and tab._try.text() == 'ON'
    assert sent[-1] == span(TWO, prepare_scene(TWO, RED).states)
    assert sent[-1][0] == 1 and len(sent[-1][1]) == 72


def test_try_follows_every_edit(tab, attributes, sent):
    tab._try.setChecked(True)
    assert sent[-1] == (1, [])                                              # an empty form: nothing to try
    power_on(attributes)
    capture(tab)
    assert sent[-1] == span(TWO, prepare_scene(TWO, Scene('X', {'*': {'power': 'on'}})).states)
    slide(attributes, 'size', 50)
    capture(tab)
    with_size = sent[-1]
    tab.select_content('*', 'a', 'size')
    tab._remove_btn.click()
    assert sent[-1] != with_size
    count = len(sent)
    select_data(tab._keep, 'layers')
    assert len(sent) == count + 1
    tab.choose('Calm')
    assert sent[-1] == span(TWO, prepare_scene(TWO, CALM).states)
    tab._new_btn.click()
    assert sent[-1] == (1, [])
    tab.choose('Calm')
    tab._try.setChecked(False)
    assert sent[-1] == (1, [])


def test_try_spans_gaps_with_zeros(tab, sent):
    apart = rig(('Laser L', GRUOLIN.key, 1), ('Laser R', GRUOLIN.key, 101))
    tab.set_rig(apart)
    tab.choose('Red tunnel')
    tab._try.setChecked(True)
    start, values = sent[-1]
    whole = render_look(apart, prepare_scene(apart, RED).states)
    assert start == 1 and len(values) == 136 and not any(values[36:100])
    assert values[100:] == [whole[c] for c in range(101, 137)] and values[:36] == [whole[c] for c in range(1, 37)]


def test_try_a_keep_scene_goes_over_the_look_playing(tab, sent, playing):
    red = prepare_scene(TWO, RED).states
    playing['look'] = red                                                   # ASSUMPTION(Q49)
    tab.choose('Blue accent')
    tab._try.setChecked(True)
    assert sent[-1] == span(TWO, prepare_scene(TWO, ACCENT, red).states)
    assert sent[-1][1][0] == 255                                            # Red tunnel's power, kept
    playing['look'] = {}
    tab.resend()
    assert sent[-1] == span(TWO, prepare_scene(TWO, ACCENT).states) and sent[-1][1][0] == 0


def test_try_with_nothing_patched_sends_nothing(tab, sent):
    tab.set_rig(rig())
    tab.choose('Red tunnel')
    tab._try.setChecked(True)
    assert sent[-1] == (1, [])


def test_reset_turns_try_off_and_clears_the_form(tab, sent):
    tab.choose('Red tunnel')
    tab._try.setChecked(True)
    sent.clear()
    tab.reset()
    assert not tab.trying() and tab._try.text() == 'OFF'
    assert tab.draft() == {} and tab.loaded() is None and tab._list.currentItem() is None
    assert sent == []


def test_the_playing_scene_is_bold_in_the_list(tab):
    assert tab.bold_rows() == []
    tab.show_playing('Calm')
    assert tab.bold_rows() == ['Calm']
    tab.set_book(FADE_BOOK)                                  # a refilled list keeps it
    assert tab.bold_rows() == ['Calm']
    tab.show_playing('')
    assert tab.bold_rows() == []

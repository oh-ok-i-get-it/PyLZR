"""The tester's Cues tab (gui/cues_tab.py) on its own: the sound-mode grid
and its Dual view, the keys, the marks (inherited, keep, quiet, playing),
choosing a scene emitted as a new book, a new book or a failed save coming
back, and Blackout. saved() plays MainWindow's part: it hands the emitted
book back to the tab."""

import pytest

from player_rigs import FADE_BOOK
from pylzr.fixtures import Scene
from pylzr.gui.cues_tab import NONE, CuesTab
from pylzr.gui.widgets import select_data
from pylzr.midi import KEY_NAMES

SCENES = [NONE, 'Red tunnel', 'Calm', 'Strobe hit', 'Portable', 'Blue accent', 'All white', 'Blackout', 'Glide',
          'Red scan', 'Flash']


@pytest.fixture
def tab(qapp):
    widget = CuesTab()
    widget.set_book(FADE_BOOK)
    yield widget
    widget.deleteLater()


@pytest.fixture
def edits(tab):
    got = []
    tab.book_edited.connect(lambda book, change: got.append((book, change)))
    return got


def saved(tab, edits):
    """MainWindow's part: the emitted book saved and handed back."""
    tab.set_book(edits[-1][0])


def items(combo) -> list[str]:
    return [combo.itemText(i) for i in range(combo.count())]


def marked(tab, prop: str) -> list[str]:
    """The cells with `prop` set, as 'L2H0' (the mode cell) or 'K17'."""
    cells = [(f'L{low}H{high}', tab.mode_cell(low, high)) for low in range(4) for high in range(4)]
    cells += [(f'K{i}', tab.key_cell(i)) for i in range(48)]
    return [key for key, combo in cells if combo.property(prop)]


# ── What the cells show ──────────────────────────────────────────────────

def test_the_mode_grid_shows_each_cells_scene(tab):
    assert tab.mode_cell(2, 0).currentText() == 'Red tunnel'
    assert tab.mode_cell(1, 1).currentText() == 'Calm'
    assert tab.mode_cell(0, 0).currentText() == 'Blackout'
    assert tab.mode_cell(1, 2).currentText() == NONE and tab.mode_cell(1, 2).currentData() is None
    assert all(items(tab.mode_cell(low, high)) == SCENES for low in range(4) for high in range(4))
    assert not tab.dual()


def test_the_dual_toggle_shows_the_dual_cues(tab):
    tab.set_book(FADE_BOOK.with_cue('L2H0D', 'Glide'))
    tab.set_dual(True)
    assert tab.mode_cell(2, 0).currentText() == 'Glide'
    assert tab.mode_cell(2, 0).property('mark') == ''
    tab.set_dual(False)
    assert tab.mode_cell(2, 0).currentText() == 'Red tunnel'


def test_a_dual_cell_with_none_shows_its_plain_scene_greyed(tab):
    tab.set_dual(True)
    cell = tab.mode_cell(2, 0)
    assert cell.currentText() == '(Red tunnel)' and cell.currentData() is None
    assert cell.property('mark') == 'inherited'
    assert "No scene of its own: plays LOW 2 × HIGH 0's" in cell.toolTip()
    empty = tab.mode_cell(1, 2)                              # its plain cell has no scene either
    assert empty.currentText() == NONE and empty.property('mark') == ''
    assert 'No scene of its own' not in empty.toolTip()
    tab.set_dual(False)
    assert cell.currentText() == 'Red tunnel' and cell.property('mark') == ''


def test_the_quiet_cell_is_marked_and_has_no_dual(tab):
    quiet = tab.mode_cell(0, 0)
    assert quiet.property('quiet') == 'true' and 'Also plays when the audio input stalls' in quiet.toolTip()
    assert quiet.isEnabled() and tab.mode_cell(0, 1).property('quiet') == ''
    tab.set_dual(True)
    assert not quiet.isEnabled() and 'no dual variant' in quiet.toolTip()
    assert quiet.currentText() == 'Blackout'                 # the same cue in both views
    tab.set_dual(False)
    assert quiet.isEnabled()


def test_keep_scenes_are_marked(tab):
    layers, everything, whole = tab.key_cell(20), tab.key_cell(21), tab.key_cell(17)
    assert (layers.currentText(), everything.currentText(), whole.currentText()) == (
        'Blue accent', 'All white', 'Strobe hit')
    assert layers.property('mark') == everything.property('mark') == 'keep'
    assert 'Keep untouched layers: a change on top of the look playing' in layers.toolTip()
    assert 'Keep everything unset: a change on top of the look playing' in everything.toolTip()
    assert whole.property('mark') == '' and 'Keep' not in whole.toolTip()
    assert sorted(marked(tab, 'mark')) == ['K20', 'K21', 'K32']   # Flash keeps everything too


def test_the_keys_show_all_48_in_cue_order(tab):
    labels = tab.key_labels()
    assert labels == [name.upper() for name in KEY_NAMES] and len(labels) == 48
    assert labels[:3] == ['1', '2', '3'] and labels[13] == 'Q' and labels[46:] == ['SPACE', 'ENTER']
    assert tab.key_cell(46).currentText() == 'Blackout'
    assert 'K17: the T key' in tab.key_cell(17).toolTip()


# ── Choosing ─────────────────────────────────────────────────────────────

def test_choosing_a_scene_maps_the_cue(tab, edits):
    select_data(tab.mode_cell(3, 0), 'Calm')
    assert edits == [(FADE_BOOK.with_cue('L3H0', 'Calm'), 'mapped L3H0 to "Calm"')]


def test_choosing_none_clears_the_cue(tab, edits):
    tab.key_cell(17).setCurrentIndex(0)
    assert edits == [(FADE_BOOK.with_cue('K17', None), 'cleared K17')]
    saved(tab, edits)
    assert tab.key_cell(17).currentText() == NONE


def test_choosing_in_the_dual_view_maps_the_dual_cue(tab, edits):
    tab.set_dual(True)
    select_data(tab.mode_cell(1, 2), 'Flash')
    assert edits == [(FADE_BOOK.with_cue('L1H2D', 'Flash'), 'mapped L1H2D to "Flash"')]
    saved(tab, edits)
    assert tab.mode_cell(1, 2).currentText() == 'Flash'
    tab.set_dual(False)
    assert tab.mode_cell(1, 2).currentText() == NONE


def test_a_new_book_refills_every_cell(tab):
    red = FADE_BOOK.scene('Red tunnel')
    book = FADE_BOOK.with_scene(Scene('Red tube', red.states), replacing='Red tunnel').without('Calm')
    tab.set_book(book)
    assert tab.mode_cell(2, 0).currentText() == 'Red tube'
    assert tab.mode_cell(1, 1).currentText() == NONE
    assert 'Calm' not in items(tab.key_cell(0)) and 'Red tube' in items(tab.key_cell(0))


def test_a_failed_save_puts_the_cells_back(tab, edits):
    select_data(tab.key_cell(17), 'Calm')
    assert tab.key_cell(17).currentText() == 'Calm' and len(edits) == 1
    tab.show_problem("Couldn't save: Permission denied")
    assert tab.key_cell(17).currentText() == 'Strobe hit'
    assert tab.problem() == "Couldn't save: Permission denied"
    tab.set_book(FADE_BOOK)
    assert tab.problem() == '' and len(edits) == 1


# ── What's playing ───────────────────────────────────────────────────────

def test_the_playing_cue_is_highlighted(tab):
    tab.show_playing('L2H0', 'Red tunnel')
    assert marked(tab, 'playing') == ['L2H0'] and tab.playing_text() == 'Playing: Red tunnel (L2H0)'
    tab.show_playing('K17', 'Strobe hit')
    assert marked(tab, 'playing') == ['K17'] and tab.playing_text() == 'Playing: Strobe hit (K17)'
    tab.set_book(FADE_BOOK)                                  # a refill keeps the highlight
    assert marked(tab, 'playing') == ['K17']


def test_a_dual_cue_highlights_its_cell_in_both_views(tab):
    tab.show_playing('L2H0D', 'Red tunnel')
    assert marked(tab, 'playing') == ['L2H0']
    tab.set_dual(True)
    assert marked(tab, 'playing') == ['L2H0']


def test_dark_and_nothing_yet(tab):
    assert tab.playing_text() == 'Nothing playing yet'
    tab.show_playing('L1H1', 'Calm')
    tab.show_playing('', '')
    assert tab.playing_text() == 'Dark' and marked(tab, 'playing') == []


def test_blackout_asks_the_app(tab):
    got = []
    tab.blackout_requested.connect(lambda: got.append('blackout'))
    tab.click_blackout()
    assert got == ['blackout']


def test_the_tab_never_overrides_the_show(tab, edits):
    got = []
    tab.channels_changed.connect(lambda start, values: got.append((start, values)))
    tab.resend()
    select_data(tab.key_cell(3), 'Calm')
    assert got == [(1, [])]


def test_reset_turns_dual_off(tab, edits):
    got = []
    tab.channels_changed.connect(lambda start, values: got.append((start, values)))
    tab.set_dual(True)
    tab.reset()
    assert not tab.dual() and tab.mode_cell(2, 0).currentText() == 'Red tunnel'
    assert got == [] and edits == []

"""The Scenes and Cues tabs through the real main window: a look built in
the Attributes tab is captured, saved to scenes.json and played by the show;
a failed save shows in the tab; the tab lets the show play until Try is on,
and closing the tester gives the show back. A key mapped in the Cues tab
plays, the tab follows the show live, and its Blackout darkens it (DMX goes
to the fake network)."""

from PyQt5.QtCore import Qt

from helpers import dmx_packets, tone_chunks
from player_rigs import KEYED, LIT, look, write_show
from pylzr.core import AVG_COUNT_RATE_DEFAULT
from pylzr.fixtures import Scene, read_scenes
from pylzr.gui.settings_store import SettingsStore
from pylzr.gui.widgets import select_data


def set_mode(harness, mode):
    harness.window.settings_panel.set_control_mode(mode)


def open_tester(harness):
    harness.window.settings_panel.dmx._tester_btn.click()
    return harness.window._dmx_tester


def lit_by_sound(harness):
    """DMX mode, sound mode on, one loud window: Lit plays (every lit cue is Lit)."""
    set_mode(harness, 'DMX')
    harness.key(Qt.Key_Shift)
    harness.feed(tone_chunks(AVG_COUNT_RATE_DEFAULT, (60, 20000), (8000, 20000)))
    harness.window.app.dmx_out._tick()


def frame(harness) -> bytes:
    harness.window.app.dmx_out._tick()
    return dmx_packets()[-1]['data']


def with_show(make_window):
    """A window whose fixtures folder holds a patch (Laser 1 at 1) and the test show."""
    write_show(SettingsStore().fixtures_folder)
    return make_window()


def scenes_tab(harness):
    tester = open_tester(harness)
    tester._tabs.setCurrentWidget(tester.scenes)
    return tester, tester.scenes


def test_capture_save_and_play(make_window):
    h = with_show(make_window)
    w = h.window
    set_mode(h, 'DMX')
    tester = open_tester(h)
    tester._tabs.setCurrentWidget(tester.attributes)
    tester.attributes._power.setChecked(True)
    select_data(tester.attributes.cell('color').combo, 'red')
    tester._tabs.setCurrentWidget(tester.scenes)
    tester.scenes._name.setText('Red')
    tester.scenes._capture_btn.click()
    tester.scenes._save_btn.click()
    red = Scene('Red', {'*': {'power': 'on', 'color': 'red'}})
    assert read_scenes(w.app.library.folder / 'scenes.json').scene('Red') == red
    assert w.app.player.book.scene('Red') == red and tester.scenes.loaded() == 'Red'
    assert w.app.save_scenes(w.app.library.scenes.with_cue('K17', 'Red'), 'mapped K17') is None   # Task 20's grid
    tester.close()
    h.key(Qt.Key_T)                                                         # slot 17; sound mode is off
    assert frame(h)[:36] == look(w.app, red)


def test_a_failed_save_shows_in_the_tab(make_window, monkeypatch):
    h = with_show(make_window)
    set_mode(h, 'DMX')

    def refuse(*_):
        raise PermissionError(13, 'Permission denied')
    monkeypatch.setattr(h.window.app.library, 'save_scenes', refuse)
    _, tab = scenes_tab(h)
    tab.choose('Lit')
    tab._fade.setValue(1.0)
    tab._save_btn.click()
    assert tab.problem() == "Couldn't save: Permission denied"
    assert h.window.app.player.book.scene('Lit').fade == 0


def test_the_scenes_tab_lets_the_show_play_until_try(make_window):
    h = with_show(make_window)
    lit_by_sound(h)
    _, tab = scenes_tab(h)
    assert frame(h)[:36] == look(h.window.app, LIT)                         # Try off: the show plays
    tab.choose('Keyed')
    tab._try.setChecked(True)
    assert frame(h)[:36] == look(h.window.app, KEYED)
    tab._try.setChecked(False)
    assert frame(h)[:36] == look(h.window.app, LIT)


def test_closing_the_tester_turns_try_off_and_gives_the_show_back(make_window):
    h = with_show(make_window)
    lit_by_sound(h)
    tester, tab = scenes_tab(h)
    tab.choose('Keyed')
    tab._try.setChecked(True)
    assert frame(h)[:36] == look(h.window.app, KEYED)
    tester.close()
    assert frame(h)[:36] == look(h.window.app, LIT)
    tester, tab = scenes_tab(h)
    assert not tab.trying() and frame(h)[:36] == look(h.window.app, LIT)


# ── The Cues tab ─────────────────────────────────────────────────────────

def cues_tab(harness):
    tester = open_tester(harness)
    tester._tabs.setCurrentWidget(tester.cues)
    return tester, tester.cues


def test_the_cue_grid_saves_and_the_key_plays(make_window):
    h = with_show(make_window)
    w = h.window
    set_mode(h, 'DMX')
    tester, tab = cues_tab(h)
    select_data(tab.key_cell(17), 'Lit')
    assert read_scenes(w.app.library.folder / 'scenes.json').cues['K17'] == 'Lit'
    assert w.app.player.book.cues['K17'] == 'Lit' and tab.key_cell(17).currentText() == 'Lit'
    tester.close()
    h.key(Qt.Key_T)                                                         # slot 17; sound mode is off
    assert frame(h)[:36] == look(w.app, LIT)


def test_the_grid_follows_the_show_live(make_window):
    h = with_show(make_window)
    set_mode(h, 'DMX')
    tester, tab = cues_tab(h)
    assert tab.playing_text() == 'Dark'
    h.key(Qt.Key_Shift)
    h.feed(tone_chunks(AVG_COUNT_RATE_DEFAULT, (60, 20000), (8000, 20000)))
    cue, scene = h.window.app.playing()
    assert scene == 'Lit' and tab.playing_text() == f'Playing: Lit ({cue})'
    low, high = int(cue[1]), int(cue[3])
    assert tab.mode_cell(low, high).property('playing') == 'true'
    assert tester.scenes.bold_rows() == ['Lit']


def test_blackout_from_the_cues_tab_darkens_the_show(make_window):
    h = with_show(make_window)
    lit_by_sound(h)
    _, tab = cues_tab(h)
    assert frame(h)[:36] == look(h.window.app, LIT)
    tab.click_blackout()
    assert frame(h) == bytes(512) and tab.playing_text() == 'Dark'


def test_a_failed_grid_save_shows_in_the_cues_tab(make_window, monkeypatch):
    h = with_show(make_window)
    set_mode(h, 'DMX')

    def refuse(*_):
        raise PermissionError(13, 'Permission denied')
    monkeypatch.setattr(h.window.app.library, 'save_scenes', refuse)
    tester, tab = cues_tab(h)
    select_data(tab.key_cell(17), 'Lit')
    assert tab.problem() == "Couldn't save: Permission denied" and tester.scenes.problem() == ''
    assert tab.key_cell(17).currentText() == 'Keyed' and h.window.app.player.book.cues['K17'] == 'Keyed'

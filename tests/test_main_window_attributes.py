"""The Attributes and Patterns tabs through the real main window: the app's
patch reaches the tabs, their values go out at each fixture's own address,
tabs hand the output over, closing clears it (DMX goes to the fake network),
and tags are saved to your copy of the binding."""

import json

from helpers import dmx_packets
from shipped import GRUOLIN, resource

from pylzr.fixtures import read_binding
from pylzr.gui.settings_store import SettingsStore


def frame(harness) -> bytes:
    harness.window.app.dmx_out._tick()
    return dmx_packets()[-1]['data']


def setup(harness, fixtures=2, tab='attributes'):
    """DMX mode, `fixtures` Gruolins patched (at 1, 37, …), the tester open on `tab`."""
    w = harness.window
    for _ in range(fixtures):
        w.settings_panel.dmx.fixtures._add_btn.click()
    w.settings_panel.set_control_mode('DMX')
    w.settings_panel.dmx._tester_btn.click()
    tester = w._dmx_tester
    tester._tabs.setCurrentWidget(getattr(tester, tab))
    return tester, getattr(tester, tab)


def test_the_tester_has_four_tabs(harness):
    tester, _ = setup(harness, fixtures=0)
    assert tester.tabs() == ['Channels', 'Attributes', 'Patterns', 'Scenes', 'Cues']


def test_the_apps_patch_reaches_the_tab(harness):
    _, tab = setup(harness)
    assert [tab._fixture.itemText(i) for i in range(tab._fixture.count())] == ['Laser 1', 'Laser 2']


def test_values_go_out_at_the_fixtures_address(harness):
    _, tab = setup(harness)
    tab._power.setChecked(True)
    data = frame(harness)
    assert data[0] == 255 and not any(data[36:])                            # Laser 1: channels 1–36
    tab._fixture.setCurrentIndex(1)
    tab._power.setChecked(True)
    data = frame(harness)
    assert data[36] == 255 and not any(data[:36])                           # Laser 2 only: Laser 1 back to dark


def test_switching_tabs_hands_the_output_over(harness):
    tester, tab = setup(harness)
    tab._power.setChecked(True)
    assert frame(harness)[0] == 255
    tester._tabs.setCurrentWidget(tester.channels)
    assert frame(harness) == bytes(512)                                     # the channel sliders are all 0
    tester._tabs.setCurrentWidget(tab)
    assert frame(harness)[0] == 255


def test_closing_the_tester_clears_and_forgets(harness):
    tester, tab = setup(harness)
    tab._power.setChecked(True)
    tester.close()
    assert frame(harness) == bytes(512) and not harness.window.app.dmx_out.universe.has_overrides
    assert tab.state() == {}                                                # opening again starts unset


def test_editing_the_patch_while_the_tester_is_open(harness):
    _, tab = setup(harness)
    harness.window.settings_panel.dmx.fixtures._add_btn.click()
    assert tab._fixture.count() == 3 and tab._fixture.itemText(2) == 'Laser 3'


def test_nothing_patched_sends_nothing(harness):
    _, tab = setup(harness, fixtures=0)
    assert tab.fixture() is None and frame(harness) == bytes(512)


# ── The Patterns tab ─────────────────────────────────────────────────────

GROUP, NUMBER = 'Pattern Group', 'Pattern Selection'


def yours():
    """Your copy of the Gruolin binding, in the test's fixtures folder."""
    return SettingsStore().fixtures_folder / 'bindings' / f'{GRUOLIN}.json'


def console(harness):
    return harness.window.log_panel._text.toPlainText()


def tag(tab, number, name, category='line'):
    """Browse to group 0, `number`, and save it as `name`."""
    tab.picker().parts[NUMBER][1].setValue(number)
    tab._name.setText(name)
    tab._category.setCurrentIndex(tab._category.findData(category))
    tab._save_btn.click()


def test_patterns_go_out_at_the_fixtures_address(harness):
    _, tab = setup(harness, tab='patterns')
    tab._fixture.setCurrentIndex(1)
    tab._power.setChecked(True)
    tab.picker().parts[NUMBER][1].setValue(9)
    data = frame(harness)
    assert data[36] == 255 and data[38:40] == bytes([0, 9])                 # Laser 2: channels 37–72
    assert not any(data[:36])


def test_tagging_saves_your_copy_of_the_binding(harness):
    shipped = resource('bindings', f'{GRUOLIN}.json').read_bytes()
    _, tab = setup(harness, fixtures=1, tab='patterns')
    tag(tab, 7, 'fan')
    (entry,) = read_binding(yours(), GRUOLIN).patterns.entries
    assert (entry.name, dict(entry.values), entry.category) == ('fan', {GROUP: 0, NUMBER: 7}, 'line')
    assert resource('bindings', f'{GRUOLIN}.json').read_bytes() == shipped
    assert f'Patterns: tagged "fan" (Gruolin RGB Beam (36ch)), saved to {yours()}' in console(harness)
    assert tab.loaded() == 'fan'


def test_tags_reach_the_attributes_tab(harness):
    tester, tab = setup(harness, fixtures=1, tab='patterns')
    tag(tab, 7, 'fan')
    cell = tester.attributes.pattern_cell('a')
    model = cell.source.model()
    assert model.item(2).isEnabled()                                        # By name
    assert [cell.entry.itemData(i) for i in range(cell.entry.count())] == ['fan']


def test_tags_survive_a_restart(make_window):
    first = make_window()
    _, tab = setup(first, fixtures=1, tab='patterns')
    tag(tab, 7, 'fan')
    first.close()
    second = make_window()
    _, tab = setup(second, fixtures=0, tab='patterns')
    assert [row[0] for row in tab.list_rows()] == ['fan']


def test_a_new_category_is_saved_to_your_vocabulary(harness):
    from pylzr.gui.pattern_library import NEW_CATEGORY
    _, tab = setup(harness, fixtures=1, tab='patterns')
    tab._category.setCurrentIndex(tab._category.findData(NEW_CATEGORY))
    tab._new_name.setText('Line Art')
    tab._add_btn.click()
    saved = json.loads((SettingsStore().fixtures_folder / 'vocabulary.json').read_text(encoding='utf-8'))
    assert saved['categories'] == ['line art']
    assert tab._category.currentData() == 'line art' and tab._new_row.isHidden()
    assert 'Patterns: new category "line art"' in console(harness)


def test_a_failed_save_says_why_and_changes_nothing(harness, monkeypatch):
    _, tab = setup(harness, fixtures=1, tab='patterns')

    def refuse(binding):
        raise OSError(28, 'No space left on device')
    monkeypatch.setattr(harness.window.app.library, 'save_binding', refuse)
    tag(tab, 7, 'fan')
    assert f"Patterns: couldn't save {yours()} (No space left on device)" in console(harness)
    assert tab.problem() == "Couldn't save: No space left on device"
    assert not yours().exists() and harness.window.app.library.renderers[GRUOLIN].library.entries == ()
    assert tab._name.text() == 'fan' and tab.loaded() is None


def test_deleting_a_tag_saves_without_it(harness):
    _, tab = setup(harness, fixtures=1, tab='patterns')
    tag(tab, 7, 'fan')
    tab._confirm_delete = lambda *args: True
    tab._delete_btn.click()
    assert read_binding(yours(), GRUOLIN).patterns.entries == ()
    assert tab.list_rows() == [] and 'Patterns: deleted "fan"' in console(harness)

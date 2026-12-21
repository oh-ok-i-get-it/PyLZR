"""Control Mode, DMX output, the node settings and the channel tester, through
the real main window (DMX goes to the fake network, see conftest)."""

import pytest
from PyQt5.QtCore import Qt

from fakes import udp as fake_udp
from helpers import (
    FakeClock, artpollreply, dmx_packets, note_ons, stall, tone_chunks, wait_for_note_offs, wait_until, watch_with,
)
from player_rigs import LIT, QUIET, SHOW, look, write_show
from pylzr.core import AVG_COUNT_RATE_DEFAULT
from pylzr.dmx import build_artpoll
from pylzr.gui.settings_store import DEFAULTS, SettingsStore

DEFAULT_NODE = ('10.201.6.100', 6454)


def set_mode(harness, mode):
    harness.window.settings_panel.set_control_mode(mode)


def set_node(harness, ip, port_address):
    harness.window.settings_panel.dmx.set_node(ip, port_address)


def frames():
    return [p['data'] for p in dmx_packets()]


def one_cue_of_loud_audio(harness):
    """Turn sound mode on and play one averaging window of loud bass + treble,
    which makes sound mode send a cue."""
    harness.key(Qt.Key_Shift)
    harness.feed(tone_chunks(AVG_COUNT_RATE_DEFAULT, (60, 20000), (8000, 20000)))


# ── Starting up ──────────────────────────────────────────────────────────

def test_starts_in_midi_mode_sending_no_dmx(harness):
    w = harness.window
    assert w.app.output.active == 'MIDI'
    assert not w.app.dmx_out.active
    assert fake_udp.sent == []
    assert not w.settings_panel.dmx._tester_btn.isEnabled()
    assert w.settings_panel._dmx_val.text() == 'Off'


# ── Switching mode ───────────────────────────────────────────────────────

def test_dmx_mode_sends_to_the_node_and_shows_status(harness):
    w = harness.window
    set_mode(harness, 'DMX')
    assert w.app.output.active == 'DMX' and w.app.dmx_out.active
    assert dmx_packets()[0]['to'] == DEFAULT_NODE
    assert w.settings_panel._dmx_val.text() == 'via 10.201.6.50'
    assert w.settings_panel.dmx._tester_btn.isEnabled()
    wait_until(lambda: len(dmx_packets()) >= 3)          # keeps streaming


def test_cues_go_only_to_the_chosen_output(harness):
    set_mode(harness, 'DMX')
    harness.key(Qt.Key_Q)                                # keyboard cue
    one_cue_of_loud_audio(harness)                       # sound-mode cue
    assert note_ons() == []                              # MIDI got nothing

    harness.key(Qt.Key_Shift)                            # sound mode off
    set_mode(harness, 'MIDI')
    harness.key(Qt.Key_Q)
    wait_for_note_offs()
    assert note_ons() == [[73, 112]]                     # MIDI works again


def test_sound_mode_cues_reach_midi_in_midi_mode(harness):
    """Control for the test above: the same audio does send a cue over MIDI."""
    one_cue_of_loud_audio(harness)
    assert len(note_ons()) == 1


def test_leaving_dmx_blacks_out_then_stops(harness, qapp):
    w = harness.window
    set_mode(harness, 'DMX')
    w.app.dmx_out.universe.set(1, 255)
    w.app.dmx_out._tick()
    set_mode(harness, 'MIDI')
    assert frames()[-3:] == [bytes(512)] * 3
    sent = len(fake_udp.sent)
    qapp.processEvents()
    assert len(fake_udp.sent) == sent and not w.app.dmx_out.active
    assert w.settings_panel._dmx_val.text() == 'Off'
    assert not w.settings_panel.dmx._tester_btn.isEnabled()


# ── Node settings ────────────────────────────────────────────────────────

def test_changing_the_node_redirects_packets_and_is_saved(harness):
    set_mode(harness, 'DMX')
    set_node(harness, '10.201.6.101', [0, 1, 2])
    latest = dmx_packets()[-1]
    assert latest['to'] == ('10.201.6.101', 6454)
    assert latest['sub_uni'] == 0x12
    store = SettingsStore()
    assert store.get('dmx/node_ip') == '10.201.6.101'
    assert store.get('dmx/port_address') == [0, 1, 2]


def test_mode_node_and_universe_are_restored_after_restart(make_window):
    first = make_window()
    set_node(first, '10.201.6.101', [0, 0, 3])
    set_mode(first, 'DMX')
    first.close()
    fake_udp.sent.clear()

    w = make_window().window
    assert w.app.output.active == 'DMX' and w.app.dmx_out.active
    assert w.settings_panel._mode_combo.currentData() == 'DMX'
    assert w.settings_panel.dmx._node_ip_edit.text() == '10.201.6.101'
    assert {(p['to'], p['sub_uni']) for p in dmx_packets()} == {(('10.201.6.101', 6454), 3)}  # never the default


def test_unusable_saved_node_falls_back_to_default(make_window):
    SettingsStore().set('dmx/node_ip', 'not an ip')
    SettingsStore().set('app/control_mode', 'DMX')
    make_window()
    assert dmx_packets()[0]['to'] == DEFAULT_NODE


def test_reset_returns_to_midi_and_the_default_node(harness):
    w = harness.window
    set_node(harness, '10.201.6.101', [1, 2, 3])
    set_mode(harness, 'DMX')
    w.settings_panel._reset_btn.click()
    assert w.app.output.active == 'MIDI' and not w.app.dmx_out.active
    assert frames()[-1] == bytes(512)
    assert (w.app.dmx_out.node_ip, str(w.app.dmx_out.port)) == ('10.201.6.100', '0:0:0')
    store = SettingsStore()
    assert {key: store.get(key) for key in DEFAULTS} == DEFAULTS


# ── Channel tester ───────────────────────────────────────────────────────

def open_tester(harness):
    harness.window.settings_panel.dmx._tester_btn.click()
    return harness.window._dmx_tester


def test_tester_values_go_out_live_and_clear_on_close(harness):
    w = harness.window
    set_mode(harness, 'DMX')
    tester = open_tester(harness)
    assert tester.isVisible()
    tester.channels._start_box.setValue(5)
    tester.channels._sliders[0].setValue(200)
    w.app.dmx_out._tick()
    assert frames()[-1][4] == 200                        # channel 5
    tester.close()
    w.app.dmx_out._tick()
    assert frames()[-1] == bytes(512)


def test_tester_is_one_window(harness):
    set_mode(harness, 'DMX')
    assert open_tester(harness) is open_tester(harness)


def test_leaving_dmx_closes_the_tester(harness):
    set_mode(harness, 'DMX')
    tester = open_tester(harness)
    tester.channels._sliders[0].setValue(255)
    set_mode(harness, 'MIDI')
    assert not tester.isVisible()
    assert not harness.window.app.dmx_out.universe.has_overrides


# ── Shutdown ─────────────────────────────────────────────────────────────

def test_closing_the_app_blacks_out_and_releases_the_socket(harness):
    w = harness.window
    set_mode(harness, 'DMX')
    w.app.dmx_out.universe.set(1, 255)
    harness.close()
    assert frames()[-3:] == [bytes(512)] * 3
    assert fake_udp.sockets[0].closed == 1               # the sending socket


def test_blackout_goes_out_before_the_audio_stream_is_closed(harness, monkeypatch):
    """Closing audio or waiting for the FFT thread could block; the laser must
    already be dark by then."""
    from pylzr.audio.audio_input import AudioInput
    w = harness.window
    set_mode(harness, 'DMX')
    w.app.dmx_out.universe.set(1, 255)
    dark_frames_when_audio_closed = []
    original_close = AudioInput.close

    def close(self):
        dark_frames_when_audio_closed.append(sum(f == bytes(512) for f in frames()))
        original_close(self)
    monkeypatch.setattr(AudioInput, 'close', close)
    harness.close()
    assert dark_frames_when_audio_closed and dark_frames_when_audio_closed[0] >= 1
    assert frames()[-1] == bytes(512)


def test_closing_the_app_closes_the_tester(harness):
    set_mode(harness, 'DMX')
    tester = open_tester(harness)
    harness.window.close()
    assert not tester.isVisible()


def test_closing_in_midi_mode_sends_no_dmx(harness):
    harness.close()
    assert fake_udp.sent == []


@pytest.mark.parametrize('mode', ['MIDI', 'DMX'])
def test_control_mode_logged(harness, mode):
    set_mode(harness, 'DMX' if mode == 'MIDI' else 'MIDI')
    set_mode(harness, mode)
    log = harness.window.log_panel._text.toPlainText()
    assert f'Control mode: {mode}' in log
    assert 'not yet implemented' not in log


# ── Node answers ─────────────────────────────────────────────────────────

def test_node_that_answers_turns_the_indicator_green(harness):
    w = harness.window
    set_mode(harness, 'DMX')
    assert ('10.201.6.100', 6454) in [to for data, to in fake_udp.sent if data == build_artpoll()]   # asked
    fake_udp.arrive(artpollreply(), '10.201.6.100')
    wait_until(lambda: w.settings_panel._dmx_val.toolTip() == 'CR011R answered · via 10.201.6.50')
    assert w.app.dmx_out.state == 'connected'


def test_late_dmx_frames_show_in_performance(harness):
    w = harness.window
    set_mode(harness, 'DMX')
    assert w.settings_panel._diag_dmx_late.text() == '0'
    w.app.dmx_out.frame_overrun.emit(2)
    assert w.settings_panel._diag_dmx_late.text() == '2'


def test_closing_the_app_stops_listening(harness):
    set_mode(harness, 'DMX')
    harness.close()
    listener = next(s for s in fake_udp.sockets if s.bound_to == ('', 6454))
    assert listener.closed == 1


# ── Find ─────────────────────────────────────────────────────────────────

def find(harness):
    """Show the window (offscreen) and its settings, as a user would, and click Find."""
    w = harness.window
    w.show()
    w._toggle_settings()
    assert w.settings_panel.isVisible()
    w.settings_panel.dmx._find_btn.click()
    return w


def test_find_asks_every_network_and_the_set_node(harness):
    w = find(harness)
    polls = [to for data, to in fake_udp.sent if data == build_artpoll()]
    assert polls == [('10.255.255.255', 6454), ('10.201.6.100', 6454)]
    assert not w.settings_panel.dmx._find_btn.isEnabled()          # searching
    assert dmx_packets() == []                   # finding sends no DMX (MIDI mode)


def test_picking_a_found_node_configures_and_saves_it(harness):
    w = find(harness)
    fake_udp.arrive(artpollreply(ip='10.201.6.120', subnet=1, sw_out=(4,)), '10.201.6.120')
    w.app.discovery._finish_search()
    dmx = w.settings_panel.dmx
    assert dmx._find_btn.isEnabled()
    [action] = dmx._nodes_menu.actions()
    assert action.text() == 'CR011R · 10.201.6.120 · 0:1:4'
    action.trigger()
    assert (w.app.dmx_out.node_ip, str(w.app.dmx_out.port)) == ('10.201.6.120', '0:1:4')
    store = SettingsStore()
    assert (store.get('dmx/node_ip'), store.get('dmx/port_address')) == ('10.201.6.120', [0, 1, 4])
    assert 'DMX: found CR011R · 10.201.6.120 · 0:1:4' in w.log_panel._text.toPlainText()


def test_nothing_found_logs_what_to_check(harness):
    w = find(harness)
    w.app.discovery._finish_search()
    assert 'no Art-Net nodes answered' in w.log_panel._text.toPlainText()
    assert [a.text() for a in w.settings_panel.dmx._nodes_menu.actions()] == [
        'No Art-Net nodes answered (see the log)']


def test_settings_closed_during_the_search_shows_no_menu(harness):
    w = find(harness)
    w._toggle_settings()                         # closed
    fake_udp.arrive(artpollreply(), '10.201.6.100')
    w.app.discovery._finish_search()
    assert w.settings_panel.dmx._nodes_menu is None
    assert w.settings_panel.dmx._find_btn.isEnabled()
    assert 'DMX: found CR011R · 10.201.6.100 · 0:0:0' in w.log_panel._text.toPlainText()


def test_search_ends_by_itself_in_the_app(harness):
    w = find(harness)
    w.app.discovery._search_timer.setInterval(10)    # instead of 2 s
    w.app.discovery._search_timer.start()
    wait_until(lambda: w.settings_panel.dmx._find_btn.isEnabled())


# ── Audio stall (audit P4, design Q15) ───────────────────────────────────

def test_an_audio_stall_doesnt_stop_dmx(harness):
    w = harness.window
    set_mode(harness, 'DMX')
    harness.key(Qt.Key_Shift)                            # sound mode on
    w.app.dmx_out.set_test_values(1, [255])                  # what the tester's sliders call
    clock = watch_with(w.app.engine, FakeClock())
    stall(w.app.engine, clock)
    assert w.app.engine.audio_stalled
    assert w.app.dmx_out.active and not w.app.safety.triggered
    n = len(dmx_packets())
    wait_until(lambda: len(dmx_packets()) >= n + 2)
    after = frames()[n:]
    assert all(f[0] == 255 for f in after)
    assert bytes(512) not in after


# ── No input device (P6) ─────────────────────────────────────────────────

def test_dmx_and_the_tester_work_with_no_input_device(make_window):
    import pyaudio as fake_pyaudio
    fake_pyaudio.devices[:] = [{'index': 0, 'name': 'Fake Speakers', 'maxInputChannels': 0}]
    harness = make_window()
    w = harness.window
    assert not w.app.engine.audio.is_open
    set_mode(harness, 'DMX')
    w.app.dmx_out.set_test_values(1, [255])
    n = len(dmx_packets())
    wait_until(lambda: len(dmx_packets()) >= n + 2)
    assert all(f[0] == 255 for f in frames()[n:])


# ── Scenes in DMX mode (D3) ──────────────────────────────────────────────

def with_show(make_window, book=SHOW):
    """A window whose fixtures folder holds a patch (Laser 1 at 1) and `book`."""
    write_show(SettingsStore().fixtures_folder, book)
    return make_window()


def lit_by_sound(harness):
    """DMX mode, sound mode on, one loud window: Lit plays (every lit cue is Lit)."""
    set_mode(harness, 'DMX')
    one_cue_of_loud_audio(harness)
    harness.window.app.dmx_out._tick()


def test_sound_mode_plays_scenes_in_dmx_mode(make_window):
    h = with_show(make_window)
    lit_by_sound(h)
    assert frames()[-1][:36] == look(h.window.app, LIT) and frames()[-1][0] == 255
    assert note_ons() == []


def test_entering_dmx_with_sound_mode_on_plays_the_current_scene(make_window):
    h = with_show(make_window)
    one_cue_of_loud_audio(h)                             # MIDI mode
    assert len(note_ons()) == 1
    n = len(dmx_packets())
    set_mode(h, 'DMX')
    assert frames()[n] == bytes(512)                     # dark first
    h.window.app.dmx_out._tick()
    assert frames()[-1][:36] == look(h.window.app, LIT)  # with no new audio


def test_the_tester_still_overrides_a_scene(make_window):
    h = with_show(make_window)
    lit_by_sound(h)
    tester = open_tester(h)
    tester.channels._start_box.setValue(5)
    tester.channels._sliders[0].setValue(200)
    h.window.app.dmx_out._tick()
    assert frames()[-1][4] == 200 and frames()[-1][0] == 255
    tester.close()
    h.window.app.dmx_out._tick()
    assert frames()[-1][:36] == look(h.window.app, LIT)


@pytest.mark.parametrize('quiet', ['quiet look', 'blackout'])
def test_a_stall_in_dmx_mode_plays_the_quiet_scene(make_window, quiet):
    """Q45: a stall sends the quiet cue, which plays its scene."""
    book = SHOW if quiet == 'quiet look' else SHOW.with_cue('L0H0', 'Blackout')
    h = with_show(make_window, book)
    w = h.window
    lit_by_sound(h)
    assert frames()[-1][0] == 255
    stall(w.app.engine, watch_with(w.app.engine, FakeClock()))
    w.app.dmx_out._tick()
    if quiet == 'quiet look':
        assert w.app.player.current.name == 'Quiet' and frames()[-1][:36] == look(w.app, QUIET)
    else:
        assert w.app.player.current.name == 'Blackout' and frames()[-1] == bytes(512)
    assert not w.app.safety.triggered


def test_closing_with_a_scene_playing_blacks_out(make_window):
    h = with_show(make_window)
    lit_by_sound(h)
    assert frames()[-1][0] == 255
    h.close()
    assert frames()[-3:] == [bytes(512)] * 3

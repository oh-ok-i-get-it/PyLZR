"""App-level behaviour of the main window, driven through its public surface
(keys, panel signals) with fake audio and MIDI."""

import gc
import logging

import pyaudio as fake_pyaudio
import rtmidi as fake_rtmidi
from PyQt5.QtCore import QEvent, QPoint, Qt
from PyQt5.QtGui import QKeyEvent
from PyQt5.QtWidgets import QApplication

from helpers import (
    FakeClock, note_messages, note_ons, stall, tone_chunks, wait_for_note_offs, wait_until, watch_with,
)
from pylzr.gui.settings_panel import _IND_OFF, _IND_ON
from pylzr.gui.settings_store import SettingsStore


def log_text(harness):
    return harness.window.log_panel._text.toPlainText()


# ── Startup / MIDI connection ────────────────────────────────────────────────

def test_startup_on_mac_uses_virtual_port(harness):
    sp = harness.window.settings_panel
    assert harness.window.app.midi_out.connected
    assert sp._midi_combo.currentText() == 'PyLZR-MIDI (virtual)'
    assert sp._midi_val.text() == 'PyLZR-MIDI (virtual)'
    assert 'MIDI: opened "PyLZR-MIDI (virtual)"' in log_text(harness)


def test_startup_on_windows_without_loopmidi(make_window):
    fake_rtmidi.reset('win')
    harness = make_window()
    sp = harness.window.settings_panel
    assert not harness.window.app.midi_out.connected
    assert sp._midi_combo.currentIndex() == -1
    assert sp._midi_val.text() == 'Not connected'
    assert log_text(harness).count('loopMIDI') == 1      # hint shown once


def test_windows_connects_when_loopmidi_appears_and_settings_opened(make_window):
    fake_rtmidi.reset('win')
    harness = make_window()
    fake_rtmidi.ports.append('PyLZR-MIDI 1')
    harness.window.controls.gear_button.click()
    assert harness.window.app.midi_out.port_label == 'PyLZR-MIDI 1'
    assert harness.window.settings_panel._midi_combo.currentText() == 'PyLZR-MIDI 1'


def test_choosing_another_midi_port(harness):
    combo = harness.window.settings_panel._midi_combo
    combo.setCurrentIndex(combo.findText('IAC Driver Bus 1'))
    harness.key(Qt.Key_Q)
    wait_for_note_offs()
    assert fake_rtmidi.sent[-2:] == [('IAC Driver Bus 1', [0x90, 73, 112]),
                                     ('IAC Driver Bus 1', [0x80, 73, 0])]
    gc.collect()
    assert fake_rtmidi.live_virtual == []


# ── Keyboard and sound mode ──────────────────────────────────────────────────

def test_keyboard_notes_only_while_sound_mode_off(os_name, harness):   # os_name first: sets the OS before the window exists
    if os_name == 'win':
        fake_rtmidi.ports.append('PyLZR-MIDI 1')
        harness.window.controls.gear_button.click()     # reconnect to loopMIDI
    harness.key(Qt.Key_Q)
    harness.key(Qt.Key_Shift)          # sound mode ON: keys ignored
    harness.key(Qt.Key_W)
    harness.key(Qt.Key_Shift)          # sound mode OFF again
    harness.key(Qt.Key_E)
    wait_for_note_offs()
    assert [m[1] for m in note_messages() if m[0] == 0x90] == [73, 75]


def press(widget, key, text='', auto_repeat=False):
    QApplication.sendEvent(widget, QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, text, auto_repeat))


def test_held_keys_act_once(harness):
    """Holding a key sends its note once; auto-repeat presses are ignored."""
    w = harness.window
    press(w, Qt.Key_Q, 'q')
    for _ in range(5):
        press(w, Qt.Key_Q, 'q', auto_repeat=True)
    wait_for_note_offs()
    assert [m[1] for m in note_messages() if m[0] == 0x90] == [73]


def test_held_shift_toggles_sound_mode_once(harness):
    w = harness.window
    press(w, Qt.Key_Shift)
    for _ in range(5):
        press(w, Qt.Key_Shift, auto_repeat=True)
    assert w.app.engine.sound_mode.enabled


def test_sound_mode_buttons_stay_in_sync(harness):
    controls, settings = harness.window.controls, harness.window.settings_panel
    harness.key(Qt.Key_Shift)
    assert controls._sm_button.isChecked() and settings._sm_btn.isChecked()
    controls._sm_button.click()
    assert not controls._sm_button.isChecked() and not settings._sm_btn.isChecked()
    settings._sm_btn.click()
    assert controls._sm_button.isChecked() and settings._sm_btn.isChecked()
    assert harness.window.app.engine.sound_mode.enabled


def test_status_label_shows_last_key(harness):
    harness.key(Qt.Key_Q)
    assert harness.window.controls.status_label.text() == f'Key: q (code {int(Qt.Key_Q)})'


# ── Settings panel ───────────────────────────────────────────────────────────

def expected_panel_pos(window):
    gear = window.controls.gear_button
    br = gear.mapTo(window, QPoint(gear.width(), gear.height()))
    return QPoint(max(0, br.x() - window.settings_panel.width()), br.y())


def test_settings_panel_opens_under_gear_and_follows_resize(harness, qapp):
    w = harness.window
    w.show()
    qapp.processEvents()
    w.controls.gear_button.click()
    assert w.settings_panel.isVisible() and w.controls.gear_button.isChecked()
    assert w.settings_panel.pos() == expected_panel_pos(w)

    w.resize(w.width() + 200, w.height())
    qapp.processEvents()
    assert w.settings_panel.pos() == expected_panel_pos(w)

    w.controls.gear_button.click()
    assert not w.settings_panel.isVisible() and not w.controls.gear_button.isChecked()


def test_audio_device_list_excludes_output_only_devices(harness):
    combo = harness.window.settings_panel._device_combo
    assert [combo.itemText(i) for i in range(combo.count())] == ['Fake Mic', 'Fake Line In']


def test_switch_audio_device(harness):
    w = harness.window
    old_stream = fake_pyaudio.streams[-1]
    w.settings_panel.audio_device_changed.emit(1)
    assert w.app.engine.audio.device_name == 'Fake Line In'
    assert w.settings_panel._audio_val.text() == 'Fake Line In'
    assert old_stream.closed
    harness.feed(tone_chunks(2, (80, 400)))      # audio still flows
    assert len(harness.frames) == 2


def test_failed_audio_device_switch_keeps_old_device(harness):
    w = harness.window
    fake_pyaudio.fail_open.add(1)
    w.settings_panel.audio_device_changed.emit(1)
    assert w.app.engine.audio.device_name == 'Fake Mic'
    assert w.settings_panel._audio_val.text() == 'Switch failed'
    assert 'Audio device switch failed' in log_text(harness)
    harness.feed(tone_chunks(2, (80, 400)))
    assert len(harness.frames) == 2


def test_default_log_level_matches_settings(harness):
    log = logging.getLogger('pylzr.test')
    assert harness.window.settings_panel._log_combo.currentText() == 'Info'
    before = log_text(harness)
    log.debug('hidden at the default level')
    log.info('shown at the default level')
    added = log_text(harness)[len(before):]
    assert 'hidden' not in added and 'shown' in added


def test_log_level_filters_console(harness):
    w = harness.window
    w.settings_panel.log_level_changed.emit('quiet')
    before = log_text(harness)
    harness.key(Qt.Key_Q)
    assert log_text(harness) == before


def test_level_meter_tracks_input_when_settings_open(harness):
    w = harness.window
    w.show()                       # the meter only updates while the panel is visible
    w.controls.gear_button.click()
    harness.feed(tone_chunks(1, (440, 16384)))
    assert 49 <= w.settings_panel._level_bar.value() <= 50


# ── Shutdown ─────────────────────────────────────────────────────────────────

def test_close_releases_audio_midi_and_fft_thread(harness):
    w = harness.window
    harness.close()
    gc.collect()
    assert fake_pyaudio.streams[-1].closed
    assert not w.app.midi_out.connected and fake_rtmidi.live_virtual == []
    wait_until(lambda: w.app.engine.fft_thread.isFinished())


def test_rescan_button_lists_new_devices(harness):
    w = harness.window
    fake_pyaudio.devices.append({'index': 3, 'name': 'USB Interface', 'maxInputChannels': 2})
    w.settings_panel._rescan_btn.click()
    combo = w.settings_panel._device_combo
    assert 'USB Interface' in [combo.itemText(i) for i in range(combo.count())]
    assert combo.currentText() == 'Fake Mic'
    harness.feed(tone_chunks(1, (440, 1000)))        # audio still flows after the restart
    assert len(harness.frames) == 1


def test_failed_rescan_shows_status(harness):
    fake_pyaudio.fail_open.add(0)
    harness.window.settings_panel._rescan_btn.click()
    assert harness.window.settings_panel._audio_val.text() == 'Rescan failed'
    assert 'Audio device rescan failed' in log_text(harness)


# ── Audio stall (audit P4) ───────────────────────────────────────────────────

def test_an_audio_stall_turns_the_dot_red_and_back(harness):
    w = harness.window
    clock = watch_with(w.app.engine, FakeClock())
    stall(w.app.engine, clock)
    sp = w.settings_panel
    assert sp._audio_val.text() == 'No audio'
    assert sp._audio_dot.styleSheet() == _IND_OFF
    harness.feed(tone_chunks(1, (440, 1000)))
    w.app.engine._check_audio()
    assert sp._audio_val.text() == 'Fake Mic'
    assert sp._audio_dot.styleSheet() == _IND_ON


def test_an_audio_stall_sends_space_to_soundswitch(harness):
    w = harness.window
    clock = watch_with(w.app.engine, FakeClock())
    harness.key(Qt.Key_Shift)                            # sound mode on
    harness.feed(tone_chunks(20, (80, 400)))
    assert note_ons()[-1] == [82, 112]
    stall(w.app.engine, clock)
    assert note_ons()[-1] == [106, 112]
    wait_for_note_offs()


def test_stall_warning_and_recovery_show_in_the_console(harness):
    w = harness.window
    assert w.settings_panel._log_combo.currentText() == 'Info'      # the console's default level
    clock = watch_with(w.app.engine, FakeClock())
    icons = w.log_panel._text.toHtml().count('pylzr-icon:triangle-alert')
    stall(w.app.engine, clock)
    text = log_text(harness)
    assert 'no sound from "Fake Mic" for 2 s' in text
    assert 'Check the audio interface' in text
    assert 'click ↻ next to Device in Settings' in text
    assert w.log_panel._text.toHtml().count('pylzr-icon:triangle-alert') == icons + 1
    harness.feed(tone_chunks(1, (440, 1000)))
    w.app.engine._check_audio()
    assert '"Fake Mic" is sending sound again.' in log_text(harness)


# ── No input device (P6) ─────────────────────────────────────────────────────

def no_inputs():
    """Only an output device: PortAudio has no input (call before making the window)."""
    fake_pyaudio.devices[:] = [{'index': 0, 'name': 'Fake Speakers', 'maxInputChannels': 0}]


def plug_in(name: str):
    fake_pyaudio.devices.append({'index': len(fake_pyaudio.devices), 'name': name, 'maxInputChannels': 1})


def device_list(w) -> list[str]:
    combo = w.settings_panel._device_combo
    return [combo.itemText(i) for i in range(combo.count())]


def assert_no_input(w, reason: str):
    sp = w.settings_panel
    assert sp._audio_val.text() == 'No input device'
    assert sp._audio_dot.styleSheet() == _IND_OFF
    assert reason in sp._audio_val.toolTip()


def test_window_opens_with_no_input_devices(make_window):
    no_inputs()
    harness = make_window()
    w = harness.window
    assert_no_input(w, 'no input devices found')
    assert device_list(w) == []
    assert w.settings_panel._device_combo.shown_text() == 'No devices found'
    assert log_text(harness).count('Audio: no input device') == 1
    harness.key(Qt.Key_Q)
    wait_for_note_offs()
    assert [73, 112] in note_ons()


def test_window_opens_with_the_default_input_busy(make_window):
    fake_pyaudio.fail_open.add(0)
    harness = make_window()
    w = harness.window
    assert_no_input(w, 'Device unavailable')
    assert 'Device unavailable' in log_text(harness)
    assert device_list(w) == ['Fake Mic', 'Fake Line In']
    assert w.settings_panel._device_combo.currentIndex() == -1


def test_rescan_opens_a_device_plugged_in_later(make_window):
    no_inputs()
    harness = make_window()
    w = harness.window
    plug_in('Fake Mic')
    w.settings_panel._rescan_btn.click()
    sp = w.settings_panel
    assert sp._audio_val.text() == 'Fake Mic' and sp._audio_dot.styleSheet() == _IND_ON
    assert sp._device_combo.currentText() == 'Fake Mic'
    harness.feed(tone_chunks(2, (440, 1000)))
    assert len(harness.frames) == 2


def test_choosing_a_device_from_no_input_opens_and_captures_it(make_window):
    fake_pyaudio.fail_open.add(0)
    harness = make_window()
    w = harness.window
    combo = w.settings_panel._device_combo
    combo.setCurrentIndex(combo.findText('Fake Line In'))
    assert w.settings_panel._audio_val.text() == 'Fake Line In'
    assert w.settings_panel._audio_dot.styleSheet() == _IND_ON
    harness.feed(tone_chunks(2, (440, 1000)))
    assert len(harness.frames) == 2
    assert w.app.store.get('audio/device') == 'Fake Line In'


def test_no_stall_warning_without_an_input_device(make_window):
    no_inputs()
    harness = make_window()
    w = harness.window
    clock = watch_with(w.app.engine, FakeClock())
    for _ in range(20):                                  # 5 s of checks
        clock.advance(0.25)
        w.app.engine._check_audio()
    assert 'no sound from' not in log_text(harness)
    assert w.settings_panel._audio_val.text() == 'No input device'
    plug_in('Fake Mic')
    w.settings_panel._rescan_btn.click()
    stall(w.app.engine, clock)
    assert w.settings_panel._audio_val.text() == 'No audio'


def test_closing_from_no_input_releases_portaudio_and_the_fft_thread(make_window):
    no_inputs()
    harness = make_window()
    w = harness.window
    harness.close()
    assert fake_pyaudio.instances[-1].terminated
    wait_until(lambda: w.app.engine.fft_thread.isFinished())


def test_a_start_with_no_input_keeps_the_saved_device(make_window):
    store = SettingsStore()
    store.set('audio/device', 'USB Interface')
    store.flush()
    no_inputs()
    w = make_window().window
    assert w.app.store.get('audio/device') == 'USB Interface'
    plug_in('Fake Mic')
    plug_in('USB Interface')
    w.settings_panel._rescan_btn.click()
    assert w.app.engine.audio.device_name == 'USB Interface'
    assert w.settings_panel._audio_val.text() == 'USB Interface'
    assert w.app.store.get('audio/device') == 'USB Interface'


def test_reset_to_defaults_with_no_input_device(make_window):
    no_inputs()
    w = make_window().window
    w.settings_panel._reset_btn.click()
    assert_no_input(w, 'no input devices found')


def test_failed_rescan_selects_no_device(harness):
    fake_pyaudio.fail_open.add(0)
    w = harness.window
    w.settings_panel._rescan_btn.click()
    assert w.settings_panel._audio_val.text() == 'Rescan failed'
    assert 'Device unavailable' in w.settings_panel._audio_val.toolTip()
    assert device_list(w) == ['Fake Mic', 'Fake Line In']
    assert w.settings_panel._device_combo.currentIndex() == -1

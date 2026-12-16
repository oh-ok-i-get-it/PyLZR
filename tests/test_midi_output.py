import gc
import threading

import pytest
import rtmidi as fake_rtmidi

from PyQt5.QtCore import Qt

from pylzr.core.cues import KeyCue, ModeCue
from pylzr.midi import BLACKOUT_NOTE, MIDIOutput, key_cue, note_for
from pylzr.midi.midi_output import VIRTUAL_LABEL

from helpers import wait_for_note_offs, wait_until

# MIDIOutput doesn't need a QApplication today; tests that wait use the Qt
# event loop so they keep working if note-offs move to a QTimer.
pytestmark = pytest.mark.usefixtures('qapp')


def connect(m: MIDIOutput) -> MIDIOutput:
    m.open(m.default_port())
    return m


def test_starts_disconnected():
    m = MIDIOutput()
    assert not m.connected
    assert m.port_label is None
    assert m.port_name == 'Not connected'


@pytest.mark.parametrize('os_name, expected', [
    ('win', ['Microsoft GS Wavetable Synth']),
    ('mac', [VIRTUAL_LABEL, 'IAC Driver Bus 1']),
])
def test_list_ports(os_name, expected):
    fake_rtmidi.reset(os_name)
    assert MIDIOutput().list_ports() == expected


def test_mac_defaults_to_own_virtual_port_not_first_system_port():
    m = connect(MIDIOutput())
    assert m.connected and m.port_label == VIRTUAL_LABEL
    assert fake_rtmidi.live_virtual == ['PyLZR-MIDI']


def test_windows_without_loopmidi_stays_disconnected():
    fake_rtmidi.reset('win')
    m = connect(MIDIOutput())
    assert not m.connected       # never falls back to the GS Wavetable synth


def test_named_port_preferred_on_every_os(os_name):
    fake_rtmidi.ports.append('PyLZR-MIDI 1')    # e.g. a loopMIDI port
    m = connect(MIDIOutput())
    assert m.port_label == 'PyLZR-MIDI 1'
    assert fake_rtmidi.live_virtual == []


def test_press_note_sends_on_then_off(os_name):
    fake_rtmidi.ports.append('PyLZR-MIDI 1')
    m = connect(MIDIOutput())
    m.press_note(64)
    wait_for_note_offs()
    assert fake_rtmidi.sent == [('PyLZR-MIDI 1', [0x90, 64, 112]),
                                ('PyLZR-MIDI 1', [0x80, 64, 0])]


def test_press_note_is_noop_while_disconnected():
    fake_rtmidi.reset('win')
    m = connect(MIDIOutput())
    m.press_note(64)
    assert fake_rtmidi.sent == []


def test_switching_port_drops_pending_note_off():
    m = connect(MIDIOutput())
    m.press_note(64)
    m.open('IAC Driver Bus 1')
    m.press_note(65)
    # Note 65's OFF is due after note 64's would have been, so once it arrives
    # note 64's OFF has had its chance
    wait_until(lambda: ('IAC Driver Bus 1', [0x80, 65, 0]) in fake_rtmidi.sent)
    assert fake_rtmidi.sent == [('PyLZR-MIDI', [0x90, 64, 112]),
                                ('IAC Driver Bus 1', [0x90, 65, 112]),
                                ('IAC Driver Bus 1', [0x80, 65, 0])]


def test_virtual_port_released_on_switch_and_reopenable():
    m = connect(MIDIOutput())
    m.open('IAC Driver Bus 1')
    gc.collect()
    assert fake_rtmidi.live_virtual == []
    assert m.open(VIRTUAL_LABEL)
    assert fake_rtmidi.live_virtual == ['PyLZR-MIDI']


def test_open_missing_port_fails_cleanly():
    m = connect(MIDIOutput())
    assert m.open('No Such Port') is False
    assert not m.connected and m.port_name == 'Not connected'


def test_close_releases_port():
    m = connect(MIDIOutput())
    m.close()
    gc.collect()
    assert not m.connected and fake_rtmidi.live_virtual == []
    m.close()   # safe to call twice


# ── Emergency stop ───────────────────────────────────────────────────────────

ALL_OFF = [0xB0, 123, 0]


def connect_named() -> tuple[MIDIOutput, str]:
    fake_rtmidi.ports.append('PyLZR-MIDI 1')
    return connect(MIDIOutput()), 'PyLZR-MIDI 1'


def test_panic_sends_all_notes_off_then_the_note_on_and_off(os_name):
    m, port = connect_named()
    assert m.panic(106) is True
    assert fake_rtmidi.sent == [(port, ALL_OFF), (port, [0x90, 106, 112]), (port, [0x80, 106, 0])]


def test_panic_without_a_note_sends_only_all_notes_off():
    m = connect(MIDIOutput())
    assert m.panic() is False
    assert [msg for _, msg in fake_rtmidi.sent] == [ALL_OFF]


def test_panic_while_disconnected_sends_nothing():
    fake_rtmidi.reset('win')
    m = connect(MIDIOutput())
    assert m.panic(106) is False
    assert fake_rtmidi.sent == []


def test_panic_keeps_going_when_a_send_fails(caplog):
    m = connect(MIDIOutput())
    real = m.midiout.send_message
    calls = []

    def flaky(message):
        calls.append(message)
        if len(calls) == 1:
            raise fake_rtmidi.RtMidiError('driver hiccup')
        real(message)

    m.midiout.send_message = flaky
    assert m.panic(106) is True
    assert [msg for _, msg in fake_rtmidi.sent] == [[0x90, 106, 112], [0x80, 106, 0]]
    errors = [r for r in caplog.records if r.levelname == 'ERROR']
    assert len(errors) == 1 and '[176, 123, 0]' in errors[0].getMessage()


def test_panic_returns_false_when_the_note_on_fails():
    m = connect(MIDIOutput())
    real = m.midiout.send_message

    def no_note_on(message):
        if message[0] == 0x90:
            raise fake_rtmidi.RtMidiError('driver hiccup')
        real(message)

    m.midiout.send_message = no_note_on
    assert m.panic(106) is False


def test_panic_on_a_port_closed_underneath_does_not_raise(caplog):
    m = connect_named()[0]
    m.midiout.close_port()                 # the fake then raises InvalidUseError on every send
    assert m.panic(106) is False
    assert any(r.levelname == 'ERROR' for r in caplog.records)


def test_panic_from_another_thread():
    m, port = connect_named()
    t = threading.Thread(target=m.panic, args=(106,))
    t.start()
    t.join()
    assert fake_rtmidi.sent == [(port, ALL_OFF), (port, [0x90, 106, 112]), (port, [0x80, 106, 0])]


def test_a_pending_note_off_still_arrives_after_panic():
    m = connect(MIDIOutput())
    m.press_note(64)
    m.panic(106)
    wait_for_note_offs()
    assert [msg for _, msg in fake_rtmidi.sent] == [
        [0x90, 64, 112], ALL_OFF, [0x90, 106, 112], [0x80, 106, 0], [0x80, 64, 0]]


# ── Last note (design Q21) ───────────────────────────────────────────────────

SPACE = 106


def note_ons_sent() -> list[int]:
    return [msg[1] for _, msg in fake_rtmidi.sent if msg[0] == 0x90]


def test_last_note_is_the_last_note_on_sent():
    m = connect(MIDIOutput())
    assert m.last_note is None
    m.press_note(64)
    assert m.last_note == 64
    m.panic(SPACE)
    assert m.last_note == SPACE
    m.panic()                                    # all notes off only
    assert m.last_note == SPACE
    m.forget_last_note()
    assert m.last_note is None
    m.press_note(64)
    m.close()
    assert m.last_note is None
    m.open(m.default_port())
    assert m.last_note is None

    m.press_note(64)
    real = m.midiout.send_message

    def fails_on_70(message):
        if message[:2] == [0x90, 70]:
            raise fake_rtmidi.RtMidiError('driver hiccup')
        real(message)

    m.midiout.send_message = fails_on_70
    with pytest.raises(fake_rtmidi.RtMidiError):
        m.press_note(70)
    assert m.last_note == 64                     # a failed send doesn't count
    m.close()                                    # drops the pending Note OFF, so it can't land in a later test


def test_skip_if_last_skips_only_a_repeat():
    m = connect(MIDIOutput())
    m.press_note(SPACE, skip_if_last=True)
    m.press_note(SPACE, skip_if_last=True)
    assert note_ons_sent() == [SPACE]
    m.press_note(82)
    m.press_note(SPACE, skip_if_last=True)
    assert note_ons_sent() == [SPACE, 82, SPACE]
    m.press_note(SPACE)                          # the keyboard's path: never skips
    m.press_note(SPACE)
    assert note_ons_sent() == [SPACE, 82, SPACE, SPACE, SPACE]
    wait_for_note_offs()


def test_panic_skips_its_note_when_it_is_already_the_last_note():
    m = connect(MIDIOutput())
    m.press_note(SPACE)
    before = len(fake_rtmidi.sent)
    assert m.panic(SPACE) is False
    assert [msg for _, msg in fake_rtmidi.sent[before:]] == [ALL_OFF]
    m.press_note(82)
    before = len(fake_rtmidi.sent)
    assert m.panic(SPACE) is True
    assert [msg for _, msg in fake_rtmidi.sent[before:]] == [ALL_OFF, [0x90, SPACE, 112], [0x80, SPACE, 0]]
    wait_for_note_offs()


def test_panic_and_a_skipping_press_on_two_threads_send_space_once():
    m = connect(MIDIOutput())
    real = m.midiout.send_message
    main = threading.current_thread()
    result = {}
    stopper = threading.Thread(target=lambda: result.setdefault('panic', m.panic(SPACE)))

    def send(message):
        if message[:2] == [0x90, SPACE] and threading.current_thread() is main and not stopper.is_alive()                 and 'panic' not in result:
            stopper.start()                      # the stop arrives while press_note is sending SPACE
            stopper.join(0.05)                   # with the check under the lock, it is still waiting
        real(message)

    m.midiout.send_message = send
    m.press_note(SPACE, skip_if_last=True)
    stopper.join()
    assert note_ons_sent() == [SPACE]
    assert result['panic'] is False
    wait_for_note_offs()


# ── Cues (D3 prep 1) ─────────────────────────────────────────────────────────

# (low_mode, high_mode) -> MIDI note with dual mode off. (0, 0) is "SPACE".
# Written out here, not read from MODE_NOTES, so the table is checked independently.
BASE_NOTES = {
    (0, 0): 106, (0, 1): 60, (0, 2): 61, (0, 3): 62,
    (1, 0): 63,  (1, 1): 64, (1, 2): 65, (1, 3): 66,
    (2, 0): 67,  (2, 1): 68, (2, 2): 69, (2, 3): 70,
    (3, 0): 71,  (3, 1): 72, (3, 2): 73, (3, 3): 74,
}
DUAL_MODE_OFFSET = 15

MODE_CUES = [ModeCue(low, high, dual) for (low, high) in BASE_NOTES for dual in (False, True)
             if not (dual and (low, high) == (0, 0))]


@pytest.mark.parametrize('cue', MODE_CUES, ids=repr)
def test_note_for_every_mode_cue(cue):
    expected = BASE_NOTES[cue.low, cue.high] + (DUAL_MODE_OFFSET if cue.dual else 0)
    assert note_for(cue) == expected


def test_key_cue_notes_run_from_60_to_107():
    assert [note_for(KeyCue(i)) for i in range(48)] == list(range(60, 108))


def test_note_for_refuses_what_is_not_a_cue():
    with pytest.raises(TypeError):
        note_for(64)


def test_blackout_note_is_the_space_key_and_the_quiet_cue():
    assert BLACKOUT_NOTE == 106
    assert note_for(ModeCue(0, 0)) == BLACKOUT_NOTE
    assert note_for(key_cue(int(Qt.Key_Space))) == BLACKOUT_NOTE


def test_send_plays_the_cues_note():
    m = connect(MIDIOutput())
    m.send(ModeCue(2, 0, True))
    wait_for_note_offs()
    assert [msg for _, msg in fake_rtmidi.sent] == [[0x90, 82, 112], [0x80, 82, 0]]


def test_send_while_disconnected_sends_nothing():
    m = MIDIOutput()
    m.send(KeyCue(0, '1'))
    assert fake_rtmidi.sent == []


def test_only_the_quiet_cue_is_not_repeated():
    m = connect(MIDIOutput())
    quiet, space_key = ModeCue(0, 0), KeyCue(46, 'SPACE')
    m.send(quiet)
    m.send(quiet)
    assert note_ons_sent() == [SPACE]
    m.send(ModeCue(2, 0, True))
    m.send(quiet)
    assert note_ons_sent() == [SPACE, 82, SPACE]
    m.send(space_key)                            # the keyboard: never skipped
    m.send(space_key)
    assert note_ons_sent() == [SPACE, 82, SPACE, SPACE, SPACE]
    wait_for_note_offs()


def test_send_logs_the_note_at_debug(caplog):
    m = connect(MIDIOutput())
    with caplog.at_level('DEBUG', logger='pylzr'):
        m.send(KeyCue(13, 'q'))
    lines = [r.getMessage() for r in caplog.records if r.name == 'pylzr.midi' and r.levelname == 'DEBUG']
    assert lines == ["MIDI: KeyCue(index=13, name='q') → note 73"]
    wait_for_note_offs()

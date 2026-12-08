import numpy as np
import pyaudio as fake_pyaudio
import pytest

from pylzr.audio import AudioInput


def warnings(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelname == 'WARNING']


def no_inputs():
    """Only an output device: PortAudio has no input, so no default input either."""
    fake_pyaudio.devices[:] = [{'index': 0, 'name': 'Fake Speakers', 'maxInputChannels': 0}]


def plug_in(name: str) -> int:
    index = len(fake_pyaudio.devices)
    fake_pyaudio.devices.append({'index': index, 'name': name, 'maxInputChannels': 1})
    return index


def test_opens_default_device():
    audio = AudioInput()
    assert (audio.device_index, audio.device_name) == (0, 'Fake Mic')
    assert len(fake_pyaudio.streams) == 1


def test_switch_device_closes_old_stream():
    audio = AudioInput()
    pa = audio._pa
    old = fake_pyaudio.streams[-1]
    audio.switch_device(1)
    assert (audio.device_index, audio.device_name) == (1, 'Fake Line In')
    assert old.closed and not fake_pyaudio.streams[-1].closed
    assert audio._pa is pa and not pa.terminated       # PortAudio is not restarted


def test_failed_switch_keeps_current_device():
    received = []
    audio = AudioInput(on_chunk=lambda samples, overflowed: received.append(samples[0]))
    audio.start()
    current = fake_pyaudio.streams[-1]
    fake_pyaudio.fail_open.add(1)
    with pytest.raises(OSError):
        audio.switch_device(1)
    assert audio.device_name == 'Fake Mic' and not current.closed and audio.is_active
    fake_pyaudio.deliver(np.full(audio.chunk, 7, dtype=np.int16).tobytes())
    assert received == [7]                              # still capturing


def test_callback_passes_samples_and_overflow_flag():
    received = []
    audio = AudioInput(on_chunk=lambda samples, overflowed: received.append((samples, overflowed)))
    assert not audio.is_active                          # opened stopped; start() begins capture
    audio.start()
    fake_pyaudio.deliver(np.arange(audio.chunk, dtype=np.int16).tobytes())
    fake_pyaudio.deliver(np.zeros(audio.chunk, dtype=np.int16).tobytes(), overflow=True)
    (first, overflow1), (_, overflow2) = received
    assert first.dtype == np.int16 and first[5] == 5 and first.flags.writeable
    assert (overflow1, overflow2) == (False, True)


def test_switch_keeps_capturing_state():
    audio = AudioInput()
    audio.start()
    audio.switch_device(1)
    assert audio.is_active
    audio.stop()
    audio.switch_device(0)
    assert not audio.is_active


def test_busy_default_opens_nothing_and_says_why(caplog):
    fake_pyaudio.fail_open.add(0)
    with caplog.at_level('WARNING', logger='pylzr'):
        audio = AudioInput()
    assert not audio.is_open and audio.device_name is None
    assert 'Device unavailable' in audio.error
    assert [m for m in warnings(caplog) if 'no input device' in m] == [
        f'Audio: no input device ({audio.error}). Keyboard cues, MIDI and DMX still work. Plug in or enable an '
        f'input, then click ↻ next to Device in Settings (⚙).']
    assert [name for _, name in audio.get_input_devices()] == ['Fake Mic', 'Fake Line In']
    audio.close()
    assert fake_pyaudio.instances[-1].terminated


def test_close():
    audio = AudioInput()
    audio.close()
    assert fake_pyaudio.streams[-1].closed and audio._pa.terminated


def test_refresh_finds_newly_plugged_in_device():
    audio = AudioInput(device_index=1)
    audio.start()
    fake_pyaudio.devices.append({'index': 3, 'name': 'USB Interface', 'maxInputChannels': 2})
    assert 'USB Interface' not in [name for _, name in audio.get_input_devices()]   # PortAudio's snapshot
    old_pa = audio._pa
    devices = audio.refresh_devices()
    assert (3, 'USB Interface') in devices
    assert old_pa.terminated and audio._pa is not old_pa
    assert audio.device_name == 'Fake Line In' and audio.is_active   # same device, still capturing


def test_refresh_falls_back_to_default_if_current_device_is_gone():
    audio = AudioInput(device_index=1)
    del fake_pyaudio.devices[1]                      # Fake Line In unplugged
    fake_pyaudio.devices[1]['index'] = 1             # keep indexes == positions
    audio.refresh_devices()
    assert audio.device_name == 'Fake Mic'


def test_failed_refresh_leaves_a_safe_object():
    audio = AudioInput()
    fake_pyaudio.fail_open.add(0)
    with pytest.raises(OSError):
        audio.refresh_devices()
    assert not audio.is_active and not audio.is_open
    assert audio.device_name is None and audio.device_index is None
    assert 'Device unavailable' in audio.error
    audio.stop()
    audio.close()                                    # no crash without a stream


def test_open_by_name():
    assert AudioInput(device_name='Fake Line In').device_name == 'Fake Line In'
    assert AudioInput(device_name='Not Here').device_name == 'Fake Mic'


# ── No input device (P6) ─────────────────────────────────────────────────────

def test_no_input_devices_opens_nothing_and_says_why(caplog):
    no_inputs()
    with caplog.at_level('WARNING', logger='pylzr'):
        audio = AudioInput()
    assert not audio.is_open and (audio.device_name, audio.device_index) == (None, None)
    assert audio.error == 'no input devices found'
    [warning] = warnings(caplog)
    assert 'no input devices found' in warning and 'click ↻' in warning
    audio.start()
    audio.stop()
    assert not audio.is_active
    audio.close()
    assert fake_pyaudio.instances[-1].terminated


def test_portaudio_failing_to_start_opens_nothing():
    fake_pyaudio.fail_init = True
    audio = AudioInput()
    assert not audio.is_open
    assert audio.error.startswith('PortAudio failed to start')
    assert audio.get_input_devices() == []
    audio.close()                                    # nothing to terminate
    fake_pyaudio.fail_init = False
    audio.refresh_devices()
    assert audio.device_name == 'Fake Mic' and audio.error is None


def test_busy_saved_device_falls_back_to_the_default(caplog):
    fake_pyaudio.fail_open.add(1)
    with caplog.at_level('WARNING', logger='pylzr'):
        audio = AudioInput(device_name='Fake Line In')
    assert audio.device_name == 'Fake Mic' and audio.error is None
    [warning] = warnings(caplog)
    assert 'could not open "Fake Line In"' in warning and 'system default' in warning


@pytest.mark.parametrize('wanted', [True, False], ids=['started', 'stopped'])
def test_a_device_found_later_captures_if_capture_was_wanted(wanted):
    no_inputs()
    received = []
    audio = AudioInput(on_chunk=lambda samples, overflowed: received.append(samples[0]))
    audio.start()
    if not wanted:
        audio.stop()
    plug_in('Fake Mic')
    audio.refresh_devices()
    assert audio.device_name == 'Fake Mic'
    assert audio.is_active is wanted
    if wanted:
        fake_pyaudio.deliver(np.full(audio.chunk, 7, dtype=np.int16).tobytes())
        assert received == [7]


def test_switch_from_no_input_opens_the_chosen_device():
    fake_pyaudio.fail_open.add(0)
    audio = AudioInput()
    audio.start()
    audio.switch_device(1)
    assert audio.device_name == 'Fake Line In' and audio.is_active and audio.error is None


def test_rescan_from_no_input_reopens_the_saved_device_by_name():
    no_inputs()
    audio = AudioInput(device_name='USB Interface')
    plug_in('Fake Mic')
    plug_in('USB Interface')
    audio.refresh_devices()
    assert audio.device_name == 'USB Interface'


@pytest.mark.parametrize('action', ['refresh', 'switch'])
def test_a_stream_portaudio_ended_is_reopened_capturing(action):
    audio = AudioInput()
    audio.start()
    fake_pyaudio.streams[-1].active = False          # PortAudio ended it (e.g. WASAPI after an unplug)
    assert not audio.is_active
    if action == 'refresh':
        audio.refresh_devices()
    else:
        audio.switch_device(1)
    assert audio.is_active and fake_pyaudio.streams[-1].active

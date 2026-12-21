"""AudioEngine used on its own, without any window."""

import threading

import numpy as np
import pyaudio as fake_pyaudio
import pytest
from PyQt5.QtCore import Qt

from pylzr.core.cues import ModeCue
from pylzr.engine import AudioEngine
from pylzr.midi import note_for

import pylzr.engine as engine_module
from helpers import FakeClock, stall, tone_chunks, wait_until, watch_with


class RecordingOutput:
    def __init__(self):
        self.cues = []

    def send(self, cue):
        self.cues.append(cue)

    @property
    def notes(self) -> list[int]:
        """The MIDI notes the cues would play."""
        return [note_for(cue) for cue in self.cues]


@pytest.fixture
def engine(qapp):
    output = RecordingOutput()
    eng = AudioEngine(output)
    eng.output = output                     # for the tests' convenience
    eng.frames, eng.averages, eng.levels = [], [], []
    eng.spectrum_ready.connect(eng.frames.append)
    eng.averages_ready.connect(lambda lo, hi: eng.averages.append((lo, hi)))
    eng.level_measured.connect(lambda peak, clip: eng.levels.append((peak, clip)))
    eng.diagnostics = []
    eng.diagnostics_updated.connect(lambda fps, overflows: eng.diagnostics.append((fps, overflows)))
    eng.start()
    yield eng
    eng.shutdown()


def feed(engine, chunks, overflow=False):
    target = len(engine.frames) + len(chunks)
    for chunk in chunks:
        fake_pyaudio.deliver(chunk.tobytes(), overflow=overflow)
    wait_until(lambda: len(engine.frames) >= target)


def test_runs_without_a_gui_and_sends_notes(engine):
    engine.set_sound_mode(True)
    feed(engine, tone_chunks(20, (80, 400)))
    assert len(engine.averages) == 1
    assert engine.output.notes == [82]       # LOW 2 / HIGH 0, dual mode on


def test_no_notes_while_sound_mode_off(engine):
    feed(engine, tone_chunks(20, (80, 400)))
    assert len(engine.averages) == 1 and engine.output.notes == []


def test_toggle_sound_mode(engine):
    assert engine.toggle_sound_mode() is True
    assert engine.toggle_sound_mode() is False


@pytest.mark.parametrize('count_rate, windows', [(20, 120), (10, 240), (30, 80), (35, 69), (50, 48)])
def test_dual_mode_period_stays_about_2400_frames(engine, count_rate, windows):
    engine.set_count_rate(count_rate)
    assert engine.analyzer.count_rate == count_rate
    assert engine.sound_mode.dm_countdown == windows


def test_level_measured_only_when_requested(engine):
    feed(engine, tone_chunks(1, (440, 16384)))
    assert engine.levels == []
    engine.measure_level = True
    feed(engine, tone_chunks(1, (440, 32767)))
    peak, clipping = engine.levels[0]
    assert peak > 0.99 and clipping


def test_gain_scales_input(engine):
    engine.measure_level = True
    engine.set_gain(2.0)
    feed(engine, tone_chunks(1, (440, 8000)))
    assert engine.levels[0][0] == pytest.approx(16000 / 32767, rel=1e-3)


def test_failed_device_switch_keeps_running(engine):
    fake_pyaudio.fail_open.add(1)
    assert engine.switch_device(1) is False
    assert engine.audio.device_name == 'Fake Mic'
    assert engine.audio.is_active
    engine.stop()
    assert engine.switch_device(0) is True
    assert not engine.audio.is_active               # stays stopped if it was stopped


def test_stop_and_start(engine):
    engine.stop()
    assert not engine.audio.is_active
    engine.start()
    feed(engine, tone_chunks(1, (440, 1000)))
    assert len(engine.frames) == 1


def test_overflows_are_counted_and_reported(engine, caplog):
    feed(engine, tone_chunks(3, (440, 1000)), overflow=True)
    feed(engine, tone_chunks(2, (440, 1000)))
    with caplog.at_level('WARNING', logger='pylzr'):
        engine._report_diagnostics()             # the 1 s diagnostics tick
        engine._report_diagnostics()
    assert [fps_overflows[1] for fps_overflows in engine.diagnostics] == [3, 3]   # running total
    warnings = [r.getMessage() for r in caplog.records if r.levelname == 'WARNING']
    assert warnings == ['Audio input overflowed 3× in the last second']           # once, not every tick


def test_chunks_from_the_audio_thread_are_processed_in_order(engine):
    """PortAudio calls back on its own thread; processing must stay ordered
    and happen on the engine's thread."""
    engine.measure_level = True
    amplitudes = [1000 * (i + 1) for i in range(10)]
    threads = set()
    # DirectConnection: record the thread that actually emits (i.e. that processed the chunk)
    engine.level_measured.connect(lambda *_: threads.add(threading.get_ident()), Qt.DirectConnection)

    def audio_thread():
        for amp in amplitudes:
            fake_pyaudio.deliver(np.full(engine.audio.chunk, amp, dtype=np.int16).tobytes())

    worker = threading.Thread(target=audio_thread)
    worker.start()
    worker.join()
    wait_until(lambda: len(engine.levels) == len(amplitudes))
    assert [round(peak * 32767) for peak, _ in engine.levels] == amplitudes
    assert threads == {threading.get_ident()}       # processed on this (GUI) thread, not the audio thread


def test_shutdown_stops_everything_and_is_idempotent(engine):
    engine.shutdown()
    assert fake_pyaudio.streams[-1].closed
    assert engine.fft_thread.isFinished()
    engine.shutdown()      # second call is a no-op (the fixture calls it again too)


def test_shutdown_continues_if_the_fft_thread_does_not_stop(engine, caplog):
    """A stuck FFT thread must not keep the app (and the DMX blackout) from finishing."""
    from PyQt5.QtCore import QThread
    thread = engine.fft_thread
    thread.wait = lambda *_args: False                # as if it never finished
    with caplog.at_level('WARNING', logger='pylzr'):
        engine.shutdown()
    assert any('FFT thread did not stop' in r.getMessage() for r in caplog.records)
    assert fake_pyaudio.streams[-1].closed
    QThread.wait(thread)                              # really join it now (quit() was called)


def test_turning_sound_mode_on_sends_current_cue_at_once(engine):
    feed(engine, tone_chunks(20, (80, 400)))          # analysed while off: LOW 2 / HIGH 0
    assert engine.output.notes == []
    engine.set_sound_mode(True)
    assert engine.output.notes == [82]                # no need to wait for the next window
    engine.set_sound_mode(False)
    engine.set_sound_mode(True)
    assert engine.output.notes == [82, 82]            # re-sent even though the mode is unchanged


def test_turning_sound_mode_on_before_any_audio_sends_nothing(engine):
    engine.set_sound_mode(True)
    assert engine.output.notes == []


def test_resend_cue_sends_the_current_cue_again(engine):
    modes = []
    engine.modes_updated.connect(lambda *m: modes.append(m))
    feed(engine, tone_chunks(20, (80, 400)))
    engine.set_sound_mode(True)
    assert engine.output.notes == [82]
    shown = len(modes)
    assert engine.resend_cue()
    assert engine.output.notes == [82, 82]            # the mode hasn't changed: sent anyway
    assert len(modes) == shown + 1


def test_resend_cue_sends_nothing_with_sound_mode_off_or_before_audio(engine):
    assert not engine.resend_cue()                    # off, no audio
    engine.set_sound_mode(True)
    assert not engine.resend_cue()                    # on, no audio yet
    engine.set_sound_mode(False)
    feed(engine, tone_chunks(20, (80, 400)))
    assert not engine.resend_cue()                    # off, after a window
    assert engine.output.notes == []


def test_cue_logic_runs_before_display_redraws(engine):
    """Same thread, same values, less time before the cue (audit P7): the FFT is queued before the
    waveform is drawn, and the cue (modes_updated) is out before the spectrum plot is redrawn."""
    events = []
    for name in ('_process_audio', 'waveform_ready', 'modes_updated', 'spectrum_ready'):
        getattr(engine, name).connect(lambda *_, n=name: events.append(n), Qt.DirectConnection)
    engine.set_sound_mode(True)
    feed(engine, tone_chunks(20, (80, 400)))            # exactly one averaging window

    def positions(name):
        return [i for i, e in enumerate(events) if e == name]

    queued, drawn = positions('_process_audio'), positions('waveform_ready')
    assert len(queued) == len(drawn) == 20
    assert all(q < d for q, d in zip(queued, drawn, strict=True))     # for each chunk

    cues, plots = positions('modes_updated'), positions('spectrum_ready')
    assert len(cues) == 1 and len(plots) == 20
    assert cues[0] < plots[-1]                           # the window's last frame: cue first, then the plot
    assert engine.output.notes == [82]                   # values unchanged


# ── Audio stall (audit P4, docs/design/safety-phase.md Q15–Q19) ──────────────

@pytest.fixture
def stalls(engine):
    """The engine on a fake clock: only the test calls _check_audio()."""
    engine.clock = watch_with(engine, FakeClock())
    engine.statuses, engine.modes = [], []
    engine.audio_status_changed.connect(lambda ok, detail: engine.statuses.append((ok, detail)))
    engine.modes_updated.connect(lambda *m: engine.modes.append(m))
    return engine


def run_checks(engine, seconds: float, step: float = 0.25):
    """Move the fake clock on by `seconds`, checking every `step` as the timer would."""
    left = seconds
    while left > 1e-9:
        dt = min(step, left)
        engine.clock.advance(dt)
        engine._check_audio()
        left -= dt


def messages(caplog, level):
    return [r.getMessage() for r in caplog.records if r.levelname == level and r.name == 'pylzr.engine']


def test_a_stall_sends_the_quiet_cue_once(stalls, caplog):
    eng = stalls
    eng.set_sound_mode(True)
    feed(eng, tone_chunks(20, (80, 400)))
    with caplog.at_level('INFO', logger='pylzr'):
        stall(eng, eng.clock)
        assert eng.output.notes == [82, 106]
        assert eng.output.cues[-1] == ModeCue(0, 0)     # the quiet cue; not repeating SPACE is the port's job
        assert eng.statuses == [(False, 'No audio')]
        assert eng.audio_stalled
        [warning] = messages(caplog, 'WARNING')
        assert 'no sound from "Fake Mic" for 2 s' in warning
        assert 'Sound mode stays on its quiet cue' in warning
        run_checks(eng, 1.25)
    assert eng.output.notes == [82, 106]
    assert eng.statuses == [(False, 'No audio')]
    assert len(messages(caplog, 'WARNING')) == 1


def test_a_stall_when_already_quiet_sends_nothing(stalls, caplog):
    eng = stalls
    eng.set_sound_mode(True)
    feed(eng, tone_chunks(20, (440, 1)))
    assert eng.output.notes == [106]
    with caplog.at_level('WARNING', logger='pylzr'):
        stall(eng, eng.clock)
    assert eng.output.notes == [106]
    assert len(messages(caplog, 'WARNING')) == 1


def test_a_stall_with_sound_mode_off_only_warns(stalls, caplog):
    eng = stalls
    feed(eng, tone_chunks(20, (80, 400)))
    with caplog.at_level('WARNING', logger='pylzr'):
        stall(eng, eng.clock)
    assert eng.output.notes == []
    [warning] = messages(caplog, 'WARNING')
    assert 'no sound from "Fake Mic"' in warning and 'Sound mode' not in warning
    assert eng.statuses == [(False, 'No audio')]


def test_audio_back_after_a_stall(stalls, caplog):
    eng = stalls
    eng.set_sound_mode(True)
    feed(eng, tone_chunks(20, (80, 400)))
    stall(eng, eng.clock)
    with caplog.at_level('INFO', logger='pylzr'):
        feed(eng, tone_chunks(20, (80, 400)))
        eng._check_audio()
    assert eng.statuses[-1] == (True, 'Fake Mic')
    assert [m for m in messages(caplog, 'INFO') if m.startswith('Audio')] == [
        'Audio: "Fake Mic" is sending sound again.']
    assert not eng.audio_stalled
    assert eng.output.notes == [82, 106, 82]            # the first window after the stall sends its cue


def test_a_stall_drops_the_partial_window(stalls):
    eng = stalls
    feed(eng, tone_chunks(20, (80, 400)))
    [before] = eng.averages
    feed(eng, tone_chunks(10, (440, 30000)))
    stall(eng, eng.clock)
    feed(eng, tone_chunks(20, (80, 400)))
    assert eng.averages == [before, before]             # the 10 loud chunks were dropped


def test_turning_sound_mode_on_during_a_stall_sends_the_quiet_cue(stalls):
    eng = stalls
    feed(eng, tone_chunks(20, (80, 400)))               # analysed while off: would be 82
    stall(eng, eng.clock)
    eng.set_sound_mode(True)
    assert eng.output.notes == [106]
    assert eng.modes[-1][:2] == (0, 0)


def test_resend_cue_during_a_stall_sends_the_quiet_cue(stalls):
    eng = stalls
    eng.set_sound_mode(True)
    feed(eng, tone_chunks(20, (80, 400)))
    stall(eng, eng.clock)
    assert eng.output.notes == [82, 106]
    assert eng.resend_cue()
    assert eng.output.notes == [82, 106, 106]
    assert eng.modes[-1][:2] == (0, 0)


def test_a_busy_gui_thread_is_not_a_stall(stalls):
    eng = stalls
    run_checks(eng, 1.9)
    for chunk in tone_chunks(3, (440, 1000)):
        fake_pyaudio.deliver(chunk.tobytes())           # queued for the GUI thread, not processed yet
    assert eng.frames == []
    run_checks(eng, 1.9)
    assert not eng.audio_stalled and eng.statuses == []
    wait_until(lambda: len(eng.frames) == 3)


@pytest.mark.parametrize('action, device', [
    ('stop+start', 'Fake Mic'),
    ('switch_device', 'Fake Line In'),
    ('refresh_devices', 'Fake Mic'),
])
def test_starting_switching_or_rescanning_restarts_the_wait(stalls, caplog, action, device):
    eng = stalls
    eng.set_sound_mode(True)
    with caplog.at_level('WARNING', logger='pylzr'):
        stall(eng, eng.clock)
        assert eng.output.notes == [106]
        if action == 'stop+start':
            eng.stop()
            eng.start()
            eng._stall_timer.stop()                     # the test still does the checking
        elif action == 'switch_device':
            assert eng.switch_device(1) is True
        else:
            assert eng.refresh_devices() is True
        assert eng.statuses[-1] == (True, device)
        assert not eng.audio_stalled
        run_checks(eng, 1.9)
        assert not eng.audio_stalled
        run_checks(eng, 0.1)
        assert eng.audio_stalled
    assert eng.statuses[-1] == (False, 'No audio')
    assert len(messages(caplog, 'WARNING')) == 2
    assert eng.output.notes == [106]                    # already quiet


def test_the_check_timer_finds_a_stall_by_itself(qapp, monkeypatch):
    monkeypatch.setattr(engine_module, 'STALL_TIMEOUT_S', 0.2)
    monkeypatch.setattr(engine_module, 'STALL_CHECK_MS', 20)
    eng = AudioEngine(RecordingOutput())
    try:
        eng.start()
        wait_until(lambda: eng.audio_stalled, timeout=2)
        fake_pyaudio.deliver(tone_chunks(1, (440, 1000))[0].tobytes())
        wait_until(lambda: not eng.audio_stalled, timeout=2)
    finally:
        eng.shutdown()


# ── No input device (P6) ─────────────────────────────────────────────────────

def no_inputs():
    fake_pyaudio.devices[:] = [{'index': 0, 'name': 'Fake Speakers', 'maxInputChannels': 0}]


def test_engine_runs_and_shuts_down_with_no_input(qapp):
    no_inputs()
    output = RecordingOutput()
    eng = AudioEngine(output)
    eng.start()
    assert not eng.audio.is_open
    eng.set_sound_mode(True)
    assert output.notes == []
    eng.shutdown()
    assert fake_pyaudio.instances[-1].terminated
    assert eng.fft_thread.isFinished()


def test_no_stall_check_while_no_input_is_open(qapp, caplog):
    no_inputs()
    eng = AudioEngine(RecordingOutput())
    try:
        eng.start()
        eng.clock = watch_with(eng, FakeClock())
        statuses = []
        eng.audio_status_changed.connect(lambda ok, detail: statuses.append((ok, detail)))
        with caplog.at_level('WARNING', logger='pylzr'):
            run_checks(eng, 5.0)
            assert not eng.audio_stalled and statuses == []
            assert messages(caplog, 'WARNING') == []
            fake_pyaudio.devices.append({'index': 1, 'name': 'Fake Mic', 'maxInputChannels': 1})
            assert eng.refresh_devices() is True
            run_checks(eng, 1.9)
            assert not eng.audio_stalled
            run_checks(eng, 0.1)
            assert eng.audio_stalled
        assert statuses == [(False, 'No audio')]
    finally:
        eng.shutdown()

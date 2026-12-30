import math

import numpy as np
from PyQt5.QtCore import QObject, QThread, QTimer, Qt, pyqtSignal, pyqtSlot

from .analysis import AudioAnalyzer, BandLayout, FFTWorker, SoundMode
from .audio import AudioInput, StallWatch
from .core import (
    AVG_COUNT_RATE_DEFAULT, CHUNK, DEFAULT_HIGH_THRESHOLDS, DEFAULT_LOW_THRESHOLDS,
    DM_TOGGLE_FRAMES, SAMPLE_RATE,
)
from .core.app_logger import Tone, get_logger
from .core.protocols import CueOutput

log = get_logger('engine')

FFT_THREAD_WAIT_MS = 2000   # how long shutdown() waits for the FFT thread before carrying on

# Audio stall (audit P4, docs/design/safety-phase.md Q16): no chunk for this
# long while capturing = the input has stopped; checked this often. Read when
# used, so tests can patch them.
STALL_TIMEOUT_S = 2.0
STALL_CHECK_MS  = 250


class AudioEngine(QObject):
    """The sound-reactive pipeline, independent of any GUI:

        AudioInput (PortAudio thread) → gain → FFTWorker (own thread)
            → AudioAnalyzer → SoundMode → cues → output

    Captured chunks are queued onto this object's (GUI) thread in arrival
    order, so a busy GUI delays processing instead of losing audio.
    If chunks stop arriving for STALL_TIMEOUT_S while capturing, it warns,
    reports audio_status_changed(False, …) and, with sound mode on, sends the
    quiet cue. With no input open (none at startup, or a failed rescan) it
    runs without audio and skips the stall check.
    Displays subscribe to the signals; nothing here knows about widgets.
    Call start() to begin capturing, shutdown() when done.
    """

    waveform_ready      = pyqtSignal(np.ndarray)                          # gain-applied int16 chunk
    spectrum_ready      = pyqtSignal(np.ndarray)                          # raw scaled spectrum (see BandLayout)
    averages_ready      = pyqtSignal(float, float)                        # low_avg, high_avg per window
    modes_updated       = pyqtSignal(int, int, int, int)                  # low, high, dual-mode label, countdown
    level_measured      = pyqtSignal(float, bool)                         # peak 0–1, clipping
    diagnostics_updated = pyqtSignal(float, int)                          # FFT frames/s, input overflows
    audio_status_changed = pyqtSignal(bool, str)                          # ok, detail: (False, 'No audio') on a stall,
                                                                          # (True, device name) when audio is back

    _chunk_captured = pyqtSignal(np.ndarray, bool)   # from PortAudio's thread
    _process_audio  = pyqtSignal(np.ndarray)

    def __init__(self, output: CueOutput, parent: QObject | None = None,
                 device_name: str | None = None):
        """device_name: preferred audio input (falls back to the system default)."""
        super().__init__(parent)
        self.bands      = BandLayout(CHUNK, SAMPLE_RATE)
        self._stall     = StallWatch(STALL_TIMEOUT_S)      # before the input: its callback stamps it
        self.audio      = AudioInput(CHUNK, SAMPLE_RATE, on_chunk=self._on_audio_chunk,
                                     device_name=device_name)
        self.analyzer   = AudioAnalyzer(AVG_COUNT_RATE_DEFAULT)
        self.sound_mode = SoundMode(DEFAULT_LOW_THRESHOLDS, DEFAULT_HIGH_THRESHOLDS, output)
        self._apply_dm_period(AVG_COUNT_RATE_DEFAULT)

        self.gain = 1.0              # input gain multiplier
        self.measure_level = False   # peak metering costs a little; only while someone shows it

        self._last_averages: tuple[float, float] | None = None
        self._fft_frames       = 0
        self._overflow_count   = 0      # total since start (shown in Settings)
        self._recent_overflows = 0      # since the last diagnostics report
        self._is_shut_down     = False

        # FFT on a worker thread
        self.fft_thread = QThread(self)
        self._fft_worker = FFTWorker(self.bands)
        self._fft_worker.moveToThread(self.fft_thread)
        self.fft_thread.start()
        self._process_audio.connect(self._fft_worker.process, Qt.QueuedConnection)
        self._fft_worker.resultReady.connect(self._on_spectrum)

        self._chunk_captured.connect(self._process_chunk, Qt.QueuedConnection)

        self._diag_timer = QTimer(self)
        self._diag_timer.timeout.connect(self._report_diagnostics)

        self._stall_timer = QTimer(self)
        self._stall_timer.timeout.connect(self._check_audio)

    # ── Lifecycle ──────────────────────────────────────────────────────────

    def start(self):
        """Start capturing audio, and watching that it keeps arriving."""
        self.audio.start()
        self._restart_stall_watch()
        self._diag_timer.start(1000)
        self._stall_timer.start(STALL_CHECK_MS)

    def stop(self):
        self.audio.stop()
        self._diag_timer.stop()
        self._stall_timer.stop()

    @property
    def audio_stalled(self) -> bool:
        """No audio has arrived for STALL_TIMEOUT_S while capturing."""
        return self._stall.stalled

    def shutdown(self):
        """Stop capturing and release audio and the FFT thread. Safe to call twice."""
        if self._is_shut_down:
            return
        self._is_shut_down = True
        self.stop()
        self.audio.close()
        self.fft_thread.quit()
        if not self.fft_thread.wait(FFT_THREAD_WAIT_MS):
            log.warning(f'FFT thread did not stop within {FFT_THREAD_WAIT_MS} ms; continuing shutdown')

    # ── Settings ───────────────────────────────────────────────────────────

    def set_gain(self, gain: float):
        self.gain = gain

    def set_count_rate(self, frames: int):
        """Frames per averaging window. Also rescales the dual-mode period so
        it stays DM_TOGGLE_FRAMES long."""
        self.analyzer.count_rate = frames
        self._apply_dm_period(frames)

    def _apply_dm_period(self, count_rate: int):
        # Whole windows until the flip (ceil: the flip happens once the
        # counter reaches DM_TOGGLE_FRAMES / count_rate)
        self.sound_mode.set_dm_toggle_rate(math.ceil(DM_TOGGLE_FRAMES / count_rate))

    def set_fft_window(self, name: str):
        # set_window runs directly — a single-frame transition artefact is imperceptible
        self._fft_worker.set_window(name)
        log.info(f'FFT window: {name}', extra={'tone': Tone.MUTED})

    def set_sound_mode(self, enabled: bool):
        """Turning sound mode on sends the cue for the current audio straight
        away (from the latest window), replacing any manual keyboard cue."""
        sm = self.sound_mode
        sm.enabled = enabled
        if not enabled:
            log.info('Sound mode: OFF', extra={'tone': Tone.OFF})
            return
        log.info('Sound mode: ON', extra={'tone': Tone.ON})
        self.resend_cue()

    def resend_cue(self) -> bool:
        """With sound mode on, send the cue for the current audio now, even
        if the mode hasn't changed: the quiet cue during a stall, else the
        last window's. For an output that hasn't had it (entering DMX mode).
        Nothing with sound mode off or before any audio. True if a cue went
        out."""
        sm = self.sound_mode
        if not sm.enabled:
            return False
        sm.reset()                                  # before any audio: the first window sends
        if self._stall.stalled:                     # no audio: the quiet cue, never the last one from before the stall
            sm.go_quiet()
        elif self._last_averages is not None:
            sm.check_mode(*self._last_averages)
        else:
            return False
        self.modes_updated.emit(sm.low_mode, sm.high_mode, sm.dm_mode_label, sm.dm_countdown)
        return True

    def toggle_sound_mode(self) -> bool:
        self.set_sound_mode(not self.sound_mode.enabled)
        return self.sound_mode.enabled

    def switch_device(self, device_index: int | None) -> bool:
        """Switch audio input (None = system default); on failure the current
        device keeps running."""
        try:
            self.audio.switch_device(device_index)
            self._restart_stall_watch()
            return True
        except Exception as e:
            log.error(f'Audio device switch failed: {e}')
            return False

    def refresh_devices(self) -> bool:
        """Rescan audio inputs (restarts PortAudio; capture pauses briefly)."""
        try:
            self.audio.refresh_devices()
            self._restart_stall_watch()
            return True
        except Exception as e:
            log.error(f'Audio device rescan failed: {e}')
            return False

    # ── Pipeline ───────────────────────────────────────────────────────────

    @pyqtSlot(np.ndarray, bool)
    def _process_chunk(self, chunk: np.ndarray, overflowed: bool):
        """One captured chunk, on the GUI thread."""
        if overflowed:
            self._overflow_count   += 1
            self._recent_overflows += 1

        if self.gain != 1.0:
            chunk = np.clip(chunk.astype(np.float32) * self.gain, -32767, 32767).astype(np.int16)

        # Queue the FFT before any redraw so analysis and the cue start sooner.
        self._process_audio.emit(chunk)

        if self.measure_level:
            peak = float(np.max(np.abs(chunk))) / 32767.0
            self.level_measured.emit(peak, peak >= 0.99)

        self.waveform_ready.emit(chunk)

    @pyqtSlot(np.ndarray)
    def _on_spectrum(self, spectrum: np.ndarray):
        self._fft_frames += 1

        low, _, high, _ = self.bands.split(spectrum)
        result = self.analyzer.push(low.mean(), high.mean())
        if result is not None:
            low_avg, high_avg = result
            self._last_averages = result
            sm = self.sound_mode
            sm.advance_dm_counter()
            if sm.enabled:
                sm.check_mode(low_avg, high_avg)
            self.averages_ready.emit(low_avg, high_avg)
            self.modes_updated.emit(sm.low_mode, sm.high_mode, sm.dm_mode_label, sm.dm_countdown)
            log.debug(f'LOW: {low_avg:.2f}  HIGH: {high_avg:.2f}')

        # The plot redraw goes last, after the cue has been sent, on every frame.
        self.spectrum_ready.emit(spectrum)

    def _report_diagnostics(self):
        fps, self._fft_frames = self._fft_frames, 0
        if self._recent_overflows:
            log.warning(f'Audio input overflowed {self._recent_overflows}× in the last second')
            self._recent_overflows = 0
        self.diagnostics_updated.emit(fps, self._overflow_count)

    # ── Audio stall ────────────────────────────────────────────────────────

    def _on_audio_chunk(self, samples: np.ndarray, overflowed: bool):
        """PortAudio's callback thread: note that audio arrived, then queue it
        for _process_chunk. Stamped here, not in _process_chunk, so a busy GUI
        thread never looks like a stalled input."""
        self._stall.chunk()
        self._chunk_captured.emit(samples, overflowed)

    def _restart_stall_watch(self):
        """Capture started or a new stream opened: wait STALL_TIMEOUT_S afresh.
        Ends a stall without the 'sending sound again' line: the new stream
        shows itself by delivering, or stalls again."""
        if self._stall.restart():
            self.audio_status_changed.emit(True, self.audio.device_name)

    def _check_audio(self):
        """Every STALL_CHECK_MS while started, on this (GUI) thread."""
        if not self.audio.is_open:      # no input (P6): known and already shown, not a stall;
            return                      # opening one restarts the watch (switch_device / refresh_devices)
        event = self._stall.check()
        if event == 'stalled':
            self._on_stalled()
        elif event == 'resumed':
            self._on_resumed()

    def _on_stalled(self):
        """No audio for STALL_TIMEOUT_S. Design Q15: the quiet cue, as for
        silence, not the emergency stop: the stall ends by itself when audio
        returns. In DMX mode the quiet cue plays its scene (d3-scenes.md
        Q45). The cue goes first, then the displays and the log (as in
        _on_spectrum)."""
        self._last_averages = None                # turning sound mode on now must not resend the cue from before
        self.analyzer.reset()                     # the next window is new audio only
        sm = self.sound_mode
        if sm.enabled and sm.go_quiet():
            self.modes_updated.emit(sm.low_mode, sm.high_mode, sm.dm_mode_label, sm.dm_countdown)
        if self.measure_level:
            self.level_measured.emit(0.0, False)
        self.audio_status_changed.emit(False, 'No audio')
        quiet = ' Sound mode stays on its quiet cue until sound returns.' if sm.enabled else ''
        # Design Q17 (no automatic reopen: the user clicks ↻) and Q19 (once per stall)
        log.warning(f'Audio: no sound from "{self.audio.device_name}" for {self._stall.timeout_s:g} s: the input '
                    f'has stopped (unplugged, or its driver stopped). Check the audio interface and its cable, then '
                    f'click ↻ next to Device in Settings (⚙).{quiet}')

    def _on_resumed(self):
        log.info(f'Audio: "{self.audio.device_name}" is sending sound again.', extra={'tone': Tone.ON})
        self.audio_status_changed.emit(True, self.audio.device_name)

# Design: D4 dynamic sound mode

## Scope
Small changes in the music nudge attributes inside the current scene (speed, size, position, strobe, …); big changes
still switch scenes through sound mode's cues. Three enabling components first: (0) benchmarks behind
`PYLZR_BENCH=1` (audit I8), so the next two are measured, not assumed; (1) the analysis worker thread, so cues and
features never wait for the GUI (audit I1), with the chunk-queue bound (audit P8); (2) a 1024-sample hop with the
2048-sample window, so features arrive every 23 ms (audit I7). Audio-stall detection (audit P4) is already in place
from D2.5 Task 6; component 1 moves it onto the worker's thread. Out of scope: beat tracking beyond a simple onset,
any learned behaviour (D7), a modulation *editor* beyond a table in the tester's Scenes tab (Q57), changing the 4×4
mode logic.

## Interfaces
```python
# src/pylzr/core/config.py
HOP = 1024                       # samples between analyses; CHUNK (2048) stays the analysis window

# src/pylzr/analysis/features.py  (pure, numpy)
@dataclass(frozen=True)
class Features:
    t:      float                # seconds since engine start (audio clock: hops × HOP / SAMPLE_RATE)
    low:    float                # band means as today (same scale as the cutoffs)
    high:   float
    level:  float                # peak 0–1 of the hop
    onset:  bool                 # spectral-flux onset in this hop (simple threshold, documented)

class FeatureExtractor:
    def __init__(self, bands: BandLayout, hop: int)
    def push(self, samples: np.ndarray) -> list[Features]       # int16 hop; returns 0 or 1 Features per hop

# src/pylzr/analysis/worker.py  (replaces fft_worker.py)
class AnalysisWorker(QObject):           # lives on its own QThread with an event loop
    spectrum_ready      = pyqtSignal(np.ndarray)         # display
    waveform_ready      = pyqtSignal(np.ndarray)         # display (gain applied)
    level_measured      = pyqtSignal(float, bool)
    features_ready      = pyqtSignal(object)             # Features, every hop
    averages_ready      = pyqtSignal(float, float)
    modes_updated       = pyqtSignal(int, int, int, int)
    @pyqtSlot(np.ndarray, bool) def process(self, chunk, overflowed)   # from the audio callback, queued
    # owns: FeatureExtractor, AudioAnalyzer, SoundMode (cue output is called from this thread)
    # settings slots (queued): set_gain, set_window, set_count_rate, set_sound_mode, set_cutoff, resend_cue

# src/pylzr/engine.py
class AudioEngine(QObject):              # keeps its public signals; forwards from the worker; owns the thread
    features_ready = pyqtSignal(object)

# src/pylzr/show/modulation.py  (pure)
@dataclass(frozen=True)
class Modulation:
    feature:   str               # 'low' | 'high' | 'level' | 'onset'
    attribute: str               # core attribute name, e.g. 'scan_speed' (layered: applies to every layer)
    target:    str = '*'         # fixture name or '*'
    low:       float = 0.0       # feature value mapped to `amount` 0 …
    high:      float = 1.0       # … and this to 1 (clamped)
    depth:     float = 0.5       # how far from the scene's value the attribute may move (fraction of its range)
    smooth:    float = 0.2       # seconds, one-pole smoothing of the feature
    decay:     float = 0.3       # onset only: seconds to fall back

class Modulator:
    def __init__(self, modulations: Sequence[Modulation])
    def update(self, f: Features) -> None                       # called per hop (any thread, under one lock)
    def apply(self, fixture: str, state: dict[AttrKey, Any], t: FrameTime) -> dict[AttrKey, Any]   # used by ScenePlayer.frame

# scenes.json gains "modulations": [...] per scene (default: none) → Scene.modulations: tuple[Modulation, ...]  (Q53)
```
Ownership: `AudioEngine` owns the worker and its thread; `App` connects `features_ready` to the player's modulator;
`ScenePlayer.frame` applies the modulator after the fade's `blend` and before `render_look`, so limits and safety
still hold.

### Calls into the engine from other threads (v0.7.0, checked 29 Dec 2026)
What component 1 has to turn into queued calls, or keep safe to read across threads:

| Caller | Where | Call | After component 1 |
|---|---|---|---|
| `App._apply_settings` | `app.py:183-184`, `:201` | `set_count_rate`, `set_gain`, `set_fft_window` | queued slots on the worker |
| `App._apply_cutoffs`, `App.set_cutoff` | `app.py:195`, `:333` | `engine.sound_mode.set_cutoff(...)`, directly on the object | a queued `set_cutoff` slot; `App` stops reaching into `sound_mode` |
| `App.set_count_rate`, `App.set_gain` | `app.py:337`, `:341` | engine setters | queued slots |
| `App.toggle_sound_mode` | `app.py:323` | `engine.toggle_sound_mode()`, uses the returned state | the engine keeps the switch's state on the GUI thread and queues `set_sound_mode` to the worker |
| `App` entering DMX mode | `app.py:233` | `engine.resend_cue()` (return value unused) | a queued slot |
| `KeyboardMapper` | `app.py:124` | reads `engine.sound_mode.enabled` | reads the engine's GUI-side copy of the switch |
| `MainWindow` | `gui/main_window.py:68`, `:205` | `engine.bands` (read once), `engine.measure_level = visible` | `bands` is immutable; `measure_level` a plain bool the worker reads (one writer) |
| `DMXOutput.send` → `App._play_cue` | `dmx/dmx_output.py:336-348`, `app.py:363` | the cue handler runs the scene player on the caller's thread | the player stays on the GUI thread (its frame source is pulled by the DMX tick there): `App` queues the cue onto it (`d3-scenes.md`, Threading / timing) |

## Threading / timing
- Audio callback (PortAudio thread) → queued `process` on the analysis thread: gain, hop buffering, window, FFT,
  features, analyzer, sound mode, cue `send()`. The GUI thread receives display signals only. `MIDIOutput.send`'s
  note-off `QTimer.singleShot` runs on the analysis thread's event loop. `DMXOutput.send` calls `App._play_cue` on
  the analysis thread, which posts the cue to the player's (GUI) thread, queued; the scene player stays
  single-threaded (`d3-scenes.md`). A keyboard cue already starts on the GUI thread and plays at once.
- Hop 1024 at 44.1 kHz = 23.2 ms per `Features`; the window stays 2048 so bins and the cutoff scale are unchanged
  (the golden file changes only in frame count, not in band values per window: regenerate and review).
- The modulator's `update` runs on the analysis thread and `apply` on the frame-clock thread; one lock around a small
  float snapshot (no allocation per hop). Budget: `update` < 50 µs, `apply` < 100 µs per fixture.
- `ScenePlayer.frame` returns None while nothing changes (`show/player.py:357-382`), so DMX resends the last base
  layer. A scene with modulations changes every frame: while one plays, `frame` renders every tick. A scene without
  any keeps today's behaviour.
- Queue bound (audit P8, built with component 1): the worker drops *display* emits when more than 2 chunks are
  pending, never analysis; a counter shows "late" in Performance.
- Stall check (audit P4, from D2.5 Task 6): the callback thread still stamps `StallWatch.chunk()`; the check timer
  and the quiet cue move to the worker's thread with `SoundMode` (`go_quiet` runs where `check_mode` runs);
  `audio_status_changed` reaches the GUI queued.

## Failure modes
| Failure | Safe state |
|---|---|
| Analysis thread raises | exception hook → blackout; the thread's loop continues; FFT rate shows 0 if it died |
| Audio stops (device gone) | no features → modulations decay to 0 → the scene's own values; the D2.5 Task 6 stall handling (warning, dot red, quiet cue) runs on the worker's thread (its `StallWatch` check timer lives on the worker's event loop, so a frozen GUI can't delay it) |
| Feature NaN/inf (silence with log scaling bug) | `Features` validates finite numbers; non-finite → hop skipped and counted |
| Modulation names an attribute a fixture lacks | skipped, reported with the scene's `unsupported` |
| Modulated value leaves the range | clamped to the attribute's range before render; binding limits (`limit`, `min`/`max`) then apply |
| GUI frozen | cues and features unaffected; only the display lags (the point of I1). In DMX mode a mode cue's scene waits for the GUI thread (the player lives there); MIDI cues don't |

## Migration (each step leaves the app working)
0. **Task 22.** Benchmarks (audit I8): `tests/bench/bench_*.py` with the helper `tests/benchkit.py`, skipped unless
   `PYLZR_BENCH=1`, with the audit's measured table as baselines (render, frame build, FFT, settings save, plot
   redraw), D3's player paths, and chunk-to-cue latency with the GUI idle and with it busy. Run before and after
   steps 1 and 2; the numbers go in their commit messages. (A folder, not `tests/bench_*.py` beside the tests, so
   `pytest tests/bench` runs them in any shell.)
1. **Task 23.** `AnalysisWorker` = today's `FFTWorker` (`analysis/fft_worker.py:33-37`) plus `AudioAnalyzer` and
   `SoundMode` moved from the engine's GUI-thread pipeline (`engine.py:199-236`); the engine forwards signals; settings
   become queued slots (table above). The queue bound (audit P8) and the stall check's move (`engine.py:245-293`) are
   part of this step. Update `tests/test_engine.py:123-142` (processing thread is now the worker). Golden file
   unchanged. Hardware check: a modal open doesn't stop MIDI cues.
2. **Task 24.** `HOP`: buffer two hops into the 2048 window; `FeatureExtractor` emits `Features`; `AudioAnalyzer.push`
   is fed per hop (count_rate semantics: frames = hops, Q55; the `DM_TOGGLE_FRAMES` constant doubles to keep ~111 s).
   Regenerate the golden file; review the diff (twice the frames, same averages within tolerance).
3. **Task 25.** `Modulation`/`Modulator` (pure) + the scene file field and its strict loading. No playback yet.
4. **Task 26.** The player applies the modulator; `App` feeds it `features_ready`; a hand-written modulation on
   `scan_speed` from `level`. Hardware check.
5. **Task 27.** The modulation table (feature, attribute, depth, smoothing) for the selected scene, in the tester's
   Scenes tab (Q57).
6. **Task 28.** README; v0.8.0.

## Tests
CI: feature determinism on `tone_chunks` (exact values per hop in a golden); onset on a step; modulator table tests
(mapping, clamping, smoothing, decay); thread-ownership test; queue-bound test (stall the GUI with a sleep in a slot,
assert no dropped analysis and a counted display drop); the full golden pipeline. Benchmarks (opt-in): every row of
step 0 before and after steps 1 and 2. Hardware: level → size, high → scan speed on the Gruolin; a frozen GUI (open a
modal) does not stop cues.

## Dependencies
Safety phase, cue abstraction, app object, frame clock, D3 scenes (modulations live on scenes).

## Open questions (assumptions until you decide)
Numbered on from D3's Q50.

| Q | Question | Built as | Alternative | Affects |
|---|---|---|---|---|
| Q51 (was Q1) | Hop 1024 (23 ms) or 512 (12 ms)? 512 quadruples FFT work (still µs) but halves the averaging resolution of `count_rate` unless its range is rescaled. | 1024 (the audit's I7) | 512 | Task 24 |
| Q52 (was Q2) | Feature set for v1: just `low`, `high`, `level`, `onset`, or also a mid band and spectral centroid? | the four | add `mid` and `centroid` | Tasks 24, 25 |
| Q53 (was Q3) | Modulations per scene (proposed) or one global table that applies to every scene? | per scene (`Scene.modulations`) | one global table, or both (global plus a scene's own) | Tasks 25–27 |
| Q54 (was Q4) | Should audit P4 (audio-stall warning, quiet cue on silence) be adopted as part of this phase, since the worker is where it belongs? | **Decided: no, earlier.** Adopted in D2.5 as Task 6 (`safety-phase.md`, `docs/plans/task-6-audio-stall.md`), since a held cue on a dead input matters before anything runs unattended. This phase only moves its check and the quiet cue onto the worker's thread (Task 23) | — | Task 23 |
| Q55 (was Q5) | Should `count_rate` stay in "frames" (now hops) or become seconds in the UI, now that the hop changes? | frames, now hops: the saved values keep their number, so a saved 20 averages over 0.46 s instead of 0.93 s | seconds in the UI and the settings file (a migration of the saved value) | Task 24 |
| Q56 (new) | When does a benchmark fail? | only past a row's ceiling, a budget about ten times today's figure; the ratio to the audit's baseline is reported, not checked | fail on a ratio to the baseline (say 3×); or report only | Task 22 |
| Q57 (new) | Where is the modulation table? (This note said Settings; D3 put scene editing in the tester.) | in the tester's Scenes tab, for the selected scene | Settings → DMX; a tab of its own | Task 27 |

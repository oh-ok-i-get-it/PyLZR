# Task 14: a pull-model frame clock (D3 prep 3, audit I4): implementation plan

Branch `hayden/scenes-prep-refactors`, after Task 13 (`7a4bbdb`). Baseline: `pytest -q` gives **1621 passed**.

- Task text: `PLAN.md`, Task 14.
- Design: `docs/design/frame-clock.md` (updated in this planning step, see section 9).
- Audit: `docs/AUDIT.md` I4.

`DMXOutput` gets a *frame source*: a plain callable it asks for the base layer on every tick, with one monotonic
clock started at `start()`. D3's `ScenePlayer.frame` will be that source. Nothing installs one in this task, so the
app's output is unchanged: every existing DMX test must pass as it is.

What it adds:
- `FrameTime` and `FrameClock`, pure, in `core/clock.py`;
- `DMXUniverse.set_channels`, the dict form of `set_range`;
- in `DMXOutput`: `set_frame_source`, the clock, the source pulled in `_tick`, failure counting (3 in a row →
  `panic()`), overrun counting and `frame_overrun`;
- a "DMX Late" readout in Settings → Performance.

The guards:
- `tests/test_dmx_output.py` and `tests/test_dmx_universe.py` unchanged;
- every DMX window and safety test;
- the golden files.

---

## 1. What's there today (checked in this planning step)

| What | Where | Today |
|---|---|---|
| The tick | `dmx/dmx_output.py:315-321` | `_tick`: count the tick, check the route once a second, ping the node every 3 s, then `_send(self.universe.frame())` |
| Start | `:181-197` | resets `_ticks` and the node watch, checks the route, starts the 25 ms `PreciseTimer`, sends the first frame at once (`_tick()`) |
| Other `_tick` calls | `configure()` `:178` | while active, a new node gets a frame at once |
| A name in use | `:118` | `self._source` is the local address packets leave from (the route), used by the status. The frame source needs another name: `_frame_source` |
| After `panic()` | `_send` `:326-334` | only dark frames go out until a `start()` after a `stop()`; the queued `stop()` runs on the next event-loop pass |
| Base layer | `dmx/universe.py:44-47` | `set_range(start, values)` validates through `_span` (1–512, 0–255, all at once through `bytes()`); nothing writes the base in the app today, so it stays dark |
| Overrides | `universe.py:55-62`, `frame()` `:70-75` | the testers' layer, merged over the base in `frame()` |
| What D3 returns | `fixtures/patch.py:231-244` | `Rig.render(states) -> dict[int, int]`, plain ints |
| Performance row | `gui/settings_panel.py:328-347`, `set_diagnostics` `:415` | "FFT Rate" and "Overflow" readouts; the window updates them from `engine.diagnostics_updated` only while Settings is shown |
| Where D3 needs `FrameTime` | `docs/design/d3-scenes.md`: `show/player.py` is "Qt-free" and `frame(t: FrameTime)` | `pylzr.dmx`'s `__init__` imports `DMXOutput` and so PyQt5. A player importing `pylzr.dmx.clock` would load Qt |
| Tests calling `_tick()` directly | 28 calls in the tests | some may run on a stopped output, so `_tick()` must work before `start()` |

What the design note misses (fixed in it, see section 9):
1. **Where the clock lives.** `dmx/clock.py`, as designed, makes a Qt-free player load Qt through the `dmx` package.
   `core/clock.py` is pure and sits next to `core/cues.py`, which D3's pure modules already import. The same purity
   test guards it.
2. **What `frame_overrun` carries.** The design says "consecutive over-budget frames". The Performance row's
   neighbour ("Overflow") shows a total since start, which is what a user can read. So the signal carries the number
   of over-budget frames since `start()`, and `start()` emits 0. A streak count only matters for Q37's alternative.
3. **The source after a `panic()`.** Until its queued `stop()` runs, ticks can still come. The source is the likely
   culprit, and only dark frames go out anyway, so it isn't called while `_panicked`.
4. **"Logged once".** A source that fails every other frame would never reach 3 in a row and would log 20 lines a
   second. So the first failure after each `start()` is logged at ERROR with its traceback, and later ones at DEBUG.
   The overrun warning is also once per `start()`.

---

## 2. Changes by file

### 2.1 `src/pylzr/core/clock.py` (new, pure: stdlib only)

```python
FrameSource = Callable[['FrameTime'], Mapping[int, int] | None]   # {DMX channel 1–512: value}; None = no change

@dataclass(frozen=True)
class FrameTime:
    seconds: float    # since start(); never goes back
    frame:   int      # 0, 1, 2, … since start()
    dt:      float    # seconds since the previous frame (0 for the first)

class FrameClock:
    """One frame time per tick, from a monotonic clock (time.perf_counter;
    injectable for tests)."""
    def __init__(self, now: Callable[[], float] = time.perf_counter): self.now = now; self._t0 = None
    def start(self) -> None          # t0 = now(); the next tick is frame 0
    def tick(self) -> FrameTime      # RuntimeError before start()
```

`tick()`:
- `seconds = max(previous seconds, now() - t0)`, with the first tick's floor at 0;
- `dt = seconds - previous seconds` (0 for the first tick), so a clock that goes back gives `dt = 0` and holds
  `seconds`;
- `frame` counts from 0.

`now` is public: `DMXOutput` times the source with the same clock, so one injected fake drives both.

### 2.2 `src/pylzr/dmx/universe.py`

`set_channels(values: Mapping[int, int])` writes the base layer:
- The keys are 1-based channels. Each key and value must be an `int` and not a `bool`, in 1–512 and 0–255.
- A wrong type raises `TypeError`; a value out of range raises `ValueError`.
- It's all or nothing: every entry is checked before any is written.
- An empty mapping changes nothing.
- The docstring's layer table says the base is "set by the show (the frame source, D3)".

### 2.3 `src/pylzr/dmx/dmx_output.py`

```python
SOURCE_BUDGET_MS    = 10    # a source slower than this is counted (frame_overrun) and logged once per start()
MAX_SOURCE_FAILURES = 3     # this many failed frames in a row: emergency stop

frame_overrun = pyqtSignal(int)        # over-budget frames since start(); start() emits 0

def __init__(…, clock: FrameClock | None = None):
    self._clock = clock or FrameClock()
    self._clock.start()                # so a _tick() before start() works (tests call it directly)
    self._frame_source: FrameSource | None = None
    self._source_failures = 0          # in a row
    self._failure_logged = False       # since start()
    self._overruns = 0                 # since start()

def set_frame_source(self, source: FrameSource | None):
    """What sets the base layer on every tick (D3: the scene player's frame).
    None: the base layer stays as it is."""
    self._frame_source = source
    self._source_failures = 0
```

- **`start()`** (after the panic bookkeeping, before the first `_tick()`):
  1. `self._clock.start()` (ASSUMPTION(Q39): `seconds` and `frame` restart on every start);
  2. reset `_source_failures`, `_failure_logged` and `_overruns`;
  3. `self.frame_overrun.emit(0)`.
- **`_tick()`**:
  ```python
  self._ticks += 1
  … route check, ping (unchanged) …
  t = self._clock.tick()
  if self._frame_source is not None and not self._panicked:
      self._pull(t)                          # sets the base layer; may panic()
  self._send(self.universe.frame())
  ```
- **`_pull(t)`**:
  ```python
  began = self._clock.now()
  try:
      values = self._frame_source(t)
      if values is not None:
          self.universe.set_channels(values)  # all or nothing
  except Exception as e:
      self._source_failed(e)
  else:
      self._source_failures = 0
  self._check_budget(self._clock.now() - began)
  ```
- **`_source_failed(e)`**:
  - `_source_failures += 1`;
  - the first failure since `start()` → ERROR with the traceback (`exc_info=e`): `DMX: the frame source failed
    (…); the last look is held`; later failures → DEBUG;
  - at `MAX_SOURCE_FAILURES` → ERROR `DMX: the frame source failed 3 frames in a row: emergency stop. Switch
    Control Mode to MIDI and back to DMX to send again.`, then `self.panic()`.
- **`_check_budget(seconds)`**: over `SOURCE_BUDGET_MS`:
  - `_overruns += 1` and `frame_overrun.emit(_overruns)`;
  - the first one since `start()` → WARNING `DMX: the frame source took 14.2 ms (budget 10 ms); frames go out late
    (Settings → Performance counts them).`
  - Every pull is timed, whether it failed or not.
- The docstring gains a paragraph on the frame source, the clock, the failure rule and `frame_overrun`.

Why `panic()` and not the app's `EmergencyStop`: `DMXOutput` doesn't know the app. A source only runs in DMX mode,
where the stop's MIDI half does nothing anyway (`App._midi_emergency_stop` returns unless MIDI is active). `panic()`
is the DMX half and leaves the app running, as the exception hook does.

### 2.4 `src/pylzr/gui/settings_panel.py`

- A third readout in the Performance row: `('_diag_dmx_late', 'DMX Late')`, showing '—' until set.
- `set_dmx_late(count: int)` shows the count.

### 2.5 `src/pylzr/gui/main_window.py`

`app.dmx_out.frame_overrun.connect(panel.set_dmx_late)`, next to `status_changed`. This is always on, not only while
Settings is shown: it emits only on `start()` and on a late frame, so it costs nothing per frame. The design note said
"wired by the window (or App)"; `App` has no widgets, so the window wires it, and PLAN's "`app.py` wires it" is
corrected.

### 2.6 `src/pylzr/core/__init__.py`

Nothing changes: `clock` is imported by its users as `pylzr.core.clock`, like `pylzr.core.cues`.

---

## 3. New and changed names

| Name | Kind |
|---|---|
| `pylzr.core.clock.FrameTime`, `FrameClock`, `FrameSource` | new |
| `DMXUniverse.set_channels` | new |
| `DMXOutput.set_frame_source`, `frame_overrun`, `SOURCE_BUDGET_MS`, `MAX_SOURCE_FAILURES`, the `clock=` keyword | new |
| `SettingsPanel.set_dmx_late` | new |

---

## 4. Edge cases

- **No source** (the whole app until D3): `_tick` calls `clock.tick()` and nothing else new. The bytes sent are
  unchanged.
- **The source returns `None`:** the base layer is held. A static look needs no re-render.
- **The source returns a partial mapping:** only those channels change; the rest of the base is held. D3's player
  returns every patched channel when it renders.
- **Bad values** (channel 0 or 513, a value of 256, a float, a bool): `set_channels` raises before writing anything,
  and it counts as a failure, as the design's failure table says.
- **Three failures in a row:**
  - `panic()` sends the blackout 3 times at once, and its queued `stop()` sends it again and stops the timer.
  - Until that `stop()` runs, ticks send only dark frames and don't call the source.
  - The next `start()` (Control Mode MIDI → DMX) resumes with the counters reset.
- **Fail, fail, succeed, fail, fail:** no stop. The streak restarts on every success.
- **Overrides:** the tester's values still win: `frame()` merges them over the base, and `set_channels` never touches
  them.
- **`configure()` while active:** it sends a frame at once through `_tick()`, so the source is called one extra time,
  off the 25 ms cadence. That is a real tick: `frame` advances and `dt` is the real gap.
- **`_tick()` before `start()`** (tests): the clock was started in `__init__`, so it works. `seconds` counts from
  construction until the first `start()` restarts it.
- **A late frame** isn't skipped: `PreciseTimer` coalesces, and the frame goes out late (design).
- **`set_frame_source(None)` while running:** the base keeps the last values. Whoever removes a source decides
  whether to clear it (D3: `blackout()` before removing).
- **Threading:** the source, the clock and the counters are used on the GUI thread only. `panic()` (any thread)
  touches none of them.

---

## 5. Order of work (the suite green after each step)

1. `core/clock.py` + `tests/test_clock.py`; the purity test in `test_architecture.py`.
2. `DMXUniverse.set_channels` + its tests in `test_dmx_universe.py`.
3. `DMXOutput`:
   - the `clock=` keyword, `start()` restarting it;
   - `set_frame_source`, `_pull` in `_tick`;
   - the failure rule (`_source_failed`, `panic()`), the `_panicked` guard;
   - with the tests in 6.3, items 1–11.
4. Overruns: `_check_budget`, `frame_overrun`, the warning; tests 6.3 items 12–14.
5. The Performance readout and the window's wiring; tests 6.4 and 6.5.
6. Docs (section 8).

---

## 6. Tests (+37: 1621 → 1658)

### 6.1 `tests/test_clock.py` (new, 7)

A `FakeNow` (a list of times returned in turn) drives the clock.

| # | Test | Checks |
|---|---|---|
| 1 | `test_the_first_tick_is_frame_zero_at_zero` | start at 100.0, tick at 100.0 → `FrameTime(0.0, 0, 0.0)` |
| 2 | `test_ticks_give_time_since_start_and_the_real_spacing` | ticks at +0, +0.025, +0.060, +0.085 → `seconds` 0/0.025/0.060/0.085, `frame` 0–3, `dt` 0/0.025/0.035/0.025 (approx) |
| 3 | `test_start_restarts_the_count` | after a second `start()` at 200.0, the next tick is frame 0 at 0 |
| 4 | `test_a_clock_going_back_never_moves_seconds_back` | ticks at +0.050, then +0.040 → `seconds` held at 0.050 with `dt` 0, then +0.075 → 0.075 with `dt` 0.025 |
| 5 | `test_a_tick_before_start_is_refused` | `RuntimeError` |
| 6 | `test_frame_time_is_frozen` | assigning `seconds` raises `FrozenInstanceError` |
| 7 | `test_the_real_clock_is_perf_counter` | `FrameClock().now is time.perf_counter`; two real ticks give `seconds ≥ 0`, frames 0, 1 |

### 6.2 `tests/test_dmx_universe.py` (+12)

- `test_set_channels_sets_each_channel`: `{1: 200, 37: 9, 512: 255}`; the others stay 0.
- `test_set_channels_with_nothing_changes_nothing`.
- `test_set_channels_refuses` (parametrized, 8 ids): `{0: 1}`, `{513: 1}`, `{1: -1}`, `{1: 256}`, `{True: 1}`,
  `{1: True}`, `{1.0: 1}`, `{1: 1.5}`.
- `test_set_channels_is_all_or_nothing`: `{1: 200, 2: 999}` raises, and channel 1 is still 0.
- `test_set_channels_leaves_the_overrides_winning`.

### 6.3 `tests/test_dmx_output.py`, new section `# ── Frame source (D3 prep 3) ──` (+15)

The tests use `DMXOutput(socket_factory=FakeSocket, clock=FrameClock(now=fake))` and a recording source.

| # | Test | Checks |
|---|---|---|
| 1 | `test_without_a_source_frames_are_as_before` | start, three ticks: every frame is the universe as set by hand |
| 2 | `test_the_source_is_asked_once_per_tick_with_the_frame_time` | start (frame 0, seconds 0), two ticks → frames 0, 1, 2 with increasing `seconds` |
| 3 | `test_the_sources_values_go_out_in_that_frame` | `{1: 200}` → that tick's packet has 200 at channel 1 |
| 4 | `test_none_holds_the_last_look` | `{1: 200}`, then `None` → still 200 |
| 5 | `test_overrides_win_over_the_source` | `set_test_values(1, [7])` over a source of `{1: 200}` → 7; cleared → 200 |
| 6 | `test_the_clock_restarts_on_each_start` | stop, then start → frame 0 at 0 again (ASSUMPTION(Q39)) |
| 7 | `test_a_failing_source_holds_the_look_and_the_frame_still_goes_out` | ok `{1: 200}`, then raises → a packet goes out with 200, still active |
| 8 | `test_three_failures_in_a_row_black_out_and_stop` | 3 raises → the last frames are dark, and after processing events the output is stopped, ERROR "emergency stop" logged |
| 9 | `test_a_success_restarts_the_failure_count` | fail, fail, ok, fail, fail → still active |
| 10 | `test_a_failure_is_logged_once_per_start` | two failures → one ERROR with a traceback; after stop and start, a failure logs again |
| 11 | `test_bad_values_from_the_source_count_as_failures` | a source returning `{0: 1}` three times → stopped; the base unchanged |
| 12 | `test_a_source_over_budget_counts_an_overrun_and_warns_once` | a source that moves the fake clock 5 ms → no overrun; 11 ms twice → `frame_overrun` 1, 2 and one WARNING |
| 13 | `test_start_emits_zero_overruns` | start → `frame_overrun(0)`; a late frame, stop, start → 0 again |
| 14 | `test_the_source_is_not_asked_after_a_panic` | `panic()`, then `_tick()` before events are processed → the source isn't called, the frame is dark |
| 15 | `test_removing_the_source_stops_asking_and_keeps_the_look` | `set_frame_source(None)` → not called, channel 1 still 200 |

### 6.4 `tests/test_settings_panel.py` (+1)

`test_dmx_late_shows_the_count`: '—' at first; `set_dmx_late(3)` → '3'.

### 6.5 `tests/test_main_window_dmx.py` (+1)

`test_late_dmx_frames_show_in_performance`:
- DMX mode → the readout shows '0';
- `app.dmx_out.frame_overrun.emit(2)` → '2'.

### 6.6 `tests/test_architecture.py` (+1)

`test_clock_module_is_pure`: `core/clock.py` imports only `dataclasses`, `time` and `collections.abc` (D3's
Qt-free player imports it).

### 6.7 Must pass unchanged

- `test_dmx_output.py` (everything outside the new section), `test_dmx_universe.py`;
- `test_main_window_dmx.py`, `test_main_window_attributes.py` (the testers' overrides);
- `test_safety.py` (the panic, blackout and at-exit tests);
- `test_app.py`;
- `test_pipeline_golden.py` and `tests/golden/` byte for byte.

---

## 7. Verification

1. **Targeted:** `pytest tests/test_clock.py tests/test_dmx_universe.py tests/test_dmx_output.py
   tests/test_settings_panel.py tests/test_main_window_dmx.py tests/test_safety.py tests/test_architecture.py -q`.
2. **Full suite three runs in a row:** `pytest -q` → **1658 passed** each time. `ruff check .` clean. `tests/golden/`
   unchanged.
3. **No source in the app yet:** `git grep -n "set_frame_source" src` finds only its definition.
4. **Regression table** (`scratchpad/regress14.py`: break, run the named tests, restore byte for byte):

| Break | Must fail |
|---|---|
| `tick()` without the `max()` (seconds = now − t0) | 6.1 #4 |
| `dt` from the raw clock, not the clamped `seconds` | 6.1 #4 |
| `DMXOutput.start()` doesn't restart the clock | 6.3 #6 |
| `_tick` sends before it pulls | 6.3 #3 |
| `_tick` without the `_panicked` guard | 6.3 #14 |
| A success doesn't reset `_source_failures` | 6.3 #9 |
| `MAX_SOURCE_FAILURES` reached at 2 | 6.3 #8, #9 |
| `set_channels` writes as it checks | 6.2 all-or-nothing |
| `set_channels` takes bools | 6.2 `refuses[True-key]`, `refuses[True-value]` |
| The budget compared in seconds as if ms (`> SOURCE_BUDGET_MS`) | 6.3 #12 |
| Every failure logged at ERROR | 6.3 #10 |
| Every overrun logged at WARNING | 6.3 #12 |
| The window doesn't wire `frame_overrun` | 6.5 |

5. **Manual (you, optional):** start PyLZR in DMX mode. Settings → Performance shows "DMX Late 0", and nothing else
   changes on the laser. The source arrives with D3.

---

## 8. Docs (with the build)

- `docs/design/frame-clock.md`: the interfaces as built and the migration marked as built.
- `docs/AUDIT.md`: I4 done.
- `PLAN.md` Task 14 DONE, with the count; `ROADMAP.md` (D3 prep 3 done, so D3 prep is done); `HANDOFF.md`.
- README: "Performance → DMX Late" next to "Performance → Overflow" (README line 342): frames that went out late
  because the frame source was slow; it stays at 0 until D3 installs one.

---

## 9. Decisions and open questions

The design's Q1–Q4 continue the global numbering (Q35 was Task 13):

| Q | Question | Built as | Alternative |
|---|---|---|---|
| Q36 (design Q1) | Move `DMXOutput` to its own thread now, or after D3 proves the pull model? | Not now: everything stays on the GUI thread. The source is a plain callable that touches no widget, so a later move is `moveToThread` plus queued setters | an output thread in this task |
| Q37 (design Q2) | Over budget: only count and log, or also hold the base layer when a source is slow 3 ticks running? | Count, log once per `start()`, show in Performance. Never skip or hold: a late frame still goes out | hold the base after 3 slow ticks |
| Q38 (design Q3) | 40 Hz, or 44? | 40 Hz: `DMX_REFRESH_HZ` unchanged | 44 Hz |
| Q39 (design Q4) | Does `FrameTime.seconds` restart on every `start()`, or keep counting across stop/start? | Restart: `start()` restarts the clock | one continuous clock for a show |

Other decisions (no question; each is a design-note fix, said in the commit):
- **`core/clock.py`, not `dmx/clock.py`** (section 1, item 1). `pylzr.dmx` loads Qt, and D3's player is Qt-free.
- **`frame_overrun` carries the total since `start()`** (item 2). `start()` emits 0.
- **No source call while `_panicked`** (item 3).
- **Failures and overruns are logged once per `start()`** (item 4).
- **The window wires the readout,** not `App`: `App` has no widgets.
- **`panic()`, not the app's `EmergencyStop`:** a source runs only in DMX mode, where the stop's MIDI half does
  nothing.

# Task 7: start without an input device (P6): implementation plan

Branch `hayden/components-pt3`, after `22d1942` (Task 6). Task text: `PLAN.md`, Task 7. Design:
`docs/design/safety-phase.md` (Interfaces, Threading, Failure modes, Migration step 7, Q20, Q22). Audit:
`docs/AUDIT.md` P6. Baseline: `pytest -q` gives **1428 passed**.

Decisions this task rests on:
- **Q20, decided:** no retry on a timer; ↻ (rescan) or choosing a device opens one later.
- **ASSUMPTION(Q22), new in this plan:** at startup, a saved device that exists but can't be opened (busy, driver
  error) falls back to the system default, with a WARNING, as rescan already does today
  (`audio_input.py:118-123`). Only if the default fails too does PyLZR start with no input. Reversible: drop the
  fallback in `_open_preferred` for the constructor.

---

## 1. What happens today (checked in this planning step)

| Case | Where | Today |
|---|---|---|
| No input device at all | `audio_input.py:54-64`, `:65-74` | `get_default_input_device_info()` raises (PyAudio's docstring: "IOError: No default input device available"); `_open` swallows that, keeps `index = None`, `name = 'Unknown'`, and calls `pa.open(input_device_index=None)`, which asks PortAudio for its default input; with none, opening fails. `__init__` terminates PortAudio and re-raises (`:40-44`), `AudioEngine.__init__` and `MainWindow.__init__` raise, the window never opens. |
| Default device busy | same | `pa.open` raises (`-9985 Device unavailable` in the fake); same crash. |
| Saved device busy, default fine | `:38-41` | the saved device is opened by index; its failure crashes the same way. There is no fallback here, unlike rescan (`:118-123`). |
| PortAudio fails to start | `:36` | `pyaudio.PyAudio()` calls `pa.initialize()` (`pyaudio/__init__.py:589-591`), which raises; crash before any of the above. |
| PortAudio ended the stream by itself (WASAPI after an unplug) | `:88-90`, `:104`, `:112` | `is_active` is False, so `switch_device` and `refresh_devices` reopen the new stream **stopped**: ↻ after an unplug (which Task 6's warning tells the user to press) gives a working device that never captures. Not in the audit; the design's "capture wanted" state (Interfaces) fixes it. |
| A failed rescan | `:112-123` | `_stream` is None but `device_name` / `device_index` still name the old device; the window keeps the old device selected in the list. |

The fake PyAudio doesn't model the first case: `get_default_input_device_info()` returns `devices[0]` whatever it
is, and `open(input_device_index=None)` always succeeds (`tests/fakes/pyaudio.py:79-96`).

## 2. Changes by file

### 2.1 `src/pylzr/audio/audio_input.py`

Class docstring (`:15-27`): add "If no input can be opened (none plugged in, the device busy, PortAudio failing to
start), it is created anyway with no stream: `is_open` is False, `device_name` None and `error` says why. start() and
stop() record whether capture is wanted, so a device opened later by switch_device() or refresh_devices() starts
capturing if it is."

`__init__` (`:29-44`) becomes:

```python
        self.chunk = chunk
        self.rate  = rate
        self._on_chunk = on_chunk or (lambda samples, overflowed: None)

        self._pa = None                        # None only if PortAudio failed to start
        self._stream = None
        self.device_index: int | None = None
        self.device_name: str | None = None    # None: no input open
        self.error: str | None = None          # why no input is open; None while one is
        self._capture_wanted = False           # start() / stop(): a stream opened later starts capturing if True
        self._reopen_name = device_name        # what rescan looks for: the last device opened, else the one asked for
        try:
            self._pa = pyaudio.PyAudio()
            if device_index is None and device_name:
                device_index = self.find_device(device_name)
            self._open_preferred(device_index, start=False)
        except Exception as e:
            self._set_no_input(e)
            log.warning(f'Audio: no input device ({self.error}). Keyboard cues, MIDI and DMX still work. Plug in or '
                        f'enable an input, then click ↻ next to Device in Settings (⚙).')
```

New helpers:

```python
    def _open_preferred(self, device_index: int | None, start: bool):
        """Open device_index, or the system default if that fails
        (ASSUMPTION(Q22); rescan did this already). Raises if the default
        fails too."""
        try:
            self._open(device_index, start)
        except Exception as e:
            if device_index is None:
                raise
            log.warning(f'Audio: could not open "{self._device_label(device_index)}" ({e}); '
                        f'trying the system default')
            self._open(None, start)

    def _device_label(self, device_index: int) -> str:
        try:
            return self._pa.get_device_info_by_index(device_index)['name']
        except Exception:
            return f'device {device_index}'

    def _set_no_input(self, e: Exception):
        """No stream open: record why (shown in the log and in Settings)."""
        self._stream = None
        self.device_index = self.device_name = None
        if self._pa is None:
            self.error = f'PortAudio failed to start: {e}'
        elif not self.get_input_devices():
            self.error = 'no input devices found'
        else:
            self.error = str(e)
```

`_open` (`:50-78`): after a successful open also `self.error = None` and `self._reopen_name = name`.

New property next to `is_active` (`:88-90`):

```python
    @property
    def is_open(self) -> bool:
        """An input stream is open (it may be stopped)."""
        return self._stream is not None
```

`start()` / `stop()` (`:92-98`): set `self._capture_wanted = True` / `False` first, then as today.

`switch_device` (`:100-105`):

```python
        old_name = self.device_name
        previous = self._open(device_index, start=self._capture_wanted)
        if previous is not None:
            self._close_stream(previous, old_name)
```

(`start=self._capture_wanted` instead of `self.is_active`: the §1 WASAPI row. With capture wanted, nothing else
changes: `is_active` was True in exactly that case before, unless PortAudio had stopped the stream.)

`refresh_devices` (`:107-126`):

```python
        if self._stream is not None:
            self._close_stream(self._stream, self.device_name)
            self._stream = None
        if self._pa is not None:
            self._pa.terminate()
            self._pa = None
        try:
            self._pa = pyaudio.PyAudio()
            index = self.find_device(self._reopen_name) if self._reopen_name else None
            self._open_preferred(index, start=self._capture_wanted)
        except Exception as e:
            self._set_no_input(e)
            raise                               # the engine logs it; the window shows "Rescan failed"
        devices = self.get_input_devices()
        …                                       # log and return as today
```

`_reopen_name` instead of `device_name`: after a start with no input, the saved device (the constructor's
`device_name`) is what a rescan looks for, so plugging in the usual interface and pressing ↻ reopens it rather than
whatever the default is. After any successful open it is that device's name, so in every other case it equals
today's `self.device_name`.

`get_input_devices` (`:128-138`): `return []` while `self._pa is None`.
`close` (`:146-150`): terminate only if `self._pa is not None`.
`find_device` is unchanged (it calls `get_input_devices`).

### 2.2 `src/pylzr/engine.py`

`_check_audio` (`:247`), first lines:

```python
        if not self.audio.is_open:      # no input (P6): known and already shown, not a stall;
            return                      # opening one restarts the watch (switch_device / refresh_devices)
```

Class docstring: "With no input open (none at startup, or a failed rescan) it runs without audio and skips the stall
check." `switch_device` / `refresh_devices` already restart the watch on success (Task 6). Nothing else changes:
`AudioInput` no longer raises from the constructor, so `AudioEngine.__init__` needs no change.

### 2.3 `src/pylzr/gui/settings_panel.py`

`set_audio_status` (`:398-401`) gains `reason: str = ''`, set as the tooltip of the status text (`_audio_val`) and the
dot. It is how the design's "error shown in Settings" fits the 24-character status line.

`set_audio_devices` (`:418-421`):

```python
    def set_audio_devices(self, devices: list[tuple[int, str]], current_index: int | None):
        """devices are (PyAudio index, name); an unknown current selects the
        first; None (no input open) selects nothing, so picking any device,
        the first included, opens it."""
        self._device_combo.setPlaceholderText('Choose a device' if devices else 'No devices found')
        _fill_combo(self._device_combo, [(name, idx) for idx, name in devices],
                    current_index, fallback_row=0 if current_index is not None else -1)
```

With nothing selected, choosing the busy default again emits `audio_device_changed` (with it pre-selected, picking it
wouldn't: no index change), and the placeholder says what to do.

### 2.4 `src/pylzr/gui/main_window.py`

`_show_audio_device` (`:263-266`) loses its `ok` parameter and reads the state:

```python
    def _show_audio_device(self):
        """The audio input in Settings: its name (dot green), or "No input
        device" (dot red, the reason as tooltip), and the device list."""
        audio = self.engine.audio
        if audio.is_open:
            self.settings_panel.set_audio_status(True, audio.device_name)
        else:
            self.settings_panel.set_audio_status(False, 'No input device', reason=audio.error or '')
        self.settings_panel.set_audio_devices(audio.get_input_devices(), audio.device_index)
```

Callers: startup (`:116`), `_reset_settings` (`:198-199`: now called whether or not the switch succeeded, so a
failed reset shows the device actually open, or none), `_on_audio_device_changed` and `_rescan_audio_devices` on
success (`:252`, `:259`). The failure branches keep their texts ('Switch failed', 'Rescan failed'); after a failed
rescan the list is also refreshed with nothing selected (`set_audio_devices(audio.get_input_devices(), None)`), since
the old device is closed. `_on_audio_device_changed` still saves `audio/device` only after a successful switch, so a
start with no input never overwrites it.

Class docstring: add "With no input device it still opens: Settings shows "No input device", and ↻ or choosing a
device opens one (design Q20)."

### 2.5 `tests/fakes/pyaudio.py`

Model PortAudio with no input:
- `fail_init = False` (module state, reset by `reset()`): `PyAudio()` raises `OSError(-9999, 'Unanticipated host
  error')` while it is True, as `pa.initialize()` would.
- `get_default_input_device_info()`: the first device with `maxInputChannels > 0`, else
  `OSError(-9996, 'No Default Input Device Available')`. Same as today for the default device list (`Fake Mic` is
  first).
- `open(input_device_index=None)` with no input device: `OSError(-9996, 'Invalid input device (no default input
  device)')`.
- Module docstring: one line for each.

`tests/test_dependency_contract.py` needs no change: it checks the names the fake shares with the real package, and
`fail_init` is fake-only state like `fail_open`.

### 2.6 Docs

- `README.md` (Usage, after "New audio inputs"): "**No microphone?** PyLZR starts without an input device: Settings
  shows "No input device" and the console says why. Keyboard cues, MIDI and DMX work as usual. Plug one in (or free
  it from the program using it), then click **↻** or choose it in the Device list."
- `docs/design/safety-phase.md`: Interfaces (`is_open`, `error` = why no input is open, the default fallback);
  Failure modes (the busy-saved-device row); Q22; migration step 7 points at this plan. Done with this plan.
- At the end of the build: `PLAN.md` Task 7 `— DONE`, `docs/AUDIT.md` P6 row, `HANDOFF.md`.

## 3. New and changed names

| Name | Where | Kind |
|---|---|---|
| `AudioInput.is_open`, `.error`, `._capture_wanted`, `._reopen_name` | `audio/audio_input.py` | new |
| `AudioInput._open_preferred()`, `._device_label()`, `._set_no_input()` | same | new private |
| `AudioInput.device_name`, `.device_index` | same | may be None now |
| `SettingsPanel.set_audio_status(…, reason='')`, `set_audio_devices(…, current_index: int \| None)` | `gui/settings_panel.py` | new keyword / None allowed |
| `MainWindow._show_audio_device()` | `gui/main_window.py` | `ok` parameter removed |
| `fail_init` | `tests/fakes/pyaudio.py` | new fake state |

## 4. Threading and timing

Everything here runs on the GUI thread, as today: construction, start/stop, switch, rescan, the stall check. The
callback thread never sees the no-input state (there is no stream to call back). `_capture_wanted` and
`_reopen_name` have one writer (the GUI thread). Rescan blocks the GUI thread while PortAudio restarts, as today;
nothing new runs on a timer (Q20).

## 5. Edge cases

1. **No device at all.** Window opens; "No input device", dot red, tooltip "no input devices found"; device list
   empty with "No devices found"; one WARNING. Sound mode can be turned on; it sends nothing (no audio). ↻ with still
   nothing plugged in: "Rescan failed" and the engine's ERROR line, as for any failed rescan today.
2. **Default device busy.** As 1, the tooltip and WARNING give PortAudio's reason; the list shows the devices with
   none selected; choosing one (the busy one included) tries it.
3. **Saved device busy, default fine.** The default opens (Q22), one WARNING; the saved setting is unchanged, so
   next launch tries the saved device again.
4. **Saved device unplugged, nothing else.** As 1; `_reopen_name` keeps the saved name, so plugging it in and
   pressing ↻ reopens it; plugging in another device and pressing ↻ opens the default.
5. **PortAudio fails to start.** As 1 with "PortAudio failed to start: …"; the list is empty; ↻ starts PortAudio
   again.
6. **Device found later.** ↻ or choosing it: dot green with its name, capture starts if the engine is started
   (always, in the app), the stall watch restarts (Task 6), so a device that opens but never delivers is reported
   2 s later.
7. **A stall, then the stream is gone** (failed rescan): no stall check runs without a stream; the status says
   "Rescan failed". The stall flag is left as it was, and cleared by the next successful open.
8. **Reset to defaults with no input:** the switch to the default fails (ERROR, as today for a failed switch), the
   status shows "No input device".
9. **Close with no input:** `engine.shutdown()` → `audio.stop()` (no stream), `audio.close()` terminates PortAudio,
   the FFT thread stops.
10. **PortAudio ended the stream** (WASAPI unplug, §1): ↻ now reopens it capturing.

## 6. Tests

### 6.1 Existing tests that change

- `test_audio_input.py::test_failed_open_releases_portaudio` becomes
  `test_busy_default_opens_nothing_and_says_why` (#2 below): no exception; `close()` terminates PortAudio.
- `test_audio_input.py::test_failed_refresh_leaves_a_safe_object`: also asserts `device_name is None`,
  `not audio.is_open`, `audio.error` set.
- No other test depends on the constructor raising or on `_show_audio_device(ok=…)` (checked with grep).

### 6.2 New: `tests/test_audio_input.py`

1. `test_no_input_devices_opens_nothing_and_says_why`: devices = `Fake Speakers` only; `AudioInput()` → no
   stream, `device_name`/`device_index` None, `error == 'no input devices found'`, one WARNING containing it and
   `click ↻`; `start()`, `stop()`, `is_active` work; `close()` terminates PortAudio.
2. `test_busy_default_opens_nothing_and_says_why` (replaces the old test): `fail_open = {0}` → as 1, `error`
   contains `Device unavailable`, and `get_input_devices()` still lists both inputs.
3. `test_portaudio_failing_to_start_opens_nothing`: `fail_init = True` → `error` starts with `PortAudio failed to
   start`, `get_input_devices() == []`, `close()` doesn't raise; then `fail_init = False`, `refresh_devices()` opens
   `Fake Mic`.
4. `test_busy_saved_device_falls_back_to_the_default`: `fail_open = {1}`, `AudioInput(device_name='Fake Line
   In')` → `Fake Mic`, one WARNING naming `Fake Line In`, `error is None`.
5. `test_a_device_found_later_captures_if_capture_was_wanted` (parametrised `started` / `stopped`): no inputs;
   `start()` (and `stop()` for `stopped`); add `Fake Mic`; `refresh_devices()` → `is_active` is True / False; when
   started, a delivered chunk reaches `on_chunk`.
6. `test_switch_from_no_input_opens_the_chosen_device`: `fail_open = {0}`; `start()`; `switch_device(1)` →
   `Fake Line In`, capturing, `error is None`.
7. `test_rescan_from_no_input_reopens_the_saved_device_by_name`: no inputs; `AudioInput(device_name='USB
   Interface')`; add `Fake Mic` and `USB Interface`; `refresh_devices()` → `USB Interface`.
8. `test_a_stream_portaudio_ended_is_reopened_capturing` (parametrised `refresh` / `switch`): `start()`; the
   stream's `active = False` (PortAudio ended it); `refresh_devices()` or `switch_device(1)` → the new stream is
   active. Fails with today's `is_active` in place of `_capture_wanted`.

### 6.3 New: `tests/test_engine.py` (section `# ── No input device (P6) ──`)

9. `test_engine_runs_and_shuts_down_with_no_input`: no inputs; `AudioEngine(output)`, `start()`,
   `set_sound_mode(True)` (no note), `shutdown()` → PortAudio terminated, FFT thread finished.
10. `test_no_stall_check_while_no_input_is_open`: no inputs; `watch_with(eng, FakeClock())`; 5 s of checks →
    not stalled, no status, no WARNING from `pylzr.engine`; add `Fake Mic`, `refresh_devices()`; 1.9 s → not
    stalled; 0.1 s more → stalled.

### 6.4 New: `tests/test_settings_panel.py`

11. `test_no_open_device_selects_nothing`: `set_audio_devices([(3, 'Mic A')], None)` → `currentIndex() == -1`,
    `shown_text() == 'Choose a device'`; choosing row 0 emits 3. `set_audio_devices([], None)` → `'No devices
    found'`.
12. `test_audio_status_reason_is_the_tooltip`: `set_audio_status(False, 'No input device', reason='busy')` →
    text, red dot, tooltip `busy`; `set_audio_status(True, 'Mic')` clears the tooltip.

### 6.5 New: `tests/test_main_window.py` (section `# ── No input device (P6) ──`)

A helper `no_inputs()` sets `fake_pyaudio.devices` to `Fake Speakers` only (before the window is made).

13. `test_window_opens_with_no_input_devices`: dot `_IND_OFF`, text `No input device`, tooltip `no input devices
    found`; device combo empty, `shown_text() == 'No devices found'`; one WARNING in the console with `no input
    device`; `Q` sends note 73 on MIDI.
14. `test_window_opens_with_the_default_input_busy`: `fail_open = {0}` → as 13 with `Device unavailable` in the
    console and the tooltip; the combo lists `Fake Mic`, `Fake Line In` with nothing selected.
15. `test_rescan_opens_a_device_plugged_in_later`: no inputs; add `Fake Mic`; click ↻ → `Fake Mic`, dot green,
    selected in the list; `harness.feed` produces frames.
16. `test_choosing_a_device_from_no_input_opens_and_captures_it`: `fail_open = {0}`; select `Fake Line In` in the
    combo → green, frames flow, `audio/device` saved as `Fake Line In`.
17. `test_no_stall_warning_without_an_input_device`: no inputs; fake clock; 5 s of checks → the console has no
    `no sound from`, the status still `No input device`; add a device, ↻, 2 s → `No audio`.
18. `test_closing_from_no_input_releases_portaudio_and_the_fft_thread`.
19. `test_a_start_with_no_input_keeps_the_saved_device`: `SettingsStore().set('audio/device', 'USB Interface')`
    and `flush()`; no inputs; window → the store still says `USB Interface`; add `Fake Mic` and `USB Interface`;
    ↻ → `USB Interface` opens; the store unchanged.
20. `test_reset_to_defaults_with_no_input_device`: no inputs; Reset to defaults → no exception, status `No input
    device`.
21. `test_failed_rescan_selects_no_device`: `fail_open = {0}`; ↻ → `Rescan failed`, combo lists both inputs with
    nothing selected.

### 6.6 New: `tests/test_main_window_dmx.py`

22. `test_dmx_and_the_tester_work_with_no_input_device`: no inputs; DMX mode; `set_test_values(1, [255])` → the
    next frames carry 255 on channel 1.

New test ids: #1, #3–#7 with #5 two cases, #8 two cases, #9–#22 (#2 replaces an existing test): **23**. Expected
suite: 1428 + 23 = **1451**.

## 7. Verification

```
pytest tests/test_audio_input.py tests/test_engine.py tests/test_settings_panel.py tests/test_main_window.py tests/test_main_window_dmx.py -q
pytest -q          # three runs in a row; 1451 passed each time
ruff check .
git status --short tests/golden          # empty
```

Regression checks (each undone afterwards; `git diff --stat` identical before and after, as for Task 6):

| Remove or break | Must fail |
|---|---|
| `__init__` re-raises instead of `_set_no_input` | #1, #2, #13 |
| `switch_device` / `refresh_devices` use `is_active` instead of `_capture_wanted` | #5 (started), #8 |
| No `is_open` guard in `_check_audio` | #10, #17 |
| `refresh_devices` looks for `device_name` instead of `_reopen_name` | #7, #19 |
| No default fallback in `_open_preferred` | #4 |
| `_show_audio_device` without the no-input branch | #13 |
| `set_audio_devices` keeps `fallback_row=0` for None | #11, #14 |
| `close()` / `get_input_devices()` without the `_pa is None` guard | #3 |
| The failed-rescan branch without the list refresh | #21 |

Manual checks (you; they need the machine's audio settings):
1. Windows: Sound settings → disable every recording device; start PyLZR: the window opens, the console says
   "no input device", Settings shows "No input device"; Q sends a cue to SoundSwitch.
2. Enable the microphone again, click ↻: it opens, the spectrum moves.
3. Optional: open the microphone in exclusive mode in another app (WASAPI) and start PyLZR: the default falls back
   or the reason shows.

## 8. Checklist

1. [ ] Fake PyAudio (§2.5). Full suite: nothing changes yet.
2. [ ] Tests #1–#8 and the two changed tests (fail).
3. [ ] `audio_input.py` (§2.1). #1–#8 pass; full suite.
4. [ ] `engine.py` guard and docstring; #9, #10.
5. [ ] `settings_panel.py`; #11, #12.
6. [ ] `main_window.py`; #13–#21; `test_main_window_dmx.py` #22.
7. [ ] README; `ASSUMPTION(Q22)` in `_open_preferred`'s docstring.
8. [ ] §7: targeted tests, suite ×3, ruff, golden, the regression table.
9. [ ] `PLAN.md` Task 7 `— DONE`, `docs/AUDIT.md` P6 row, `HANDOFF.md` (results, anything that differed).
10. [ ] Stop for review with a commit message.

## 9. Decisions and open questions

- **Q20, decided:** no timer retry; ↻ or choosing a device (shared with Q17's "Later improvements" entry if that is
  ever built).
- **ASSUMPTION(Q22), to review:** a saved device that can't be opened at startup falls back to the default (§2.1).
  The alternative is to start with no input and say so, which keeps "my interface isn't working" visible but leaves
  the show without audio when the laptop's own microphone would do.
- Not in this task: what the stage does with no audio in DMX mode once scenes exist (`d3-scenes.md` Q6, as for a
  stall); a main-window indicator for "no input" (the console line and the Settings dot are the signals today).

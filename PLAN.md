# PLAN: D2.5 fail-safe output (audit P2, P3, P1, P5, P7, P4, P6), then D2 components 11 and 12

Branch: `hayden/components-pt3`. Same procedure as D2: one task at a time, stop for review, commit message given.

Design notes:
- Tasks 1–7: `docs/design/safety-phase.md`.
- Tasks 8–9 (component 11, the Patterns tab): `docs/design/d2-patterns-tab.md`.
- Task 10 (component 12, docs and v0.6.0): no design note; the plan is `docs/plans/task-10-docs-v060.md`.
- Task 11 (CI fixes): no design note; the plan is `docs/plans/task-11-ci-fixes.md`.

Every task ends with:
- `pytest -q`. Counts so far: 1318 tests before Task 3, 1391 after Task 5, 1428 after Task 6, 1451 after Task 7, 1476
  after Task 8, 1526 after Task 9, 1533 after Task 10, 1535 after Task 11.
- `ruff check .`.
- The golden files unchanged (`tests/golden/pipeline.json`, `tests/golden/gruolin_renders.json`).

History of this plan:
- Tasks 6 and 7 (P4, P6) were added on 13 Nov 2026, when the audit's deferred items were decided (`docs/AUDIT.md`).
- Tasks 8 and 9 (component 11) were added on 8 Dec 2026, Task 10 (component 12) the same day.
- Task 11 (CI fixes) was added on 8 Dec 2026, after the PR's CI failed on Python 3.11 and on Windows.

Tags: **[mechanical]** = the change is fully specified here; **[careful]** = judgement calls, read the design first.

---

## Task 1 — Blackout before anything that can block on exit (P2) [mechanical] — DONE

**Files:** `src/pylzr/gui/main_window.py:371-378` (`closeEvent`), `src/pylzr/engine.py:84-92` (`shutdown`).

**Change:** in `closeEvent`, call `self.dmx_out.stop()` first (sends the blackout while the socket is open), then
`_close_dmx_tester()`, `engine.shutdown()`, `discovery.close()`, `midi_out.close()`, and `self.dmx_out.close()` last.
In `AudioEngine.shutdown`, `self.fft_thread.wait(2000)` and log a warning if it returns False.

**Acceptance:**
- In DMX mode, the first thing closing the app does is send dark frames; the audio stream is closed after them.
- `tests/test_main_window_dmx.py::test_closing_the_app_blacks_out_and_releases_the_socket` still passes.
- New test: monkeypatch `AudioInput.close` to record how many dark frames were already in `fake_udp.sent`; assert ≥ 1.
- New test: an FFT thread that never finishes (monkeypatch `wait` to return False) still lets `closeEvent` complete.

**Verify:** `pytest tests/test_main_window_dmx.py tests/test_engine.py -q`, then the full suite.

---

## Task 2 — Repeat the blackout (P3) [mechanical] — DONE

**Files:** `src/pylzr/dmx/dmx_output.py:16` (constant), `:133-134` (`configure`), `:156-163` (`stop`);
tests `tests/test_dmx_output.py:70-79, 90-94, 126-136`, `tests/test_main_window_dmx.py:77-89, 174-181`.

**Change:** add `BLACKOUT_REPEATS = 3` next to `_BLACKOUT`. `stop()` sends `_BLACKOUT` that many times; `configure()`
does the same to the old node while active. Sequence numbers keep advancing (`_send` already does).

**Acceptance:**
- `stop()` after `start()` yields exactly 1 + 3 packets, the last 3 all `bytes(512)`.
- `close()` after `start()` yields 1 + 3 packets; a second `close()` sends nothing.
- `configure()` while sending: the old node's last 3 packets are dark; the new node's first packet carries the show.
- Stopped output still never sends (`test_stopped_output_never_sends`).
- Update the counts in the tests listed above; the window-level tests assert `frames()[-3:] == [bytes(512)] * 3`.

**Verify:** `pytest tests/test_dmx_output.py tests/test_main_window_dmx.py -q`.

---

## Task 3 — Exception hook and emergency stop (P1) [careful] — DONE

**Files:** new `src/pylzr/core/safety.py`; `src/pylzr/__main__.py:1-14`; `src/pylzr/dmx/dmx_output.py` (`panic()`,
send lock and flag in `_send()` `:213-217`, panic ids in `start()` `:152-161` and `stop()`); `src/pylzr/midi/midi_output.py`
(`panic(note)`, send lock); `src/pylzr/midi/key_map.py` + `midi/__init__.py` (`BLACKOUT_NOTE`);
`src/pylzr/gui/main_window.py` (`:12` import, `:44` signature, registration after `:65`, re-arm in
`_on_control_mode_changed` `:261-272`, new methods before `:352`, every `midi_out.open` through
`_open_midi_port`, unregister in `closeEvent` `:371-382`);
`tests/conftest.py:101-111`; new `tests/test_safety.py`; new tests in `tests/test_dmx_output.py`,
`tests/test_midi_output.py`, `tests/test_key_map.py`. Implementation plan: `docs/plans/task-3-emergency-stop.md`.

**Change (see the design, "Interfaces"):** `EmergencyStop` holds stop callables. `install_excepthook()` sets
`sys.excepthook` and `threading.excepthook` to a handler that first calls `EmergencyStop.trigger()`, then logs the
traceback at ERROR (a repeating error: once, then one line at the 2nd, 4th, 8th… time, Q7), then, after the first
error only, follows design Q1: the app keeps running with DMX output stopped and the Control Mode dropdown untouched;
the user re-enables DMX by switching Control Mode. A `KeyboardInterrupt` (Ctrl+C) triggers the stop, then quits
through the normal close path (Q8). `DMXOutput.panic()` first takes a new panic id, which makes `_send()` refuse every
non-dark frame until a `start()` that comes after a `stop()` (checked under a short send lock, so no show frame can
follow the blackout; a `start()` racing with the panic doesn't end it). If the output may be lit (`_may_be_lit`, set
before start()'s first frame), it then sends `BLACKOUT_REPEATS` dark frames straight through the sender, swallowing
every exception; if the lock took over 5 ms it sends them without it, then again once the send holding it is done.
It asks the GUI thread to stop the timer through a queued signal (`stop()` blacks out once more). `main()` sets up console logging first,
then installs the hook and the `atexit` stop before any Qt object exists. The window registers `dmx_out.panic` as
`'dmx'` and a second stop, `'midi'` (Q2). In MIDI mode it sends MIDI all-notes-off, and on the first stop after MIDI
was (re)enabled also the SPACE note (106, on and off), so SoundSwitch goes to its blackout look. Later stops send
all-notes-off only; switching Control Mode to MIDI (re-armed before the switch) or opening a MIDI port re-arms SPACE
(Q10, Q12). In DMX mode it sends nothing.
`MIDIOutput.panic()` never raises and sends nothing while no MIDI port is open.

**Acceptance:**
- A `RuntimeError` raised inside a slot (e.g. a test-only slot connected to a signal, emitted from the GUI thread)
  does not abort the process; the log shows the traceback once; 3 dark frames are sent before the hook returns; after
  the next event-loop pass `dmx_out.active` is False and the last 3 frames are dark.
- The same from the FFT thread (raise in a monkeypatched `FFTWorker.process`) while the DMX timer is running, with the
  FFT thread's sends slowed down: no non-dark frame follows the first dark frame.
- In MIDI mode (DMX off): no DMX is sent; the SPACE note and all-notes-off are sent (all-notes-off first, then SPACE
  on and off); and the app keeps running. With no MIDI port open, nothing is sent and the app keeps running.
- A second stop in MIDI mode sends all-notes-off only; after switching Control Mode to MIDI again, or opening a MIDI
  port, the next stop sends SPACE again. Two stops at once on two threads send SPACE once (deterministic test: fails
  without the arm's lock).
- The send lock and the second blackout after a send stuck past 5 ms each have a deterministic test that fails
  without them; a `start()` before the panic's own `stop()` sends nothing lit; a panic right after start()'s first
  frame blacks out.
- In DMX mode the emergency stop sends no MIDI.
- After the stop the Control Mode dropdown is unchanged; switching Control Mode to MIDI and back to DMX sends DMX again.
- Ctrl+C (a `KeyboardInterrupt` in a slot) triggers the stop, then the window closes through `closeEvent` (engine shut
  down, sockets released, last 3 frames dark).
- `trigger()` twice sends dark frames once per call but never raises, even if a stop callable raises.
- `atexit` runs the stop too, also after the Qt object is deleted (test: subprocess that registers, sets a fake
  sender, exits via `sys.exit`).

**Verify:** `pytest tests/test_safety.py tests/test_dmx_output.py tests/test_midi_output.py -q`; the race tests 20×
in a row; full suite (1379 after the review follow-up, plan §10); manual: run the app, inject `raise` in a handler,
watch the console and the DMX indicator; Ctrl+C in the terminal; MIDI mode with a MIDI monitor.

---

## Task 4 — Debounced settings writes (P5) [careful] — DONE

**Files:** `src/pylzr/gui/settings_store.py:1-91`; `src/pylzr/gui/main_window.py:46-48` (docstring) and
`closeEvent` `:423-436` (flush right after `_close_dmx_tester()`, before `engine.shutdown()`);
`tests/test_settings_store.py:77-81` (replace), new tests there and in `tests/test_safety.py`. Implementation plan:
`docs/plans/task-4-debounced-settings.md`.

**Change:** `SettingsStore.set()` writes the value into `QSettings` but defers `sync()` to a single-shot `QTimer`
(`FLUSH_MS = 400`, restarted on every set). Qt's own automatic write is held back too: plain `QSettings` posts itself
an `UpdateRequest` after any change and writes on the next event-loop pass, so the store uses a `QSettings` subclass
that ignores that event (Q14). `flush()` syncs now and stops the timer. `clear()` stops the timer, clears and syncs.
The timer needs a `QCoreApplication`; without one (plain unit tests) `set()` syncs immediately, so the store works
headless. A failed write (`sync()` doesn't raise; `status()` reports it) is logged once per store. `closeEvent`
flushes after the blackout and before anything that can block.

**Acceptance:**
- 100 `set()` calls in a row, with events processed between them, produce no write until `flush()`, then one (count
  `sync` calls through a monkeypatch, and read the file text).
- With nothing else called, the value is on disk once the timer fires (`wait_until` on the file text; tests patch
  `FLUSH_MS` to a few ms).
- `flush()` writes immediately. A window closed right after a change has it **in the file on disk** when `closeEvent`
  returns, read before any other store is created (a new `SettingsStore` or `QSettings` would itself write pending
  changes, and stores in one process share Qt's cache, so a same-process restart test can't show this). The flush
  comes after the blackout and before `engine.shutdown()`.
- Ctrl+C right after a change keeps it (written by `closeEvent`, not the timer).
- `test_each_change_is_written_to_disk_immediately` becomes "written when the timer fires, and at once on flush";
  "immediately" stays true without a `QCoreApplication`.
- Reset to defaults still clears the file (`test_clear`, `test_reset_to_defaults`), and drops a pending write.
- The new tests add well under 0.5 s to the suite.

**Verify:** `pytest tests/test_settings_store.py -q`; full suite; manual: drag a cutoff slider for 5 s and check the
.ini changed once, about 0.4 s after release, not hundreds of times (watch its mtime).

---

## Task 5 — Cue logic before display redraws (P7) [mechanical] — DONE

**Files:** `src/pylzr/engine.py:154-169` (`_process_chunk`), `:171-188` (`_on_spectrum`); new test in
`tests/test_engine.py`.

**Change:** in `_process_chunk`: gain, then `self._process_audio.emit(chunk)` (queues the FFT), then level, then
`waveform_ready`. In `_on_spectrum`: count the frame, split, push, run sound mode and emit `averages_ready` /
`modes_updated`, and emit `spectrum_ready` last. No values change.

**Acceptance:**
- New test: connect `DirectConnection` recorders to `_process_audio`, `waveform_ready`, `modes_updated` and
  `spectrum_ready`; feed one window; assert the order `_process_audio < waveform_ready` and
  `modes_updated < spectrum_ready` for each frame.
- `tests/test_pipeline_golden.py` passes unchanged (same frames, averages and notes).
- `tests/helpers.py:119-125` (the harness records `spectrum_ready` and `averages_ready`) needs no change.

**Verify:** `pytest tests/test_engine.py tests/test_pipeline_golden.py -q`; full suite.

---

## Task 6 — Notice an audio stall (P4) [careful] — DONE

**Files:** new `src/pylzr/audio/stall.py`, `src/pylzr/audio/__init__.py`; `src/pylzr/engine.py` (constants after
`:17`, signal after `:37`, `__init__` `:42-73`, `start`/`stop` `:77-84`, `set_sound_mode` `:118-130`,
`switch_device`/`refresh_devices` `:136-153`, new methods after `:201`); `src/pylzr/analysis/sound_mode.py` (new
`go_quiet` after `:84`, `update_mode` `:70`); `src/pylzr/analysis/analyzer.py:21-37` (`_reset` → `reset`);
`src/pylzr/midi/midi_output.py` (`__init__` `:57`, new `last_note`/`forget_last_note`, `close` `:95-103`,
`press_note` `:105-119`, `panic` `:121-153`); `src/pylzr/core/protocols.py:7`, `src/pylzr/core/output_switch.py:39-40`,
`src/pylzr/dmx/dmx_output.py:296` (`skip_if_last` keyword); `src/pylzr/gui/main_window.py` (one connection after
`:125`, `_on_control_mode_changed` `:283-284`); `tests/conftest.py` (autouse fixture); `tests/helpers.py`
(`FakeClock`, `watch_with`, `stall`); new `tests/test_stall.py`; new tests in `tests/test_sound_mode.py`,
`tests/test_analyzer.py`, `tests/test_midi_output.py`, `tests/test_output_switch.py`, `tests/test_engine.py`,
`tests/test_main_window.py`, `tests/test_main_window_dmx.py`, `tests/test_safety.py`; `README.md:288`.
Implementation plan: `docs/plans/task-6-audio-stall.md`.

**Change:** PortAudio's callback stamps a `StallWatch` before queueing each chunk. A 250 ms timer on the GUI thread
asks it whether audio has stopped: no chunk for `STALL_TIMEOUT_S = 2.0` while the engine is started (Q16). On a stall
(once): with sound mode on, `SoundMode.go_quiet()` sends the quiet cue (LOW 0 / HIGH 0, SPACE) unless the mode is
already quiet; the analyzer's partial window and the last averages are dropped; one WARNING in the console that says
what happened and what to do (`Audio: no sound from "<device>" for 2 s: the input has stopped (unplugged, or its
driver stopped). Check the audio interface and its cable, then click ↻ next to Device in Settings (⚙).`);
`audio_status_changed(False, 'No audio')` turns the Settings dot red. On the first chunk after it: one INFO
(`"<device>" is sending sound again.`), dot green with the device name. A check that comes over 2 s late (sleep, a
blocked GUI thread) restarts the wait instead. Starting capture, switching device and rescanning restart it too. Not
the emergency stop, and DMX output is untouched (Q15). No automatic reopen (Q17, for now).
SPACE stays consistent with Task 3's Q10–Q12 (ASSUMPTION(Q21)): sound mode's quiet cue already is SPACE, and the
stall uses that path; `MIDIOutput` now records the last Note ON, and neither sound mode's SPACE cue
(`press_note(…, skip_if_last=True)`) nor the emergency stop's SPACE (`panic`) goes out when SPACE is already the last
note sent. Checked and sent under the MIDI send lock. Switching Control Mode to MIDI forgets the last note when it
re-arms SPACE; opening a port starts with none. The keyboard's SPACE key never skips.

**Acceptance:**
- No chunk for 2 s with sound mode on: exactly one quiet cue (note 106), one WARNING, `audio_status_changed(False,
  'No audio')`, `modes_updated` with LOW 0 / HIGH 0. Already quiet: no cue. Sound mode off: no cue, still warned.
- Still no audio on later checks: nothing more is sent or logged.
- Audio back: one INFO, `audio_status_changed(True, <device>)`; the next full window sends its cue.
- The warning and the recovery line appear in the window's console at its default level (Info), the warning with
  its icon, and name the device, the cause and the ↻ button.
- Turning sound mode on during a stall sends the quiet cue, not the cue from before the stall.
- A busy GUI thread (chunks queued, not yet processed) is not a stall; a late check is not a stall.
- SPACE reaches SoundSwitch once for: a stall then an emergency stop (and a second stop right after); an emergency
  stop then a stall; two stalls with quiet audio between; sound mode toggled during a stall. Two stalls with a lit
  cue between send SPACE after each lit cue, never twice in a row. A skipped SPACE leaves the arm set (Q11).
  `panic()` and a skipping `press_note` on two threads at once send SPACE once (deterministic test).
- Task 3's SPACE tests pass unchanged (re-enabling MIDI or opening a port still gives the next stop its SPACE).
- DMX: during a stall in DMX mode the frames sent are unchanged (tester values still out, no blackout).
- Every other test runs with stalls off (autouse fixture); the golden pipeline test is unchanged.

**Verify:** `pytest tests/test_stall.py tests/test_sound_mode.py tests/test_analyzer.py tests/test_midi_output.py
tests/test_output_switch.py tests/test_engine.py tests/test_main_window.py tests/test_main_window_dmx.py
tests/test_safety.py -q`; the real-timer and two-thread tests 20× each; full suite ×3 (1428); `ruff check .`.
Manual (you): unplug the USB microphone with sound mode on, watch the in-app console, the Settings dot and
SoundSwitch; plug it back and press ↻; trigger an emergency stop during a stall and check a MIDI monitor shows one
SPACE.

---

## Task 7 — Start without an input device (P6) [careful] — DONE

**Files:** `src/pylzr/audio/audio_input.py:15-150` (`__init__`, new `_open_preferred` / `_device_label` /
`_set_no_input` / `is_open`, `_open`, `start`, `stop`, `switch_device`, `refresh_devices`, `get_input_devices`,
`close`); `src/pylzr/engine.py:247` (skip the stall check with no stream), docstring;
`src/pylzr/gui/main_window.py:116`, `:196-199`, `:250-266` (`_show_audio_device` and its callers), docstring;
`src/pylzr/gui/settings_panel.py:398-401` (`set_audio_status` reason tooltip), `:418-421` (`set_audio_devices` with
nothing open); `tests/fakes/pyaudio.py` (no default device when there are no inputs, `fail_init`); tests in
`tests/test_audio_input.py` (two existing tests change), `tests/test_engine.py`, `tests/test_settings_panel.py`,
`tests/test_main_window.py`, `tests/test_main_window_dmx.py`; `README.md`. Implementation plan:
`docs/plans/task-7-no-input-device.md`.

**Change:** `AudioInput.__init__` no longer raises when no input can be opened (no device, device busy, PortAudio
fails to start): it logs a WARNING with the reason, keeps `_stream = None`, `device_name = None`, `error = <reason>`.
`start()`/`stop()` record whether capture is wanted; `switch_device()` and `refresh_devices()` work from that state
and start the new stream if capture is wanted. The engine skips the stall check while no stream is open. The window
shows "No input device" (dot red, the reason as tooltip) and the device list with nothing selected; keyboard cues,
MIDI, DMX and the tester all work. No automatic retry (design Q20): ↻ opens a device plugged in later, and looks for
the saved device first. A saved device that can't be opened falls back to the default (ASSUMPTION(Q22)). Switch and
rescan start the new stream when capture is wanted, also after PortAudio ended the old one (today they reopen it
stopped).

**Acceptance:**
- With no input devices (fake), the window opens, the dot is red with "No input device", one WARNING names the
  reason, and a keyboard cue reaches MIDI.
- `fail_open = {0}` (the default is busy): same, with the error in the WARNING.
- A device added, then ↻: it opens and captures (`harness.feed` produces frames), dot green.
- Choosing a device from the no-input state opens and captures it.
- No stall warning while there's no stream; a stall is still detected once a stream is open.
- Closing the window from the no-input state releases PortAudio and the FFT thread.
- The saved `audio/device` isn't overwritten by a start with no device, and ↻ reopens it once it's plugged in.
- A busy saved device falls back to the default (Q22); a stream PortAudio ended is reopened capturing.

**Verify:** `pytest tests/test_audio_input.py tests/test_engine.py tests/test_settings_panel.py
tests/test_main_window.py tests/test_main_window_dmx.py -q`; full suite ×3 (1451); the regression table (plan §7);
`ruff check .`. Manual (you): start PyLZR with every input disabled in the OS sound settings; then enable one and ↻.

---

## After task 7
- **Hardware check (you)**, still open:
  1. Close PyLZR while the Gruolin is lit.
  2. Pull the node's cable, then plug it back.
  3. Note what the CR011R does without DMX (hold or dark), and record it in the README's DMX section.
- Then the D2 remainder:
  - component 11: Tasks 8 and 9 below;
  - component 12.

---

## Task 8 — The pattern cell on its own, one wheel guard, one combo helper (I5, I6, I9) [careful] — DONE

Component 11, part 1: a refactor with no new behaviour, so the Patterns tab starts from reusable pieces.
- Design: `docs/design/d2-patterns-tab.md` ("Part 1").
- In-depth plan: `docs/plans/task-8-pattern-cell.md`.

**Files:**
- New: `src/pylzr/gui/pattern_cell.py` (`PatternCell`, `RawPatternPicker`, `default_raw`).
- Changed:
  - `gui/attribute_tester.py`: from 789 to 522 lines;
  - `gui/widgets.py`: `scroll_safe`, `scroll_safe_combo`, `fill_combo`, `select_data`;
  - `gui/panel_style.py`: `attribute_label`, `choice_label`;
  - `gui/settings_panel.py`;
  - `gui/spectrum_widget.py`, `gui/style.py`.
- Tests: `tests/conftest.py`, `tests/shipped.py`; new `tests/test_pattern_cell.py`; sections in `test_widgets.py`,
  `test_attribute_tester.py`, `test_settings_panel.py`, `test_style.py`, `test_spectrum_widget.py`.

**Change:**
- **I5.** Move `_PatternCell` into `gui/pattern_cell.py`, with its untagged picker as its own widget,
  `RawPatternPicker`. Replace the three wheel-guard subclasses with one event filter, `widgets.scroll_safe()`.
- **I6.** One `fill_combo` / `select_data` pair in `widgets.py` replaces the tester's and the Settings panel's. The
  Settings status details become `ElidedLabel`s capped at `DETAIL_W` (120 px).
- **I9.** The pyqtgraph `antialias` option moves to `style.apply`.

**Acceptance:**
- The Attributes tab is pixel-identical before and after, in four states (plan §7).
- Every existing test of the tab passes unchanged, except the wheel test. That test called `wheelEvent` directly, which
  a filter doesn't see, so it now sends the event through `QApplication.sendEvent`, over a slider, a dropdown and an
  untagged value box.
- A wheel over an unfocused control is not taken; with focus, it is.
- Settings: a long audio device name ends in '…' within its column, and the full name is its tooltip. 'PyLZR-MIDI
  (virtual)' and 'via 10.201.6.50' stay whole beside it. Today's dropdown name cutting (32 characters) is unchanged.
- `style.apply` sets antialiasing, and building a `SpectrumWidget` changes no global option.

**Verify:** the targeted tests in plan §7.3; the full suite ×3 (1476); `ruff check .`; golden files unchanged;
the regression table (plan §7.6); the screenshots (plan §7.1–2). Manual (you): scroll over the Attributes tab's controls
without clicking them; look at Settings with a long audio device name.

---

## Task 9 — The Patterns tab (component 11, part 2) [careful] — DONE

- Design: `docs/design/d2-patterns-tab.md` ("Part 2"), with open questions Q23–Q27 (assumptions until you decide).
- In-depth plan: `docs/plans/task-9-patterns-tab.md`.

**Files:**
- New: `src/pylzr/gui/pattern_library.py` (`PatternLibraryTab`), `tests/test_pattern_library.py`.
- Changed: `gui/dmx_tester.py` (the third tab), `gui/main_window.py` (rig, save handlers), `gui/style.py` (a `list`
  role for the TAGGED list), `gui/__init__.py`.
- Tests: sections in `tests/test_dmx_tester.py` and `tests/test_main_window_attributes.py`.

**Change:** a **Patterns** tab in the tester window:
- **Fixture:** the patched fixtures that have a pattern library, and Power, starting OFF.
- **BROWSE:** the `RawPatternPicker` on layer A. Changes go out live, with layer B dark (Q23) and everything else at
  the fixture's defaults (Q24). A line says whether the pattern is tagged.
- **TAGS:** the form follows the browser (Q25):
  - name, with a "<category> <n>" suggestion;
  - category, plus "New category…";
  - a 1–5 row per scale (unrated when none is lit);
  - Save (add, or update in place) and Delete (asks first, Q26).
- **TAGGED:** the library in order; clicking a row browses to it.
- **Saving:** the tab emits `binding_edited` and `vocabulary_edited`. `MainWindow` saves through
  `FixtureLibrary.save_binding` and `FixtureLibrary.save_vocabulary` (your copy; the shipped file is never written),
  logs, and refreshes both tester tabs. A failed save logs an error, shows in the tab, and leaves the library as it was.

**Acceptance:**
- **Browsing:** sends exactly `rig.render_fixture(name, {'power': …}, {'a': values})`, and never a value outside the
  profile's pattern segments.
- **Saving:**
  - tagging adds an entry to your copy of the binding, at the end;
  - editing replaces it in place;
  - deleting removes it after the confirm.
- **Refused, nothing saved:**
  - a duplicate name (ignoring case);
  - the "no pattern" values;
  - an empty category (Save is disabled while "New category…" is open).
- **Kept when saving:** ratings on scales the form doesn't show, a category not in your list, and an untouched rating
  that isn't a whole level.
- **A refresh keeps unsaved edits** unless the tag at the current values changed.
- **New category:** adds to `vocabulary.json` and is selected.
- **After a save:** the Attributes tab offers By category and By name for the new tags.
- **After a failed save:** the library is unchanged and the form keeps its contents.
- **Closing the window:** resets the tab (Power off, nothing emitted).

**Verify:** `pytest tests/test_pattern_library.py tests/test_dmx_tester.py tests/test_main_window_attributes.py -q`;
the full suite ×3 (1526: the plan's 1525 and one more); `ruff check .`; golden files unchanged; the regression table (plan §8.5); a styled
screenshot for review.

**Hardware check (you):**
1. Tag three Gruolin patterns in two categories, with ratings.
2. Restart PyLZR: they're listed.
3. In the Attributes tab, By category and By name show them on the laser.
4. The shipped binding file is unchanged.

---

## Task 10 — Docs and v0.6.0 (component 12), and P13 [careful] — DONE

**Plan:** `docs/plans/task-10-docs-v060.md`. Q28 (how much of the README's "Creator's Commentary" to change) is open;
built as its assumption: factual corrections only.

**Change:**
- **README:** version 0.6.0; a Features bullet; Project Structure (`fixtures/`, `docs/`, `ROADMAP.md`); the tester's
  three tabs; a new **Fixtures and patterns** section (patch, Attributes tab, Patterns tab, your fixtures folder);
  Saved Settings mentions the fixtures folder; the Creator's Commentary corrected (Q28) and pointing at `ROADMAP.md`.
- **`docs/fixtures.md` (new):** the format reference for profiles, bindings (keys, mapping specs, safety rules,
  layers), the patterns block, `vocabulary.json` and `patch.json`, with three complete examples.
- **Version 0.6.0** in `pyproject.toml`, README and `uv.lock`.
- **P13:** all five items are still used only by tests, so they go: `PatternChannel.allows`, `Renderer.defaults`,
  `FixtureLibrary.source`, `AttributeSet.validate_state`, `Tone.NOTICE`. Their tests check the same facts another way.
- **ROADMAP:** D2 and D2.5 move to Done as v0.6.0; the open hardware checks are listed there.

**Acceptance:**
- No behaviour change: golden files unchanged.
- The removed names appear nowhere in `src/` or `tests/`.
- New `tests/test_docs.py`: the version is the same in all three files; the three examples in `docs/fixtures.md` load
  (the binding resolves against the shipped profile); every JSON block parses; every core attribute is documented;
  relative links in README and `docs/fixtures.md` point at files that exist.

**Verify:** `pytest -q` ×3 (1533: 1526 − 1 + 8); `ruff check .`; `uv lock --check --offline`; the regression table
(plan §8.4).

---

## Task 11 — CI fixes: Python 3.11 and fresh Windows checkouts [mechanical] — DONE

**Plan:** `docs/plans/task-11-ci-fixes.md`. CI fails 5 of the 9 `test` jobs on the PR; `main` passes all of them.

**Change:**
- **`fixtures/renderer.py`:** `Render.patterns` defaults through `field(default_factory=lambda: MappingProxyType({}))`.
  Python 3.11's dataclasses reject a `MappingProxyType` default as mutable (it only became hashable in 3.12), so
  `pylzr.fixtures` can't be imported on 3.11: 36 collection errors on every OS.
- **`.gitattributes`:** `*.json text eol=lf`. With `core.autocrlf`, a fresh Windows checkout gives the Gruolin binding
  CRLF, and `test_the_file_is_in_canonical_form` compares it byte for byte with what PyLZR writes (LF).
- **`tests/test_portability.py` (new):** dataclass defaults are plain (a constant, a tuple, a name or `field(…)`), and
  every tracked JSON file is `eol=lf`, so both show up in the local run, not only on CI.

**Acceptance:**
- A fresh clone passes on Python 3.11 and 3.12, on Windows.
- Both new tests fail when their fix is undone.
- No behaviour change: golden files unchanged.

**Verify:** `pytest -q` ×3 (1535: 1533 + 2); `ruff check .`; fresh-clone runs on 3.12 and 3.11 in the scratchpad;
the regression table (plan §8.4). After the push: every CI job on the PR passes.

---

## After task 11
- Merging the branch as v0.6.0 once CI is green (your call; tag it then if you want one).
- Then the D3 prep refactors, in the order in `ROADMAP.md`.

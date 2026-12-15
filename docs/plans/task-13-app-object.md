# Task 13: a non-GUI app object (D3 prep 2, audit I3, with I10 and P11): implementation plan

Branch `hayden/scenes-prep-refactors`, after Task 12 (`fb86399`). Baseline: `pytest -q` gives **1596 passed**.

- Task text: `PLAN.md`, Task 13.
- Design: `docs/design/app-object.md` (updated in this planning step, see section 9).
- Audit: `docs/AUDIT.md` I3, I10, P11.

This is a refactor with no behaviour change. One object, `App` in `src/pylzr/app.py`, owns every subsystem and the
wiring between them:
- the settings store and the fixture library;
- MIDI, node discovery and DMX, and the cue switch;
- the audio engine and the keyboard mapper;
- the emergency stop and its SPACE arm.

`MainWindow` becomes a view: it builds panels, sends what the user does to `App` methods, and shows what `App`
reports through its signals. That gives D3 an owner for the scene player that isn't a widget, and lets tests run the
app with no window.

Two small fixes fold in:
- **I10:** one `library.rig()` per fixtures refresh, not two.
- **P11:** discovery's 50 ms read timer runs only while a search runs or DMX mode watches its node.

The guards:
- `tests/test_pipeline_golden.py`;
- every window test (`test_main_window*.py`, `test_safety.py`, the window tests in `test_settings_store.py`). Only
  their paths to subsystems change (`w.engine` → `w.app.engine`).

---

## 1. What's there today (checked in this planning step)

| What | Where | Today |
|---|---|---|
| Subsystems | `gui/main_window.py:66-96` | The window builds, in order: the log panel and its handler, so startup messages show in it; `SettingsStore`, `FixtureLibrary`; the SPACE arm; `MIDIOutput` (saved port opened); `NodeDiscovery`, `DMXOutput` (saved node), `OutputSwitch`; the `EmergencyStop` registrations; `AudioEngine` (saved device), `KeyboardMapper` |
| Startup display | `:121-124` | `_show_audio_device`, `_refresh_midi_ports` (retries the default port), `set_dmx_status`, `_show_fixtures` (logs each fixture file problem once per run) |
| Restore, then save | `:161-166`, `_apply_settings` `:177-188`, `_save_changes` `:190-199` | Saved values are set through the panels' setters, which emit like user input, so the handlers apply them. The save lambdas are connected *after*, so a start writes nothing. Panel setters emit only on a change, except `set_cutoffs` and `dmx.set_node`, which always emit |
| Handlers | `:201-453` | Control mode (`:296-310`), node, find, nodes found, audio device, rescan, MIDI port, reset, patch/binding/vocabulary saves, sound mode, the emergency stop's MIDI half and the SPACE arm (`:428-453`) |
| Close | `closeEvent` `:474-488` | `dmx_out.stop()` → close tester → `store.flush()` → `engine.shutdown()` → `discovery.close()` → `midi_out.close()` → `dmx_out.close()` → unregister the stops → remove the log handler |
| I10 | `_show_fixtures` `:341-356` | `library.rig()` twice when the tester exists (`:346`, `:350`), once more in `_open_dmx_tester` (`:413`) |
| P11 | `dmx/discovery.py:136` | `_open_listener` starts the 50 ms `_drain_timer` on the first poll; nothing stops it except `close()` |
| Entry | `__main__.py:24-35` | `QApplication` → `style.apply` → `MainWindow(safety=safety)` → `show()` |
| Tests reaching in | all window tests | `w.engine` 51, `w.dmx_out` 34, `w.safety` 23, `w.store` 14, `w.midi_out` 10, `w.output` 8, `w.library` 5, `w.discovery` 5: about 150 uses. `test_safety.py:454-467` swaps the window's class to pause inside the SPACE arm. `test_safety.py:602-644` stubs `MainWindow(safety=)` in `main()`. `conftest.py:89-92` patches `main_window.DMXOutput` / `NodeDiscovery`; `:113-129` `make_window(**kwargs)` → `MainWindow(**kwargs)`. `helpers.WindowHarness` reads `window.engine` |
| Startup messages in the console | `test_main_window.py:288-309`, `test_main_window_fixtures.py:150-163` | The no-input warning and fixture file problems must be in the window's console exactly once |

What the design note misses:
1. **Startup messages.** The design builds `App` before the window, so everything logged while it's built would miss
   the console:
   - `MIDI: opened …`;
   - the no-input warning (`AudioInput`, Task 7);
   - the busy-port warning.

   Fix: `App.__init__` records what it logs (`App.startup_log`). The window replays those records into its console
   before it attaches its own handler. Everything later (`start()` on) reaches the console live.
2. **Restoring without saving.** If `App.start()` used the same setters as user input, every saved key would be
   written back at startup. Fix:
   - commands (user input) apply and save;
   - `start()` and `reset_settings()` apply through private `_apply_…` methods that don't save;
   - `start()` then emits one `settings_applied(dict)`;
   - the window shows those values with its panels' signals blocked, so nothing comes back to `App`.
3. **The DMX tester closes after the blackout,** not before it. It is GUI-owned, so the window closes it on
   `control_mode_changed` and after `App.shutdown()`. To keep the wire identical, `App` clears the test values
   itself before stopping DMX, which is what the tester's `closed` signal did before. The frames sent are the same:
   blackouts ignore overrides, and nothing is sent after them.
4. **Display-only settings.** `display/smoothing` and `app/log_level` only change what the window shows. They stay
   with the window, which saves them through `app.store` (ASSUMPTION(Q35)).
5. **The audio status needs a reason** (Task 7's tooltip). So `audio_status_changed` is `(bool, str, str)`, and the
   device list is `(list, object)`, since the current device may be `None`.

---

## 2. Changes by file

### 2.1 `src/pylzr/app.py` (new, about 400 lines)

```python
class App(QObject):
    """Everything PyLZR does that isn't a widget (docs/design/app-object.md).
    Build it, connect a view (or nothing), then start(); shutdown() when done.
    Constructing opens the saved devices but sends nothing; start() restores
    the saved settings and starts audio."""

    audio_status_changed  = pyqtSignal(bool, str, str)   # ok, detail (device name / 'No audio' / …), reason (tooltip)
    audio_devices_changed = pyqtSignal(list, object)     # [(index, name)], current index or None
    midi_ports_changed    = pyqtSignal(list, object)     # labels, current label or None
    midi_status_changed   = pyqtSignal(bool, str)        # connected, port name
    control_mode_changed  = pyqtSignal(str)
    sound_mode_changed    = pyqtSignal(bool)
    fixtures_changed      = pyqtSignal()                 # library reloaded or a file saved: re-read types/patch/problems
    settings_applied      = pyqtSignal(dict)             # start()/reset: the saved values now in force (APP_KEYS)
    nodes_found           = pyqtSignal(list)             # [NodeChoice] when a search ends

    store: SettingsStore; library: FixtureLibrary; midi_out: MIDIOutput; discovery: NodeDiscovery
    dmx_out: DMXOutput; output: OutputSwitch; engine: AudioEngine; key_map: KeyboardMapper; safety: EmergencyStop
    startup_log: tuple[logging.LogRecord, ...]            # what __init__ logged, for a console made later
```

**`__init__(self, store=None, safety=None)`** keeps today's order (`main_window.py:69-95`), inside a `_StartupLog`
recorder. The recorder is a `logging.Handler` on the `pylzr` logger, removed in a `finally`.

**APP_KEYS** are the saved keys `App` owns: `cutoffs/low`, `cutoffs/high`, `analysis/count_rate`, `audio/gain`,
`analysis/fft_window`, `app/control_mode`, `dmx/node_ip`, `dmx/port_address`. `audio/device` and `midi/port` are
saved by their commands and opened at construction, as today.

**Lifecycle**
- `start()`:
  1. `refresh_midi_ports()` (retries the default port, as `_refresh_midi_ports` did at window init);
  2. `_announce_audio()`;
  3. `_fixtures_changed()` (logs file problems not logged before, emits `fixtures_changed`);
  4. the `_apply_…` of every APP_KEY from `store.get` (cutoffs sorted and clamped as `ControlPanel.set_cutoffs`
     does);
  5. `settings_applied.emit({key: value})`;
  6. `engine.start()`.

  A second call does nothing.
- `shutdown()`: the safety-phase order, idempotent.
  1. `dmx_out.stop()`, then `dmx_out.clear_test_values()`;
  2. `store.flush()`;
  3. `engine.shutdown()`;
  4. `discovery.close()`;
  5. `midi_out.close()`;
  6. `dmx_out.close()`;
  7. unregister `'dmx'` and `'midi'`.

**Commands** (each applies, saves what it applied, and reports)

| Method | Replaces | Notes |
|---|---|---|
| `set_control_mode(mode)` | `_on_control_mode_changed` | No-op if unchanged (as the combo's no-emit). To MIDI: re-arm SPACE and forget the last note before `select()`, then clear the test values, `dmx_out.stop()`. To DMX: `dmx_out.start()`. `discovery.set_watching(mode == 'DMX')` (P11). Logs `Control mode: …`, saves, emits `control_mode_changed` |
| `set_node(ip, port_address) -> bool` | `_on_dmx_node_changed` | unchanged values: True, nothing done; `configure` fails: False, not saved |
| `find_nodes() -> bool` | `_find_dmx_nodes` | logs `looking for…`; the reply handler (`_on_search_finished`) logs each find (or the warning) and emits `nodes_found` |
| `switch_audio_device(index) -> bool` | `_on_audio_device_changed` | success: saves `audio/device`, `_announce_audio()`; failure: `audio_status_changed(False, 'Switch failed', '')` |
| `rescan_audio_devices() -> bool` | `_rescan_audio_devices` | failure: `(False, 'Rescan failed', reason)` and the device list with `None` |
| `open_midi_port(label) -> bool` | `_on_midi_port_changed` | through `_open_midi_port` (re-arms SPACE); saves on success; `refresh_midi_ports()` |
| `refresh_midi_ports()` | `_refresh_midi_ports` | emits `midi_ports_changed` and `midi_status_changed` |
| `toggle_sound_mode() -> bool` | `_toggle_sound_mode` | emits `sound_mode_changed` |
| `key_pressed(qt_key)` | `key_map.handle_key` | |
| `set_cutoff(band, mode, value)` | engine + save lambda | keeps `_cutoffs[band]` (the panel's list, as emitted) and saves the whole band |
| `set_count_rate(frames)`, `set_gain(gain)`, `set_fft_window(name)` | engine + save lambdas | `set_fft_window` logs only on a change (as the combo emitted only on one) |
| `set_test_values(start, values)`, `clear_test_values()` | tester → `dmx_out` | |
| `reset_settings()` | `_reset_settings` | `_apply_…` defaults, `settings_applied`, `switch_device(None)` + `_announce_audio()`, the default MIDI port if different, `refresh_midi_ports()`, `store.clear()`, log |
| `reload_fixtures()` | `_toggle_settings`'s `library.reload()` | `_fixtures_changed()` |
| `save_patch(patch)` | `_on_patch_edited` | logs a failure; `_fixtures_changed()` either way |
| `save_binding(binding, change) -> str \| None` | `_on_binding_edited` | the reason on failure (logged), else None; `_fixtures_changed()` on success |
| `save_vocabulary(vocabulary, category) -> str \| None` | `_on_vocabulary_edited` | same |

**Emergency stop:** `_midi_emergency_stop`, `_rearm_space`, `_open_midi_port`, `_space_lock` and `_space_armed` move
here word for word (`main_window.py:428-453`). They are registered in `__init__` as today. The engine's
`audio_status_changed(ok, detail)` is forwarded as `(ok, detail, '')`.

### 2.2 `src/pylzr/gui/main_window.py` (488 → about 330 lines)

- `__init__(self, app: App)`:
  1. the log panel; replay `app.startup_log` into `log_panel.log_handler.handle(record)`; then attach the handler;
  2. the panels;
  3. connect the panels → `app` commands, `app` signals → the window's setters, and `app.engine` /
     `app.dmx_out.status_changed` → the displays, as today;
  4. the display keys (`display/smoothing`, `app/log_level`) restored through their panel setters and saved through
     `app.store` (as today);
  5. `settings_panel.set_dmx_status()`.

  No subsystem is built here, and it doesn't call `start()`.
- `_show_settings(values)` (`settings_applied`) sets the controls, `settings_panel` and `settings_panel.dmx` under
  `QSignalBlocker`s.
- `_on_control_mode_changed(mode)` (the app signal): select the mode quietly, close the tester when leaving DMX,
  `set_tester_enabled`.
- `_show_fixtures()` (`fixtures_changed`) builds one `rig = app.library.rig()` for both the list and the tester (I10).
  It no longer logs.
- `_toggle_settings`: on opening, `app.refresh_midi_ports()` and `app.reload_fixtures()`, then as today.
- The tester: the window still owns `DMXTesterWindow`.
  - `channels_changed` → `app.set_test_values`, `closed` → `app.clear_test_values`;
  - the binding/vocabulary edits → `app.save_…`, showing the returned reason in the tab;
  - opening builds one rig.
- `keyPressEvent`: Shift → `app.toggle_sound_mode()`, otherwise `app.key_pressed(key)`; the status label as today.
- `closeEvent`: `app.shutdown()`, `_close_dmx_tester()`, remove the log handler.
- The docstring describes the view. The subsystem aliases exist only between steps 1 and 6 of section 5.

### 2.3 `src/pylzr/dmx/discovery.py` (P11)

- A new `set_watching(on: bool)`: the DMX output is (or isn't) asking its node, so its replies must be read.
- A new `_update_drain()`: the timer runs iff the listener is open, the object isn't closed, and it is searching or
  watching. It is called from `_open_listener`, `search`, `_finish_search` and `set_watching`.
- The docstring for `ping`: its reply arrives through `reply_received` while watching or searching.

### 2.4 `src/pylzr/__main__.py`

```python
qapp = QApplication(sys.argv)
from .app import App
from .gui import MainWindow, style
style.apply(qapp)
app = App(safety=safety)
window = MainWindow(app)
app.start()                              # after the window listens (design: start() must follow the view)
window.show()
sys.exit(qapp.exec_())
```

### 2.5 Tests (section 6) and docs (section 8)

---

## 3. New and changed names

| Name | Kind |
|---|---|
| `pylzr.app.App`, `APP_KEYS` | new |
| `MainWindow(app)` | signature changed (was `MainWindow(safety=None)`) |
| `NodeDiscovery.set_watching` | new |
| `MainWindow._apply_settings`, `_save_changes`, `_reset_settings` (now the display keys only), `_on_audio_device_changed`, `_rescan_audio_devices`, `_on_midi_port_changed`, `_on_dmx_node_changed`, `_find_dmx_nodes`, `_on_patch_edited`, `_midi_emergency_stop`, `_rearm_space`, `_open_midi_port`, `_open_saved_midi_port`, `_logged_fixture_problems` | moved to `App` or removed |

---

## 4. Edge cases

- **A saved DMX control mode.** `start()` → `_apply_control_mode('DMX')` starts DMX and emits
  `control_mode_changed`. The window enables the tester button, and `settings_applied` selects DMX quietly. The log
  line `Control mode: DMX` is as before.
- **A saved MIDI mode** (the default) changes nothing and logs nothing, as before: the combo didn't emit then.
- **Hand-edited unordered cutoffs** (`test_hand_edited_cutoffs_are_put_in_order`) are sorted and clamped in
  `_apply_cutoffs`, so the engine gets the same values as before.
- **A user's cutoff drag.**
  - `ControlPanel` clamps and emits `(band, mode, val)`. `App` updates its band list and saves it.
  - There's no echo back to the panel: `settings_applied` comes only from `start` and `reset`.
- **Reset.** The window first resets its display keys through the panels (they save), then calls
  `app.reset_settings()`, which clears the store last. The end state is the same as `test_reset_to_defaults` checks.
- **The emergency stop while closing.**
  - The stops stay registered until the end of `shutdown()`, as today.
  - A stop after `shutdown()` does nothing (`test_closing_the_window_unregisters_its_stops`).
- **Two `shutdown()` calls** (the window, then atexit through the safety stop): the second returns at once. A
  `shutdown()` without `start()` still closes everything.
- **`start()` not called:**
  - no timers run;
  - DMX is off, so nothing is sent;
  - the saved MIDI port is open, but nothing is sent on it.
- **P11.**
  - A ping while not watching and not searching: the reply waits in the socket until the next search or DMX mode.
    Only `DMXOutput` pings, and only while started, which happens only in DMX mode.
  - After an emergency stop in DMX mode, watching stays on until Control Mode changes. The output is stopped, so it
    doesn't ping, and the drain finds nothing.
- **The startup log** records only what `__init__` logs. `start()` runs after the window attaches its handler, so
  nothing is logged twice. The terminal console sees everything live, as before.
- **`App` lifetime.** It has no Qt parent; Python owns it. `WindowHarness.close()` also calls
  `window.app.deleteLater()`, after `shutdown()` has stopped the FFT thread. Its children (engine, DMX, discovery)
  go with it.

---

## 5. Order of work (the suite green after each step)

1. **`App` with the objects** (design step 1).
   - `app.py`: the construction, the startup log, the SPACE arm and the stops.
   - `MainWindow(app)` with aliases (`self.engine = app.engine`, …).
   - `conftest.make_window(**kw)`: `App(**kw)` → `MainWindow(app)`. `start()` is still called from the window's
     `__init__` for this step.
   - `conftest._no_real_network` patches `pylzr.app`.
   - `helpers.WindowHarness`, `__main__`.
   - `test_safety.py`: the class swap and the `main()` stub.
2. **Commands and signals** (design step 2). The window handlers call `App` methods; I10.
3. **`start()`** (design step 3). The window shows `settings_applied`. `make_window` and `__main__` call
   `app.start()` after the window.
4. **`shutdown()`** (design step 4). `closeEvent` calls it.
5. **P11** in `discovery.py` and `set_control_mode`. Update `test_ping_replies_are_passed_on_without_a_search`
   (6.2).
6. **Headless tests and no aliases** (design steps 5 and 6).
   - `tests/test_app.py`.
   - The aliases are dropped. Every `<window>.<subsystem>` in the tests becomes `<window>.app.<subsystem>`: a
     scripted replace over the nine names, then a `git grep` that finds none left.
   - Then the docs.

---

## 6. Tests (+25: 1596 → 1621)

### 6.1 `tests/test_app.py` (new, 20)

It has a fixture `make_app(**kw)`, which builds an `App` and shuts it down and deletes it afterwards. There is no
window and no `QWidget` in the file.

| # | Test | Checks |
|---|---|---|
| 1 | `test_nothing_runs_before_start` | after `App()`: the engine's timers stopped, DMX off, `fake_udp.sent == []`, no MIDI sent |
| 2 | `test_runs_without_a_window` | `start()`; `key_pressed(Qt.Key_Q)` → Note ON 73; `toggle_sound_mode()` → True and `sound_mode_changed(True)` |
| 3 | `test_start_applies_the_saved_settings` | stored gain 2.0, count rate 30, fft `hann`, low cutoffs `[500, 100, 300]`, mode DMX → engine gain, `analyzer.count_rate`, sound mode thresholds `[100, 300, 500]`, `dmx_out.active`, `output.active == 'DMX'` |
| 4 | `test_start_writes_nothing` | after `start()` with saved values: `store.pending` is False and the file's text is unchanged; with the default FFT window, no `FFT window` line is logged |
| 5 | `test_start_announces_what_it_applied` | `settings_applied` once, with exactly APP_KEYS; the MIDI ports, audio status and `fixtures_changed` each emitted |
| 6 | `test_startup_log_keeps_what_construction_logged` | no input devices → a WARNING with `Audio: no input device` in `startup_log`; the recorder is no longer on the logger |
| 7 | `test_set_control_mode_switches_saves_and_announces` | DMX: output active, saved, one signal, logged; DMX again: nothing emitted or logged |
| 8 | `test_leaving_dmx_clears_the_test_values_then_blacks_out` | test values set; MIDI → no overrides, last 3 frames dark, discovery not watching |
| 9 | `test_set_node_configures_and_saves` | new node: `dmx_out.node_ip`, saved; the same node again: True, no write |
| 10 | `test_an_invalid_node_is_refused_and_not_saved` | `set_node('300.1.1.1', …)` → False, store unchanged |
| 11 | `test_a_cutoff_change_saves_the_whole_band` | `set_cutoff('low', 1, 250)` → store `cutoffs/low == [100, 250, 500]`, sound mode threshold changed |
| 12 | `test_save_patch_saves_and_announces` | the patch on disk, `fixtures_changed` once |
| 13 | `test_a_failed_save_is_logged_and_still_announced` | `library.save_patch` raises `OSError` → ERROR logged, `fixtures_changed`; `save_binding` failure returns the reason |
| 14 | `test_fixture_problems_are_logged_once` | a broken `patch.json`: one WARNING at `start()`, none after two `reload_fixtures()` |
| 15 | `test_reset_settings_applies_defaults_and_clears_the_store` | changed values → defaults in the engine, `settings_applied(defaults)`, every key back to its default |
| 16 | `test_shutdown_in_midi_mode_sends_no_dmx` | `fake_udp.sent == []`, the engine shut down, MIDI closed |
| 17 | `test_shutdown_in_dmx_mode_blacks_out_before_anything_that_can_block` | ≥ 3 dark frames already sent when `store.flush` and `engine.shutdown` run (recorded through monkeypatches); the socket closed last |
| 18 | `test_shutdown_twice_does_nothing_more_and_unregisters_the_stops` | the second call sends nothing; `safety._stops == {}`; `safety.trigger()` sends nothing |
| 19 | `test_find_nodes_reports_what_answered` | `find_nodes()` True; a fake reply; `_finish_search` → `nodes_found([choice])` and a `DMX: found …` INFO |
| 20 | `test_dmx_mode_watches_for_answers_and_midi_mode_does_not` | DMX: drain timer running after a search ends; MIDI after a search: not running |

### 6.2 `tests/test_discovery.py` (+3, one changed)

- `test_ping_replies_are_passed_on_without_a_search` now calls `set_watching(True)` first.
- New:
  - `test_the_drain_runs_only_while_searching`: off before, on during a search, off after `_finish_search`;
  - `test_watching_keeps_the_drain_running_after_a_search`;
  - `test_stopping_watching_stops_the_drain_unless_a_search_runs`.

### 6.3 Window tests (+2)

- `tests/test_main_window_fixtures.py`: `test_each_fixtures_refresh_builds_one_rig` (I10). With the tester open,
  count the `library.rig` calls across one `fixtures_changed` → 1.
- `tests/test_settings_store.py`: `test_a_restart_with_saved_settings_writes_nothing`. With every APP_KEY saved
  (changed from the default), a new window plus `start()` leaves `store.pending` False and the file unchanged: the
  panels showed the values without sending them back.

### 6.4 Changed, no new ids

- Every window test: `<window>.<subsystem>` → `<window>.app.<subsystem>` (step 6).
- `test_safety.py`:
  - `test_two_stops_at_once_send_space_once` swaps `type(w.app)`, not the window's class;
  - `test_main_installs_the_hook_and_atexit_before_any_qt_object` stubs `App(safety=)`, `MainWindow(app)` and
    `start()`. Events: `console, hook, atexit, qapp, App, window, start`. `App` gets the hook's stop.
- `conftest.py`, `helpers.py` as in step 1.
- `test_architecture.py`: `'app'` joins `OTHER_LAYERS`, so `fixtures` can't import it.

### 6.5 Must pass unchanged in substance

- `test_pipeline_golden.py`.
- Every Task 3/6/7 safety, stall and no-input test.
- `test_settings_store.py`'s window tests:
  - restore after a restart;
  - cutoffs put in order;
  - reset;
  - close right after a change: the flush comes after the blackout and before the engine shutdown;
  - the failed switch isn't saved.
- The two console tests named in section 1, with exactly one copy of each startup message.

---

## 7. Verification

1. **Targeted:** `pytest tests/test_app.py tests/test_discovery.py tests/test_main_window*.py tests/test_safety.py
   tests/test_settings_store.py tests/test_pipeline_golden.py -q`.
2. **Full suite three runs in a row:** `pytest -q` → **1621 passed** each time. `ruff check .` clean. `tests/golden/`
   unchanged.
3. **No aliases left:**
   `git grep -nE "(w|window|harness\.window|h\.window)\.(engine|dmx_out|midi_out|output|store|library|discovery|safety|key_map)\b" tests`
   finds nothing, and `main_window.py` builds no subsystem.
4. **Regression table** (`scratchpad/regress13.py`: break, run the named tests, restore byte for byte):

| Break | Must fail |
|---|---|
| `shutdown()` flushes the store before `dmx_out.stop()` | 6.1 #17, `test_closing_right_after_a_change_writes_it_after_the_blackout` |
| `shutdown()` without its "done" flag | 6.1 #18 (it checks that a second call reaches no subsystem: each one's close is idempotent, so nothing extra is sent) |
| `App.__init__` doesn't register the `'midi'` stop | `test_midi_mode_stop_sends_all_notes_off_then_space_and_keeps_running` |
| `start()` saves what it applies (commands instead of `_apply_…`) | 6.1 #4 |
| The window shows `settings_applied` without blocking signals | 6.3 `test_a_restart_with_saved_settings_writes_nothing` |
| `startup_log` not replayed | `test_window_opens_with_no_input_devices` (fixture problems are logged in `start()`, after the window's handler is attached, so the broken-patch test can't catch this) |
| The startup recorder left attached | 6.1 #6 |
| `set_control_mode` re-arms SPACE after `select()` | `test_a_stop_during_the_switch_to_midi_sends_space` |
| `set_control_mode` not idempotent (re-runs on the same mode) | 6.1 #7 |
| `_show_fixtures` builds two rigs | 6.3 |
| P11: `_finish_search` doesn't stop the drain | 6.2, 6.1 #20 |
| P11: `set_control_mode` never watches | `test_node_that_answers_turns_the_indicator_green`, 6.1 #20 |
| `set_fft_window` logs when unchanged | 6.1 #4 |

5. **Manual (you, optional):**
   - start PyLZR with saved DMX mode and a changed gain: both are shown and in force, and `PyLZR.ini` isn't rewritten
     at startup (mtime);
   - close while lit: dark;
   - unplug the microphone, then start: the warning is in the console once.

---

## 8. Docs (with the build)

- `docs/design/app-object.md`: the interfaces as built (the signals above, `startup_log`, `settings_applied`,
  `save_binding`/`save_vocabulary`, `set_watching`) and the migration marked as built.
- `docs/AUDIT.md`: I3, I10 and P11 done.
- `PLAN.md` Task 13 DONE, with the count; `ROADMAP.md` (D3 prep 2 done; P11 in "Folded into other work" done);
  `HANDOFF.md`.
- README: no change (no behaviour change). The "Project Structure" list gains `app.py` if it lists modules (to check
  while building).

---

## 9. Decisions and open questions

The design's Q1–Q4 continue the global numbering (Q31 was Task 12):

| Q | Question | Built as | Alternative |
|---|---|---|---|
| Q32 (design Q1) | Name: `App`, `Session` or `Controller`? | `App` (`pylzr/app.py`); in code next to `QApplication` the Qt one is called `qapp` | `Session` |
| Q33 (design Q2) | The DMX tester's `set_rig`: through `fixtures_changed`, or a direct call? | Through the signal: the window's `fixtures_changed` slot builds one rig and gives it to the list and the tester (I10). The tester stays GUI-owned | `App` hands the rig to the tester directly |
| Q34 (design Q3) | A headless `pylzr --no-gui` entry in D3? | Not built: only the testability. `App` has no console status output of its own | an entry point and a status line now |
| Q35 (design Q4) | `display/smoothing` (and `app/log_level`) with the window, or every key in `App`? | With the window: both only change what the window shows. Saved through `app.store` | every key in `App` |

Other decisions (no question):
- **The startup log** (section 1, item 1) is a design-doc fix.
- **`settings_applied` instead of echoing every command** (section 1, item 2). User input is already shown by the
  widget that made it, so only `start` and `reset` announce values.
- **The window tests aren't moved into `test_app.py`.** Design step 5 says to move the widget-free cases. But those
  cases drive the app through the panels, and that is the wiring the window still owns. So they stay, and
  `test_app.py` adds the headless versions of the commands (20 tests). This is a design-doc fix.
- **P11 is owned by `App`,** not `DMXOutput`. `App` decides when the output watches (Control Mode), and `DMXOutput`'s
  duck-typed discovery (`ping`, `reply_received`) stays as it is, so its stub-based tests are unchanged.
- **The tester closes after the blackout;** `App` clears the test values first (section 1, item 3). The wire is the
  same.

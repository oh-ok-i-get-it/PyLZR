# Design: a non-GUI app object (D3 prep 2)

PLAN Task 13; in-depth plan `docs/plans/task-13-app-object.md`. **Built in Task 13** (`src/pylzr/app.py`); see
"As built" under Migration. Updated 15 Dec 2026 while planning it. The changes:
- the signals' exact shapes (the audio status carries Task 7's reason);
- `startup_log`, so messages logged while `App` is built still reach the window's console;
- `settings_applied`, so a start restores without writing;
- P11's `NodeDiscovery.set_watching`.

Open questions continue the global numbering (Q32 on).

## Scope
One object owns the subsystems and their wiring: settings store, fixture library, MIDI output, node discovery, DMX
output, the cue switch, the audio engine, the keyboard mapper, the emergency stop. `MainWindow` becomes a view: it
builds panels, connects them to the app's signals and methods, and owns nothing that runs without a window. Out of
scope: a command-line interface (enabled, not built), moving anything onto another thread, changing any behaviour.

## Interfaces
```python
# src/pylzr/app.py
class App(QObject):
    """Everything PyLZR does that isn't a widget. Constructed once, before any window."""
    # Signals the GUI (or a CLI) listens to
    audio_status_changed   = pyqtSignal(bool, str, str) # ok, detail (device name or error), reason (tooltip)
    audio_devices_changed  = pyqtSignal(list, object)   # [(index, name)], current index or None (no input open)
    midi_ports_changed     = pyqtSignal(list, object)   # labels, current label or None
    midi_status_changed    = pyqtSignal(bool, str)
    control_mode_changed   = pyqtSignal(str)
    fixtures_changed       = pyqtSignal()               # library reloaded or a file saved: ask for types/patch/problems
    sound_mode_changed     = pyqtSignal(bool)
    settings_applied       = pyqtSignal(dict)           # start()/reset_settings(): the saved values now in force
    nodes_found            = pyqtSignal(list)           # [NodeChoice] when a search ends
    startup_log: tuple[logging.LogRecord, ...]          # what __init__ logged, for a console attached afterwards
    # Pass-through objects the GUI reads from (no setters on them from the GUI side)
    store: SettingsStore; library: FixtureLibrary; engine: AudioEngine; dmx_out: DMXOutput
    midi_out: MIDIOutput; discovery: NodeDiscovery; output: OutputSwitch; safety: EmergencyStop

    def __init__(self, store: SettingsStore | None = None, safety: EmergencyStop | None = None)
    def start(self) -> None                 # restore saved settings (without saving them), announce them, start the engine
    def shutdown(self) -> None              # the safety-phase order: dmx stop → tester-independent closes → dmx close

    # Commands (what today's MainWindow handlers do minus the widget updates)
    def set_control_mode(self, mode: str) -> None
    def set_node(self, ip: str, port_address: list[int]) -> bool
    def find_nodes(self) -> bool
    def switch_audio_device(self, index: int | None) -> bool
    def rescan_audio_devices(self) -> bool
    def open_midi_port(self, label: str | None) -> bool
    def toggle_sound_mode(self) -> bool
    def set_cutoff(self, band: str, mode: int, value: int) -> None
    def set_count_rate(self, frames: int) -> None
    def set_gain(self, gain: float) -> None
    def set_fft_window(self, name: str) -> None
    def reset_settings(self) -> None
    def reload_fixtures(self) -> None
    def save_patch(self, patch: Patch) -> None
    def save_binding(self, binding: Binding, change: str) -> str | None       # the reason on failure (logged), else None
    def save_vocabulary(self, vocabulary: Vocabulary, category: str) -> str | None
    def refresh_midi_ports(self) -> None
    def key_pressed(self, qt_key: int) -> None
    def set_test_values(self, start: int, values: Sequence[int]) -> None
    def clear_test_values(self) -> None

# src/pylzr/gui/main_window.py
class MainWindow(QWidget):
    def __init__(self, app: App)            # builds panels, connects panel signals → app methods, app signals → setters

# src/pylzr/dmx/discovery.py  (audit P11)
class NodeDiscovery:
    def set_watching(self, on: bool) -> None   # App: on in DMX mode. The 50 ms read timer runs only while searching or watching
```
Commands apply and save, as the window's handlers did. `start()` and `reset_settings()` apply through private
`_apply_…` methods that don't save (today the save wiring was connected after the restore). Then they emit
`settings_applied`, which the window shows with its panels' signals blocked.

`App.__init__` logs while it builds the subsystems (MIDI port opened, no input device, a busy Art-Net port). Those
messages would miss the window's console, which is made later. So `__init__` records them in `startup_log`, and the
window replays them before attaching its own handler.

The saved keys that only change the display (`display/smoothing`, `app/log_level`) stay with the window, which saves
them through `app.store` (ASSUMPTION(Q35)).
Ownership: `App` owns every subsystem, the `EmergencyStop` registrations and the SPACE arm. The settings-save wiring
moves into `App` (the app saves what it applied, not what a widget emitted). Display-only state stays in the window:
smoothing, the spectrum widget's EMA, the console's log level. `display/smoothing` and `app/log_level` are saved by
the window through `app.store`.

The DMX tester window stays GUI-owned, but drives `app.set_test_values`. Leaving DMX, `App` clears the test values
before the blackout (what the tester's `closed` signal did), and the window then closes the tester.

## Threading / timing
All on the GUI thread, as today. `App` is a `QObject` so its signals are queued correctly if a subsystem later moves
to a thread (D4's analysis worker). No new timers. `start()` must be called after the window has connected to the
signals, otherwise the restored settings are applied without being shown; `__main__` does: `app = App()`, `window =
MainWindow(app)`, `app.start()`, `window.show()`.

## Failure modes
| Failure | Safe state |
|---|---|
| No usable audio input (audit P6) | handled since D2.5 Task 7 (`safety-phase.md`): `AudioInput` constructs with no stream, the app runs, `audio_status_changed(False, 'No input device')`; `App` keeps that behaviour and forwards the engine's signal |
| Another subsystem fails to construct | `App.__init__` raises as today; `main()` logs and exits before any DMX is sent |
| `shutdown()` called twice (window close + atexit) | idempotent, like `engine.shutdown()` and `dmx_out.close()` today |
| A GUI setter raises while handling an app signal | exception hook → blackout; the app's state is already updated, so a later re-sync (`fixtures_changed`) repairs the view |
| `start()` never called (a test forgot) | nothing runs, nothing is sent |

## Migration (each step leaves the app working)
As built (Task 13): the end state was built in one pass, so there were no interim aliases (step 1). The tests moved
to `w.app.<subsystem>` in the same change, and the suite was green before and after. Also:
- `pylzr.app` imports `gui.settings_store`, which loads the `gui` package, so `main_window.py` imports `App` only for
  type hints (otherwise the imports would go in a circle).
- Leaving DMX, `App` clears the test values and then stops the output; `shutdown()` stops it and then clears them.
  Both are today's orders. The wire is the same either way: blackouts ignore overrides.
- `set_fft_window` and `set_control_mode` do nothing when the value is unchanged. That keeps today's log lines, since
  the combos emitted only on a change.

1. Create `App` holding exactly the objects `MainWindow.__init__` builds at `main_window.py:54-68`; `MainWindow`
   keeps attributes as aliases (`self.engine = app.engine`, …) so `tests/helpers.py:119` and the existing tests pass.
2. Move the handlers that touch no widget (`_on_control_mode_changed` minus the `set_tester_enabled` call,
   `_on_dmx_node_changed`, `_find_dmx_nodes`, `_on_audio_device_changed`, `_rescan_audio_devices`,
   `_on_midi_port_changed`, `_reset_settings` minus `_refresh_midi_ports`, `_on_patch_edited`,
   `main_window.py:227-324`) into `App` methods; the window's handlers call them and update widgets from the result or
   from the new signals. Audit I10 folds in here: the window's fixture view (`_show_fixtures`, which stays in the
   window) builds `library.rig()` once per call and passes that one rig to both the fixtures list and the tester,
   instead of building it twice (`main_window.py:329, 333` today).
3. Move `_apply_settings`/`_save_changes` (`main_window.py:149-171`) into `App.start()`; the window shows what the app
   applied by listening to the signals (the same path user input takes today).
4. Move the `EmergencyStop` registration and `closeEvent` order into `App.shutdown()`; `closeEvent` calls it.
5. `tests/test_app.py`: control mode, node, patch save, sound-mode toggle and shutdown order with no window. The
   window tests stay where they are: they drive the app through the panels, which is the wiring the window keeps
   (changed while planning Task 13; it said "move").
6. Drop the aliases once no test uses `window.<subsystem>` (the harness uses `window.app.engine`).

## Tests
CI only. The window tests are the regression guard for each step; the new `test_app.py` proves headless use. Add a
test that `App()` + `start()` + `shutdown()` sends no DMX in MIDI mode and the blackout sequence in DMX mode.

## Dependencies
Builds on the safety phase (ownership of the stop; the audio status from P4/P6) and the cue abstraction (`output` is a `CueOutput` switch). The
frame clock and D3's scene player are created by `App`.

## Open questions (assumptions until you decide)
| Q | Question | Built as | Alternative |
|---|---|---|---|
| Q32 (was Q1) | Name: `App`, `Session`, or `Controller`? (`App` collides a little with `QApplication` in conversation.) | `App`; next to it the Qt one is called `qapp` | `Session` |
| Q33 (was Q2) | Should the DMX tester's `set_rig` updates go through `fixtures_changed`, or stay a direct call? | Through the signal: the window's `fixtures_changed` slot builds one rig for the list and the tester (I10) | `App` hands the rig over directly |
| Q34 (was Q3) | Is a headless `pylzr --no-gui` entry wanted in D3 (sound mode + scenes on a venue laptop with the window closed), or only the testability? | Only the testability; `App` has no console status output of its own | the entry and a status line now |
| Q35 (was Q4) | Keep `display/smoothing` with the window, or move every saved key into `App` for one save path? | With the window, and `app/log_level` too: both only change what the window shows | every key in `App` |

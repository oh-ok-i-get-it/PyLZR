# PLAN: D3 prep, three refactors with no behaviour change (audit I2, I3, I4)

Branch: `hayden/scenes-prep-refactors`, from `main` at `f5f4232` (v0.6.0). Same procedure as before: one task at a
time, an in-depth plan first, stop for review, commit message given.

Tasks 1–11 (D2.5 fail-safe output, D2 components 11 and 12, the CI fixes) are done and merged as v0.6.0. Their plan
is in git: `git show f5f4232:PLAN.md`. Their in-depth plans are in `docs/plans/`. The open hardware checks are listed
in `ROADMAP.md` ("Open checks").

Why these three, in this order (`ROADMAP.md`, "D3 prep"; `docs/design/d3-scenes.md`, "Dependencies"):
- D3's scenes are keyed by cues (`SceneBook.cues`: 'L2H0', 'K17'), so sound mode and the keyboard must emit cues, not
  MIDI notes (Task 12).
- `App` owns the scene player and installs it, which needs an owner that isn't a widget (Task 13).
- The player is the DMX frame source, on one clock (Task 14).

Design notes:
- Task 12: `docs/design/cue-abstraction.md`.
- Task 13: `docs/design/app-object.md`.
- Task 14: `docs/design/frame-clock.md`.

In-depth plans: `docs/plans/task-12-cues.md`, `docs/plans/task-13-app-object.md`,
`docs/plans/task-14-frame-clock.md`.

Open questions continue the global numbering: Task 12 has Q29–Q31, Task 13 has Q32–Q35, Task 14 has Q36–Q39.

Every task ends with:
- `pytest -q` three runs in a row. Counts: 1535 at the start, 1596 after Task 12, 1621 after Task 13; 1658 planned
  after Task 14.
- `ruff check .`.
- The golden files unchanged (`tests/golden/pipeline.json`, `tests/golden/gruolin_renders.json`).
- A regression table: break each guard, see its tests fail, restore the file byte for byte.

Tags: **[mechanical]** = the change is fully specified here; **[careful]** = judgement calls, read the design first.

---

## Task 12 — Cues instead of MIDI note numbers (I2) [careful] — DONE

- Design: `docs/design/cue-abstraction.md`.
- In-depth plan: `docs/plans/task-12-cues.md`.

**Files:**
- New: `src/pylzr/core/cues.py` (`ModeCue`, `KeyCue`, `Cue`), `tests/test_cues.py`.
- Changed:
  - `core/protocols.py` (`CueOutput` replaces `NoteOutput`), `core/output_switch.py` (`send`);
  - `midi/midi_output.py` (`MODE_NOTES`, `note_for`, `BLACKOUT_NOTE`, `MIDIOutput.send`), `midi/key_map.py`
    (`key_cue`), `midi/__init__.py`;
  - `analysis/sound_mode.py` (`MODE_MAP` removed), `dmx/dmx_output.py` (`send`, `set_cue_handler`), `engine.py`
    (types).
- Tests: `test_midi_output.py`, `test_sound_mode.py`, `test_key_map.py`, `test_output_switch.py`,
  `test_dmx_output.py`, `test_engine.py`, `test_architecture.py`, `test_logging.py` (a comment).

**Change:**
- Sound mode emits `ModeCue(low, high, dual)`; the quiet cue (0, 0) is never dual. The keyboard emits
  `KeyCue(index, name)`.
- The MIDI output owns the cue→note table and plays the same notes as today.
  - It owns the SPACE repeat rule too (ASSUMPTION(Q21)): the quiet cue isn't sent when SPACE is already the port's
    last note, and the SPACE key always is.
  - `MIDIOutput.press_note` stays as the note-level primitive, out of the protocol.
  - `BLACKOUT_NOTE` moves here from `key_map`.
- `DMXOutput.send(cue)` hands cues to an installable handler (D3's scene player) while sending. With none installed,
  it logs at DEBUG.
- The console lines lose the note (Q31, decided): `SoundMode: LOW=2 HIGH=0 | DualMode=2` and `Key: q`.
  `MIDIOutput.send` logs the note at DEBUG.
- ASSUMPTION(Q29): a key cue is its index. ASSUMPTION(Q30): `ModeCue` carries no averages.

**Acceptance:**
- `tests/test_pipeline_golden.py` passes byte for byte (same Note ONs, same order).
- `test_main_window_dmx.py::test_cues_go_only_to_the_chosen_output` passes unchanged, as do the Task 3 and Task 6
  SPACE tests in `test_safety.py` and `test_midi_output.py`.
- `note_for` is tested against every mode cue (31) and every key (60–107). `BLACKOUT_NOTE` is the SPACE key's note
  and the quiet cue's.
- The DMX handler is called once per cue, only while sending.
- `press_note` remains only in `midi_output.py` and its tests. `NoteOutput`, `MODE_MAP` and `_KEY_TO_NOTE` are gone.

**Verify:** the targeted tests (plan §7.1); `pytest -q` ×3 (1596); `ruff check .`; golden files unchanged; the
regression table (plan §7.5). Manual (you, optional): MIDI mode with SoundSwitch behaves as before.

---

## Task 13 — A non-GUI app object (I3, with I10 and P11) [careful] — DONE

- Design: `docs/design/app-object.md`.
- In-depth plan: `docs/plans/task-13-app-object.md`.
- Questions, built as assumptions:
  - Q32: the name is `App`;
  - Q33: the tester's rig comes through `fixtures_changed`;
  - Q34: no headless entry point yet;
  - Q35: the display-only keys stay with the window.

**Files:**
- New: `src/pylzr/app.py` (`App(QObject)`), `tests/test_app.py`.
- Changed:
  - `gui/main_window.py`: becomes a view, `MainWindow(app)`;
  - `__main__.py`: `App()` → `MainWindow(app)` → `app.start()` → `show()`;
  - `dmx/discovery.py` (P11);
  - `tests/conftest.py`: `make_window` builds an `App`;
  - `tests/helpers.py`: `WindowHarness` reaches the engine through `window.app`.

**Change:** the design's six migration steps, each leaving the suite green. (Built in one pass, so step 1's aliases
were never needed.)
1. `App` owns what `MainWindow.__init__` builds today: the store, the library, MIDI, discovery, DMX, the switch, the
   engine, the key mapper and the emergency stop. The window keeps aliases for now.
2. The handlers that touch no widget become `App` methods:
   - control mode, node, find, audio device, rescan, MIDI port, reset, patch save, binding and vocabulary save;
   - each with a signal the window shows (`audio_status_changed`, `midi_ports_changed`, `fixtures_changed`, …);
   - I10: the window's fixture view builds `library.rig()` once per refresh.
3. `App.start()` applies the saved settings without writing them, then emits `settings_applied`. The window shows
   them with its panels' signals blocked. Commands (user input) apply and save.
4. `App.shutdown()` runs the safety-phase close order and then unregisters the emergency stops. It is idempotent, and
   `closeEvent` calls it. The stops and the SPACE arm are `App`'s from step 1.
5. `tests/test_app.py`: 20 headless tests. The window tests stay where they are: they drive the app through the
   panels, which is the wiring the window keeps.
6. The aliases are dropped. Tests use `w.app.<subsystem>` (about 150 uses).

Startup messages: `App.__init__` records what it logs (`startup_log`). The window replays it into its console before
attaching its handler, so the no-input warning and fixture problems still show there once.

P11: discovery's 50 ms drain timer runs only while a search is running or the DMX output is watching its node. Today
it starts on the first poll and never stops (`discovery.py:136`).

**Acceptance:**
- Golden files unchanged.
- Every window test passes (only the subsystem paths change).
- With no window, `App()` + `start()` + `shutdown()` sends no DMX in MIDI mode and the blackout sequence in DMX mode.
  A second `shutdown()` sends nothing.
- No drain timer is running in MIDI mode after a search ends.
- A start with saved settings writes nothing.
- Startup messages appear in the window's console exactly once.

**Verify:** the targeted tests (plan §7.1); `pytest -q` ×3 (1621); `ruff check .`; golden files unchanged; the
regression table (plan §7.4).

---

## Task 14 — A pull-model frame clock (I4) [careful]

- Design: `docs/design/frame-clock.md`.
- In-depth plan: `docs/plans/task-14-frame-clock.md`.
- Questions, built as assumptions:
  - Q36: no output thread yet;
  - Q37: over budget, count and log only;
  - Q38: 40 Hz stays;
  - Q39: the clock restarts on every `start()`.

**Files:**
- New: `src/pylzr/core/clock.py` (`FrameTime`, `FrameClock`, `FrameSource`; pure, so D3's Qt-free player can import
  it: the design said `dmx/clock.py`), `tests/test_clock.py`.
- Changed:
  - `dmx/universe.py`: `set_channels`, the dict form of `set_range`;
  - `dmx/dmx_output.py`: `set_frame_source`, the clock (a `clock=` keyword; restarted in `start()`), the source
    pulled in `_tick`, overrun and failure counting, `frame_overrun`;
  - `gui/settings_panel.py`: a "DMX Late" readout in Performance; `gui/main_window.py` wires `frame_overrun` to it
    (`App` has no widgets).
  - README: "Performance → DMX Late".

**Change:**
- On every tick, `DMXOutput` asks the installed frame source for the base layer, with one monotonic clock started at
  `start()`.
- A source that raises 3 ticks running triggers `panic()`, and isn't asked again until the next `start()`.
- A source over the 10 ms budget is counted, logged once per `start()` and emitted as the total since `start()`.
- The override layer (testers) still wins.
- Nothing installs a source yet (D3 does), so every existing DMX test passes unchanged.

**Acceptance:** the design's tests:
- an injected clock gives the right `FrameTime` sequence, and `seconds` never goes back;
- the source is called once per tick with an increasing `frame`;
- `{1: 200}` changes the frame;
- three raises → blackout and stopped;
- an over-budget source counts an overrun;
- overrides win over the source.

**Verify:** the targeted tests (plan §7.1); `pytest -q` ×3 (1658); `ruff check .`; golden files unchanged; the
regression table (plan §7.4).

---

## After Task 14
- D3 prep is done: merging the branch is your call.
- Then D3 (`docs/design/d3-scenes.md`). Its Q6 (what an audio stall does in DMX mode once scenes drive the laser)
  must be decided before its playback step.

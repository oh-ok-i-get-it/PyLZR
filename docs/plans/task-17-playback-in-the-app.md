# Task 17: playback in the app (D3 step 3): implementation plan

Branch `hayden/scenes`, at `38944d1` (Task 16, the scene player). Baseline: `pytest -q` gives **1797 passed** (checked
20 Dec 2026).

- Task text: `PLAN.md`, Task 17.
- Design: `docs/design/d3-scenes.md` (updated in this planning step, see section 9).
- Audit: P4 (the audio stall). Its row points at Q45, decided in this planning step.

This task makes DMX mode play scenes. `App` builds a `ScenePlayer` on the library's rig and scene book, installs its
`frame` as the DMX frame source and its `on_cue` as the DMX cue handler, and keeps it up to date when the fixture
files change. Then sound mode's cues and the keyboard's keys light the laser in DMX mode, through `scenes.json`
(written by hand until Tasks 19–20).

**Q45 is decided (20 Dec 2026): an audio stall plays the quiet cue's scene.** No new code: a stall already sends sound
mode's quiet cue (Task 6), and the cue map plays its scene. The starter book maps the quiet cue to Blackout, so by
default a stall goes dark. A quiet cue with no scene holds the look.

What it adds:
- `App.player`, installed in DMX output, and told about every fixture change;
- leaving DMX mode blacks the player out, so the old look never comes back on the next start;
- entering DMX mode with sound mode on sends the current cue again at once (new `AudioEngine.resend_cue()`), so its
  scene plays without waiting for the music to change;
- a DMX debug line that no longer says "no scene player yet" when the player is installed but DMX isn't sending;
- the README's DMX section and `docs/fixtures.md` §9 say DMX mode plays scenes.

The guards:
- `tests/golden/pipeline.json` and the other golden files unchanged (the pipeline test runs in MIDI mode);
- every existing app, window, DMX and safety test passes as before (one test renamed, section 6.6);
- the hardware check (section 7.6), yours.

---

## 1. What's there today (checked in this planning step)

| What | Where | Today |
|---|---|---|
| The app | `app.py` `_build` | Builds the library, MIDI, discovery, `dmx_out`, the `OutputSwitch` (`MIDI`/`DMX`), the emergency stop (`dmx_out.panic` first), the engine on the switch, the keyboard mapper. No frame source, no cue handler |
| Fixture changes | `app.py` `_fixtures_changed` | Called by `start()`, `reload_fixtures()` (the window calls it each time Settings opens), `save_patch`, `save_binding`, `save_vocabulary`. Logs new file problems once, then emits `fixtures_changed` |
| The library | `fixtures/library.py` | `rig()` builds a new `Rig(patch, renderers)`; `scenes` is your `scenes.json` or `STARTER` (Blackout on `L0H0` and `K46`); a broken file is a `Problem` (`scenes.json: …`) and the starter book is used |
| Control mode | `app.py` `_apply_control_mode` | To DMX: `output.select`, `dmx_out.start()`. To MIDI: `clear_test_values()`, `dmx_out.stop()` (three dark frames). Then the watch, the log line `Control mode: …`, `control_mode_changed` |
| Starting DMX | `dmx_output.py` `start()` | Restarts the clock and ends a stopped emergency stop, then `_tick()` at once: **the frame source is pulled before the first packet**. The universe's base layer is kept across stop/start |
| A cue to DMX | `dmx_output.py` `send()` | Calls the handler only while sending. Otherwise logs `DMX: cue … (no scene player yet — nothing to show)` at DEBUG, also when a handler is installed |
| Emergency stop | `dmx_output.py` `panic()` | Only dark frames, then a queued `stop()`. Control mode stays DMX, so cues still go to DMX (not sending: dropped). DMX sends again only after **MIDI and back to DMX** (the log says so) |
| Sound mode | `analysis/sound_mode.py` | Sends a `ModeCue` only when the mode changes. `reset()` forgets the mode; `go_quiet()` sends the quiet cue unless already quiet |
| Turning sound mode on | `engine.py` `set_sound_mode(True)` | `reset()`, then the quiet cue during a stall, else `check_mode` on the last window's averages: the current cue at once. Before any audio: nothing |
| A stall | `engine.py` `_on_stalled` | With sound mode on: `go_quiet()`. Its docstring says "DMX content doesn't follow cues yet" |
| The keyboard | `midi/key_map.py` | `KeyCue`s, blocked while sound mode is on. `t` is slot 17, SPACE slot 46 |
| The tester | `main_window.py`, `dmx_tester` | Sets DMX overrides, which win over the base layer, released on close or on leaving DMX |
| Reloading by hand | `main_window.py:197` | Opening Settings (⚙) calls `reload_fixtures()`, so a hand-edited `scenes.json` is read then |
| The player | `show/player.py` | Starts dark; `on_cue`, `go`, `blackout`, `set_rig`, `set_book`; `frame(t)` renders after a change, else `None` |

What PLAN and the design note leave open or get wrong (fixed in the note, see section 9):
1. **"Entering DMX mode: `sound_mode.reset()`" plays nothing during a stall, and waits a window otherwise.** After
   `reset()`, the next averaging window sends the current cue, but a stalled input has no windows, so DMX would stay
   dark until audio returns, not play the quiet scene (Q45). Fix: `AudioEngine.resend_cue()`, the part of
   `set_sound_mode(True)` that sends the current cue now (the quiet cue during a stall, else the last window's), and
   `App` calls it after DMX has started. The cue then goes out at once, as turning sound mode on does.
2. **The order on entering DMX matters.** `DMXOutput.send` drops cues until `start()`, so `resend_cue()` comes after
   `dmx_out.start()`. It goes after the `Control mode: DMX` log line too, so the log reads mode, then cue, then scene.
3. **After an emergency stop, cues go to DMX while it isn't sending.** The debug line said "no scene player yet",
   which is wrong once the player is installed. It now says DMX isn't sending.
4. **Every way back to sending passes through leaving DMX.** `start()` is called only by `_apply_control_mode('DMX')`,
   which does nothing unless the mode changes, and the emergency stop's own message asks for MIDI and back. So
   `player.blackout()` on leaving covers the panic path too: the first frame after the stop is dark. Pinned by a test
   (6.5).
5. **Q45 is decided** (section 9).

---

## 2. Changes by file

### 2.1 `src/pylzr/app.py`

```python
from .show import ScenePlayer
```

In `_build`, right after `self.output = OutputSwitch(…)`:
```python
        # The scene player (D3): DMX mode plays scenes. Cues reach it through DMX's cue handler (only while DMX
        # sends), and DMX pulls its frame on every tick (docs/design/d3-scenes.md)
        self.player = ScenePlayer(self.library.rig(), self.library.scenes)
        self.dmx_out.set_frame_source(self.player.frame)
        self.dmx_out.set_cue_handler(self.player.on_cue)
```

`_fixtures_changed`: after logging new problems, before `fixtures_changed.emit()`:
```python
        self.player.set_rig(self.library.rig())
        self.player.set_book(self.library.scenes)
```
So a saved patch, a new binding (tags), and a hand-edited `scenes.json` read when Settings opens all reach the player.
The scene playing shows its edited version; a deleted one holds its look until the next cue (Task 16's rules).

`_apply_control_mode`:
- leaving DMX: after `self.dmx_out.stop()`, `self.player.blackout()` (the next `start()` sends dark first, and the
  old look never flashes up);
- entering DMX: at the end, after `control_mode_changed.emit(mode)`, `if mode == 'DMX': self.engine.resend_cue()`.

The class docstring gains: "In DMX mode the scene player (`player`) turns cues into looks through `scenes.json`; DMX
pulls its frames."

### 2.2 `src/pylzr/engine.py`

```python
    def resend_cue(self) -> bool:
        """With sound mode on, send the cue for the current audio now, even
        if the mode hasn't changed: the quiet cue during a stall, else the
        last window's. For an output that hasn't had it (entering DMX mode).
        Nothing with sound mode off or before any audio. True if a cue went
        out."""
```
- The body is what `set_sound_mode(True)` does after its log line (`reset()`, then `go_quiet()` during a stall or
  `check_mode(*self._last_averages)`, then `modes_updated`). `set_sound_mode` calls it, so its behaviour is
  unchanged.
- Returns False with sound mode off, and before any audio (`_last_averages` is None and no stall).
- `_on_stalled`'s docstring: "… the stall ends by itself when audio returns. In DMX mode the quiet cue plays its scene
  (`d3-scenes.md` Q45)."

### 2.3 `src/pylzr/dmx/dmx_output.py`

`send()`: two debug lines instead of one.
```python
        if self._cue_handler is None:
            log.debug(f'DMX: cue {cue!r} (no scene player yet — nothing to show)')
        elif not self.active:
            log.debug(f"DMX: cue {cue!r} not played: DMX isn't sending")
        else:
            self._cue_handler(cue)
```
Same behaviour; the docstring is unchanged apart from "(the scene player, D3)" → "(the scene player)".

### 2.4 `README.md`, DMX Output

The note "In this version DMX mode sends what the tester sets … Use MIDI mode for shows in the meantime" becomes a
short section, **Scenes**, after "The tester":
- In DMX mode, Sound Mode and the keyboard play **scenes**: named looks in `scenes.json`, in your fixtures folder.
  Each cue (sound mode's LOW/HIGH pair, or a key) plays the scene mapped to it; a cue with no scene leaves the look as
  it is.
- Until the Scenes tab comes (a later version), write `scenes.json` by hand: the format and an example are in
  [docs/fixtures.md §9](docs/fixtures.md). PyLZR reads it at start and each time you open Settings (⚙), so the scene
  playing shows your edit as soon as you open Settings.
- Without a `scenes.json`, PyLZR uses one scene, Blackout, on the quiet cue and SPACE. Your file replaces it: map
  those cues yourself.
- When the audio input stops (unplugged), sound mode sends its quiet cue (LOW 0 / HIGH 0), so the quiet cue's scene
  plays: dark by default, or a calm look if you map one.
- Entering DMX mode starts dark; with Sound Mode on, the current cue's scene plays straight away. Leaving DMX mode
  blacks out as before.
- The tester's values win over the scene while it's open.
- The keyboard plays scenes only while Sound Mode is off (as in MIDI mode).

"Fixtures and patterns" intro: "Scenes and shows (coming in later versions) are written in attributes only" →
"Scenes (DMX Output, above) and shows are written in attributes only". "Your fixtures folder" gains
`- scenes.json: your scenes and which cue plays which.`

### 2.5 `docs/fixtures.md` §9

The line "> PyLZR reads this file in this version but doesn't play it yet. From v0.7.0, DMX mode plays the scenes on
their cues." becomes "> DMX mode plays these scenes on their cues (README, DMX Output). PyLZR reads the file at start
and each time Settings (⚙) opens." `test_docs.py` passes unchanged.

### 2.6 Shared test data: `tests/player_rigs.py`

Added for the app, window and safety tests (they run the shipped Gruolin binding through the real library):
```python
ONE   = Patch((PatchEntry('Laser 1', SHIPPED_GRUOLIN, 1),))          # shipped.GRUOLIN, the key
LIT   = Scene('Lit',   {'*': {'power': 'on', 'color': 'green', 'size': 0.5}})
QUIET = Scene('Quiet', {'*': {'power': 'on', 'color': 'blue', 'size': 0.2}})
KEYED = Scene('Keyed', {'*': {'power': 'on', 'color': 'red'}})
SHOW  = SceneBook((LIT, QUIET, KEYED, BLACKOUT),
                  {**{key: 'Lit' for key in PLAIN_LIT_CUES}, 'L0H0': 'Quiet', 'K17': 'Keyed', 'K46': 'Blackout'})
def write_show(folder, book=SHOW, patch=ONE)     # patch.json and scenes.json in the fixtures folder
def look(app, scene) -> bytes                    # channels 1–36 for `scene` on Laser 1, from the app's own library
```
`PLAIN_LIT_CUES` is the 15 plain mode cues other than `L0H0`. Dual cues fall back to them (Q41), so the test doesn't
depend on which cue the fake audio makes.

---

## 3. New and changed names

| Name | Kind |
|---|---|
| `App.player` | new |
| `App.rig` (added while building: one rig per refresh, I10) | new |
| `AudioEngine.resend_cue()` | new (from `set_sound_mode`) |
| `DMXOutput.send`'s debug line while not sending | changed |
| `tests/player_rigs.py`: `ONE`, `LIT`, `QUIET`, `KEYED`, `SHOW`, `PLAIN_LIT_CUES`, `write_show`, `look` | new |

---

## 4. Edge cases

- **Entering DMX with sound mode on, during a stall:** `resend_cue()` sends the quiet cue, so the quiet scene plays.
- **Entering DMX with sound mode on, before any audio:** nothing is sent; dark until the first window.
- **Entering DMX with sound mode off:** dark until a key. The last key pressed in MIDI mode isn't replayed.
- **A stall with sound mode off:** nothing changes; the keyboard's scene stays (Q45 works through sound mode's cue).
- **The quiet cue mapped to nothing:** a stall holds the look (Task 16: a cue with no scene holds).
- **A stall in MIDI mode:** as before (SPACE, Q21). The player never sees MIDI-mode cues.
- **Back to DMX after an emergency stop** (MIDI, then DMX): the first frame is dark on every patched channel. With
  sound mode on, the current cue plays at once, as on any entry to DMX. The stop's cause may still be there; a
  renderer bug then fails three frames and stops again (Task 14), which is the existing rule.
- **Cues during an emergency stop** (control mode still DMX, not sending): not played, logged at DEBUG.
- **A broken `scenes.json`:** the starter book plays; lit cues have no scene, so the look holds (dark). The problem is
  logged once and listed in Settings → DMX (existing).
- **`scenes.json` edited by hand while playing:** read when Settings opens. An edited scene shows its new version at
  the next frame; a removed one holds until the next cue.
- **The patch edited while playing:** each save prepares the scene again for the new rig at the next frame; removed
  or moved lasers' old channels go to 0 once.
- **The tester:** its overrides win (the universe's rule). Closing it releases them, and the scene shows again.
- **Channels no laser uses:** the player never writes them. The base layer keeps whatever was there (nothing writes it
  but the player now). The existing `test_switching_control_mode_after_the_stop_resumes_dmx` relies on this (no patch
  there) and passes unchanged.
- **Closing:** unchanged (`dmx_out.stop()` blacks out first).
- **Startup in DMX mode:** `start()` runs `_fixtures_changed()` (rig and book) before `_apply_settings` starts DMX,
  and sound mode is off at start, so the first frame is dark and nothing is resent.

---

## 5. Order of work (the suite green after each step)

1. `AudioEngine.resend_cue()`, `set_sound_mode` through it, with its tests (6.1).
2. `DMXOutput.send`'s debug line, with its test (6.2).
3. `tests/player_rigs.py` additions.
4. `App`: the player, installed; `_fixtures_changed`; leaving and entering DMX; the docstring; with the app tests (6.3).
5. The window and safety tests (6.4, 6.5); the renamed stall test.
6. README, `docs/fixtures.md` §9.

---

## 6. Tests (+19: 1797 → 1816)

### 6.1 `tests/test_engine.py` (+3)

| # | Test | Checks |
|---|---|---|
| 1 | `test_resend_cue_sends_the_current_cue_again` | sound mode on after a window (`82`), `resend_cue()` → True, notes `[82, 82]`, `modes_updated` emitted again |
| 2 | `test_resend_cue_during_a_stall_sends_the_quiet_cue` | sound mode on, a lit window, a stall (`106`): `resend_cue()` → True, another `106` |
| 3 | `test_resend_cue_sends_nothing_with_sound_mode_off_or_before_audio` | off after a window: False, no notes; on before any audio: False, no notes |

`test_turning_sound_mode_on_*` (3 tests) pass unchanged: `set_sound_mode` goes through `resend_cue()`.

### 6.2 `tests/test_dmx_output.py` (+1)

| # | Test | Checks |
|---|---|---|
| 4 | `test_a_cue_while_not_sending_is_logged_as_such` | handler installed, never started: the handler isn't called, and the DEBUG line says `DMX isn't sending`, not `no scene player` |

### 6.3 `tests/test_app.py` (+7)

All write `write_show(SettingsStore().fixtures_folder)` first unless said.

| # | Test | Checks |
|---|---|---|
| 5 | `test_the_player_plays_the_library` | `app.player.rig.usable == ('Laser 1',)`, `app.player.book == SHOW`; without `scenes.json`, `STARTER` |
| 6 | `test_a_cue_in_dmx_mode_plays_its_scene` | DMX mode; the first packet is dark; `app.output.send(ModeCue(2, 0))` (what sound mode calls), `_tick()`: channels 1–36 are `look(app, LIT)`; a `KeyCue(17)` → `look(app, KEYED)` |
| 7 | `test_cues_in_midi_mode_dont_reach_the_player` | MIDI mode: `output.send(ModeCue(2, 0))` → `player.current is None`; then DMX: the first packet is dark |
| 8 | `test_leaving_dmx_blacks_the_player_out` | DMX, a cue, a tick (lit); MIDI: `player.current is None`; DMX again: the first packet after `start()` is dark (the old look never comes back) |
| 9 | `test_fixture_changes_reach_the_player` | `LIT` playing; `save_patch` adding Laser 2 at 37: the next frame lights 37–72 too. `scenes.json` rewritten with Lit in red, `reload_fixtures()`: the next frame is red; `player.book` is the new book |
| 10 | `test_a_headless_app_started_in_dmx_mode_plays_a_key` | saved `app/control_mode` DMX: `App(store)`, `start()`: DMX sending, dark; `key_pressed(Qt.Key_T)` (slot 17), `_tick()`: `look(app, KEYED)` |
| 11 | `test_a_broken_scenes_file_plays_the_starter_book` | `scenes.json` not JSON: `Fixtures: scenes.json: …` logged once; `player.book == STARTER`; in DMX a lit cue holds (dark), `KeyCue(46)` plays Blackout |

### 6.4 `tests/test_main_window_dmx.py` (+6)

Through the real window, with `write_show` before `make_window()`.

| # | Test | Checks |
|---|---|---|
| 12 | `test_sound_mode_plays_scenes_in_dmx_mode` | DMX; `one_cue_of_loud_audio`; a tick: channels 1–36 are `look(app, LIT)`; no MIDI note |
| 13 | `test_entering_dmx_with_sound_mode_on_plays_the_current_scene` | MIDI mode, sound mode on, one loud window (a MIDI note); DMX: the first packet is dark, the next tick shows Lit, with no new audio |
| 14 | `test_the_tester_still_overrides_a_scene` | Lit playing; the tester's Channels tab, start 5, slider 0 at 200: channel 5 is 200, channel 1 still 255 (the scene's power); tester closed: channel 5 back to Lit's |
| 15 | `test_a_stall_in_dmx_mode_plays_the_quiet_scene` (2 ids: `quiet look`, `blackout`) | DMX, sound mode on, a loud window (Lit); a stall: the next frame is `look(app, QUIET)`, or, with `L0H0` mapped to Blackout, channels 1–36 at 0. Q45 |
| 16 | `test_closing_with_a_scene_playing_blacks_out` | Lit playing; the window closed: the last three packets dark |

The existing `test_an_audio_stall_leaves_dmx_alone` becomes `test_an_audio_stall_doesnt_stop_dmx` (it has no patch, so
DMX's look is the tester's; it checks the stop isn't triggered and DMX keeps sending). Its body is unchanged.

### 6.5 `tests/test_safety.py` (+2)

| # | Test | Checks |
|---|---|---|
| 17 | `test_an_emergency_stop_with_a_scene_playing_resumes_dark` | DMX, sound mode off, key `t` (Keyed); `raise_in_a_slot()`: dark frames, DMX stopped; a key while stopped plays nothing (`player.current` unchanged, no packet); MIDI, DMX: the first packet is dark and `player.current is None`; key `t` lights again |
| 18 | `test_a_failing_renderer_stops_dmx_and_resumes_dark` | Keyed playing; the player's rig made to raise on render; a key, three ticks: DMX stops (source failures); the rig restored; MIDI, DMX: dark first, then a key plays |

### 6.6 The count, and what must pass unchanged

3 + 1 + 7 + 6 (#15 has two ids) + 2 = **19**. 1797 + 19 = **1816**.

Unchanged: every other test, including `test_pipeline_golden.py` (MIDI mode) and the existing DMX, safety and stall
tests; `test_switching_control_mode_after_the_stop_resumes_dmx` (channel 1 isn't a patched channel there). One rename,
no new id: `test_an_audio_stall_leaves_dmx_alone` → `test_an_audio_stall_doesnt_stop_dmx`.

---

## 7. Verification

1. **Targeted:** `python -m pytest tests/test_app.py tests/test_main_window_dmx.py tests/test_safety.py
   tests/test_engine.py tests/test_dmx_output.py tests/test_player.py tests/test_docs.py -q`.
2. **Full suite three runs in a row:** `python -m pytest -q` → **1816 passed** each time, with
   `PYTHONDONTWRITEBYTECODE=1`. `ruff check .` clean. `tests/golden/` unchanged.
3. **Nothing else wires the player:** `git grep -n "ScenePlayer\|set_frame_source\|set_cue_handler" src` finds only
   `show/`, `dmx/dmx_output.py` and the three lines in `app.py`.
4. **Startup cost (measured, not a test):** `App()` construction time before and after, on the test machine (one
   `library.rig()` more). Recorded in `HANDOFF.md`.
5. **Regression table** (`scratchpad/regress17.py`, as for Task 16: break, run, restore byte for byte, clear
   `__pycache__`, `PYTHONDONTWRITEBYTECODE=1`):

| Break | Must fail |
|---|---|
| the frame source not installed | 6.3 #6, #10; 6.4 #12 |
| the cue handler not installed | 6.3 #6; 6.4 #12, #15 |
| `_fixtures_changed` doesn't call `set_rig` | 6.3 #9 |
| `_fixtures_changed` doesn't call `set_book` | 6.3 #9 |
| leaving DMX doesn't black the player out | 6.3 #8; 6.5 #17, #18 |
| entering DMX doesn't resend the cue | 6.4 #13 |
| the cue resent before `dmx_out.start()` | 6.4 #13 |
| `resend_cue` only `reset()`s (PLAN's version) | 6.1 #1, #2; 6.4 #13 |
| `resend_cue` sends with sound mode off | 6.1 #3 |
| `send()` calls the handler while not sending | 6.2 #4; 6.5 #17 |
| `send()`'s old debug line kept | 6.2 #4 |

6. **Hardware check (you; plan step, not a test):**
   - Set up: two Gruolins (or one, patched twice), on the node, in Settings → DMX. A hand-written `scenes.json` in the
     fixtures folder: four whole-look scenes on mode cues (e.g. `L1H0`, `L1H1`, `L2H0`, `L3H3`), one on a key (e.g.
     `K17`, the `t` key), a quiet look on `L0H0`, and a Blackout scene on `K46` (SPACE). Your file replaces the
     starter book, so SPACE needs mapping.
   - Control Mode DMX, Sound Mode on, music: the looks follow the music; the log shows `Scene: … (L2H0)` lines.
   - Sound Mode off: `t` plays its scene, SPACE blacks out.
   - The tester (Channels or Attributes) overrides while open; closing it brings the scene back.
   - Unplug the audio interface with Sound Mode on: within about 2 s the quiet look plays.
   - Switch to MIDI: the lasers go dark. Back to DMX with Sound Mode on: dark, then the current look.
   - Edit a scene's colour in `scenes.json`, open Settings: the scene playing changes.
   - Close PyLZR: dark.
   - Note anything that looks wrong in `HANDOFF.md` (or tell me), especially: does the first lit frame after entering
     DMX look right on both lasers, and how quickly does a cue's look appear?

---

## 8. Docs (with the build)

- README: the Scenes section and the two small changes (2.4).
- `docs/fixtures.md` §9's first line (2.5).
- `docs/design/d3-scenes.md`: migration step 3 marked built, with the as-built names.
- `docs/AUDIT.md`: P4's row, Q45 decided and built (commit hash at commit).
- `PLAN.md` Task 17 DONE with the count; `HANDOFF.md` with the results and the hardware check's outcome.

---

## 9. Decisions and open questions

| Q | Question | Built as here | Alternative |
|---|---|---|---|
| Q45 | What does an audio stall do in DMX mode? | **Decided 20 Dec 2026:** the quiet cue's scene, through the cue map; no new code. The starter book's quiet cue is Blackout; a quiet cue with no scene holds | — |
| Q41 | Which cues can have scenes? | All 79; dual cues fall back (Task 15). The window tests rely on it | — |
| Q46 | How is "dark" written? | `blackout: true`; the starter book (Task 15). With Q45, a stall with no `scenes.json` goes dark | — |
| Q47 | After a blackout, does a `keep` scene keep the look before it? | No (Task 16). Leaving DMX is a blackout too, so a `keep` scene first after entering DMX keeps nothing | — |

Other decisions (design-note fixes, said in the commit), from section 1:
- **Entering DMX mode resends the current cue at once** (`AudioEngine.resend_cue()`, after `dmx_out.start()`),
  instead of PLAN's `sound_mode.reset()`, which waits for the next window and never plays the quiet scene during a
  stall (item 1). Reversible: one call in `_apply_control_mode`.
- **Back to DMX after an emergency stop is like any entry to DMX:** dark first, then, with sound mode on, the current
  cue's scene. The alternative is to stay dark until the music changes, which would need a flag for "entered after a
  stop".
- ~~**The player has its own rig**~~ **Corrected while building:** `test_each_fixtures_refresh_builds_one_rig` pins
  I10 (one `library.rig()` per refresh), and a second rig for the player failed it. Built instead: `App.rig`, built
  once in `_build` and in each `_fixtures_changed`, shared by the player, the Fixtures list and the tester
  (`MainWindow._show_fixtures` and `_open_dmx_tester` use `app.rig`). Regression row 12.
- **DMX's debug line while not sending** names the reason (item 3).

For the later tasks:
- **Task 18 (fades):** entering DMX starts from dark (`blackout()`), so ~~the first scene fades in from dark if it has
  a fade~~ the first scene cuts (corrected in Task 18's plan: dark cuts both ways). A stall's quiet scene fades from
  the lit look, as its `fade` says.
- **Task 19 (the Scenes tab):** saving goes through `library.save_scenes` and then `_fixtures_changed`, so the player
  gets the new book; "try" can call `app.player.go(scene)`.
- **Task 20 (the cue grid and Blackout button):** the button calls `app.player.blackout()`, only in DMX mode.

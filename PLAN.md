# PLAN: D3, scenes (v0.7.0)

Branch: `hayden/scenes`, from `main` at `1542541` (PR #21: D3 prep, Tasks 12–14). Same procedure as before: one task
at a time, an in-depth plan first, stop for review, commit message given.

Tasks 1–14 are done and merged:
- Tasks 1–11: D2.5 fail-safe output, D2 components 11 and 12, and the CI fixes (v0.6.0). Their plan is
  `git show f5f4232:PLAN.md`.
- Tasks 12–14: the D3 prep refactors. Their plan is `git show 1542541:PLAN.md`.

The in-depth plans are in `docs/plans/`, and the open hardware checks in `ROADMAP.md` ("Open checks").

D3 makes DMX mode play **scenes**: named looks written in attributes, chosen by the same cues that drive MIDI mode
(sound mode's `ModeCue`s, the keyboard's `KeyCue`s), rendered through the patch on the frame clock. Design:
`docs/design/d3-scenes.md`. The tasks follow its six migration steps (step 5, the GUI, in two parts). Each leaves the
app working:

| Task | Step | What | Changes what the app does |
|---|---|---|---|
| 15 | 1 | `scenes.json`: the scene file and the library | no (a broken file is listed) |
| 16 | 2 | The scene player, cuts only (Qt-free) | no |
| 17 | 3 | `App` installs the player: cues light the laser in DMX mode | **yes**: hardware check |
| 18 | 4 | Fades | yes |
| 19 | 5a | The Scenes tab: capture, name, fade, delete, try | yes |
| 20 | 5b | The cue grid and the blackout button | yes |
| 21 | 6 | README, `docs/fixtures.md`, v0.7.0 | docs |

Open questions continue the global numbering: D3's design questions are Q40–Q45 (its Q1–Q6). New since: Q46 (how
"dark" is written), Q47 (what a `keep` scene keeps after a blackout), Q48 (a key on one side of a fade), Q49 (Try over
the look playing) and Q50 (Blackout, dark until the next cue). Q42 is decided: `keep` per scene. Q45 is decided: a
stall plays the quiet cue's scene. The others are built as the most reversible option and marked
`# ASSUMPTION(Q<n>)`. The table is in the design note.

Every task ends with:
- `pytest -q` three runs in a row. Counts: 1658 at the start, 1732 after Task 15, 1797 after Task 16, 1816 after
  Task 17, 1843 after Task 18, 1885 after Task 19, 1913 after Task 20, 1914 after Task 21.
- `ruff check .`.
- The golden files changed only on purpose (`tests/golden/pipeline.json`, `tests/golden/gruolin_renders.json`; Task 16
  adds one).
- A regression table: break each guard, see its tests fail, restore the file byte for byte.

Tags: **[mechanical]** = the change is fully specified here; **[careful]** = judgement calls, read the design first.

---

## Task 15 — The scene file (D3 step 1) [careful] — DONE (1732 tests)

- Design: `docs/design/d3-scenes.md`.
- In-depth plan: `docs/plans/task-15-scene-file.md`.
- Questions, built as assumptions:
  - Q41: all 79 cues can have scenes, and a dual cue falls back to its plain one;
  - Q42: a scene is a whole look (decided 17 Dec 2026: both, per scene; `keep` comes in Task 16);
  - Q44: no raw patterns;
  - Q46: `"blackout": true`, and the starter book.

**Files:**
- New: `src/pylzr/fixtures/scenes.py`, `tests/test_scenes.py`.
- Changed:
  - `fixtures/errors.py` (`SceneError`), `fixtures/library.py` (`scenes`, `save_scenes`), `fixtures/__init__.py`;
  - `core/cues.py` (`SPACE_KEY`), `midi/key_map.py` (an assert);
  - `docs/fixtures.md` (§9).
- Tests: `test_library.py`, `test_docs.py`, `test_architecture.py`.

**Change:**
- `Scene(name, states, fade)`. `states` maps a target (`*` or a fixture name) to an attribute state. Core values are
  checked by kind; a binding's `x_` extras only by form (the player checks their kind).
- `Scene.state_for(fixture)` is `*` with the fixture's own entries over it.
- `SceneBook(scenes, cues)`:
  - names are unique ignoring case;
  - the cues are keyed `L2H0`, `L2H0D` (dual), `K17`, kept in one canonical order, and each names a scene;
  - `for_cue`;
  - editing: a rename carries its cues, and removing a scene drops them.
- `load_scenes` / `read_scenes` / `write_scenes`: versioned, strict, atomic, like `patch.json`. A pattern request is
  `{"category": …, "scales": {…}}` or `{"entry": …}`.
- `FixtureLibrary.scenes`: your `scenes.json`, or the starter book (a "Blackout" scene on the quiet cue and SPACE) if
  it's missing or unreadable. `save_scenes` sets an unreadable file aside first.

**Acceptance:**
- A file round-trips byte for byte in canonical form, and every validation error names its place and the file.
- `for_cue` covers mode cues, key cues and the dual fallback.
- The library reads, starts from the starter book, and saves.
- `fixtures/` stays pure: it imports only the pure `core.cues` and `core.clock` from outside.
- Nothing plays the scenes yet: the app behaves as before.

**Verify:** the targeted tests (plan §7.1); `pytest -q` ×3 (1732); `ruff check .`; golden files unchanged; the
regression table (plan §7.4).

---

## Task 16 — The scene player, cuts only, with keep modes (D3 step 2) [careful] — DONE (1797 tests)

- Design: `docs/design/d3-scenes.md`.
- In-depth plan: `docs/plans/task-16-scene-player.md`.
- Q42 is decided (17 Dec 2026): both behaviours, chosen per scene (`keep`). Q47 is new, built as an assumption.
  Builds on Q41 (the dual fallback) and Q46 (`blackout: true` is dark).

**Files:**
- New: `src/pylzr/show/__init__.py`, `src/pylzr/show/player.py`, `tests/test_player.py`,
  `tests/test_player_golden.py`, `tests/player_rigs.py` (the rigs and book both use), `tests/golden/scenes_cut.json`
  (a new golden file, on purpose).
- Changed:
  - `fixtures/scenes.py` (`Scene.keep`, `KEEP`), `fixtures/__init__.py`, `docs/fixtures.md` §9;
  - tests: `test_scenes.py`, `test_architecture.py` (the `show` package is pure; `fixtures/` can't import it).

**Change:**
- **Keep modes.** `Scene.keep` says what happens to what a scene doesn't set. It is written `"keep"` in
  `scenes.json`, and only when it isn't `nothing`, so Task 15's files are unchanged:
  - `nothing` (default): the fixture's default, a whole look;
  - `layers`: a layer the scene doesn't touch keeps what it shows, and so do whole-fixture settings it doesn't set
    (power); a layer it touches is a whole look on that layer;
  - `everything`: every key it doesn't set keeps its value.
- `prepare_scene(rig, scene, shown) → Prepared`, pure, per usable fixture:
  - `state_for(name)`; `blackout: true` makes the fixture dark (all 0) whatever `keep` says;
  - merged with the look shown, as `keep` says;
  - keys the fixture doesn't support, options it doesn't offer, and extras whose value doesn't fit
    (`renderer.attributes.validate`) are dropped. The scene's own are listed in `unsupported`; kept keys that a new
    fixture type can't use are dropped silently;
  - a target naming no fixture in the patch is listed under its name;
  - so a prepared state renders without failing on content. The Scenes tab (Task 19) can use it for any scene.
- `ScenePlayer(rig, book)`, Qt-free, single-threaded, used on the GUI thread:
  - **starts dark:** its first frame sets every usable fixture to 0;
  - keeps the look shown, in attributes (`shown`), and the look each scene went over, so an edited book or a new rig
    prepares it again over the same look;
  - `go(scene)` prepares the scene over the look shown; it shows at the next `frame(t)`. Every `go()` is a change;
  - `on_cue(cue)`: `book.for_cue` → `go()`, logged `Scene: Red tunnel (L2H0)`. A cue with no scene holds the look
    and is logged at DEBUG once per key;
  - `blackout()`: dark at the next frame, the scene forgotten. A `keep` scene after it keeps nothing
    (ASSUMPTION(Q47));
  - `frame(t)`, the `FrameSource`: renders only after a change, else `None`. Rendering happens only here, so a
    renderer bug is a source failure (the look holds), never an exception out of `DMXOutput.send`. Channels sent
    before that no longer belong to a usable fixture go to 0 once;
  - `set_rig` prepares the current scene again. `set_book` plays the book's version of the current scene, or, if
    it's gone, holds the look until the next cue;
  - `unsupported()` for the scene playing. Skipped keys are logged once.

**Acceptance:**
- Golden frames for a cue sequence (cut, hold, a `layers` and an `everything` scene over it, an unmapped cue, the dual
  fallback, a key cue, unsupported content, blackout, a `keep` scene after it, a new rig with an EL-400, an edited
  book): exact `{channel: value}`.
- `*` + override merge, unsupported and bad extras listed, an unknown cue holds, `None` while unchanged.
- Each keep mode, including power under `layers`, a bad extra touching its layer, and keeping over dark.
- A removed, moved or broken fixture's channels go to 0 once.
- Through `DMXOutput`: a cue changes the sent frame, and bad content never trips the source-failure stop.
- `show/` imports no Qt and no other layer. A book without `keep` reads and writes as before.

**Verify:** the targeted tests (plan §7.1); `pytest -q` ×3 (1797); `ruff check .`; the old golden files unchanged and
the new one checked by hand (plan §7.3); the regression table (plan §7.6), run with `PYTHONDONTWRITEBYTECODE=1`.

---

## Task 17 — Playback in the app (D3 step 3) [careful] — DONE (1816 tests; hardware check pending)

- Design: `docs/design/d3-scenes.md`.
- In-depth plan: `docs/plans/task-17-playback-in-the-app.md`.
- **Q45 is decided (20 Dec 2026): an audio stall in DMX mode plays the quiet cue's scene**, through the cue map: no
  new code, since the stall already sends the quiet cue (Task 6). With the starter book (Q46) that is Blackout; a
  quiet cue with no scene holds the look.

**Files:**
- Changed: `app.py` (`player`, `rig`), `engine.py` (`resend_cue`), `dmx/dmx_output.py` (a debug line),
  `gui/main_window.py` (uses `app.rig`: one rig per refresh, I10), `README.md` (DMX Output: a
  Scenes section; until Tasks 19–20, write `scenes.json` by hand, `docs/fixtures.md` §9), `docs/fixtures.md` (§9's
  first line).
- Tests: `test_app.py`, `test_main_window_dmx.py`, `test_safety.py`, `test_engine.py`, `test_dmx_output.py`;
  `tests/player_rigs.py` (a patch and a book for the app).

**Change:**
- `App` builds `self.player = ScenePlayer(library.rig(), library.scenes)`, installs `player.frame` as the DMX frame
  source and `player.on_cue` as the DMX cue handler, and calls `set_rig` / `set_book` in `_fixtures_changed` (start,
  every save, and each time Settings opens and reloads the folder).
- **Leaving DMX mode:** `player.blackout()`, so the next `start()` sends dark first and the old look never flashes up.
  Every way back to sending, the emergency stop's included, passes through here.
- **Entering DMX mode:** after `dmx_out.start()`, `engine.resend_cue()`: with sound mode on, the current cue goes out
  at once (the quiet cue during a stall, else the last window's), so its scene plays. New in `AudioEngine`, taken out
  of `set_sound_mode(True)`. (PLAN said `sound_mode.reset()`, which waits a window and never plays the quiet scene
  during a stall.)
- `DMXOutput.send`: while not sending, the debug line says so, instead of "no scene player yet".
- Startup: a broken `scenes.json` is logged with the other fixture problems (already, through `library.problems`).

**Acceptance:**
- In DMX mode, a `ModeCue` changes the sent frame to its scene, and a `KeyCue` likewise.
- In MIDI mode, nothing reaches the player.
- The tester's override still wins.
- Leaving and re-entering DMX starts dark; with sound mode on, the current cue's scene follows at once.
- A stall in DMX mode plays the quiet cue's scene (Q45).
- The emergency stop and close still black out, and DMX resumes dark after a stop.
- Headless `App()` + `start()` in DMX mode with a `scenes.json` plays a cue.

**Verify:** the targeted tests (plan §7.1); `pytest -q` ×3 (1816); `ruff check .`; golden files unchanged; the
regression table (plan §7.5).

**Hardware check (you):** two Gruolins (or one, patched twice), a hand-written `scenes.json` with four scenes on mode
cues, one on a key, a quiet look on `L0H0`, and a Blackout scene on `K46` (SPACE). Your file replaces the starter book,
so map SPACE yourself. Sound mode switches looks, the keyboard (sound mode off) plays its scene, SPACE blacks out, the
tester still overrides, unplugging the audio plays the quiet look. The full list is in the plan, §7.6.

---

## Task 18 — Fades (D3 step 4) [careful] — DONE (1843 tests)

- Design: `docs/design/d3-scenes.md`.
- In-depth plan: `docs/plans/task-18-fades.md`.
- Q40 (fades in D3) is built as yes: this task. Dropping it to D4 leaves Tasks 15–17 and 19–21 unchanged.
- Q48 is new, built as an assumption: a key set on only one side of a fade switches at the start.

**Files:**
- Changed: `show/player.py` (`blend`, `displayed`, `fading`, the fade in `go`/`blackout`/`frame`), `show/__init__.py`,
  `docs/fixtures.md` §9 (the `fade` row, a Fades part), `README.md` (one line).
- New: `tests/test_player_fades.py`, `tests/golden/scenes_fade.json` (a new golden file, on purpose).
- Tests: `tests/player_rigs.py` (`runs` moved from `test_player_golden.py`, fading scenes).

**Change:**
- `go()` starts a fade of the scene's `fade` seconds from **the look on the laser** (`displayed`: the states of the
  last frame sent, mid-fade included) to the scene's target (`shown`, merged as its `keep` says). Its first frame is
  the next `frame(t)`; it lasts `fade` seconds of `FrameTime.seconds`, so `dt` jitter doesn't change it.
- The fade runs in attribute space, then renders (`blend`), so binding limits and safety hold on every frame:
  - continuous and bipolar values, and a binding's numeric extras, move in a straight line;
  - options, patterns, power, events and the extras that aren't numbers switch at the start;
  - a key set on only one side switches at the start (ASSUMPTION(Q48));
  - a start value that doesn't fit the target fixture's attribute (after a type change) switches.
- `frame(t)` renders every tick while a fade runs, then returns `None`.
- Dark cuts both ways: to or from `blackout: true`, nothing playing, and the first scene after entering DMX mode.
  `blackout()` ends a fade and makes the look on the laser dark.
- A `go()` to the scene playing, with the same target, doesn't restart its fade (sound mode's dual fallback sends it
  twice).
- `set_rig` and `set_book` (every Settings refresh) keep a running fade's timing and fade on to the re-prepared
  target; a fixture new to the patch cuts.
- A `keep` scene arriving mid-fade merges over the running fade's target (`shown`) and fades from the look on the
  laser, so kept keys finish their journey to that target.

**Acceptance:**
- Golden frames at t = 0, mid and end, for a fade and for a cue arriving mid-fade (a `keep` scene).
- `dt` jitter doesn't change a fade's length.
- DMX Late stays 0 for two Gruolins.
- Every Task 16–17 test, and `scenes_cut.json`, unchanged.

**Verify:** the targeted tests (plan §7.1); `pytest -q` ×3 (1843); `ruff check .`; `scenes_cut.json` unchanged and
`scenes_fade.json` checked by hand (plan §7.3); the regression table (plan §7.5).

---

## Task 19 — The Scenes tab (D3 step 5, part 1) [careful] — DONE (1885 tests)

- Design: `docs/design/d3-scenes.md` (GUI).
- In-depth plan: `docs/plans/task-19-scenes-tab.md`.
- Q43 (where scenes are edited) is built as a fourth tab in the tester window, next to Patterns. It uses the same
  override layer for trying a scene.
- Q49 is new, built as an assumption: Try shows a `keep` scene over the look the player shows now.

**Files:**
- New: `gui/scenes_tab.py`, `tests/test_scenes_tab.py`, `tests/test_main_window_scenes.py`.
- Changed: `show/player.py` (`render_look`, used by `frame`), `show/__init__.py`, `gui/dmx_tester.py` (the fourth
  tab), `gui/main_window.py` (book in, `book_edited` out), `app.py` (`save_scenes`), README, `docs/fixtures.md` §9.

**Change:**
- A scene list (name, keep, fade, the cues that play it). Choosing one loads it into the form.
- **Capture, then trim:**
  - Capture takes the Attributes tab's state for its fixture (`AttributeTester.state()`: only what you touched), as
    the `*` state or as that fixture's own, replacing that target's state in the scene;
  - a layer showing a raw pattern is refused with "tag it in the Patterns tab first" (Q44);
  - the scene's contents show as a tree (target → Layer A / Layer B / Whole fixture → key), and Remove drops a key, a
    layer or a target. That is how a `layers` or `everything` scene gets only what you pick.
- Name with a suggestion (`Scene <n>`), a fade, a Keep choice (whole look / keep untouched layers / keep everything
  unset), New, Save (adds, or "Save changes" replaces in place; with a new name it renames, keeping its cues),
  Delete (asks first). "Won't play here" lists what the patch can't use (`prepare_scene`).
- **Try:** a toggle. On, the scene shows on the lasers through the override layer, as its cue would show it (over the
  look playing, Q49; a cut). A scene covers every fixture, so it goes out as one span from the first usable channel
  to the last, with unused channels between at 0 (no change to the override). Off, the tab clears the override and
  the show plays.
- The tab emits `book_edited(SceneBook, str)`. `App.save_scenes` saves, logs and calls `_fixtures_changed` (the
  player gets the book; the tab gets it back); a failed save shows in the tab.

**Acceptance:**
- A look built in Attributes, captured, saved, is in `scenes.json` and plays from its cue.
- Try shows exactly what the player would (`render_look` shared).
- Every Task 15–18 test unchanged; golden files unchanged.

**Verify:** the targeted tests (plan §7.1); `pytest -q` ×3 (1885); `ruff check .`; screenshots of the tab (plan
§7.3); the regression table (plan §7.4).

---

## Task 20 — The cue grid and blackout (D3 step 5, part 2) [careful] — DONE (1913 tests)

- Design: `docs/design/d3-scenes.md` (GUI).
- In-depth plan: `docs/plans/task-20-cue-grid.md`.
- Q43 refined: the grid gets a tester tab of its own, **Cues**, after Scenes (the Scenes tab is full at 660 px, and a
  tab that never overrides is where you watch the show).
- Q50 is new, built as an assumption: Blackout is a button in the Cues tab, dark until the next cue.

**Files:**
- New: `gui/cues_tab.py`, `tests/test_cues_tab.py`.
- Changed: `show/player.py` (`cue`), `app.py` (`scene_changed`, `playing()`, `scene_blackout()`, its own cue
  handler), `midi/key_map.py` (`KEY_NAMES`), `gui/scenes_tab.py` (`show_playing`), `gui/dmx_tester.py` (the fifth
  tab), `gui/main_window.py`, `gui/style.py` (cell marks), README, `docs/fixtures.md` §9.

**Change:**
- A Cues tab: the 4×4 sound-mode cells (LOW × HIGH) with a **Dual** toggle, and the 48 keys (built in three columns,
  see the design note), each a dropdown picking a scene or none, saved at once (`book_edited` → `App.save_scenes`).
  - A dual cell with none shows its plain cell's scene greyed (Q41).
  - Cells playing a `keep` scene are marked, so changes on top stand out from whole looks.
  - The quiet cell is marked "also plays on an audio stall" (Q45), and has no dual variant.
- The playing cue and scene are highlighted live: `ScenePlayer.cue` (the cue that started the scene), and `App`
  emits `scene_changed(cue_key, scene_name)` when the pair changes (cues, blackout, leaving DMX). A dual cue
  highlights its LOW × HIGH cell in both views. The Scenes list bolds the playing scene.
- A **Blackout** button (`App.scene_blackout()` → `player.blackout()`), only in DMX mode: dark until the next cue.

**Acceptance:**
- A key mapped in the grid is in `scenes.json` and plays.
- The grid follows sound mode live; Blackout darkens the show.
- Every Task 15–19 test unchanged; golden files unchanged.

**Verify:** the targeted tests (plan §7.1); `pytest -q` ×3 (1913); `ruff check .`; screenshots of the tab (plan
§7.3); the regression table (plan §7.4).

---

## Task 21 — Docs and v0.7.0 (D3 step 6) [mechanical] — DONE (1914 tests)

- Design: `docs/design/d3-scenes.md` (Migration step 6; "As built").
- In-depth plan: `docs/plans/task-21-docs-v070.md`.
- No new questions. The README's Creator's Commentary changes under Q28's rule (only what's factually stale).

**Files:**
- Changed: `README.md`, `pyproject.toml`, `uv.lock`, `docs/design/d3-scenes.md`, `ROADMAP.md`, `docs/AUDIT.md`,
  `PLAN.md`, `HANDOFF.md`.
- Tests: `tests/test_docs.py` (+1).

**Change:**
- The README's Scenes docs were written in Tasks 17–20 (the DMX section's Scenes part, "Make scenes", "Map cues"), and
  the "scenes come in a later version" note went in Task 17. What's left:
  - version 0.7.0; a Features bullet; `show/` in Project Structure;
  - a short "Your first show" list at the top of the Scenes part, linking the steps in order;
  - the stale Usage lines (Sound Mode and keys "MIDI note" only; scenes in the fixtures folder; DMX Late "until scenes
    arrive in v0.7.0");
  - Creator's Commentary: a v0.7.0 bullet, and "DMX mode can't play scenes yet" with the Scenes bullet goes.
- `docs/fixtures.md` §9 is complete; a test now checks its keyboard slot table against `midi.KEY_NAMES`.
- The version 0.7.0 in `pyproject.toml`, README and `uv.lock`.
- ROADMAP: D3 prep and D3 under Done (v0.7.0), D3's hardware check under Open checks.
- The design note: Interfaces in line with the code (`ScenePlayer.cue`/`rig`/`book`, `render_look`, App's scene
  names, the cue handler, `resend_cue`), migration step 6, an "As built" paragraph.
- AUDIT: P4 and I10 get Task 17's hash (`a92b202`).

**Acceptance:**
- One version everywhere; every relative link resolves; the slot table matches the keyboard.
- Goldens unchanged.

**Verify:** `pytest -q` ×3 (1914); `ruff check .`; `uv lock --check --offline`; the regression table (plan §8.4);
the README read through by hand (plan §8.5).

---

## After Task 21
- D3 is done: merging `hayden/scenes` is your call.
- Then D4 (`docs/design/d4-dynamic-sound-mode.md`): benchmarks (I8) first.

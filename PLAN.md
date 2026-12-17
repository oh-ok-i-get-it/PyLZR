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

Open questions continue the global numbering: D3's design questions are Q40–Q45 (its Q1–Q6), and Q46 is new (how
"dark" is written). Each is built as the most reversible option and marked `# ASSUMPTION(Q<n>)`, except **Q45 (what
an audio stall does in DMX mode), which you decide before Task 17**. The table is in the design note.

Every task ends with:
- `pytest -q` three runs in a row. Counts: 1658 at the start, 1732 after Task 15. Later tasks give theirs in their
  plans.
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
  - Q42: a scene is a whole look;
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

## Task 16 — The scene player, cuts only (D3 step 2) [careful]

In-depth plan written when the task starts (`docs/plans/task-16-scene-player.md`).

**Files:**
- New: `src/pylzr/show/__init__.py`, `src/pylzr/show/player.py`, `tests/test_player.py`,
  `tests/golden/scenes_cut.json` (new golden file, on purpose), `tests/test_player_golden.py`.
- Changed: `tests/test_architecture.py` (the `show` package is pure).

**Change:** `ScenePlayer(rig, book)`, Qt-free, single-threaded, used on the GUI thread:
- `go(scene)` records the scene. The change starts at the next `frame(t)`: `on_cue` has no `FrameTime`, so `go()`
  takes none (a fix to the design).
- `on_cue(cue)`: `book.for_cue` → `go()`. A cue with no scene holds the look and is logged at DEBUG once per key.
- `blackout()`: dark now, the scene forgotten.
- `frame(t)` (the `FrameSource`):
  - Only after a change (a scene, a blackout, a new rig or book) does it return every usable fixture's channels;
    otherwise `None`. A fixture's channels are its scene state rendered, or all 0 when the state has
    `blackout: true`.
  - Channels it wrote before that no longer belong to a usable fixture (removed from the patch, or with a problem)
    are set to 0 once, so nothing stays lit outside the patch.
- **Preparing a scene** (on `go`, `set_rig`, `set_book`), per usable fixture:
  - `state_for(name)`;
  - keys the fixture's renderer doesn't support are dropped;
  - extras whose value doesn't fit the fixture's attribute (`renderer.attributes.validate`) are dropped;
  - both are reported in `unsupported()` (per fixture, for the UI) and logged once per scene and fixture. The
    render then can't fail on content, so a scene never triggers the source-failure emergency stop.
- `set_rig` / `set_book` re-prepare the current scene. If the new book no longer has it, the look holds until the
  next cue.

**Acceptance:**
- Golden frames for two Gruolins over a cue sequence (cut, hold, a key cue, blackout, a new rig): exact
  `{channel: value}`.
- `*` + override merge, unsupported reporting, an unknown cue holds, `None` while unchanged.
- A removed fixture's channels go to 0 once.
- `show/` imports no Qt and no other app layer.

---

## Task 17 — Playback in the app (D3 step 3) [careful]

**Decide Q45 first** (design note): what an audio stall does in DMX mode. Built as by default:
- the quiet cue's scene, through the cue map: no new code, since the stall already sends the quiet cue (Task 6);
- with the starter book (Q46) that is the Blackout scene;
- a quiet cue with no scene holds the look.

**Files:**
- Changed: `app.py`, `README.md` (the DMX section: DMX mode plays scenes; until Tasks 19–20, write `scenes.json` by
  hand, `docs/fixtures.md` §9), `docs/fixtures.md` (drop §9's "from v0.7.0" line).
- Tests: `test_app.py`, `test_main_window_dmx.py`, `test_safety.py`.

**Change:**
- `App` builds `self.player = ScenePlayer(library.rig(), library.scenes)`, installs `player.frame` as the DMX frame
  source and `player.on_cue` as the DMX cue handler, and calls `set_rig` / `set_book` in `_fixtures_changed`.
- **Leaving DMX mode:** `player.blackout()`, so the base layer is dark on the next `start()` and the old look never
  flashes up.
- **Entering DMX mode** with sound mode on: `engine.sound_mode.reset()`, so the next averaging window sends the
  current mode's cue and its scene plays (sound mode only sends on change).
- Startup: a broken `scenes.json` is logged with the other fixture problems (already, through `library.problems`).

**Acceptance:**
- In DMX mode, a `ModeCue` changes the sent frame to its scene, and a `KeyCue` likewise.
- In MIDI mode, nothing reaches DMX.
- The tester's override still wins.
- Leaving and re-entering DMX starts dark until a cue.
- A stall in DMX mode plays the quiet cue's scene (Q45).
- The emergency stop and close still black out.
- Headless `App()` + `start()` in DMX mode with a `scenes.json` plays a cue.

**Hardware check (you):** two Gruolins (or one, patched twice), a hand-written `scenes.json` with four scenes on mode
cues, one on a key, and a Blackout scene on `K46` (SPACE). Your file replaces the starter book, so map SPACE yourself.
Sound mode switches looks, the keyboard plays its scene, SPACE blacks out, and the tester still overrides.

---

## Task 18 — Fades (D3 step 4) [careful]

Q40 (fades in D3) is built as yes: this task. Dropping it to D4 leaves Tasks 15–17 and 19–21 unchanged.

**Change:**
- `go()` starts a fade of the scene's `fade` seconds from the look being shown, which may itself be mid-fade, to the
  scene's.
- The fade runs in attribute space, then renders, so binding limits and safety hold on every frame:
  - continuous and bipolar values interpolate linearly on `FrameTime.seconds`;
  - options, patterns, power, events and the extras that aren't numbers switch at the start.
- `frame(t)` renders every tick while a fade runs, then returns `None`.
- A fixture going to or coming from `blackout: true` cuts.
- What a key set on only one side does is a question for the task's plan. The renderer has no default in attribute
  space, so the likely answer is that it switches at the start.

**Acceptance:**
- Golden frames at t = 0, mid and end, for a fade and for a cue arriving mid-fade.
- `dt` jitter doesn't change a fade's length.
- DMX Late stays 0 for two Gruolins.

---

## Task 19 — The Scenes tab (D3 step 5, part 1) [careful]

Q43 (where scenes are edited) is built as a fourth tab in the tester window, next to Attributes. It uses the same
override layer for trying a scene.

**Change:**
- A scene list.
- **Capture:**
  - it takes the Attributes tab's state for the chosen fixture (`AttributeTester.state()`), as the `*` state or as
    that fixture's own;
  - a layer showing a raw pattern is refused with "tag it in the Patterns tab first" (Q44).
- Name with a suggestion, a fade, Save (adds or replaces in place), Rename, Delete (asks first).
- **Try:** shows the scene on the laser through the override layer, like the other tabs. The override takes one
  channel range today (`set_test_values(start, values)`), and a scene covers every fixture, so the task's plan
  decides how: a dict form of the override, or one fixture at a time.
- The tab emits `book_edited(SceneBook, str)`. `App.save_scenes` saves, logs and emits `fixtures_changed`; a failed
  save shows in the tab.

---

## Task 20 — The cue grid and blackout (D3 step 5, part 2) [careful]

**Change:**
- In the Scenes tab, a cue grid: the 4×4 mode cells (LOW × HIGH) with a dual toggle, and the 48 keys. Each cell picks
  a scene or none. A dual cell with none shows its plain cell's scene greyed (Q41).
- The quiet cell is marked "also plays on an audio stall" (Q45).
- The playing cue and scene are highlighted live (a `scene_changed` signal from `App`).
- A **Blackout** button (`App.scene_blackout()` → `player.blackout()`), active in DMX mode.

---

## Task 21 — Docs and v0.7.0 (D3 step 6) [mechanical]

- README: a "Scenes" section (making scenes, the cue grid, the stall, the tester still overriding); the DMX section's
  "scenes come in a later version" note goes.
- `docs/fixtures.md` §9 final; the version 0.7.0 in `pyproject.toml`, README and `uv.lock`.
- ROADMAP: D3 under Done.
- The design note's "As built".

---

## After Task 21
- D3 is done: merging `hayden/scenes` is your call.
- Then D4 (`docs/design/d4-dynamic-sound-mode.md`): benchmarks (I8) first.

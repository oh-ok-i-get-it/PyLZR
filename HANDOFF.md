# Handoff

## Current state

Branch `hayden/dyanmic-sound-mode`, from `main` at `5c6f8d2`. That is PR #22 merged: `hayden/scenes` (D3, Tasks
15–21, v0.7.0). Suite at the start: **1914 passed** (the count Task 21 ended on).

**D4 planning step, not committed yet** (29 Dec 2026):
- `PLAN.md`, rewritten: Tasks 22–28, one per migration step of `docs/design/d4-dynamic-sound-mode.md` (benchmarks,
  the worker, the hop and features, modulations in the file, playing them, their table, docs and v0.8.0). The D3
  plan is in `git show 5c6f8d2:PLAN.md`.
- `docs/plans/task-22-benchmarks.md`: the in-depth plan for Task 22 (benchmarks behind `PYLZR_BENCH=1`, audit I8;
  +5 tests → 1919). Tasks 23–28 get theirs when they start.
- `docs/design/d4-dynamic-sound-mode.md`, brought up to date with D3 as built:
  - a table of every call into the engine from another object (`App`, `KeyboardMapper`, `MainWindow`, DMX's cue
    handler), and what each becomes once the worker owns sound mode (Task 23);
  - DMX cues reach the scene player on the GUI thread, queued by `App` (the player stays single-threaded);
  - `ScenePlayer.frame` returns None while nothing changes: with modulations it renders every frame;
  - the modulation table goes in the tester's Scenes tab, not Settings (Q57, new);
  - the benches go in `tests/bench/`, not `tests/bench_*.py` (any shell can run the folder);
  - migration steps 0–6 name Tasks 22–28, with current line references;
  - the questions renumbered Q51–Q55 (Q54, the stall, decided in D2.5), and Q56 (when a bench fails) new.
- `ROADMAP.md`: D4 names its tasks. `docs/AUDIT.md`: I1, I7, I8 and P8 point at their PLAN tasks; P4 cites Q54.
- Tried while planning (scratchpad, not kept): chunk-to-cue latency through today's engine is 0.51 ms median with
  the GUI idle and 16.7 ms median (41 ms p95) with the GUI thread busy 40 ms in every 50. That gap is what Task 23
  removes, and what Task 22's latency bench measures.

To decide (questions in `docs/design/d4-dynamic-sound-mode.md`):
- Before Task 24: Q51 (hop 1024 or 512), Q52 (the feature set), Q55 (`count_rate` in hops or seconds).
- Before Task 25: Q53 (modulations per scene or global).
- Before Task 27: Q57 (where the modulation table lives).
- Built as an assumption in Task 22: Q56 (a bench fails only past a ceiling).

**Task 21 (docs and v0.7.0) is committed as `f1be354` and merged (PR #22, `5c6f8d2`). With it D3 is done: v0.7.0.**
Plan (committed as `022e79e`): `docs/plans/task-21-docs-v070.md`. Suite: **1914 passed** (1913 + 1, as planned).
- README: version 0.7.0; a "Scenes in DMX mode" Features bullet; `show/` in Project Structure; a "Your first show"
  list at the top of the Scenes part (patch, tag, make scenes, map cues, Sound Mode on in DMX mode), linking the
  sections; the Usage lines for Sound Mode, keys, Saved Settings and DMX Late; Creator's Commentary under Q28's rule
  (a v0.7.0 bullet; "DMX mode can't play scenes yet" and the Scenes bullet gone; the MIDI recommendation kept, plan
  9.1).
- Version 0.7.0 in `pyproject.toml`, README and `uv.lock` (`uv lock --offline`: one line; `uv lock --check
  --offline` passes). The local `.venv` was synced (`uv sync --offline --inexact`): `pylzr.__version__` says 0.7.0.
- `docs/design/d3-scenes.md`: Interfaces in line with the code (`render_look`; `ScenePlayer.cue`, `rig`, `book`; an
  App block; the cue handler `App._play_cue`; `resend_cue` on entering DMX), migration step 6 built, an "As built"
  paragraph, the hardware line.
- ROADMAP: D3 prep and D3 under Done (v0.7.0); D3's hardware check under Open checks; Next starts at D4; Folders
  names `scenes.json`. AUDIT: P4 and I10 get `a92b202`.
- `tests/test_docs.py`: `test_the_key_slot_table_matches_the_keyboard`.

Results (Task 21):
- `pytest -q`: 1914 passed, three runs in a row (22.7 s each), with `PYTHONDONTWRITEBYTECODE=1`. `ruff check .`:
  clean. `tests/golden/` unchanged.
- Regression table (plan §8.4, `scratchpad/regress21.py`): all 5 rows caught; every file restored byte for byte.
- By hand: all 21 in-page links in the README land on a heading (checked against GitHub's heading slugs); the grep
  of plan §8.5 finds only history and the v0.6.0 rows.
- Line endings: the working tree mixes them (`README.md`, `docs/AUDIT.md`, `pyproject.toml`, `uv.lock` and
  `tests/test_docs.py` are LF; most other files CRLF; the index is LF throughout). Every edit kept each file's own.
- **Hardware check (D3, Tasks 17–20): not run yet.** Nothing here drove a real laser, node or MIDI port.

**Task 20 (the cue grid and blackout) is committed as `5170e58`.** Plan (committed as `cb21d47`):
`docs/plans/task-20-cue-grid.md`. Suite: **1913 passed** (1885 + 28, as planned).
- A fifth tester tab, **Cues** (Q43 refined: the Scenes tab is full): the 4×4 sound-mode cells with a Dual toggle and
  the 48 keys, each a dropdown saved at once through `App.save_scenes`. Dual cells with none show their plain
  cell's scene greyed, in brackets (Q41); keep scenes (blue text) and the quiet cell (dashed, Q45) are marked.
- Live: `ScenePlayer.cue` (the cue that started the scene) and `App.scene_changed(cue_key, scene_name)`, emitted only
  when the pair changes; `App.playing()` for a tester opened later. The playing cell is outlined green (a mode cue's
  cell in both views), and the Scenes list bolds the playing scene.
- New Q50, built as an assumption: a Blackout button in the Cues tab (`App.scene_blackout()`, DMX mode only), dark
  until the next cue.
- `midi.KEY_NAMES` labels the keys.

Results (Task 20):
- `pytest -q`: 1913 passed, three runs in a row (21.5 s each), with `PYTHONDONTWRITEBYTECODE=1`. `ruff check .`:
  clean. `tests/golden/` unchanged.
- **Beyond the plan:** the keys are in **three columns of 16**, not four of 12. At the tester's width (664 px), four
  columns didn't fit at all at first (the dropdowns' minimum made the page 736 px wide, cutting off the right-hand
  column); shrunk to fit, each dropdown was about 100 px and most scene names were cut short. Three columns give
  about 150 px, as wide as the mode cells; the tab scrolls about 200 px. The plan and the design note say so. Also a
  "Keys play while Sound Mode is off" note on the Keys card, and the quiet cell's tooltip has no "(Q45)" (no
  question numbers in the UI).
- Screenshots (plan §7.3, offscreen at 660 px, `scratchpad/shots20.py`): plain, dual (greyed fallbacks, the quiet
  cell disabled), a playing mode cell and key cell, keep cells in blue; checked by eye.
- Regression table (plan §7.4, `scratchpad/regress20.py`): all 13 rows caught. Every file was restored byte for
  byte (`git diff --stat` identical before and after).
- **Hardware check (plan §7.5, with Tasks 17–19's): not run yet.** Nothing here drove a real laser, node or MIDI port.

**Task 19 (the Scenes tab) is committed as `886a701`.** Plan (committed as `50c9acb`):
`docs/plans/task-19-scenes-tab.md`. Suite: **1885 passed** (1843 + 42, as planned).
- A fourth tester tab, Scenes: a scene list and a form (name with a suggestion, fade, keep), Capture from the
  Attributes tab (for `*` or one fixture), then trim (Remove a key, a layer or a target), Save / Save changes (a new
  name renames), Delete (asks first), and Try.
- Try sends the scene as one override span over every usable fixture (gaps at 0), rendered as the player would
  (`render_look`, new in `show/`, shared with `ScenePlayer.frame`). Off, the tab clears the override and the show
  plays.
- New Q49, built as an assumption: Try shows a `keep` scene over the look the player shows now.
- `App.save_scenes(book, change)` saves, logs and refreshes the player and the tab. Mapping scenes to cues stays by
  hand until Task 20's grid.

Results (Task 19):
- `pytest -q`: 1885 passed, three runs in a row (80.7 s, 81.2 s, 69.6 s: the machine was busy all session, every
  test about three times slower than usual, none slow on its own), with `PYTHONDONTWRITEBYTECODE=1`. `ruff check .`:
  clean. `tests/golden/` unchanged.
- **A flaky Task 18 test, found here and fixed:** one early run failed once and then passed eight times. Stressing
  the suspect, `test_a_fade_stays_inside_the_source_budget` (real clock, worst frame against the 10 ms budget),
  gave 19 failures in 300 on the busy machine: a pause by the OS lands on one frame. It now times each pull itself
  and checks the median against a tenth of the budget: 0 failures in 300, and it still fails when the player sleeps
  2 ms a frame.
- **Beyond the plan:** `style.py` gives `QDoubleSpinBox` the input style (`QSpinBox` rules didn't reach it). The
  tab's list is a fixed 104 px (about four scenes; it scrolls) and the contents tree takes the room left, so the
  whole form shows at the window's 660 px; the screenshots (plan §7.3) showed the buttons below the fold before.
- Tests made stronger by the regression table: #14 also removes a three-key layer (the one-key layers couldn't tell
  "drop the first key" from "drop the layer"); #9's first capture has a colour the last lacks (so a merge shows);
  #36 also pins dark fixtures to an all-0 footprint (the player uses `render_look`, so comparing the two alone proves
  nothing).
- Regression table (plan §7.4, `scratchpad/regress19.py`): all 14 rows caught after the #14 fix. Every file was
  restored byte for byte (`git diff --stat` identical before and after) and its `__pycache__` cleared.
- **Hardware check (plan §7.5, with Tasks 17–18's): not run yet.** Nothing here drove a real laser, node or MIDI port.

**Task 18 (fades) is committed as `4ac7d06`.** Plan (committed as `d0f6a60`): `docs/plans/task-18-fades.md`.
Suite: **1843 passed** (1816 + 27; the plan said 26 and 1842, but its table has 22 rows of pure tests, not 21: the
plan is corrected).
- A scene's `fade` plays: numbers (and numeric extras) move in a straight line on `FrameTime.seconds`; options,
  patterns, power and the rest switch at the start; dark cuts both ways. In attribute space, rendered every frame.
- A fade starts from the look on the laser (new `ScenePlayer.displayed`, the states of the last frame sent), not from
  `shown` (the target keep modes merge over).
- New Q48, built as an assumption: a key on only one side of a fade switches at the start.
- The scene playing doesn't restart its fade on a second `go()`; `set_rig`/`set_book` keep a running fade's timing.
- Only `show/player.py`, its tests and the docs change; a new golden file `tests/golden/scenes_fade.json`.

Results (Task 18):
- `pytest -q`: 1843 passed, three runs in a row (16.80 s, 17.64 s, 18.48 s), with `PYTHONDONTWRITEBYTECODE=1`.
  `ruff check .`: clean. `tests/golden/`: `scenes_cut.json` unchanged; `scenes_fade.json` new, checked by hand (plan
  §7.3): step 3 has Glide's colour with Red scan's size and scan speed; step 4's size channel is exactly halfway (153
  between 102 and 204); Laser R's `pos_x@b` (only in the start) is at the centre, 128, from step 3 on (Q48); step 10 is
  white with step 9's size; step 12 equals Flash over Glide rendered directly; step 14 is all 0.
- **One small addition beyond the plan:** `go()` starts no fade when nothing is lit on the laser or the target lights
  nothing, so the first scene, a scene after a blackout and a fade to Blackout are plain cuts and `fading` stays False
  (the plan's "dark cuts both ways", made exact; #14, #15 and #17 check `fading` too).
- Two test fixes on the first run, not player bugs: the Gruolin's size channel goes up as the size goes down (the DMX
  test now checks a steady move either way), and `start()` emits `frame_overrun(0)` by design (the budget test expects
  just that one).
- Speed (measured, not a test): a fade frame for two Gruolins takes 0.10 ms (best of 5 × 1000), against the 10 ms
  budget; the plan estimated 0.08 ms.
- Regression table (plan §7.5, `scratchpad/regress18.py`): all 14 rows caught. Breaks inside `blend` are caught by the
  `blend` tests, the golden file and the tests that check numbers directly (#10, #12, #21, the DMX glide), not by #7,
  whose expected frames use `blend` itself. Every file was restored byte for byte (`git diff --stat` identical before
  and after) and its `__pycache__` cleared.
- **Hardware check (plan §7.6, with Task 17's): not run yet.** Nothing here drove a real laser, node or MIDI port.

**Task 17 (playback in the app) is committed as `a92b202`.** Its hardware check (plan §7.6) isn't recorded here
yet: please add what you saw (or run it with Task 18's, plan §7.6). Plan (committed as `415c10d`):
`docs/plans/task-17-playback-in-the-app.md`. Suite: **1816 passed** (1797 + 19, as planned).
- **Q45 decided (20 Dec 2026): an audio stall in DMX mode plays the quiet cue's scene**, through the cue map (no new
  code). With the starter book that is Blackout.
- `App.player`, installed as DMX's frame source and cue handler, told about every fixture change.
- Leaving DMX mode blacks the player out; that also makes DMX resume dark after an emergency stop.
- Entering DMX mode calls a new `AudioEngine.resend_cue()` after `start()`: with sound mode on, the current cue's
  scene plays at once. PLAN said `sound_mode.reset()`, which waits a window and, during a stall, never plays the quiet
  scene. The design note and PLAN are fixed.
- `DMXOutput.send`'s debug line names "not sending" instead of "no scene player yet".
- README gets a Scenes section in DMX Output. Then the hardware check (plan §7.6), yours.

Results (Task 17):
- `pytest -q`: 1816 passed, three runs in a row (16.17 s, 16.06 s, 15.94 s), with `PYTHONDONTWRITEBYTECODE=1`.
  `ruff check .`: clean. `tests/golden/` unchanged.
- **Deviation, found by the suite:** the plan had the player build its own rig. The first full run failed
  `test_each_fixtures_refresh_builds_one_rig` (audit I10: one `library.rig()` per refresh). Fixed on the first try:
  `App.rig` is built once in `_build` and in each `_fixtures_changed`, and the player, the Fixtures list
  (`MainWindow._show_fixtures`) and the tester (`_open_dmx_tester`) all use it. So `gui/main_window.py` changed too
  (two lines), and I10's audit row says where the rig lives now. The plan's §9 and §3 are corrected.
- Only `app.py` wires the player (`set_frame_source`, `set_cue_handler`); nothing else in `src/` does.
- Startup cost (measured, not a test): `library.rig()` plus `ScenePlayer(…)` on a two-laser patch took about
  0.002 ms (renderers are cached by the library).
- Regression table (plan §7.5, `scratchpad/regress17.py`): all 12 rows caught (the plan's 11, plus "the window builds
  its own rig again"). Every file was restored byte for byte (`git diff --stat` identical before and after) and its
  `__pycache__` cleared.
- Small additions beyond the plan: the README's Scenes part has a laser-safety note (a scene lights the lasers the
  moment its cue comes), and #14 also checks that closing the tester brings the scene back.
- **Hardware check (plan §7.6): not run yet.** Nothing here drove a real laser, node or MIDI port.

**Task 16 (the scene player, cuts only, with keep modes) is committed as `38944d1`.** Plan (committed as
`4460d72`): `docs/plans/task-16-scene-player.md`. Suite: **1797 passed** (1732 + 65, as planned).
- **Q42 decided (17 Dec 2026): keep modes, per scene.** `Scene.keep` is `nothing` (default: a whole look), `layers`
  (untouched layers and unset whole-fixture settings keep what they show) or `everything` (every unset key keeps).
  A small follow-up to Task 15's `scenes.py`, file format (written only when not `nothing`) and `docs/fixtures.md` §9.
- A new pure package `show/`:
  - `prepare_scene(rig, scene, shown) → Prepared`: the scene merged over the look shown, as `keep` says; content a
    fixture can't use (keys, options, extras with a bad value) is dropped, and the scene's own is listed;
  - `ScenePlayer`: starts dark; keeps the look shown and the look each scene went over; `go`/`on_cue`/`blackout`
    prepare; `frame(t)` renders only after a change; stale channels go to 0 once.
- A new golden file, `tests/golden/scenes_cut.json`.
- New question Q47, built as an assumption: a `keep` scene after a blackout keeps nothing. The design note gained the
  planning fixes (its "Updated 17 Dec 2026" list), and PLAN Tasks 18–20 note what keep modes mean for them.
- Found while checking the baseline: `pytest -q` at `a39d696` gave 2 failures in `test_library.py` (`save_scenes`).
  The cause was a stale `fixtures/__pycache__/library.cpython-312.pyc` left by Task 15's regression script. Its
  break (`self.folder / SCENES_FILE`) is the same length as the real line (`self._target(SCENES_FILE)`), and the
  restore landed in the same second, so Python kept the cached bytecode. The committed code is right. Deleting that
  cache file gives 1732 passed. From Task 16 on, the regression scripts run with `PYTHONDONTWRITEBYTECODE=1` and clear
  the touched package's `__pycache__` after each restore. **Another working copy that ran `regress15.py` may have the
  same stale file.**

Results (Task 16):
- `pytest -q`: 1797 passed, three runs in a row (15.53 s, 15.54 s, 16.20 s), with `PYTHONDONTWRITEBYTECODE=1`.
  `ruff check .`: clean. `tests/golden/`: only `scenes_cut.json` new; the old files unchanged.
- The new golden file was checked by hand (plan §7.3):
  - steps 1, 11 and 13 are all 0, and so are step 16's channels 1–72;
  - in step 3 the two lasers differ only in channel 8 (colour a: red 8, blue 24) and channel 23 (`pos_x@b`: 128,
    115);
  - power is 255, the pattern 64/15, and size 0.6 gives 102, as `gruolin_renders.json`'s inverted size channel
    (half 128) and the binding's colours give;
  - step 5 keeps channels 1–19 of step 3, and layer b is pattern 0/6 in blue, with Laser R's position back at 128;
  - step 6 differs from step 5 only in channels 8 and 25 (white, 4);
  - step 14's power is 0;
  - step 16's EL-400 run has 9 values, and step 18 has nothing on 1–72.
- Nothing in `src/` outside `show/` imports the player.
- Speed (1000 runs each, measured, not a test): the frame after a `go()` on two Gruolins took 0.065 ms; preparing
  All white over Red tunnel took 0.016 ms.
- Regression table (plan §7.6, `scratchpad/regress16.py`): all 28 rows caught, each failing its named tests. Every
  file was restored byte for byte and its `__pycache__` cleared. One row first showed as missed: the script's
  regex cut the test id `[dual falls back]` at its first space. Rerun with a fixed match, it was caught.
- Manual check: none (nothing plays the player until Task 17).
- Deviations from the plan:
  - the shared rigs and `BOOK` live in a new `tests/player_rigs.py`, used by both `test_player.py` and
    `test_player_golden.py` (the plan put them in `test_player.py`);
  - the architecture tests share a `heavy_modules_loaded(package)` helper, which the fixtures test now uses too;
  - two tests check a little more than their rows: #7 also checks the order of `unsupported` (rig order, then
    unknown targets), and #47 checks the power channels in the frame (Laser R kept power on; Laser N has none).

**Task 15 (the scene file, `scenes.json`) is committed as `a39d696`.** Plan: `docs/plans/task-15-scene-file.md`.
Suite: 1732 passed (1658 + 74, as planned).

What changed (Task 15), as in the plan's §2:
- New `fixtures/scenes.py` (pure):
  - the cue keys (`cue_key`, `parse_cue_key`, `CUE_KEYS`: 79, canonical order);
  - `Scene` (name, `states` by target, `fade` 0–60 s; core values checked, extras by form; `state_for`);
  - `SceneBook` (unique names, cues in `CUE_KEYS` order in the scenes' spelling, `for_cue` with the dual fallback
    ASSUMPTION(Q41), `with_scene`/`without`/`with_cue`);
  - `load_scenes`/`read_scenes`/`write_scenes`;
  - `STARTER` (ASSUMPTION(Q46)).
- `fixtures/errors.py`: `SceneError`.
- `fixtures/library.py`: `scenes` (missing or unreadable → `STARTER`), `save_scenes`, `SCENES_FILE`.
- `fixtures/__init__.py`: exports.
- `core/cues.py`: `SPACE_KEY = 46`; `midi/key_map.py` asserts it is SPACE.
- `docs/fixtures.md`: the tree, the event kind, a new §9 with the keyboard's slots and an example.
- Tests:
  - new `test_scenes.py` (68);
  - `test_library.py` +4;
  - `test_docs.py` +1 (the scenes example);
  - `test_architecture.py` +1 (`fixtures/` uses only `core.cues`/`core.clock` from `pylzr.core`).

Results (Task 15):
- `pytest -q`: 1732 passed, three runs in a row (15.61 s, 15.54 s, 15.49 s). `ruff check .`: clean.
  `tests/golden/` unchanged.
- `git grep -i scene src/pylzr/app.py src/pylzr/gui` finds only an old comment: nothing plays scenes yet.
- Regression table (plan §7.4, `scratchpad/regress15.py`): all 15 rows caught (exit 1, the named test failing).
  Every file was restored byte for byte (`git diff --stat` identical before and after).
- The doc's keyboard-slot table was checked against `key_map._KEYS`.
- Manual check (plan §7.5, optional) **not run**.
- No deviation from the plan. One small fix along the way: the plan's `KeyCue(17, 'w')` example names the wrong key
  (slot 17 is `t`). The test uses `t`; the name isn't compared, so nothing else changes.

**D3 planning step, committed as `2bc4fe8`:**
- `PLAN.md`, rewritten: Tasks 15–21, D3's six migration steps (the GUI in two tasks). The D3 prep plan is in
  `git show 1542541:PLAN.md`.
- `docs/plans/task-15-scene-file.md`: the in-depth plan for Task 15 (`scenes.json`, +74 tests → 1732). Tasks 16–21
  get theirs when they start.
- `docs/design/d3-scenes.md`, brought up to date with D3 prep as built and with what reading the code turned up:
  - the dual cue's key `L2H0D`;
  - extras checked by form in the file and by kind in the player, so content can't trigger the emergency stop;
  - `go(scene)` without a time;
  - the player zeros channels that are no longer patched;
  - `App` blacks the player out on leaving DMX mode and resets sound mode on entering it;
  - "dark" written as `"blackout": true`, with a starter book (Q46, new);
  - the questions renumbered Q40–Q45.
- `docs/AUDIT.md`:
  - P11, I3 and I10 give `7a4bbdb`, and I4 gives `4bd741f` (they said "commit pending review");
  - plan change 4 (D3 prep first) is done;
  - P4 points at Q45.
- `ROADMAP.md`: D3 prep merged; D3 names its tasks. `safety-phase.md` Q15 points at Q45.

To decide (questions in `docs/design/d3-scenes.md`):
- **Q45:** decided 20 Dec 2026: an audio stall in DMX mode plays the quiet cue's scene (no new code). With no quiet
  scene the look holds; with the starter book (Q46) it is a blackout.
- Built as assumptions in Task 15: Q41 (all 79 cues; a dual cue falls back to its plain one), Q44 (no raw patterns),
  Q46 (`"blackout": true`; the starter book maps the quiet cue and SPACE to Blackout). Q42 (a scene is a whole look)
  was decided on 17 Dec 2026: keep modes, per scene, built in Task 16.
- Later tasks: Q40 (fades in D3: Task 18), Q43 (the Scenes tab and the cue grid in the tester: Tasks 19–20).

**Task 14 (the pull-model frame clock, I4) is committed as `4bd741f`** and merged with PR #21. Its plan:
`da558bc` (`docs/plans/task-14-frame-clock.md`). Suite: 1658 passed (1621 + 37, as planned). With it, D3 prep is done.

What changed (Task 14), as in the plan's §2:
- New `core/clock.py` (pure): `FrameTime(seconds, frame, dt)`, `FrameClock` (`now` injectable; `seconds` never goes
  back; ASSUMPTION(Q39): `start()` restarts it), `FrameSource`.
- `dmx/universe.py`: `set_channels({channel: value})`, all or nothing, ints only.
- `dmx/dmx_output.py`:
  - `set_frame_source`, and the `clock=` keyword;
  - `_tick` asks the source (not while an emergency stop is in force), then sends;
  - a failure holds the last look, and 3 in a row call `panic()`;
  - a source over `SOURCE_BUDGET_MS` (10) is counted: `frame_overrun(late frames since start())`, and `start()`
    emits 0 (ASSUMPTION(Q37));
  - the first failure and the first late frame after each `start()` are logged.
- `gui/settings_panel.py`: a "DMX Late" readout in Performance (`set_dmx_late`). `gui/main_window.py` wires it.
- README: "Performance → DMX Late".
- Nothing installs a source yet: D3 does.
- Tests: new `test_clock.py` (7); `test_dmx_universe.py` +12; `test_dmx_output.py` +15; `test_settings_panel.py`,
  `test_main_window_dmx.py` and `test_architecture.py` +1 each.

Results (Task 14):
- `pytest -q`: 1658 passed, three runs in a row (16.53 s, 16.67 s, 16.15 s). `ruff check .`: clean.
  `tests/golden/` unchanged.
- `git grep set_frame_source src` finds only the definition (and the docstring).
- Regression table (plan §7.4, `scratchpad/regress14.py`): all 13 rows, 15 test runs, caught as test failures (exit
  1, not an import error). Every file was restored byte for byte (`git diff --stat` identical before and after).
- Manual check (plan §7.5, optional) **not run**.
- No deviation from the plan, except `test_start_emits_zero_overruns`: its source is late on every frame, so it checks
  `[0, 1, 0, 1]` (each start emits 0, then counts its first, late, frame).

**Task 13 (the app object, I3 with I10 and P11) is committed as `7a4bbdb`.** Plan: `docs/plans/task-13-app-object.md`.
Suite: 1621 passed (1596 + 25, as planned).

What changed (Task 13), as in the plan's §2:
- New `src/pylzr/app.py`: `App(QObject)` and `APP_KEYS`.
  - It owns the store, the library, MIDI, discovery, DMX, the switch, the engine, the key mapper, the emergency
    stop's registrations and the SPACE arm (moved word for word).
  - `startup_log`: what `__init__` logged, which the window replays into its console.
  - `start()` applies the saved settings through `_apply_…` methods that don't save, then emits `settings_applied`.
    `shutdown()` runs the close order and is idempotent.
  - The commands and signals are those in the plan's table.
- `gui/main_window.py`: `MainWindow(app)`, a view.
  - It shows `settings_applied` with its panels' signals blocked.
  - It keeps the display-only keys (Q35) and the tester.
  - `_show_fixtures` builds one rig (I10).
  - `closeEvent` calls `app.shutdown()`, then closes the tester.
- `dmx/discovery.py` (P11): `set_watching` and `_update_drain`. The 50 ms read timer runs only while a search runs or
  in DMX mode.
- `__main__.py`: `App(safety=)` → `MainWindow(app)` → `app.start()` → `show()`.
- Tests:
  - new `test_app.py` (20);
  - `test_discovery.py` +3, and the ping test sets watching first;
  - +1 each in `test_main_window_fixtures.py` (I10) and `test_settings_store.py` (a restart writes nothing);
  - `'app'` is in `test_architecture`'s `OTHER_LAYERS`;
  - `conftest` (`make_window` builds an `App`; the network fakes patch `pylzr.app`), `helpers.WindowHarness`
    (through `window.app`; it also deletes the app);
  - 149 `w.<subsystem>` uses became `w.app.<subsystem>`;
  - `test_safety`: the class swap is on the app; the `main()` stub records `qapp, App, window, start, show`.

Results (Task 13):
- `pytest -q`: 1621 passed, three runs in a row (16.53 s, 16.94 s, 18.32 s). `ruff check .`: clean.
  `tests/golden/` unchanged.
- No `<window>.<subsystem>` left in the tests (`git grep`), and `main_window.py` builds no subsystem.
- Regression table (plan §7.4, `scratchpad/regress13.py`): all 13 rows, 16 test runs, caught. Every file was restored
  byte for byte (`git diff --stat` identical before and after).
- Manual check (plan §7.5, optional) **not run**.

Deviations from the plan (also in the design note's "As built"):
- Built in one pass, not six green steps: no interim aliases. The suite passed unchanged in count (1596) right after
  the move, before any new test.
- `main_window.py` imports `App` only for type hints: `pylzr.app` imports `gui.settings_store`, which loads the `gui`
  package, so a runtime import would go in a circle.
- The regression table was corrected in the plan (§7.4):
  - the "no replay" row can only be caught by the no-input test, since fixture problems are now logged in
    `start()`, after the window's handler is attached;
  - the "recorder left attached" row is caught by `test_app.py` #6;
  - #18 checks that a second `shutdown()` reaches no subsystem, since each close is already idempotent and sends
    nothing extra.

**Task 12 (cues instead of MIDI note numbers, I2) is committed as `fb86399`.** Plan: `docs/plans/task-12-cues.md`.
Suite: 1596 passed (1535 + 61, as planned).

What changed (Task 12), as in the plan's §2:
- New `core/cues.py`: `ModeCue(low, high, dual)`, `KeyCue(index, name)`, `Cue`. They are frozen and hashable. Modes
  outside 0–3 are refused, and so is a dual quiet cue.
- `core/protocols.py`: `CueOutput.send(cue)` replaces `NoteOutput`. `OutputSwitch.send` replaces `press_note`.
- `midi/midi_output.py`:
  - `MODE_NOTES`, `note_for(cue)`, `BLACKOUT_NOTE` (moved from `key_map`);
  - `MIDIOutput.send(cue)`, which carries ASSUMPTION(Q21): only the quiet cue asks not to be repeated;
  - `press_note` kept as the note-level method.
- `midi/key_map.py`: `key_cue(qt_key)`. The keyboard sends `KeyCue`s and logs `Key: q`.
- `analysis/sound_mode.py`: `MODE_MAP` gone. It sends `ModeCue`s and logs `SoundMode: LOW=2 HIGH=0 | DualMode=2`
  (Q31).
- `dmx/dmx_output.py`: `send(cue)` and `set_cue_handler()`. The handler is called only while sending; with none,
  the cue is logged at DEBUG.
- `engine.py`: types.
- Tests:
  - new `test_cues.py` (15);
  - new sections in `test_midi_output.py` (38), `test_dmx_output.py` (+4), `test_key_map.py` (+2),
    `test_sound_mode.py` (+1), `test_architecture.py` (+1);
  - the test doubles in `test_sound_mode.py`, `test_key_map.py`, `test_output_switch.py` and `test_engine.py`
    record cues (`test_engine`'s `notes` is now `note_for` of each cue).

Results (Task 12):
- `pytest -q`: 1596 passed, three runs in a row (14.93 s, 14.83 s, 15.09 s). `ruff check .`: clean.
  `tests/golden/` unchanged; the golden pipeline test passes unchanged.
- `git grep` finds `press_note` only in `midi_output.py` and `test_midi_output.py`, and no `NoteOutput`, `MODE_MAP`,
  `_KEY_TO_NOTE` or `_FIRST_NOTE` in `src/` or `tests/`.
- Regression table (plan §7.5, `scratchpad/regress12.py`): all 10 rows caught. Every file was restored byte for byte
  (`git diff --stat` identical before and after).
- One deviation from the plan's order: `key_cue()` came in step 2, not step 4, since the `BLACKOUT_NOTE` test needs
  it. Nothing else differed.
- Manual check (plan §7.6, optional) **not run**: MIDI mode with SoundSwitch.

The planning step (now committed as `54c6321`):
- `PLAN.md`, rewritten: Tasks 12–14, the three D3 prep refactors (I2, I3, I4). The old plan is in
  `git show f5f4232:PLAN.md`.
- `docs/plans/task-12-cues.md`: the in-depth plan for Task 12 (cues instead of MIDI note numbers). Tasks 13 and 14
  get theirs when they start.
- `docs/design/cue-abstraction.md`: brought up to date with D2.5.
  - The SPACE repeat rule (Q21) moves into `MIDIOutput.send`.
  - `MIDIOutput.press_note` stays as the note-level method.
  - The questions are numbered Q29–Q31.
- `docs/AUDIT.md` (the I2–I4 rows, two stale statuses) and `ROADMAP.md` (D3 prep items name their tasks).

Decided while planning (15 Dec 2026):
- Q31: sound mode's and the keyboard's console lines drop the MIDI note (`SoundMode: LOW=2 HIGH=0 | DualMode=2`,
  `Key: q`). The MIDI output logs the note at DEBUG.
- Only Task 12 gets its in-depth plan now.

Still assumptions for Task 12:
- Q29: a key cue is its index; its name is for logs.
- Q30: `ModeCue` carries no averages.

The Task 11 notes below are kept for reference.

**Task 11 (CI fixes: Python 3.11 and fresh Windows checkouts) is committed as `78752e2`.** Plan:
`docs/plans/task-11-ci-fixes.md` (`cfe2f73`). Suite: 1535 passed (1533 + 2, as planned).

What changed (Task 11), as in the plan's §2:
- `fixtures/renderer.py`: `Render.patterns` defaults through `field(default_factory=lambda: MappingProxyType({}))`.
  Python 3.11's dataclasses rejected the `MappingProxyType({})` default, so `pylzr.fixtures` couldn't be imported
  there (36 collection errors).
- `.gitattributes`: `*.json text eol=lf`. A fresh Windows checkout (autocrlf) gave the Gruolin binding CRLF, and
  `test_the_file_is_in_canonical_form` compares it byte for byte with what PyLZR writes.
- New `tests/test_portability.py` (2 tests): dataclass defaults are a constant, a tuple, a name or `field(…)`; every
  tracked JSON file is `eol=lf` (skipped outside a git work tree).
- In this working copy `tests/golden/pipeline.json` was CRLF (index LF). It was checked out again, so its content in
  git is unchanged. `git add --renormalize .` stages nothing beyond the task's changes.

Results (Task 11):
- Both new tests failed before the fixes: #1 named only `renderer.py:88 Render.patterns`, and #2 listed all five
  JSON files.
- `pytest -q`: 1535 passed, three runs in a row (15.11 s, 15.40 s, 18.65 s). `ruff check .`: clean.
  `tests/golden/` unchanged.
- A fresh clone in the scratchpad, with the changes in a throwaway commit, run as CI does it
  (`uv sync --locked --extra dev`, offscreen):
  - 3.12: 1535 passed.
  - 3.11: 1535 passed (uv's Python, kept in the scratchpad).
  - Every JSON file is `w/lf`, and `uv lock --check` passes.
  - The 3.11 venv's launcher is blocked by this machine's Application Control policy, so the 3.11 run used the base
    interpreter with the venv's site-packages added by a `.pth` file inside the scratch install. `pytest.exe` is
    blocked too; every run here used `python -m pytest`.
- Regression table (plan §8.4, `scratchpad/regress11.py`): all caught.
  - Line 88 put back: #1 fails on 3.12, and the 3.11 clone shows 36 collection errors.
  - The `*.json` rule removed: #2 fails, and the clone's binding comes out `w/crlf` and fails the canonical-form
    test.
  - A `= dict()` default in a throwaway dataclass: #1 fails and names `Throwaway.things`.
  - Every file was restored byte for byte.
- The PR was merged (`f5f4232`); its CI results weren't checked from here. Another machine's old working copy may still have a CRLF
  binding until that file is checked out again.

Component 11 is planned (`a4f7465`, Task 9's plan `c36ba5e`): `docs/design/d2-patterns-tab.md` (open questions
Q23–Q27), `docs/plans/task-8-pattern-cell.md`, `docs/plans/task-9-patterns-tab.md`.

**Task 10 (component 12: docs, v0.6.0 and P13) is committed as `8acfb1f`.** Plan: `docs/plans/task-10-docs-v060.md`
(`83aaecb`). Suite: 1533 passed (1526 − 1 + 8, as planned). This finishes D2 and D2.5: the branch is v0.6.0.

What changed (Task 10), as in the plan's §2:
- P13: `PatternChannel.allows`, `Renderer.defaults`, `FixtureLibrary.source` (with `_sources`),
  `AttributeSet.validate_state` and `Tone.NOTICE` removed; `_choose` returns the value alone and `_Candidate` lost
  its unused `source` field (item 29). Their tests check the same facts another way; `test_bad_states` lost its
  "given twice" case (`test_renderer.py` covers it).
- README: version 0.6.0; a Features bullet; Project Structure (`ROADMAP.md`, `docs/`, `fixtures/`); "The tester"
  (three tabs); a new "Fixtures and patterns" section (patch, Attributes tab, Patterns tab, your fixtures folder);
  Saved Settings points at the fixtures folder; Creator's Commentary corrected (ASSUMPTION(Q28), item 30).
- New `docs/fixtures.md`: the format reference (where files live, reading rules, the 26 core attributes, profiles,
  bindings and the five mapping types, safety rules, patterns, `vocabulary.json`, `patch.json`), with three complete
  examples.
- Version 0.6.0 in `pyproject.toml`, README and `uv.lock` (`uv lock --offline`: one line). The local `.venv` was
  synced (`uv sync --offline --inexact`), so `pylzr.__version__` says 0.6.0.
- New `tests/test_docs.py` (8 tests): one version everywhere, the examples load (the binding resolves against the
  shipped profile and renders), every JSON block parses, every core attribute is documented, relative links lead to
  files.
- ROADMAP: D2 and D2.5 under Done as v0.6.0, with the open hardware checks; P13, I6 and I9 marked done. The design
  note, AUDIT (P13, section 5 row 3) and PLAN updated.

Results (Task 10):
- `pytest -q`: 1533 passed, three runs in a row (14.47 s, 14.43 s, 14.44 s). `ruff check .`: clean.
  `tests/golden/` unchanged. `uv lock --check --offline`: passes.
- `git grep` finds none of the removed names in `src/` or `tests/`.
- Regression table (plan §8.4): all 7 rows caught (`scratchpad/regress10.py`); every file restored byte for byte.
- README anchors checked by hand: `#fixtures-and-patterns` and `#your-fixtures-folder` match their headings; nothing
  linked to the old `#channel-tester`.

**Task 9 (component 11 part 2: the Patterns tab) is committed as `789f0e8`.** Suite: 1526 passed (1476 + 50: the
49 planned and one more, item 25).

What changed (Task 9), as in `docs/plans/task-9-patterns-tab.md` §2:
- New `gui/pattern_library.py`:
  - `PatternLibraryTab`, the tester's third tab. Browse on layer A (Q23) with the rest at the fixture's defaults (Q24)
    and Power sent as 'off' until turned on.
  - The form follows the browser (Q25): name with a suggestion, category plus "New category…", and a `LevelRow` per
    scale.
  - Save adds or replaces in place; Delete asks first (Q26).
  - The TAGGED list; clicking a row browses to it.
  - It emits `binding_edited(Binding, str)` and `vocabulary_edited(Vocabulary, str)` and never writes files.
  - The cards sit in a scroll area.
- `gui/main_window.py`: `_on_binding_edited`, `_on_vocabulary_edited` and `_save_failed`. They save your copy, log,
  and refresh both tester tabs; a failed save logs an ERROR and shows in the tab.
- `gui/dmx_tester.py`: the Patterns tab, and the window height 600 → 660 (item 26). `gui/style.py`: a `list` role
  for the TAGGED list. `gui/__init__.py` exports the tab.
- Tests: new `test_pattern_library.py` (42); `test_dmx_tester.py` (tab list, plus one reset test);
  `test_main_window_attributes.py` (three tabs, plus 7 Patterns tests).

Results (Task 9):
- `pytest -q`: 1526 passed, three runs in a row (14.24 s, 14.23 s, 14.24 s). `ruff check .`: clean.
  `tests/golden/` unchanged.
- Each of Q23–Q27 is marked `# ASSUMPTION(Q<n>)` in `pattern_library.py`.
- Regression table (plan §8.5): all 15 rows caught (`scratchpad/regress9.py`); every file restored byte for byte
  (two tests were tightened first, item 27).
- A styled screenshot was checked: no clipping or overlap at 660×660.
- Manual and hardware checks (plan §8.6) **not run**: tag three patterns, restart, see them in the Attributes tab and
  on the laser.

**Task 8 (component 11 part 1: I5, I6, I9) is committed as `39dfa7f`.** Suite: 1476 passed (1451 + 25, as planned).

What changed (Task 8), as in `docs/plans/task-8-pattern-cell.md` §2:
- New `gui/pattern_cell.py`: `PatternCell` (was the tester's `_PatternCell`), `RawPatternPicker` (its untagged
  picker as a widget, for Task 9's browser), `default_raw`, `SOURCES`, `NO_TAGS`.
- `gui/widgets.py`: `scroll_safe` (one wheel event filter instead of three subclasses), `scroll_safe_combo`,
  `fill_combo`, `select_data`.
- `gui/panel_style.py`: `attribute_label`, `choice_label` (moved; still importable from `attribute_tester`).
- `gui/attribute_tester.py`: 789 → 522 lines.
- `gui/settings_panel.py`: the shared combo helpers (`NAME_CHARS = 32`); the Audio In / MIDI / DMX details are
  `ElidedLabel`s capped at `DETAIL_W = 120` px. The Audio In tooltip is the reason, else the full name.
- I9: `antialias=True` set in `style.apply`, no longer in `SpectrumWidget`; `styled_app` restores it.
- Tests: new `test_pattern_cell.py`; sections in `test_widgets.py`, `test_settings_panel.py`, `test_style.py`,
  `test_spectrum_widget.py`; the wheel test in `test_attribute_tester.py` now sends through Qt over three controls;
  `tagged_gruolin()` moved to `tests/shipped.py`.

Results (Task 8):
- `pytest -q`: 1476 passed, three runs in a row (12.65 s, 12.56 s, 12.50 s). `ruff check .`: clean.
  `tests/golden/` unchanged.
- Screenshots (plan §7.1–2): the Attributes tab is pixel-identical before and after in all four states. The Settings
  panel differs only around the DMX status: the new labels are 2 px wider than the old, so the DMX group sits 1 px
  further left.
- Regression table (plan §7.6): all 13 rows caught (`scratchpad/regress8.py`); every file restored byte for byte.
- Manual checks (plan §7.7) **not run**: scrolling over the Attributes tab's controls, a long audio name in Settings.

What changed (Task 7), as in `docs/plans/task-7-no-input-device.md` §2:
- `audio_input.py`: a failed open at construction (no device, busy, PortAudio failing to start) leaves no stream,
  `device_name` None, `error` with the reason, one WARNING; `is_open`; `start()`/`stop()` record whether capture is
  wanted, and `switch_device`/`refresh_devices` start the new stream from that (also after PortAudio ended the old
  one); rescan looks for the last device opened, or the saved one; a saved device that can't be opened falls back to
  the default (ASSUMPTION(Q22)); a failed rescan leaves the no-input state.
- `engine.py`: the stall check is skipped while no input is open.
- `settings_panel.py`: `set_audio_status(…, reason=)` sets the tooltip; `set_audio_devices(…, None)` selects nothing,
  placeholder "Choose a device" / "No devices found".
- `main_window.py`: `_show_audio_device()` shows the name or "No input device" with the reason; reset always shows
  the state; a failed rescan lists the devices with none selected (and the reason as tooltip).
- Fake PyAudio: no default input when there is no input device; `fail_init`.
- Tests: 23 new ids in `test_audio_input.py`, `test_engine.py`, `test_settings_panel.py`, `test_main_window.py`,
  `test_main_window_dmx.py`; `test_failed_open_releases_portaudio` replaced, `test_failed_refresh_leaves_a_safe_object`
  extended. README ("No microphone?"), PLAN, AUDIT.

Results (Task 7):
- `pytest -q`: 1451 passed, three runs in a row (13.04 s, 13.10 s, 13.26 s). `ruff check .`: clean. `tests/golden/`
  unchanged.
- Regression table (plan §7): every row checked by a script that breaks the guard, runs its tests and restores the
  file (the `_pa` guard row split into two, `get_input_devices` and `close`); every guard's tests failed, and
  `git diff --stat` was identical before and after.
- Manual checks (plan §7, 1–3) **not run**: they need the machine's audio settings.


Task 6 notes (kept for reference):

What changed (Task 6), as in `docs/plans/task-6-audio-stall.md` §3:
- New `src/pylzr/audio/stall.py` (`StallWatch`, `StallEvent`), exported from `pylzr.audio`.
- `engine.py`: `STALL_TIMEOUT_S = 2.0`, `STALL_CHECK_MS = 250`; chunks stamped on PortAudio's callback thread
  (`_on_audio_chunk`); a 250 ms check timer from `start()` to `stop()`; on a stall: analyzer reset, `_last_averages`
  dropped, `go_quiet()` with sound mode on, `audio_status_changed(False, 'No audio')`, one WARNING; on recovery one
  INFO and `(True, <device>)`; start, switch and rescan restart the wait; `set_sound_mode(True)` during a stall sends
  the quiet cue.
- `sound_mode.py`: `go_quiet()`; the SPACE cue goes out with `skip_if_last=True` (ASSUMPTION(Q21)).
- `midi_output.py`: `last_note` / `forget_last_note()`, reset on close/open; `press_note(…, skip_if_last=)` checks and
  sends under the send lock; `panic(note)` skips a repeat of the last note and returns False (the arm stays set).
- `skip_if_last` keyword on `NoteOutput`, `OutputSwitch`, `DMXOutput` (ignored there). `analyzer._reset` → `reset`.
- `main_window.py`: `audio_status_changed` → the Settings Audio In dot; `forget_last_note()` next to `_rearm_space()`
  when Control Mode switches to MIDI; docstring.
- Tests: autouse `_no_audio_stalls` (conftest); `FakeClock`, `watch_with`, `stall` (helpers); `tests/test_stall.py`
  and new sections in the sound-mode, analyzer, MIDI, switch, engine, window, DMX-window and safety tests.
- `README.md` ("New audio inputs"), `PLAN.md` (Task 6 DONE), `docs/AUDIT.md` (P4 row, D2.5 row). The design doc
  needed no change.

Results (Task 6):
- `pytest -q`: 1428 passed, three runs in a row (11.86 s, 11.92 s, 12.00 s). `ruff check .`: clean. `tests/golden/`
  unchanged; `test_pipeline_golden.py` passes unchanged.
- Between step 5 and step 9 of the checklist exactly the two Task 3 tests the plan predicted failed, and passed again
  once the window forgets the last note on Control Mode.
- The real-timer test (#26) and the two-thread SPACE test (#16): 20 runs each, all passed.
- Added time: the new tests' calls total 0.79 s (`--durations=0`), the slowest the real-timer test.
- Regression table (plan §8): all 16 rows checked by a script that breaks each guard, runs its tests and restores the
  file; every guard's tests failed, and `git diff --stat` was identical before and after.
- Manual checks (plan §8, 1–5) **not run**: they need the microphone, SoundSwitch and the laser.

What changed (Task 5):
- `engine.py` `_process_chunk`: gain, then `_process_audio.emit` (queues the FFT), then level, then `waveform_ready`.
- `engine.py` `_on_spectrum`: count the frame, split, push, sound mode, `averages_ready` / `modes_updated`, and
  `spectrum_ready` last. No values change.
- `tests/test_engine.py`: `test_cue_logic_runs_before_display_redraws` (DirectConnection recorders; 20 chunks = one
  window; per chunk `_process_audio < waveform_ready`; `modes_updated` before the window's last `spectrum_ready`).

Results (Task 5):
- `pytest -q`: 1391 passed, three runs in a row (11.64 s, 11.60 s, 11.60 s). `ruff check .`: clean. `tests/golden/`
  unchanged (`git status` shows only engine.py, test_engine.py, PLAN.md and this file). `test_pipeline_golden.py` passes
  unchanged.
- With the old `engine.py` restored (from `HEAD`), the new test fails (the other 18 engine tests pass); the fix was put
  back afterwards.
- No manual checks: the plan lists none for this task.

Results (Task 4):
- `pytest -q`: 1390 passed, three runs in a row (11.55 s, 11.86 s, 11.61 s; baseline 11.57 s). `ruff check .`: clean.
  `tests/golden/` unchanged.
- Added suite time: the 12 new tests run in 0.42 s together (`--durations=0`; slowest: the close-order window test,
  0.05 s). Under the 0.5 s target.
- Timing tests (`-k` list from the plan, 8 tests) passed 20 runs out of 20.
- Regression checks, each restored afterwards (the full suite passes again, `git diff` shows only the task's work):
  `event()` passing everything fails #1, #2, #3; `set()` calling `_sync()` fails #1, #2, #5, #7, #10; timeout not
  connected fails #3, #12; no restart fails #5; no flush in `closeEvent` fails #10, #11; flush after
  `engine.shutdown()` fails #10; flush before `dmx_out.stop()` fails #10; `clear()` without the timer stop fails #7.
  Every guard caught its regression (a few also caught extra tests, which the plan allows).
- The manual checks in plan section 8 (1-3) were **not run** (they start the app; the laser/MIDI/DMX paths are not
  safe to drive from here). Only the tests ran.

Results (Task 3):
- `pytest -q`: 1379 passed (1373 after `efa64b9`), three runs in a row. `ruff check .`: clean. `tests/golden/`
  unchanged.
- Race and ordering tests (`-k "dark or show_frame or in_flight or being_sent or two_stops"`): 20 runs in a row, all
  passed.
- Each fix was removed in turn and its test failed 5 runs out of 5: the DMX send lock, the SPACE lock, the flag
  check, the second blackout, the panic ids in `start()`, `_may_be_lit`, the re-arm order and the port re-arm. Every
  file was restored byte for byte.
- The manual checks in plan section 8 (1-5) were **not run**: they start the app, drive DMX/MIDI to real ports, or
  need the laser. Only the fake-socket / fake-rtmidi tests ran.

## Next task

Review the D4 planning step (`PLAN.md`, `docs/plans/task-22-benchmarks.md`, the design note) and commit it; then
build Task 22, benchmarks (I8). Decide Q51, Q52 and Q55 before Task 24.
The D3 hardware check is still to be recorded (ROADMAP, Open checks): two Gruolins and a cue grid of four scenes,
fades, the tester overriding, Blackout from the Cues tab and SPACE, a key mapped in the grid, the grid following
sound mode.
Still open from D3: Q41, Q43, Q44, Q46, Q47, Q48, Q49, Q50, each built as its assumption
(`docs/design/d3-scenes.md`, Open questions).
Still open from D3 prep:
- Q29 and Q30 (Task 12, `docs/design/cue-abstraction.md`);
- Q32–Q35 (Task 13, `docs/design/app-object.md`);
- Q36–Q39 (Task 14, `docs/design/frame-clock.md`);
- Q28 (Task 10, item 30 below).

Still open from Task 9: decide Q23–Q27 (`docs/design/d2-patterns-tab.md`; each is built as its assumption and
marked in the code), and the Patterns tab hardware check (Task 9 plan §8.6).

Still to confirm from Task 7: ASSUMPTION(Q22) (item 18) and items 19–20 below. Also still open, per
"After task 7" in PLAN.md: (1) hardware check (you): close PyLZR while
the Gruolin is lit; pull the node's cable, then plug it back; note what the CR011R does without DMX (hold or dark) and
record it in the README's DMX section. (2) After component 11 (Tasks 8–9): component 12, then the D3
prep refactors, in the order in `ROADMAP.md`.

## Assumptions and deviations to confirm

1. **ASSUMPTION(Q11)** (from the plan): SPACE's arm is used up only when SPACE actually reaches the MIDI port. A stop
   with no open port, or a failed Note ON, leaves it armed. One line in `MainWindow._midi_emergency_stop`.
2. `__main__.py`: the plan's snippet left out the `if __name__ == '__main__': main()` block. I kept it, since
   `python -m pylzr` needs it.
3. Plan test 7.4 #7 (`test_panic_never_raises`): the autouse `_no_real_network` fixture sets monkeypatch up first, so
   it is torn down after the `out` fixture's `close()`. The test undoes its patch with `monkeypatch.context()`; the
   section comment in `tests/test_dmx_output.py` now says so.
4. Plan tests 22 and 23 (FFT thread): replacing `FFTWorker.process` with a `pyqtSlot` wrapper never gets called
   (PyQt registered the original as the slot). The tests make the first `np.fft.rfft` call on a non-main thread raise
   instead, which raises inside the real `process` on the FFT thread. Behaviour under test is the same.
5. Test 7.5 #34 patches the global `atexit.register` for the length of one test; `monkeypatch` restores it.
6. The deterministic SPACE test (7.5 #28) swaps the window's class for a subclass with a `_space_armed` property, to
   pause the first stop between reading and clearing the arm. It's the only way to stop a thread inside that
   one-statement test-and-clear without changing the production code for the test.
7. Source and test files keep CRLF endings in the working tree; git normalises them (autocrlf). The exception is
   JSON files, which are LF in every checkout (`.gitattributes`): the canonical-form test compares the shipped
   binding byte for byte.
8. Task 4: `get_logger` is imported as `from ..core.app_logger import get_logger`, placed after the `..core` import
   block as the plan says (alphabetical before `..dmx`). Nothing else differed from the plan.
9. Task 4, test #10 (`test_closing_right_after_a_change_writes_it_after_the_blackout`) counts all-zero DMX frames
   seen when `flush` runs, as the plan says. Moving the flush before `dmx_out.stop()` does fail it, so the count
   does discriminate in practice.
10. **Task 5, deviation to confirm:** the plan says to emit `spectrum_ready` last, but `_on_spectrum` returned early on
    the frames that don't complete an averaging window. Moving the emit to the end of the old shape would have dropped
    `spectrum_ready` on most frames (19 of 20 at the default count rate). I replaced the early return with an
    `if result is not None:` block so `spectrum_ready` still fires on every frame, after the cue. Emitted frames and
    values are unchanged (the golden test confirms).
11. Task 5: the ordering test pairs `modes_updated` with the window's last `spectrum_ready`, since `modes_updated` only
    fires once per window; the plan's "for each frame" holds for the frames that produce a cue.
12. **Task 6, to confirm: ASSUMPTION(Q21)**: no automatic SPACE (sound mode's quiet cue, the emergency stop) when SPACE is
    already the last note sent on the MIDI port (plan §2). It changes Task 3 code (`MIDIOutput.panic`
    skips a repeat SPACE; `_on_control_mode_changed` forgets the last note) and one sound-mode behaviour: turning sound
    mode off and on in quiet music no longer resends SPACE when SPACE was the last note sent. Q15–Q20 are decided.
13. **"When" for the folded-in items was my choice** (the decision was only "fold in"): I6 and I9 with component 11
    part 1, P11 with D3 prep 2, P10 with D5, P13's removals in component 12.
14. HANDOFF previously said Task 5 was "implemented, not committed"; it was committed as `211618f`. The old Task 5
    notes below are kept for reference.
15. **Task 6, test #24 differs from the plan:** the plan advanced the fake clock 1.9 s and then 1.9 s with one check
    at the end. That check is late (3.8 s > 2 s since the previous one), so it restarts the wait and would pass even
    with the stamp in the wrong place. The test checks every 0.25 s instead, like the timer, and then does fail with
    the stamp moved to `_process_chunk` (regression table).
16. Task 6, test #11 covers both dual-mode states in one test id (the plan's count of 37 assumes one), and test #13
    closes its port at the end: otherwise its last Note OFF, still pending, lands in the next test's MIDI log.
17. Task 6: new test sections were appended at the end of each test file rather than at the line numbers the plan
    gave. `stall.py` and `test_stall.py` use CRLF like the rest of the working tree.
18. **Task 7, to confirm: ASSUMPTION(Q22)**: at startup, a saved input device that exists but can't be opened falls
    back to the system default (with a WARNING), as rescan already does; PyLZR starts with no input only if the
    default fails too. The alternative is to start with no input and say so.
19. **Task 7 folds in a fix found while planning:** `switch_device` / `refresh_devices` reopen the new stream only if
    the old one `is_active`. After a WASAPI unplug PortAudio ends the stream, so ↻ (which Task 6's warning tells the
    user to press) reopens the device stopped. The design's "capture wanted" state fixes it (plan §1, test #8).
20. Task 7, small additions to the plan: after a failed rescan the status tooltip also gives the reason (as for
    "No input device"), and the Settings dot gets the same tooltip as the status text. Nothing else differed.
21. Task 8: `attribute_tester.py` came out at 522 lines (the plan estimated about 560). `pattern_cell.py` has a
    small `_quiet_select` helper for the cell's four quiet selections.
22. Task 8, regression row "PatternCell.set_value selects its source with signals": the plan names #17–20, but the
    `none` case can't catch it (the source is already None, so nothing changes or emits). The row checks the other
    three, which fail.
23. Task 8: the new wheel test sends a step each way (up and down) rather than one, so a guard that only blocks one
    direction would be caught too.
24. **Found, not changed (pre-existing):** `tests/test_widgets.py` run on its own fails
    `test_elided_combo_shortens_only_what_does_not_fit` and `test_elided_combo_shows_its_placeholder`, also at
    `a4f7465` before Task 8 (checked with the changes stashed). They pass in the full suite: they depend on a font
    or style an earlier test leaves behind. Worth fixing separately, e.g. by giving them `styled_app`.
25. **Task 9, one test more than planned:** `test_power_off_is_sent_even_when_the_fixture_defaults_to_on`. On the
    Gruolin, an unset Power and an explicit 'off' both send 0, so the planned regression row ("power left unset")
    couldn't be caught. The new test uses a Gruolin binding whose base turns On/Off to 255.
26. **Task 9, the tester window is taller:** 660 px instead of 600 (`dmx_tester.HEIGHT`). The Patterns tab needs about
    593 px with the Gruolin's three scales. The plan didn't foresee this: at 600 the window grew by itself when the tab
    was shown. The tab's cards are also in a scroll area, so your own scales (more rows) scroll instead of growing
    the window. The Channels faders and the Attributes grid just get 60 px more.
27. Task 9: two tests were tightened after the regression table first missed two rows:
    - `test_no_pattern_cannot_be_saved` also checks that no error shows. The library refuses "no pattern" too, so
      the disabled button's only visible effect is the missing error.
    - `test_browsing_to_a_tagged_pattern_selects_its_row` counts the sends of the first browse, where the row gets
      selected.
28. Task 9, cosmetic: in the TAGGED list the selected row's text sits a few pixels right of the other rows (a Qt
    style-sheet quirk with `::item:selected`). Left as is; worth a look with the hardware check.
29. Task 10, beyond the plan: with `FixtureLibrary._sources` gone, nothing read the source half of `_choose`'s
    `(source, value)` result, so `_choose` returns the value alone and `_Candidate` lost its `source` field. Also, the
    plan's replacement for `test_renderer.py:277` (`render({}).values[7] == 0`) was wrong: layer b's pattern mapping
    sends its "no pattern" value (5) there. The test checks the channel's profile default instead; the plan says so.
30. **Task 10, to confirm: ASSUMPTION(Q28)**: in the README's Creator's Commentary, only stale facts changed: a
    v0.6.0 bullet added to "Recent versions", "Fixture profiles" dropped from the next-work list, a pointer to
    `ROADMAP.md`, and the two C++/OLA/Windows paragraphs replaced by one saying the C++ version is shelved and why.
    Every other sentence is word for word. Alternatives: leave the section to you, or rewrite it.

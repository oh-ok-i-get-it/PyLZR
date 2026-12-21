# Task 19: the Scenes tab (D3 step 5, part 1): implementation plan

Branch `hayden/scenes`, at `4ac7d06` (Task 18, fades). Baseline: `pytest -q` gives **1843 passed**.

- Task text: `PLAN.md`, Task 19.
- Design: `docs/design/d3-scenes.md` (GUI; updated in this planning step, see section 9).
- Audit: none.

This task lets you make scenes in the app instead of writing `scenes.json` by hand. A fourth tab in the tester window,
**Scenes**, lists the book's scenes and edits one at a time. You build a look in the Attributes tab, capture it into
the scene (for every fixture, or for one by name), trim what you don't want, then name it, give it a fade and a keep
mode, and save. **Try** shows the scene on the lasers through the tester's override, like the other tabs.

The tab never writes files. It emits the edited book; `MainWindow` hands it to a new `App.save_scenes`, which saves,
logs and refreshes everything (the player gets the new book, so an edited scene that is playing shows at once).

Out of scope: the cue grid and the Blackout button (Task 20). Until then a new scene plays only from cues you map in
`scenes.json` by hand; an edited scene that is already mapped plays its new version.

---

## 1. What's there today (checked in this planning step)

- **Tester window** (`gui/dmx_tester.py`): `QTabWidget` with Channels, Attributes, Patterns. Each tab has
  `channels_changed(int, list)`, `resend()` and `reset()`. Only the visible tab's values go out; switching tabs
  calls the new tab's `resend()`; closing calls every tab's `reset()`. `MainWindow` connects the window's
  `channels_changed` to `App.set_test_values` and `closed` to `App.clear_test_values`.
- **The override is one channel range:** `Universe.set_overrides(start, values)` replaces all previous overrides.
  `(1, [])` clears it (the tabs' "nothing to send").
- **Attributes tab** (`gui/attribute_tester.py`): one fixture at a time (`fixture()`); `state()` gives its touched
  keys as `{'size@b': 0.5, …}` (a tagged pattern is a `PatternRequest`); `raw_patterns()` gives layers showing an
  untagged pattern (those layers have no `pattern` key in `state()`). Nothing is in the state until touched.
- **Patterns tab** (`gui/pattern_library.py`) is the model for an editor tab: a form (name with a suggestion as
  placeholder, Save / "Save changes", Delete asking first through an injectable `confirm_delete`), a list, a
  `ProblemLine`, and signals that `MainWindow` saves through `App.save_binding` (returns the reason on failure,
  shown with `show_problem`). A rename is "Save changes" with a new name.
- **`SceneBook`** (`fixtures/scenes.py`) already has the edits: `with_scene(scene, replacing=…)` (in place; a
  rename keeps its cues), `without(name)` (takes its cues too), `scene(name)`, `names`. `Scene(name, states, fade,
  keep)` checks everything in `__post_init__` (`SceneError` with a `where`).
- **`FixtureLibrary.save_scenes(book)`** writes `scenes.json` atomically and sets `library.scenes`. Nothing in the
  app calls it yet.
- **`prepare_scene(rig, scene, shown)`** (`show/player.py`) is pure and public; its `unsupported` lists what won't
  play on the rig. `ScenePlayer.frame` renders prepared states (a `None` state is the fixture's footprint at 0).
  `gui/` may import `show/` (test_architecture only keeps `fixtures/` and `show/` pure).
- **`App._save_failed(path, error)`** logs with a fixed `Patterns:` prefix.

---

## 2. The design choices PLAN left to this plan

1. **Try covers every fixture with one span** (no change to DMX, the universe or the tab protocol). The tab renders
   the scene as the player would and sends one range from the first usable fixture's first channel to the last
   one's last, with channels in between that no usable fixture uses at 0. The player never lights those channels
   either (it renders every usable fixture and nothing else), so the span shows exactly what the scene's cue would.
   The alternative, a dict form of the override, changes `Universe`, `DMXOutput`, `App` and the window for no
   visible difference.
2. **Picking is "capture, then trim".** Capture takes the Attributes tab's whole state (only what you touched there)
   into the scene, for every fixture (`*`) or for that fixture by name. The scene's contents show as a tree,
   target → group → key, the groups being **Layer A**, **Layer B**, … and **Whole fixture** (core attributes with
   `layered=False`: `power`, `blackout`). **Remove** drops the selected key, group or target. A `layers` scene is
   "remove the layers you don't want to touch"; an `everything` scene is "remove the keys you don't want to set".
   It works the same for every keep mode, and the Attributes tab's "only what you touched" already does most of the
   picking.
3. **Try over what (Q49, new, built as an assumption):** Try shows the scene over the look the player shows now
   (`App.player.shown`), so a `keep` scene looks as its cue would make it look. A whole look ignores it. With
   nothing playing, a `keep` scene goes over the defaults. The alternative, over the defaults always, makes Try
   useless for accents (a `layers` scene that doesn't set power is dark).
4. **Rename** is "Save changes" with a new name, as in the Patterns tab (`with_scene(replacing=…)` keeps the cues).
   PLAN's separate Rename button is dropped.
5. **Try is a cut.** The fade plays only when a cue plays the scene.

---

## 3. Changes by file

### 3.1 `src/pylzr/show/player.py`

- New pure `render_look(rig, look) -> dict[int, int]`: `{channel: value}` for every fixture in `look` (a `None`
  state: its footprint at 0). `ScenePlayer.frame` uses it for its render loop (the `displayed` bookkeeping stays in
  `frame`), so the tab and the player can't drift apart. `show/__init__` exports it.

### 3.2 `src/pylzr/gui/scenes_tab.py` (new)

`ScenesTab(attributes: AttributeTester, look_playing: Callable[[], Look] = lambda: {}, confirm_delete=ask_delete)`.

A tester tab (`channels_changed(int, list)`, `resend()`, `reset()`) and an editor that never writes files:
`book_edited(SceneBook, str)` (the new book, and what changed, for the log). `set_rig(rig)` and `set_book(book)`
are called again whenever they change; `show_problem(text)` shows why a save failed.

Layout (top to bottom, in a scroll area like the Patterns tab; the window height stays 660):
- **Top row:** a checkable **Try** button (`OFF`/`ON`, off at first), the live-values warning line.
- **SCENES card:** a list with columns Name, Keep, Fade, Cues (the cue keys that play it, e.g. `L2H0, K17`; Task 20
  replaces this with the grid). Choosing a row loads it into the form.
- **SCENE card (the form):**
  - Name (`QLineEdit`, `MAX_NAME`); left empty, Save uses the suggestion shown as placeholder: `Scene <n>`, the lowest
    n no other scene uses (case ignored).
  - Fade (`QDoubleSpinBox`, 0–60 s, step 0.1, 2 decimals). A loaded fade nobody touched is saved unchanged (as
    `LevelRow` does), so `0.125` from a hand-written file isn't rounded.
  - Keep (combo): **Whole look** (`nothing`), **Keep untouched layers** (`layers`), **Keep everything unset**
    (`everything`), with a one-line hint under it for the chosen mode.
  - **Capture** row: "From Attributes: Laser 1" (refreshed on `resend()`, i.e. whenever the tab comes to the front),
    a combo **for every fixture** / **for this fixture only**, and the **Capture** button.
  - The contents tree, with **Remove** (and the Delete key) for the selected item.
  - "Won't play here: …" (`prepare_scene(rig, draft).unsupported`, by target), hidden when empty.
  - Buttons: **New** (clears the form), **Save** / **Save changes**, **Delete** (asks first; says how many cues play
    the scene), and the `ProblemLine`.

Behaviour:
- **The draft** is the form's scene: `_states` (target → `{AttrKey: value}`), the name, fade and keep; `_loaded` is
  the scene it came from (Save replaces it) or `None` (Save adds).
- **Capture:** `attributes.fixture()` is `None` → nothing happens. `attributes.raw_patterns()` not empty → refused:
  "Layer A shows an untagged pattern: tag it in the Patterns tab first" (Q44; the draft is unchanged). An empty
  `state()` → "Nothing is set for Laser 1 in Attributes yet". Otherwise the target's state in the draft (`*`, or the
  fixture's name) is replaced by the Attributes state; other targets stay.
- **Save:** `Scene(name or suggestion, states, fade, keep)` then `book.with_scene(scene, replacing=_loaded)`; a
  `SceneError` (a name in use, a bad name) shows in the problem line and nothing is emitted. Emits
  `book_edited(book, 'added "X"' | 'changed "X"' | 'renamed "X" to "Y"')` and remembers the name (`_pending`). Off
  while the draft has no states.
- **Delete:** asks (`confirm_delete(parent, scene, cue_count)`); yes → `book.without(name)`, emitted as
  `'deleted "X"'`; the form clears when the new book comes.
- **`set_book(book)`:** refills the list. After our own save (`_pending` names a scene in it) the form loads that
  scene. Otherwise the form keeps its draft; if `_loaded` is no longer in the book, Save adds.
- **`set_rig(rig)`:** keeps the draft (targets are fixture names); refreshes "Won't play here" and Try.
- **Try:** while on, every change to the draft (capture, remove, keep, choosing a scene, New, a new rig or book) and
  `resend()` emit the span: `render_look(rig, prepare_scene(rig, draft, look_playing()).states)`, from its lowest to
  its highest channel, gaps at 0. Off, or no usable fixture, or an empty draft: `(1, [])`, which clears the override
  so the show plays. Turning Try off emits `(1, [])` at once.
- **`reset()`:** Try off, form and selection cleared, problem hidden; emits nothing.

### 3.3 `src/pylzr/gui/dmx_tester.py`

- A fourth tab, `self.scenes = ScenesTab(self.attributes, look_playing)`, titled **Scenes**, after Patterns. The
  window takes `look_playing: Callable[[], Look] = lambda: {}` and passes it on. Docstring: the new tab.

### 3.4 `src/pylzr/gui/main_window.py`

- `DMXTesterWindow(self, look_playing=lambda: self.app.player.shown)`.
- `tester.scenes.book_edited.connect(self._on_book_edited)`; `_on_book_edited(book, change)` →
  `self.app.save_scenes(book, change)`; a reason → `scenes.show_problem(f"Couldn't save: {reason}")`.
- `_set_tester_rig` also calls `scenes.set_rig(rig)` and `scenes.set_book(self.app.library.scenes)`.

### 3.5 `src/pylzr/app.py`

- `save_scenes(book, change) -> str | None`: `library.save_scenes(book)`; on `OSError`/`RuntimeError` returns the
  reason (logged as `Scenes: couldn't save …`); else logs `Scenes: {change}, saved to {path}` and calls
  `_fixtures_changed()` (the player's `set_book`, then `fixtures_changed` → the tab's `set_book`).
- `_save_failed(path, error, what='Patterns')`: the log prefix becomes a parameter.

### 3.6 Docs

- `README.md`:
  - The tester has four tabs; a short **Scenes** part under the tester (capture, trim, keep, Try, save) with the
    laser-safety line the other tabs have.
  - DMX Output → Scenes: "Until the Scenes tab comes, write `scenes.json` by hand" becomes "make scenes in the
    tester's Scenes tab (or write `scenes.json` by hand); mapping them to cues is still by hand until the cue grid";
    "The tester's values win over the scene while it's open" becomes "…while a tab other than Scenes is in front,
    or Scenes with Try on".
- `docs/fixtures.md` §9: one line that the Scenes tab writes this file.
- `docs/design/d3-scenes.md`: migration step 5's first part marked built; the GUI section with the choices of
  section 2.

---

## 4. Edge cases

- **The playing scene is edited:** saved → `player.set_book` → its new version shows (a running fade fades on to it).
- **The playing scene is renamed:** `with_scene(replacing=…)` keeps its cues, and `set_book` finds the scene playing
  by its old name only; `ScenePlayer.set_book` looks it up by `self._scene.name`, so after a rename the look holds
  until the next cue (Task 16's rule for a renamed scene). Recorded, not changed.
- **A scene deleted while playing:** the look holds until the next cue (Task 16).
- **Capture from a fixture with a patch problem:** not in `rig.usable`, so the Attributes tab can't choose it.
- **A scene for a fixture since removed:** stays in the draft and the file; "Won't play here" names it.
- **The STARTER Blackout** (`blackout: true`) shows under Whole fixture; it can be renamed, faded or deleted, and
  its contents trimmed, like any scene.
- **Hand-written values the Attributes tab can't show** (an extra with a bad value): kept as they are unless that
  target is captured again or the key removed.
- **Try with a `keep` scene and nothing playing:** goes over the defaults (Q47's rule: nothing to keep).
- **Try while sound mode plays:** the override wins over the show for the span; turning Try off gives the show back.
- **Switching tabs:** to Scenes with Try off clears the override (the show plays); with Try on, the scene shows.
- **The tester closing** resets every tab, Try included; `App.clear_test_values` clears the override.
- **A save failing** (read-only folder): the reason shows in the tab, the book in the tab and the player is the old
  one, the draft is kept.

---

## 5. Order of work (the suite green after each step)

1. `render_look` and the player using it (6.2 #36).
2. `App.save_scenes` (6.3).
3. `ScenesTab`: list and form, then capture and trim, then save/delete and `set_book`, then Try (6.1, in its order).
4. The tester window's fourth tab; `MainWindow` wiring (6.4); the three "three tabs" asserts become four.
5. Docs (3.6).

---

## 6. Tests (+42: 1843 → 1885)

New file `tests/test_scenes_tab.py` (the tab alone, with an `AttributeTester` on a rig of two tagged Gruolins at 1
and 37; `saved(tab, book)` plays MainWindow's part, handing the emitted book back with `set_book`; a `Confirm` stub
as in `test_pattern_library.py`; `look_playing` a test value).

### 6.1 The tab (35)

**List and form**

| # | Test | Checks |
|---|---|---|
| 1 | `test_the_list_shows_every_scene_with_its_keep_fade_and_cues` | rows for `BOOK`: name, keep label, fade (`0.5 s`, `cut`), cue keys |
| 2 | `test_choosing_a_scene_loads_the_form` | name, fade, keep combo, the contents tree (targets, groups, keys) |
| 3 | `test_new_clears_the_form_and_suggests_a_name` | empty form; placeholder `Scene 1`, then `Scene 2` when `Scene 1` exists (case ignored) |
| 4 | `test_whole_fixture_settings_group_apart_from_layers` | `power` and `blackout` under Whole fixture; `color@b` under Layer B |
| 5 | `test_wont_play_here_lists_what_the_patch_cant_use` | a target naming no fixture and an extra the EL-400 lacks (on `MIXED`); hidden when empty |
| 6 | `test_a_fade_nobody_touched_is_saved_unchanged` | a scene with fade 0.125: Save changes emits 0.125 |

**Capture**

| # | Test | Checks |
|---|---|---|
| 7 | `test_capture_for_every_fixture_takes_the_attributes_state` | Attributes on Laser L: power on, size 0.5 → draft `{'*': …}` |
| 8 | `test_capture_for_one_fixture_goes_under_its_name` | "for this fixture only" → `{'Laser L': …}` |
| 9 | `test_capture_replaces_only_that_targets_state` | `*` then Laser R's own, then `*` again: Laser R's stays, `*` is the new one |
| 10 | `test_capture_keeps_a_tagged_pattern` | a tagged pattern chosen in Attributes → the `PatternRequest` in the draft |
| 11 | `test_capture_refuses_an_untagged_pattern` | a raw pattern on layer A → the problem line names layer A and the Patterns tab; draft unchanged (Q44) |
| 12 | `test_capture_with_nothing_set_says_so` | empty Attributes state → the problem line; draft unchanged |

**Trim**

| # | Test | Checks |
|---|---|---|
| 13 | `test_remove_drops_a_key` | select `size` → Remove → gone from the draft and the tree |
| 14 | `test_remove_drops_a_layer` | select Layer B → every `@b` key gone, layer A untouched |
| 15 | `test_remove_drops_a_target` | select Laser R → its own state gone, `*` stays |

**Save and delete**

| # | Test | Checks |
|---|---|---|
| 16 | `test_save_adds_the_scene` | `book_edited` with the scene at the end and `'added "X"'` |
| 17 | `test_save_changes_replaces_it_in_place` | same position in `scenes`; `'changed "X"'` |
| 18 | `test_a_rename_keeps_its_cues` | Save changes with a new name: its cues name the new name; `'renamed "X" to "Y"'` |
| 19 | `test_an_empty_name_uses_the_suggestion` | saved as `Scene 1` |
| 20 | `test_a_name_in_use_is_refused_in_the_tab` | `Calm` (any case) → problem line, nothing emitted; the next good Save hides it |
| 21 | `test_save_is_off_until_something_is_captured` | disabled on a new form; enabled after Capture; Enter in the name field does nothing while off |
| 22 | `test_fade_and_keep_are_saved` (3 ids: each keep) | the emitted scene's `fade` and `keep` |
| 23 | `test_delete_asks_first_and_takes_its_cues_too` | Cancel → nothing; Delete → `without`, `'deleted "X"'`; the stub got the cue count |

**A new book**

| # | Test | Checks |
|---|---|---|
| 24 | `test_after_a_save_the_new_book_shows_the_saved_scene` | `saved(...)` → the row selected, the form loaded, Save says "Save changes" |
| 25 | `test_a_new_book_keeps_an_unsaved_draft` | capture into a new draft, `set_book(other)` → draft unchanged |
| 26 | `test_a_scene_gone_from_the_book_makes_save_add` | loaded `Calm`, `set_book` without it → Save says "Save", emits an add |

**Try**

| # | Test | Checks |
|---|---|---|
| 27 | `test_not_trying_clears_the_override` | `resend()` with Try off → `(1, [])` |
| 28 | `test_try_sends_the_scene_as_the_player_would` | Try on, `RED` loaded → `(1, values)` equal to `render_look(TWO, prepare_scene(TWO, RED).states)` for 1–72 |
| 29 | `test_try_follows_every_edit` | capture, remove, keep change, choosing another scene, New: each emits the new span; Try off emits `(1, [])` |
| 30 | `test_try_spans_gaps_with_zeros` | fixtures at 1 and 101: one span 1–136, 37–100 at 0 |
| 31 | `test_try_a_keep_scene_goes_over_the_look_playing` | `ACCENT` with `look_playing` = Red tunnel's look → layer A red tunnel, layer B the accent; with `{}` → dark (power unset). ASSUMPTION(Q49) |
| 32 | `test_try_with_nothing_patched_sends_nothing` | empty rig → `(1, [])` |
| 33 | `test_reset_turns_try_off_and_clears_the_form` | after `reset()`: Try off, empty form, no selection, nothing emitted |

(#22 has 3 ids: 33 rows → 35 tests.)

### 6.2 `show/` (1, in `tests/test_player.py`)

| # | Test | Checks |
|---|---|---|
| 36 | `test_render_look_is_what_the_player_sends` | for `RED`, `BLACKOUT` (None states) and a mixed rig: `render_look(rig, prepare_scene(...).states)` equals `ScenePlayer`'s frame |

### 6.3 `App` (2, in `tests/test_app.py`)

| # | Test | Checks |
|---|---|---|
| 37 | `test_save_scenes_writes_logs_and_refreshes` | `scenes.json` written, `library.scenes` and the player's book are the new book, `fixtures_changed` emitted, `Scenes: added "X", saved to …` logged |
| 38 | `test_save_scenes_returns_the_reason_when_it_fails` | `library.save_scenes` raising `OSError` → the reason returned, logged as an error, the old book kept |

### 6.4 Through the main window (4, new `tests/test_main_window_scenes.py`, the `harness` fixture)

| # | Test | Checks |
|---|---|---|
| 39 | `test_capture_save_and_play` | Attributes: power on, color red → Scenes: Capture, name "Red", Save → `scenes.json` has it; after mapping K17 to it (`app.save_scenes(book.with_cue('K17', 'Red'), …)`, standing in for Task 20's grid), Sound Mode off, key → DMX plays it |
| 40 | `test_a_failed_save_shows_in_the_tab` | `library.save_scenes` refusing → the tab's problem line says "Couldn't save: …" |
| 41 | `test_the_scenes_tab_lets_the_show_play_until_try` | a scene playing; tester on Scenes, Try off → the frame is the show's; Try on another scene → that scene's |
| 42 | `test_closing_the_tester_turns_try_off_and_gives_the_show_back` | close with Try on → the show's frame; reopen → Try off |

### 6.5 The count, and what changes

6.1: 35. 6.2: 1. 6.3: 2. 6.4: 4. **42**; 1843 + 42 = **1885**.

Changed, not new: `tests/test_dmx_tester.py` (`test_channels_attributes_then_patterns` → `…_patterns_then_scenes`,
and the styled-window assert) and `tests/test_main_window_attributes.py` (`test_the_tester_has_three_tabs` →
`…_four_tabs`) expect `['Channels', 'Attributes', 'Patterns', 'Scenes']`. Golden files unchanged.

---

## 7. Verification

1. **Targeted:** `python -m pytest tests/test_scenes_tab.py tests/test_main_window_scenes.py tests/test_app.py
   tests/test_player.py tests/test_dmx_tester.py tests/test_main_window_attributes.py tests/test_docs.py -q`.
2. **Full suite three runs in a row:** **1885 passed** each time, `PYTHONDONTWRITEBYTECODE=1`. `ruff check .` clean.
   `tests/golden/` unchanged.
3. **Screenshots** (offscreen, `scratchpad/`), checked by eye: the Scenes tab empty, with `BOOK` and a loaded `RED`,
   at the window's 660 px; nothing clipped; the column widths of the list.
4. **Regression table** (`scratchpad/regress19.py`, as before):

| Break | Must fail |
|---|---|
| the player stops using `render_look` and it drifts (None states not zeroed) | #36, #28 |
| capture ignores raw patterns | #11 |
| capture merges into the target instead of replacing it | #9 |
| Remove on a group drops only its first key | #14 |
| Save always adds (`replacing` not passed) | #17, #18 |
| the suggestion ignores case | #3 |
| a loaded fade is saved from the spin box (rounded) | #6 |
| `set_book` reloads the form over an unsaved draft | #25 |
| Try ignores `look_playing` | #31 |
| Try sends one range per fixture (only the last fixture) | #28, #30 |
| `reset()` leaves Try on | #33, #42 |
| `App.save_scenes` doesn't call `_fixtures_changed` | #37, #39 |
| `MainWindow` doesn't hand the tab the book | #39 |
| a failed save isn't shown | #40 |

5. **Hardware check (you, with Tasks 17–18's):** build a look in Attributes, capture it, save, Try it; Try a
   `layers` accent over a playing scene; edit the playing scene and see it change.

---

## 8. Docs (with the build)

- README (3.6); `docs/fixtures.md` §9 one line; `docs/design/d3-scenes.md` step 5 part 1 marked built.
- `PLAN.md` Task 19 DONE with the count; `HANDOFF.md`.

---

## 9. Decisions and open questions

| Q | Question | Built as here | Alternative |
|---|---|---|---|
| Q43 | Where scenes are edited | A fourth tab in the tester window (ASSUMPTION(Q43), as before) | a new window |
| Q44 | Raw patterns in scenes | Refused at capture: tag it first (as before) | raw values per scene |
| Q49 (new) | What does Try show a `keep` scene over? | The look the player shows now (`App.player.shown`); over the defaults when nothing plays | always over the defaults |
| — | How does Try cover several fixtures? | One span, first to last usable channel, gaps at 0 (no protocol change) | a dict form of the override |
| — | How do you pick what a `keep` scene sets? | Capture everything touched, then Remove keys, layers or targets | pick layers or keys before capturing |
| — | Rename | "Save changes" with a new name (as in the Patterns tab) | a Rename button |

Updated in this planning step:
- `docs/design/d3-scenes.md`: an "Updated … while planning Task 19" list, the GUI section, the Q49 row.
- `PLAN.md` Task 19 brought in line (no Rename button; Try's span; capture then trim; the count).
- `HANDOFF.md`: Task 18 committed as `4ac7d06`; Task 19 planned.

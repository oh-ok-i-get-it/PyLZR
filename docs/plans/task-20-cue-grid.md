# Task 20: the cue grid and blackout (D3 step 5, part 2): implementation plan

Branch `hayden/scenes`, at `886a701` (Task 19, the Scenes tab). Baseline: `pytest -q` gives **1885 passed**.

- Task text: `PLAN.md`, Task 20.
- Design: `docs/design/d3-scenes.md` (GUI; updated in this planning step, see section 9).
- Audit: none.

This task lets you choose, in the app, which cue plays which scene, and watch the show play. A fifth tester tab,
**Cues**, holds:
- the **sound-mode grid**: 4 × 4 cells (LOW × HIGH), each picking a scene or none, with a **Dual** toggle that shows
  the dual-mode cues instead;
- the **keys**: the 48 keyboard keys, each picking a scene or none;
- a **Playing** line and a highlight on the cell whose cue is playing, live;
- a **Blackout** button.

Editing a cell saves at once, through Task 19's `App.save_scenes`. The tab never overrides the output, so it's where
you watch the show while you map it.

After this task, nothing about scenes needs `scenes.json` by hand.

---

## 1. What's there today (checked in this planning step)

- **Cues** (`core/cues.py`): `ModeCue(low, high, dual)` (`MODES` = 4; the quiet cue (0, 0) has no dual variant) and
  `KeyCue(index)` (`KEY_COUNT` = 48; `SPACE_KEY` = 46). Their file keys (`fixtures/scenes.py`): `L2H0`, `L2H0D`,
  `K17`; `CUE_KEYS` lists all 79 in order.
- **Key names** live only in `midi/key_map.py` (`_KEYS`, private): `1 … 0 - = TAB q … ] a … ' z … / SPACE ENTER`.
  `tests/test_key_map.py` checks one key per slot.
- **`SceneBook.with_cue(cue, name | None)`** maps or clears a cue; `for_cue` falls back from a dual cue to its plain
  cue's scene (Q41). Nothing in the GUI edits cues yet; Task 19's list shows them read-only (its Cues column).
- **The player** (`show/player.py`): `on_cue(cue)` plays `book.for_cue(cue)` or holds the look (an unmapped cue);
  `current` is the scene playing (None: dark); `blackout()` forgets the scene. It doesn't keep which cue played it.
- **App** installs `player.on_cue` as DMX's cue handler directly, and calls `player.blackout()` on leaving DMX mode.
  App has no signal for "the scene changed".
- **The tester window** (`gui/dmx_tester.py`): four tabs (Channels, Attributes, Patterns, Scenes); only the tab in
  front sends; `(1, [])` clears the override. It exists only in DMX mode (leaving DMX closes it).
- **The Scenes tab** (Task 19) fills the window's 660 px: there's no room under its form for 64 more cells.
- **`MainWindow._on_book_edited(book, change)`** saves through `App.save_scenes` and shows a failure in the Scenes
  tab.
- **Styles** (`gui/style.py`): property-driven states exist (`QComboBox[state="ignored"]`); no state for "playing",
  "keep" or "inherited".

---

## 2. The design choices this plan makes

1. **The grid gets its own tab, Cues, after Scenes** (Q43 refined). PLAN put the grid "in the Scenes tab", but the
   Scenes tab is full at 660 px, and 16 + 48 cells need a page. A tab of its own also never overrides the output,
   so you see the show (and its highlight) while you map it. The alternative: under the Scenes form, scrolling.
2. **Each cell is a dropdown** of `—` (none) and the scene names, saved on choosing (no Save button: the grid is the
   file's `cues`, edited in place). A change is logged as `Scenes: mapped L2H0 to "Red tunnel", saved to …` or
   `Scenes: cleared L2H0, …`.
3. **The playing cue is known by the player:** `ScenePlayer.cue` is the key of the cue that started the scene
   playing (`L2H0D` for a dual cue that fell back to `L2H0`'s scene); `None` after a `go()` that wasn't a cue, a
   blackout, or at first. App wraps the cue handler, and after each cue, blackout and leaving DMX mode emits
   **`scene_changed(cue_key, scene_name)`** ('' for none), only when the pair changed. `App.playing()` gives the
   pair now, for a tab that opens later.
4. **A dual cue highlights its LOW × HIGH cell in both views** (plain and dual), so the highlight never hides behind
   the toggle.
5. **Blackout (Q50, new, built as an assumption):** a button in the Cues tab, `App.scene_blackout()` →
   `player.blackout()`, **dark until the next cue**. With Sound Mode on, the next mode change plays a scene again;
   with it off, the next key does. Only in DMX mode (the tester exists only there; App checks too). The
   alternatives: a latched blackout (dark until released), or a button in the main window.
6. **Key names become public:** `midi/key_map.KEY_NAMES` (the 48 names in cue order), so the grid labels its keys
   from the one table the keyboard uses.

---

## 3. Changes by file

### 3.1 `src/pylzr/show/player.py`

- `_cue: str | None`; `on_cue` sets it to `cue_key(cue)` when a scene plays (after `go`); `go()` called directly
  sets it to `None` first; `blackout()` sets `None`. Property `cue`.

### 3.2 `src/pylzr/app.py`

- `scene_changed = pyqtSignal(str, str)` (cue key, scene name; '' for none).
- `self.dmx_out.set_cue_handler(self._play_cue)`; `_play_cue(cue)`: `player.on_cue(cue)`, then `_scene_changed()`.
- `_scene_changed()`: the pair `(player.cue or '', player.current.name if current else '')`; emits if it differs
  from the last emitted.
- `playing() -> tuple[str, str]`: that pair.
- `scene_blackout()`: in DMX mode, `player.blackout()`, logs `Scene: blackout` (tone MODE), `_scene_changed()`;
  otherwise does nothing.
- `_apply_control_mode`: after `player.blackout()` on leaving DMX, `_scene_changed()`. `_fixtures_changed`: after
  `set_book`, `_scene_changed()` (a deleted playing scene keeps playing until the next cue, Task 16; the pair is
  unchanged then, so nothing is emitted).

### 3.3 `src/pylzr/midi/key_map.py`

- `KEY_NAMES: tuple[str, ...] = tuple(name for _key, name in _KEYS)`; exported from `midi/__init__`.

### 3.4 `src/pylzr/gui/cues_tab.py` (new)

`CuesTab()`: a tester tab (`channels_changed(int, list)` — always `(1, [])`; `resend()`; `reset()`) and an editor
that never writes files: `book_edited(SceneBook, str)`, `blackout_requested()`. `set_book(book)`,
`show_playing(cue_key, scene_name)`, `show_problem(text)`.

Layout (in a scroll area; the window height stays 660):
- **Top row:** "Playing: Red tunnel (L2H0)" / "Dark" / "Nothing playing yet" (status role), stretch, the
  **Blackout** button (`small-button`; tooltip: "Dark now, until the next cue").
- **SOUND MODE card:** a **Dual** toggle (`small-button`, checkable) and a note "Off: the plain cues. On: the cues
  sent while dual mode is on; one with no scene plays its plain cell's". A 5 × 5 grid: column headers `HIGH 0`…`HIGH
  3`, row headers `LOW 0`…`LOW 3`, a dropdown per cell (`ElidedComboBox`, scroll-safe).
- **KEYS card:** 48 cells in 3 columns (16 rows), cue order, each a key label (`1`, `Q`, `TAB`, `SPACE`, …; letters
  in upper case) and a dropdown, under a note "Keys play while Sound Mode is off". (Built: the plan had 4 columns of
  12, which left each dropdown about 100 px at the tester's width, too narrow for most scene names; see 7.3.)
- The `ProblemLine` under the cards.

Cells:
- Items: `—` (None), then the book's scene names, in book order. The current item is the cue's scene.
- A **dual** cell with no scene shows its plain cell's scene in its `—` item, greyed: `(Red tunnel)`, tooltip "No
  scene of its own: plays LOW 2 × HIGH 0's" (Q41); property `mark="inherited"`.
- A cell whose scene keeps (`layers` or `everything`): property `mark="keep"`; tooltip names the keep mode ("Keep
  untouched layers: a change on top of the look playing").
- The **quiet** cell (LOW 0 × HIGH 0): property `quiet="true"`, tooltip "Also plays when the audio input stalls"
  (no question numbers in the UI), and in the dual view disabled ("The quiet cue has no dual variant"), showing the
  plain cue's scene (it is the same cue).
- The **playing** cell: property `playing="true"` (see 2.4).
- Choosing an item emits `book_edited(book.with_cue(key, name), 'mapped KEY to "NAME"' | 'cleared KEY')`; nothing
  if unchanged.

Behaviour:
- `set_book(book)`: every cell refilled (signals blocked); marks redone; problem hidden.
- `show_problem(text)`: shows it; every cell put back to the book's value (the change didn't save).
- `show_playing(cue_key, scene_name)`: the status line, and the `playing` property on the matching cell (both views
  for a mode cue, see 2.4); '' clears it.
- The Dual toggle refills the mode grid's cells for the other view; `reset()` turns it off.

### 3.5 `src/pylzr/gui/scenes_tab.py`

- `show_playing(scene_name)`: the playing scene's row in the list is bold ('' for none). Nothing else changes.

### 3.6 `src/pylzr/gui/dmx_tester.py`

- A fifth tab, `self.cues = CuesTab()`, titled **Cues**, after Scenes. Docstring.

### 3.7 `src/pylzr/gui/main_window.py`

- `tester.cues.book_edited` → the same save as the Scenes tab; a failure shows in the tab that sent the edit
  (`_on_book_edited(tab, book, change)`).
- `tester.cues.blackout_requested` → `app.scene_blackout`.
- `app.scene_changed` → `_show_playing(cue, name)`: the tester's Cues and Scenes tabs, if it exists.
- `_set_tester_rig` also gives the Cues tab the book; opening the tester calls `_show_playing(*app.playing())`.

### 3.8 `src/pylzr/gui/style.py`

- `QComboBox[mark="keep"]` (accent-coloured text), `QComboBox[mark="inherited"]` (muted text),
  `QComboBox[quiet="true"]` (dashed border), `QComboBox[playing="true"]` (OK-green border, `OK_TINT` background).
  Documented with the other roles at the top.

### 3.9 Docs

- `README.md`:
  - the tester has five tabs;
  - a **Map cues: the Cues tab** section after "Make scenes" (the grid, Dual, keys, Playing, Blackout, saved at once);
  - DMX Output → Scenes: the "map scenes to cues by hand" line becomes "in the Cues tab (or by hand)"; a Blackout
    line.
- `docs/fixtures.md` §9: the tester's Scenes and Cues tabs write the file.
- `docs/design/d3-scenes.md`: migration step 5 part 2 built; the GUI section (choices 2.1–2.6).

---

## 4. Edge cases

- **A scene renamed** in the Scenes tab: its cues follow (`with_scene(replacing=…)`); the grid shows the new name
  when the book comes back.
- **A scene deleted:** its cues go with it (`without`); the cells show `—`.
- **The playing scene renamed or deleted:** the look holds until the next cue (Task 16); the Playing line keeps the
  old name until then. Recorded, not changed.
- **A cue mapped while it's playing:** nothing replays; the new scene plays from the next time the cue comes. (Sound
  mode resends only on a mode change.)
- **A failed save:** the problem shows in the Cues tab and the cells go back to what the book says.
- **An unmapped cue arrives:** the look holds and so do the Playing line and highlight (the pair is unchanged).
- **Blackout with Sound Mode on:** dark until the next mode change; the Playing line says Dark.
- **Blackout, then the same cue again** (e.g. a key pressed twice): plays the scene (the player cleared its scene).
- **Leaving DMX mode:** the tester closes; App emits Dark, so a reopened tester starts right.
- **Hand-edited `scenes.json` read on Settings open:** the grid refreshes through `_show_fixtures`, as the Scenes tab.

---

## 5. Order of work (the suite green after each step)

1. `ScenePlayer.cue` (6.1).
2. `KEY_NAMES` (6.2).
3. `App`: `_play_cue`, `scene_changed`, `playing()`, `scene_blackout()` (6.3).
4. `CuesTab` and the styles (6.4); `ScenesTab.show_playing` (6.5).
5. The tester's fifth tab and `MainWindow` (6.6); the "four tabs" asserts become five.
6. Docs (3.9).

---

## 6. Tests (+28: 1885 → 1913)

### 6.1 `tests/test_player.py` (1)

| # | Test | Checks |
|---|---|---|
| 1 | `test_the_cue_that_played_the_scene_is_kept` | `None` at first; `on_cue(L2H0)` → `L2H0`; a dual cue falling back → `L2H0D`; an unmapped cue → unchanged; `go()` → `None`; a cue then `blackout()` → `None` |

### 6.2 `tests/test_key_map.py` (1)

| # | Test | Checks |
|---|---|---|
| 2 | `test_key_names_are_the_keys_in_cue_order` | 48 names; `KEY_NAMES[i] == key_cue(key).name` for every mapped key; `KEY_NAMES[SPACE_KEY] == 'SPACE'` |

### 6.3 `tests/test_app.py` (4)

| # | Test | Checks |
|---|---|---|
| 3 | `test_scene_changed_follows_the_cues` | DMX mode, the test show: `ModeCue(2,0)` → `('L2H0', 'Lit')`; the same cue again → nothing; an unmapped cue → nothing; `KeyCue(17)` → `('K17', 'Keyed')`; `playing()` matches |
| 4 | `test_scene_blackout_is_dark_until_the_next_cue` | DMX: the next frame all 0, `('', '')` emitted, `Scene: blackout` logged; the next cue plays its scene |
| 5 | `test_scene_blackout_does_nothing_outside_dmx_mode` | MIDI mode: no player change, nothing emitted, no MIDI note |
| 6 | `test_leaving_dmx_says_dark` | a scene playing, MIDI mode → `('', '')` emitted; `playing() == ('', '')` |

### 6.4 `tests/test_cues_tab.py` (new, 17)

The tab alone, with `FADE_BOOK` (`tests/player_rigs.py`); `edits` records `book_edited`; `saved(tab, edits)` hands the
book back.

| # | Test | Checks |
|---|---|---|
| 7 | `test_the_mode_grid_shows_each_cells_scene` | LOW 2 × HIGH 0 shows Red tunnel, LOW 1 × HIGH 1 Calm, LOW 0 × HIGH 0 Blackout, an unmapped cell `—`; every dropdown lists `—` and the 10 scenes in book order |
| 8 | `test_the_dual_toggle_shows_the_dual_cues` | with `L2H0D` mapped to Glide (`with_cue`): Dual on shows Glide; Dual off: Red tunnel again |
| 9 | `test_a_dual_cell_with_none_shows_its_plain_scene_greyed` | Dual on: LOW 2 × HIGH 0 with no dual scene shows `(Red tunnel)`, `mark="inherited"`, its tooltip; a cell whose plain cell is empty shows `—` unmarked |
| 10 | `test_the_quiet_cell_is_marked_and_has_no_dual` | `quiet="true"` and the stall tooltip; disabled with Dual on, enabled again with it off |
| 11 | `test_keep_scenes_are_marked` | K20 (Blue accent, `layers`) and K21 (All white, `everything`): `mark="keep"`, tooltips naming the mode; K17 (Strobe hit) unmarked |
| 12 | `test_the_keys_show_all_48_in_cue_order` | labels `1`…`ENTER` (letters upper case) in cue order; K46 (`SPACE`) shows Blackout |
| 13 | `test_choosing_a_scene_maps_the_cue` | LOW 3 × HIGH 0 → Calm: `(book.with_cue('L3H0', 'Calm'), 'mapped L3H0 to "Calm"')` |
| 14 | `test_choosing_none_clears_the_cue` | K17 → `—`: `with_cue('K17', None)`, `'cleared K17'` |
| 15 | `test_choosing_in_the_dual_view_maps_the_dual_cue` | Dual on, LOW 1 × HIGH 2 → Flash: `'mapped L1H2D to "Flash"'` |
| 16 | `test_a_new_book_refills_every_cell` | a book with Red tunnel renamed (cues follow) and Calm deleted: cells show the new name and `—` |
| 17 | `test_a_failed_save_puts_the_cells_back` | choose a scene, then `show_problem('…')` → the cell shows the book's value again, the problem shown |
| 18 | `test_the_playing_cue_is_highlighted` | `show_playing('L2H0', 'Red tunnel')`: that cell `playing="true"`, no other; "Playing: Red tunnel (L2H0)"; `K17` moves it to the key cell |
| 19 | `test_a_dual_cue_highlights_its_cell_in_both_views` | `show_playing('L2H0D', 'Red tunnel')`: LOW 2 × HIGH 0 marked with Dual off and on |
| 20 | `test_dark_and_nothing_yet` | at first "Nothing playing yet"; `show_playing('', '')` after a scene → "Dark", no cell marked |
| 21 | `test_blackout_asks_the_app` | the button emits `blackout_requested` once |
| 22 | `test_the_tab_never_overrides_the_show` | `resend()` → `(1, [])` |
| 23 | `test_reset_turns_dual_off` | Dual on, `reset()` → off, plain cues shown, nothing emitted |

### 6.5 `tests/test_scenes_tab.py` (1)

| # | Test | Checks |
|---|---|---|
| 24 | `test_the_playing_scene_is_bold_in_the_list` | `show_playing('Calm')` → only Calm's row bold; `''` → none |

### 6.6 `tests/test_main_window_scenes.py` (4)

| # | Test | Checks |
|---|---|---|
| 25 | `test_the_cue_grid_saves_and_the_key_plays` | Cues tab: K17's cell → Lit → `scenes.json` maps K17 to Lit; Sound Mode off, key T → DMX plays Lit |
| 26 | `test_the_grid_follows_the_show_live` | the tester open on Cues, a loud window plays Lit → its cell is `playing`, "Playing: Lit (…)"; the Scenes list bolds Lit |
| 27 | `test_blackout_from_the_cues_tab_darkens_the_show` | Lit playing, Blackout clicked → the next frame all 0, "Dark" |
| 28 | `test_a_failed_grid_save_shows_in_the_cues_tab` | `library.save_scenes` refusing → the Cues tab's problem line, the cell back to its old scene |

### 6.7 The count, and what changes

6.1: 1. 6.2: 1. 6.3: 4. 6.4: 17. 6.5: 1. 6.6: 4. **28**; 1885 + 28 = **1913**.

Changed, not new: the three tab-list checks (`tests/test_dmx_tester.py` ×2, `tests/test_main_window_attributes.py`)
expect `['Channels', 'Attributes', 'Patterns', 'Scenes', 'Cues']`. Golden files unchanged.

---

## 7. Verification

1. **Targeted:** `python -m pytest tests/test_cues_tab.py tests/test_scenes_tab.py tests/test_main_window_scenes.py
   tests/test_app.py tests/test_player.py tests/test_key_map.py tests/test_dmx_tester.py tests/test_docs.py -q`.
2. **Full suite three runs in a row:** **1913 passed** each time, `PYTHONDONTWRITEBYTECODE=1`. `ruff check .` clean.
   `tests/golden/` unchanged.
3. **Screenshots** (offscreen, `scratchpad/`), checked by eye at 660 px: the Cues tab with `FADE_BOOK`, plain and
   dual, a playing cell, a keep cell, the quiet cell; the dropdowns wide enough for "Keep untouched…" names to read.
4. **Regression table** (`scratchpad/regress20.py`, as before):

| Break | Must fail |
|---|---|
| `on_cue` doesn't keep the cue | #1, #3 |
| `go()` keeps the old cue | #1 |
| App doesn't dedupe `scene_changed` | #3 |
| `scene_blackout` works in MIDI mode | #5 |
| leaving DMX doesn't emit | #6 |
| a dual cell with none shows `—` (no fallback) | #9 |
| the quiet cell is enabled in the dual view | #10 |
| choosing in the dual view maps the plain cue | #15 |
| `show_problem` doesn't put the cells back | #17, #28 |
| a dual cue highlights only in the dual view | #19 |
| MainWindow doesn't connect `scene_changed` | #26 |
| Blackout not connected | #27 |
| `KEY_NAMES` out of cue order | #2, #12 |

5. **Hardware check (you, with Tasks 17–19's):** map a key in the grid and press it; watch the grid follow sound
   mode; Blackout during a show.

---

## 8. Docs (with the build)

- README (3.9); `docs/fixtures.md` §9 one line; `docs/design/d3-scenes.md` step 5 part 2 marked built.
- `PLAN.md` Task 20 DONE with the count; `HANDOFF.md`.

---

## 9. Decisions and open questions

| Q | Question | Built as here | Alternative |
|---|---|---|---|
| Q43 | Where scenes and the cue grid are edited | Scenes and **Cues**, two tabs in the tester window (refined: PLAN had the grid in the Scenes tab, which is full) | the grid under the Scenes form, scrolling |
| Q41 | A dual cue with no scene | Plays its plain cue's (as before); its cell shows that scene greyed | — |
| Q45 | Audio stall | The quiet cue's scene (decided); its cell says so | — |
| Q50 (new) | Blackout: where, and for how long? | A button in the Cues tab, dark until the next cue (`player.blackout()`) | latched until released; a button in the main window |
| — | Saving the grid | Each change saves at once (no Save button) | a Save button for the grid |
| — | Which cell is "playing" for a dual cue | Its LOW × HIGH cell, in both views | only in the dual view |

Updated in this planning step:
- `docs/design/d3-scenes.md`: an "Updated … while planning Task 20" list, the GUI section, the Q50 row, Q43's row.
- `PLAN.md` Task 20 brought in line (the Cues tab; `ScenePlayer.cue`; `scene_changed`'s pair; the count).
- `HANDOFF.md`: Task 19 committed as `886a701`; Task 20 planned.

# Task 9: the Patterns tab (component 11, part 2): implementation plan

Branch `hayden/components-pt3`. Baseline: `pytest -q` gives **1476 passed**.

- Task text: `PLAN.md`, Task 9.
- Design: `docs/design/d2-patterns-tab.md`, "Part 2".
- Builds on Task 8 (`39dfa7f`): `RawPatternPicker`, `default_raw`, `scroll_safe_combo`, `fill_combo` and `select_data`.

Q23–Q27 are still open. Each is built as its assumption, and every place that depends on one is marked `# ASSUMPTION(Q<n>)` in the code.

| Q | Assumption built |
|---|---|
| Q23 | The browsed pattern shows on layer A; layer B shows no pattern. |
| Q24 | Every other attribute stays at the fixture's default. |
| Q25 | Browsing to an untagged pattern clears the name and keeps the category and ratings; unsaved edits are dropped without a prompt. |
| Q26 | Delete asks first. |
| Q27 | No new scales in the tab. |

---

## 1. What's there (checked in this planning step)

**The pure layer is complete**, so nothing in `pylzr/fixtures` changes:

| What | Code |
|---|---|
| Building an entry | `PatternEntry(name, values, category, scales)` checks the name (1–32 characters), the values and the category's format. |
| Editing the library | `PatternLibrary.with_entry(entry, replacing=)` and `.without(name)` check unique names (ignoring case), unique values and "not the no-pattern values". |
| Errors | They raise `BindingError`; its `.message` is the text without the location. |
| Finding a tag | `PatternLibrary.find(values)` returns the entry tagged with exactly these values. |
| The binding | `Renderer.resolved.binding` is the binding; `Binding.with_patterns(library)` puts a new library in it. |
| Saving the binding | `FixtureLibrary.save_binding(binding)` resolves it against its profile (raising `ValueError` or `BindingError` if it doesn't fit) and writes `bindings/<key>.json` to your folder, atomically. It updates `renderers` and returns the new renderer. |
| Categories | `Vocabulary.with_category(text)` normalises the name and raises `ValueError` for a bad or existing one. `FixtureLibrary.save_vocabulary(v)` writes `vocabulary.json`. |
| Ratings | `level_value(n)` turns a level into a stored value (0.2–1.0); `value_level(v)` goes back to the nearest level. |

**The GUI side:**

| What | Where | Notes |
|---|---|---|
| The tester window | `gui/dmx_tester.py:51-55` | The tabs are added with `_add_tab`, which connects `channels_changed`. Closing calls `reset()` on every tab. |
| Handing the rig to the tester | `MainWindow._show_fixtures()` (`main_window.py:338-351`) and `_open_dmx_tester()` (`:372-381`) | They call `attributes.set_rig(rig, vocabulary)`. `_show_fixtures` also runs when Settings opens (after `library.reload()`) and after every patch edit. |
| Saving the patch | `_on_patch_edited` (`:353-358`) | The model for the new save handlers: save, log the error on `OSError`, then `_show_fixtures()`. |
| A confirm | `fixture_list.remove_box` and `ask_remove` (`:41-63`) | A `QMessageBox` with Cancel as the default. `FixtureList` takes it as a `confirm_remove` callable (`:146`), so tests pass their own. |
| Styles | `gui/style.py` | Line edits use role `input` with `kind="text"` (`:361-362`); toggles use `small-button` with `:checked` (`:364-369`); `status`, `warning` and `problem` exist. There's no rule for an item view other than the combo popup (`:284`), so the TAGGED list needs a small new block. |
| The Gruolin's defaults | checked on 8 Dec | Pattern Size 0 is the largest, Colour 0 is white, the positions are centred and there is no motion. So Power on plus a browsed pattern is visible (Q24). |

---

## 2. Changes by file

### 2.1 `src/pylzr/gui/pattern_library.py` (new, about 450 lines)

Module docstring:
- The Patterns tab: browse a fixture's patterns live, and tag them.
- Tags belong to the fixture type's binding. The tab never writes files: it emits the edited binding (or vocabulary) and `MainWindow` saves it.
- Points to `docs/design/d2-patterns-tab.md`.

```python
_WARNING  = 'Values go out live. Keep the laser aimed safely before changing anything.'
_EMPTY    = 'No patched fixture has patterns to tag: add one in Settings → DMX.'
_NO_PATTERN_TEXT = 'This is "no pattern": nothing to tag.'
_UNRATED  = 'Unrated: matching counts it as the middle (3).'
NEW_CATEGORY = object()          # the "New category…" item's data
```

**`ask_delete(parent, entry, type_name) -> bool` and `delete_box(...) -> (QMessageBox, QPushButton)`**
- They follow `fixture_list.remove_box` and `ask_remove`.
- Title "Delete tag". Text `Delete the tag "tunnel 3"?`. Informative text: `The pattern stays; only its name, category and ratings go (for every <type name>).`
- A Delete button (DestructiveRole), and Cancel as the default and escape button.
- `ASSUMPTION(Q26)`.

**`class LevelRow(QWidget)`**: one scale.
- Layout: the low label (status role, width 56, right-aligned), five checkable `QPushButton`s '1'…'5' (role `small-button`, 26×22), and the high label.
- `changed = pyqtSignal()`.
- `value() -> float | None`. While untouched it is the value the row was given; this keeps a hand-edited 0.5 as 0.5 instead of rounding it to a level. After a click it is `level_value(n)`, or None when no button is lit.
- `set_value(v: float | None)`, quiet: lights `value_level(v)`, or nothing.
- Clicking a lit button clears the row (unrated). Clicking another lights only that one. Each click emits `changed`.
- Tooltips: each button `"<n>: <low> … <high>"`; the row `_UNRATED` while nothing is lit.

**`@dataclass class _View`**: what the tab remembers per fixture while the window is open.
- `type: str`, `power: bool = False`, `values: dict[str, int] | None = None` (None until first shown, then `default_raw`).

**`class PatternLibraryTab(QWidget)`**: a tester tab.

Signals:

```python
channels_changed  = pyqtSignal(int, list)       # tester-tab protocol
binding_edited    = pyqtSignal(object, str)     # (Binding with the new library, what changed for the log, e.g. 'tagged "tunnel 3"')
vocabulary_edited = pyqtSignal(object, str)     # (Vocabulary with the new category, the category)
```

`__init__(parent=None, confirm_delete=ask_delete)`.

Built in `_build()`, top to bottom:
1. **Top row:**
   - "Fixture" label (`tone='light'`) and `self._fixture = scroll_safe_combo([], 'Which patched fixture to show patterns on (Settings → DMX)')`, minimum width 180;
   - "Power" label and the `self._power` toggle: the same widget and texts as the Attributes tab;
   - a stretch.
2. **`self._type_note`** (status role): `Tags are saved for every <type name> (your copy of its binding).`
3. **The warning** (role `warning`), as in the Attributes tab.
4. **`self._empty`** (status role): shown instead of everything below when no fixture has patterns.
5. **`Card('BROWSE')`**, holding:
   - `self._picker_box`, a `QVBoxLayout` that holds the `RawPatternPicker`, rebuilt when the fixture type's pattern channels change;
   - `self._tagged_line` (status role): "Not tagged yet", "Tagged as tunnel 3 (tunnel)" or `_NO_PATTERN_TEXT`.
6. **`Card('TAGS')`**, a `QGridLayout`: label column 72 px, then the controls.
   - **Name:** `self._name = QLineEdit()`, role `input`, `kind='text'`, `maxLength(MAX_NAME)`. `returnPressed` saves. The placeholder is the suggestion.
   - **Category:** `self._category = scroll_safe_combo(...)` with the vocabulary's categories, then `('New category…', NEW_CATEGORY)`. Choosing the last opens `self._new_row`:
     - `self._new_name = QLineEdit()` (role `input`, `kind='text'`, placeholder "e.g. line art");
     - Add (`small-button`), which also runs on Enter;
     - Cancel (`small-button`).
     While that row is open, Save is disabled.
   - **One `LevelRow` per `vocabulary.scales`**, labelled `attribute_label(scale.name)`. Kept in `self._levels: dict[str, LevelRow]` and rebuilt when the scales change.
   - **Buttons:** `self._save_btn` ("Save", `small-button`) and `self._delete_btn` ("Delete", `small-button`), then a stretch, then `self._problem = ProblemLine()`, hidden while empty.
7. **`Card('TAGGED')`**:
   - The title is set to `TAGGED (n)` on each refresh, through `card.title.setText(...)` (`Card.title` is its `SectionTitle`).
   - `self._list = QTreeWidget()`, role `list`, with columns Name, Category, Ratings and Values. Root not decorated, one selection, no editing, all columns visible, the header not clickable.
   - It takes the stretch, with a minimum height of 80.

State: `self._rig`, `self._vocabulary`, `self._views: dict[str, _View]`, `self._picker: RawPatternPicker | None`, `self._channels: tuple[PatternChannel, ...]`, `self._loaded: str | None` (the name of the entry the form shows, which means Save replaces it), `self._pending_category: str | None`.

#### Fixture choice and `set_rig`

```python
def set_rig(self, rig: Rig, vocabulary: Vocabulary | None = None):
```

1. Note what's tagged at the current values before the update: `before = self._found_json()`, the found entry's `to_json()`, or None.
2. Store the rig and vocabulary. Drop views whose fixture is gone, or no longer usable with a library, or retyped (as `AttributeTester.set_rig` does).
3. Refill `self._fixture` with `[n for n in rig.usable if rig.renderer(n).library is not None]`, quietly, keeping the current fixture if it's still there, else the first.
4. Rebuild what depends on the vocabulary:
   - the category items, keeping the selection;
   - the `LevelRow`s, if the scale names changed, keeping their values.
5. If `_pending_category` is now in the vocabulary: select it, close the new-category row and clear the pending name.
6. `self._show_fixture(name, refollow=(fixture or type changed) or before != self._found_json())`.
   - This rule keeps unsaved edits through a refresh that didn't change this pattern's tag, e.g. adding a category while editing a tagged entry.
   - After a save, the form already holds the saved contents, so reloading it changes nothing visible.
7. If the tab is visible, `resend()`.

`_show_fixture(name, refollow=True)`:
- **No fixture:** hide everything but the top row's fixture label and combo, the warning and `_empty`. Clear `_loaded`. Return.
- **Otherwise:**
  - `renderer = rig.renderer(name)`; the layer is `renderer.layers[0]` (`ASSUMPTION(Q23)`).
  - If `renderer.pattern_channels(layer)` differs from `self._channels`, replace the picker: a new `RawPatternPicker(channels)` with `changed` connected to `_browsed`.
  - `view = self._view(name)`. If `view.values` is None, set it to `default_raw(channels, dict(library.none))`. Show it with `picker.set_values(view.values)`, quietly.
  - Power: visible only if `renderer.supports('power')`; checked from `view.power`, quietly, with the text ON or OFF.
  - `_type_note` gives the type's name.
  - `self._fill_list(library)`.
  - If `refollow`, `self._follow()`; else just `self._show_tagged()`.

#### Browsing and output

- `_browsed()`: the picker changed. `view.values = picker.values()`, then `_follow()`, then `resend()`.
- `_power_toggled(on)`: set the text, `view.power = on`, `resend()`.
- `_fixture_chosen()`: `_show_fixture(self.fixture())`, then `resend()`.

`_render() -> (start, values)`:
- `(1, [])` when there's no fixture.
- Otherwise:

  ```python
  state = {AttrKey('power'): 'on' if view.power else 'off'} if renderer.supports('power') else {}   # ASSUMPTION(Q24): nothing else set
  start, result = rig.render_fixture(name, state, {layer: dict(view.values)})                        # ASSUMPTION(Q23): layer B unset → no pattern
  return start, list(result.values)
  ```

  Power is sent as an explicit 'off' when the fixture has power, so the tab never relies on the profile's default to stay dark.

`resend()` emits `channels_changed(*self._render())`.

#### The form follows the browser

`_follow()` (`ASSUMPTION(Q25)`):
- `entry = library.find(values)`.
- **A tagged pattern:** `_loaded = entry.name`.
  - The name field shows `entry.name`.
  - The category is selected. If the entry's category isn't in the vocabulary (a hand-edited file), it is inserted before "New category…" as `"<category> (not in your list)"`, so saving keeps it.
  - Each `LevelRow` shows `entry.scales.get(scale)`.
- **Untagged:** `_loaded = None`. The name is cleared; the category and the levels are left as they are.
- Then `_show_tagged()`, `_update_buttons()` and `_select_in_list(entry)`, quietly. The problem line is cleared.

`_show_tagged()` sets the text under the picker:
- `_NO_PATTERN_TEXT` if `_is_none(values)`;
- `Tagged as {e.name} ({e.category})` if a tag is found;
- otherwise "Not tagged yet".

`_is_none(values)` means `all(values[ch] == v for ch, v in library.none.items())`.

`_update_buttons()`:
- Save is enabled when the values aren't "no pattern" and the new-category row is closed. Its text is "Save" while untagged and "Save changes" while one is loaded.
- Delete is enabled when one is loaded.
- The name's placeholder is `_suggested_name()`.

`_suggested_name()` is `f'{category} {n}'`, where n is the lowest number ≥ 1 that no entry uses (ignoring case). The current loaded entry's own name counts as free. Re-run on category change.

#### Save and delete

```python
def _save(self):
    if not self._save_btn.isEnabled():
        return                                                  # Enter in the name field while Save is disabled
    library = self._renderer().library
    name = clean_name(self._name.text()) or self._suggested_name()
    ratings = {scale: row.value() for scale, row in self._levels.items() if row.value() is not None}
    if self._loaded is not None:                                # ratings on scales the form doesn't show are kept
        old = library.entry(self._loaded)
        ratings = {**{s: v for s, v in old.scales.items() if s not in self._levels}, **ratings}
    try:
        entry = PatternEntry(name, self._view().values, self._category.currentData(), ratings)
        new = library.with_entry(entry, replacing=self._loaded)
    except BindingError as e:
        self.show_problem(e.message)
        return
    self.show_problem('')
    verb = 'tagged' if self._loaded is None else 'changed'
    self.binding_edited.emit(self._renderer().resolved.binding.with_patterns(new), f'{verb} "{entry.name}"')
```

The tab doesn't update itself. `MainWindow` saves, then calls `set_rig`, and the form, list and tagged line follow from the library. If the save fails, the library is unchanged and the form keeps what was typed.

`_delete()`:
1. `entry = library.entry(self._loaded)`.
2. If `self._confirm_delete(self, entry, renderer.name)` is True, emit `binding_edited(binding.with_patterns(library.without(entry.name)), f'deleted "{entry.name}"')`.
3. Q25 then leaves the name to be cleared by `_follow` after the refresh, since the values are untagged again.

`_add_category()`:
- `text = normalize_name(self._new_name.text())`. Empty: do nothing.
- Already in the vocabulary: select it and close the row; nothing is saved.
- Otherwise `vocabulary.with_category(text)`. A `ValueError` (a bad name) shows `str(e)` in the problem line.
- On success, set `_pending_category = text`, close the row, select the previous category for now, and emit `vocabulary_edited(new_vocab, text)`.

`_category_chosen()`:
- On `NEW_CATEGORY`: open the new-category row, focus `_new_name`, and disable Save.
- Otherwise: close the row and refresh the placeholder.

Cancel closes the row and selects the category that was selected before.

`show_problem(text)` is public. `MainWindow` uses it for a failed save. Empty text hides the line; any text also clears `_pending_category`.

#### The list

`_fill_list(library)` runs with signals blocked. One `QTreeWidgetItem` per entry, in library order:
- **Name.**
- **Category.**
- **Ratings:** each vocabulary scale's initial and level, e.g. `E4 S– C2`. Scales the entry is rated on but that aren't in the vocabulary are appended, as e.g. `x_warmth 3`.
- **Values:** the channel values joined with ' · ', e.g. `64 · 15`. The tooltip gives each channel's segment label, e.g. `Pattern Group: Animation patterns (64)`.
- The item's `UserRole` holds the entry's name.

The card title becomes `TAGGED (n)`; with no entries, one disabled row reads "Nothing tagged yet".

`currentItemChanged` (from the user) runs `_list_chosen`:
- the picker shows `entry.values`, quietly;
- `view.values = dict(entry.values)`;
- `_follow()`, then `resend()`.

`_select_in_list(entry)` selects that entry's row quietly, or clears the selection.

#### Tester-tab protocol and read-backs

- `reset()`: clear `_views`, the form (name '', the first category, levels unset), the new-category row, the problem line and `_pending_category`. Then `_show_fixture(current)` with nothing emitted.
- `fixture() -> str | None`, `values() -> dict | None`, `loaded() -> str | None`.
- `list_rows() -> list[tuple[str, str, str, str]]`: the four columns, for tests.

### 2.2 `src/pylzr/gui/style.py`

A block after the combo popup rule, for the list role:

```
QTreeWidget[role="list"] {{
    background: {t.CARD}; border: 1px solid {t.BORDER}; border-radius: {t.RADIUS}px;
    color: {t.TEXT}; font-size: {t.SIZE_LABEL}px; outline: 0;
}}
QTreeWidget[role="list"]::item {{ padding: 3px 4px; }}
QTreeWidget[role="list"]::item:hover {{ background: {t.RAISED}; }}
QTreeWidget[role="list"]::item:selected {{ background: {mix(t.ACCENT, t.CARD, 0.18)}; color: {t.TEXT}; }}
QTreeWidget[role="list"] QHeaderView::section {{
    background: {t.CARD}; color: {t.TEXT_DIM}; border: none; border-bottom: 1px solid {t.BORDER};
    padding: 3px 4px; font-size: {t.SIZE_LABEL}px;
}}
```

These use existing tokens only, so `test_stylesheet_is_built_from_theme_tokens` keeps passing.

### 2.3 `src/pylzr/gui/dmx_tester.py`

- `from .pattern_library import PatternLibraryTab`.
- After the Attributes tab: `self.patterns = PatternLibraryTab(self)`, then `self._add_tab(self.patterns, 'Patterns')`. It's parented to the window so the delete confirm has a parent.
- The docstring names the third tab: "Patterns (browse and tag a patched fixture's patterns, `patterns`; give it the patch with patterns.set_rig())".

### 2.4 `src/pylzr/gui/main_window.py`

- `_show_fixtures()` and `_open_dmx_tester()`: call `tester.patterns.set_rig(rig, library.vocabulary)` next to the Attributes call, building the rig once in each method (`rig = library.rig()`).
- `_open_dmx_tester()` connects `tester.patterns.binding_edited` to `_on_binding_edited`, and `vocabulary_edited` to `_on_vocabulary_edited`.
- New handlers, in the Fixtures section after `_on_patch_edited`:

```python
def _on_binding_edited(self, binding: Binding, change: str):
    """The Patterns tab changed a type's tags: save your copy of its binding."""
    path = self.library.folder / 'bindings' / f'{binding.key}.json'
    try:
        self.library.save_binding(binding)
    except (OSError, ValueError, RuntimeError) as e:
        reason = (e.strerror or str(e)) if isinstance(e, OSError) else str(e)
        log.error(f"Patterns: couldn't save {path} ({reason})")
        self._dmx_tester.patterns.show_problem(f"Couldn't save: {reason}")
        return
    log.info(f'Patterns: {change} ({binding.name}), saved to {path}')
    self._show_fixtures()

def _on_vocabulary_edited(self, vocabulary: Vocabulary, category: str):
    path = self.library.folder / VOCABULARY_FILE
    try:
        self.library.save_vocabulary(vocabulary)
    except (OSError, RuntimeError) as e:
        ...same shape: log.error + show_problem; return
    log.info(f'Patterns: new category "{category}", saved to {path}')
    self._show_fixtures()
```

- `library.folder` is never None in the app (`store.fixtures_folder`). `RuntimeError` covers the library's "no fixtures folder" case anyway.
- The imports gain `Binding` and `Vocabulary` from `..fixtures`, and `VOCABULARY_FILE` from `..fixtures.library`. If `fixtures/__init__` already exports what's needed, use that.
- The class docstring gains one line about the Patterns tab saving through the library.

### 2.5 `src/pylzr/gui/__init__.py`

Export `PatternLibraryTab`.

### 2.6 Docs

| File | Change |
|---|---|
| `docs/design/d2-patterns-tab.md` | Brought in line with this plan in the same commit as the plan: `binding_edited(Binding, str)` and `vocabulary_edited(Vocabulary, str)` (the string is for the log line); Power sent as an explicit 'off'; ratings on scales the form doesn't show, and a category not in your list, are kept; a refresh keeps unsaved edits unless this pattern's tag changed. |
| `docs/AUDIT.md` | Plan-change row 2: Task 9 built (commit pending), hardware checks open. |
| `PLAN.md` | Task 9 DONE, with the count. |
| `HANDOFF.md` | Results, deviations, Q23–Q27 still to confirm. |
| `README.md` | No change: component 12 writes "Fixtures and patterns". |

---

## 3. New and changed names

| Name | Where |
|---|---|
| `PatternLibraryTab`, `LevelRow`, `ask_delete`, `delete_box`, `NEW_CATEGORY` | `gui/pattern_library.py` (new) |
| `DMXTesterWindow.patterns` | `gui/dmx_tester.py` |
| `MainWindow._on_binding_edited`, `_on_vocabulary_edited` | `gui/main_window.py` |
| style role `list` (`QTreeWidget`) | `gui/style.py` |

---

## 4. Safety

- **Output only through the tester protocol:** `channels_changed` writes the override layer, cleared when the window closes. Only the visible tab sends.
- **Raw values only from the picker:** each value box is limited to one allowed segment (Task 8). `Renderer.render` also refuses any value outside the pattern segments (`ValueError`).
- **Power is OFF** for every fixture until you turn it on in this tab, and is sent as 'off', not left at the profile's default.
- **"No pattern" can't be tagged:** Save is disabled on it, and `PatternLibrary` refuses it as well.
- **Files:** saving writes only your copy (`save_binding` and `save_vocabulary` go through `_target`, under your folder). A save that fails changes nothing.

---

## 5. Edge cases

| Case | Behaviour |
|---|---|
| Two fixtures of the same type | Tags are shared (one binding); each fixture keeps its own Power and browse position. Switching sends the new fixture's values, and the previous one goes back to its base (dark). |
| A fixture type without a pattern library (e.g. a binding with no `patterns`) | Not offered. If it's the only one, the tab shows `_EMPTY`. |
| Rename an entry to another entry's name | `with_entry` raises; the problem line says `the name "calm line" is already used`; nothing is emitted. |
| Rename to the same name in another case | Allowed (replacing itself). |
| Enter in the name field while Save is disabled | Nothing happens (`_save` checks the button). |
| An entry rated on a scale not in the vocabulary, or 0.5 from a hand-edited file | Kept as it was when saved, unless that row is clicked. |
| An entry whose category isn't in the vocabulary | Shown as "<category> (not in your list)" and kept when saving. |
| A new category typed as "  Line  Art " | Saved as "line art". An existing name is just selected; a bad one ("line!") shows the error. |
| Adding a category while editing a tagged entry | The refresh doesn't reload the entry (its tag didn't change), so the unsaved edits stay and the new category is selected. |
| A failed save | Logged as an ERROR, `Couldn't save: …` in the tab, the library unchanged, the form unchanged. |
| The window closed and opened again | Power off, browse positions back to the first pattern, the form cleared. Tags are saved, so they stay. |
| Settings opened (reload) while the tester is open | `_show_fixtures` hands over the reloaded rig, and the form refollows only if this pattern's tag changed (e.g. the file was edited by hand). |
| A fixture removed from the patch while it's shown | `set_rig` drops its view and shows the first remaining one, or `_EMPTY`. |
| The binding's profile isn't available | The type isn't in `rig.usable`, so it isn't offered. |

---

## 6. Order of work

1. `pattern_library.py`: `LevelRow`, `ask_delete` and `delete_box` with their tests (7.1).
2. The tab: layout, fixture choice, browsing and output (7.2, groups A–B).
3. The form, save, delete, categories and the list (7.2, groups C–F).
4. `style.py` list rule; `dmx_tester.py`; `__init__.py`; the `test_dmx_tester.py` changes (7.3).
5. `main_window.py` handlers; window tests (7.4).
6. Full suite ×3, ruff, regression table, a styled screenshot, docs.

---

## 7. Tests

Baseline 1476. **49 new tests, giving 1525.** Three existing tests change (7.3, 7.4).

Helpers in `tests/test_pattern_library.py`:
- `make_rig(*entries, renderers=None)`, as in `test_attribute_tester.py`;
- `saved(tab, rig)`, which plays `MainWindow`'s part: it takes the last `binding_edited` binding, compiles it with the Gruolin profile (`compile_fixture(binding, renderer().resolved.profile)`), and calls `tab.set_rig` with a rig using that renderer. It returns the new rig.
- Fixtures:
  - `tab`: a `PatternLibraryTab` with `confirm_delete` recording its calls and answering from a list;
  - `sent`, `edits` and `vocab_edits`, which capture the three signals;
  - `gruolin`: one Gruolin at 1;
  - `tagged`: one Gruolin with `tagged_gruolin()` at 1.

### 7.1 `LevelRow` and the confirm

| # | Test | Checks |
|---|---|---|
| 1 | `test_level_row_click_lights_one_and_again_clears` | Click 4: value 0.8 and only button 4 lit. Click 2: 0.4. Click 2 again: None. `changed` is emitted on each of the three clicks. |
| 2 | `test_level_row_shows_a_stored_value_quietly` | `set_value(0.6)` lights 3 with no emit. `set_value(None)` lights none. |
| 3 | `test_level_row_keeps_an_untouched_odd_value` | `set_value(0.5)`: `value()` is 0.5 (button 2 or 3 is lit, by `value_level`). After a click it's a level value. |
| 4 | `test_delete_box_defaults_to_cancel` | The text names the tag and the type; Cancel is the default and escape button; the Delete button has DestructiveRole. |

### 7.2 `tests/test_pattern_library.py`: the tab

**A. Fixture choice**

| # | Test | Checks |
|---|---|---|
| 5 | `test_only_fixtures_with_patterns_are_offered` | A Gruolin, plus an EL400 whose binding has its `patterns` section removed (`el400.renderer(data)`; if that doesn't resolve, a Gruolin binding without `patterns`): only the Gruolin is listed. |
| 6 | `test_nothing_to_tag` | An empty patch: `_EMPTY` shows, the cards are hidden, and `resend()` sends `(1, [])`. |
| 7 | `test_the_type_note_names_the_type` | Shows "Gruolin RGB Beam (36ch)". |
| 8 | `test_each_fixture_keeps_its_power_and_position` | Two Gruolins at 1 and 37. Set Power and a pattern on Laser L; switch to Laser R: Power off, first pattern, the start at 37. Switch back: both kept. |
| 9 | `test_a_new_patch_drops_what_no_longer_fits` | A view for a removed fixture is dropped; a retyped one is reset. |

**B. Browsing and output**

| # | Test | Checks |
|---|---|---|
| 10 | `test_starts_dark_on_the_first_real_pattern` | Shown: the picker shows `{Group 0, Selection 1}`, Power OFF, and the last send equals `render_fixture('Laser', {power: 'off'}, {'a': {...}})`. Channel 1 (On/Off) is 0. |
| 11 | `test_browsing_sends_exactly_the_renderers_frame` | Pick Group "Animation patterns", Selection 15, Power on: the send equals the renderer's output. Layer B's pattern channels (20–21) are the "no pattern" values (Q23). Everything except power and the layer A pattern channels equals the renderer's defaults (Q24). |
| 12 | `test_power_toggles_output` | ON: channel 1 is 255. OFF: 0. The text follows. |
| 13 | `test_a_fixture_without_power_hides_the_toggle` | The EL400 (`tests/el400.py`: it has a pattern library and no power channel): the toggle is hidden, and the send equals `render_fixture(name, {}, {'a': values})`. |
| 14 | `test_set_rig_sends_only_while_shown` | As the Attributes tab's test. |
| 15 | `test_the_tagged_line` | Untagged: "Not tagged yet". At 64/15 on `tagged`: "Tagged as tunnel 3 (tunnel)". At Selection 0: `_NO_PATTERN_TEXT`. |

**C. The form follows the browser (Q25)**

| # | Test | Checks |
|---|---|---|
| 16 | `test_browsing_to_a_tagged_pattern_loads_it` | Name, category and the energy row (4) are loaded; `loaded()` is 'tunnel 3'; the button says "Save changes"; Delete is enabled. |
| 17 | `test_browsing_to_an_untagged_pattern_clears_only_the_name` | After 16, browse to 0/7: name '', category still tunnel, energy still 4, Delete disabled, the button says "Save". |
| 18 | `test_no_pattern_cannot_be_saved` | At Selection 0: Save disabled; Enter in the name field emits nothing. |
| 19 | `test_the_name_suggestion` | Category tunnel on `tagged`: placeholder "tunnel 1"; with "tunnel 1" tagged too, "tunnel 2". On the loaded "tunnel 3" its own number is free. |

**D. Save**

| # | Test | Checks |
|---|---|---|
| 20 | `test_save_tags_a_new_pattern_at_the_end` | On `gruolin` (empty library), 0/7, name "fan", category line, energy 2: one `binding_edited`. Its library has one entry with exactly `{'Pattern Group': 0, 'Pattern Selection': 7}`, 'line', `{'energy': 0.4}`; the change text is `tagged "fan"`; the binding keeps its key. |
| 21 | `test_save_with_no_name_uses_the_suggestion` | Saved as "line 1". |
| 22 | `test_saving_changes_replaces_in_place` | On `tagged`, load 'tunnel 3', rename to 'Big tunnel' and set energy 5: the library keeps order (Big tunnel first, calm line second); the change text is `changed "Big tunnel"`. |
| 23 | `test_a_duplicate_name_is_refused` | 0/7 named "Calm Line": the problem line says the name is already used, and nothing is emitted. |
| 24 | `test_after_the_save_the_form_shows_the_saved_tag` | `saved(tab, rig)`: the tagged line, the list and `loaded()` show the new entry. |
| 25 | `test_a_failed_save_keeps_the_form` | Emit, then `show_problem("Couldn't save: disk full")` with no `set_rig`: the problem is shown, and the form's name, category and levels are unchanged. |
| 26 | `test_ratings_on_scales_not_shown_are_kept` | An entry with `{'energy': 0.8, 'warmth': 0.4}` and a vocabulary without warmth: saving it with a new name keeps warmth 0.4. |
| 27 | `test_a_hand_edited_rating_survives_saving_other_changes` | An entry with energy 0.5, renamed and saved: energy is still 0.5. |
| 28 | `test_a_category_not_in_your_list_is_kept` | An entry in category 'lost': shown as "lost (not in your list)" and saved as 'lost'. |

**E. Delete (Q26)**

| # | Test | Checks |
|---|---|---|
| 29 | `test_delete_asks_and_cancel_keeps_it` | The confirm answers False: it was asked once, with the entry and "Gruolin RGB Beam (36ch)"; nothing is emitted. |
| 30 | `test_delete_removes_the_entry` | The confirm answers True: the library is without 'tunnel 3' and keeps 'calm line'; the change text is `deleted "tunnel 3"`. After `saved()`, the form is untagged (name cleared), Delete disabled, and the list has one row. |

**F. Categories and the list**

| # | Test | Checks |
|---|---|---|
| 31 | `test_new_category_row_opens_and_cancel_restores` | Choosing "New category…" shows the row and disables Save; Cancel hides it and selects the earlier category. |
| 32 | `test_adding_a_category_emits_the_vocabulary` | "  Line  Art ": `vocabulary_edited` with `own_categories == ('line art',)`, and the text 'line art'. After `set_rig(rig, new_vocab)`: 'line art' is selected, the row is closed, and Save is enabled. |
| 33 | `test_an_existing_category_is_just_selected` | "Tunnel": tunnel is selected, nothing is emitted. |
| 34 | `test_a_bad_category_name_shows_why` | "line!": the problem line shows the vocabulary's message; nothing is emitted. |
| 35 | `test_adding_a_category_keeps_unsaved_edits` | While editing loaded 'tunnel 3' (name changed, not saved), add a category: after `set_rig` the typed name is still there and the new category is selected. |
| 36 | `test_the_list_shows_the_library` | `list_rows()` on `tagged`: `[('tunnel 3', 'tunnel', 'E4 S– C–', '64 · 15'), ('calm line', 'line', 'E– S– C–', '0 · 6')]`. The card title is `TAGGED (2)`. The values tooltip names the segments. |
| 37 | `test_choosing_a_row_browses_to_it` | Clicking 'calm line' (`setCurrentItem`): the picker shows 0/6, it is sent live, and the form is loaded. |
| 38 | `test_browsing_to_a_tagged_pattern_selects_its_row` | And an untagged one clears the selection. Nothing is emitted by the selection itself. |
| 39 | `test_an_empty_library_lists_nothing_tagged` | One disabled row, `TAGGED (0)`. |

**G. Reset and layout**

| # | Test | Checks |
|---|---|---|
| 40 | `test_reset_puts_everything_back_without_sending` | After edits, Power on and a new-category row: `reset()` emits nothing; Power is off, the first pattern shows, the form is cleared, the row is hidden, the problem is hidden. |
| 41 | `test_styled_tab_fits_the_tester_window` | With `styled_app`, a `DMXTesterWindow` at its default size, on the Patterns tab with `tagged`: the Save button and the list are visible inside the tab, the list is at least 80 px high, and no `LevelRow` button is clipped (its geometry lies inside its row). |

### 7.3 `tests/test_dmx_tester.py`

- **Changed:** `test_channels_then_attributes` and `test_styled_window_keeps_the_page_as_it_was` expect `['Channels', 'Attributes', 'Patterns']`. The first is renamed `test_channels_attributes_then_patterns`.
- **New:**

| # | Test | Checks |
|---|---|---|
| 42 | `test_closing_resets_the_patterns_tab` | Power on in Patterns, close: the tab is reset. |

### 7.4 `tests/test_main_window_attributes.py`, new section `# ── The Patterns tab ──`

`setup()` grows a `tab='attributes'` argument. `test_the_tester_has_both_tabs` is renamed `test_the_tester_has_three_tabs` and expects `['Channels', 'Attributes', 'Patterns']` (changed, not new).

| # | Test | Checks |
|---|---|---|
| 44 | `test_patterns_go_out_at_the_fixtures_address` | Two Gruolins, Patterns tab, Laser 2, Power on: channel 37 is 255 and the pattern channels are at 37 + 2; Laser 1's channels are dark. |
| 45 | `test_tagging_saves_your_copy_of_the_binding` | Tag 0/7 "fan": `<fixtures_folder>/bindings/gruolin/rgb-beam-36ch.json` exists and reads back with that entry. The shipped file's bytes are unchanged. One INFO log line, `Patterns: tagged "fan" (Gruolin RGB Beam (36ch)), saved to …`. |
| 46 | `test_tags_reach_the_attributes_tab` | After tagging, the Attributes tab's pattern source "By name" is enabled and lists "fan". |
| 47 | `test_tags_survive_a_restart` | Tag, close the window, build a second window with `make_window()` (same config folder): its Patterns tab lists "fan". |
| 48 | `test_a_new_category_is_saved_to_your_vocabulary` | `vocabulary.json` has 'line art'; the tab has it selected. |
| 49 | `test_a_failed_save_says_why_and_changes_nothing` | `monkeypatch.setattr(w.library, 'save_binding', raising OSError(28, 'No space left on device'))`: one ERROR log line, the tab's problem line says "Couldn't save: No space left on device", the library and the files are unchanged. |
| 50 | `test_deleting_a_tag_saves_without_it` | `tab._confirm_delete = lambda *a: True`: the saved file has no entry. |

The count: 41 (7.1–7.2) + 1 (7.3) + 7 (7.4) = **49**, so **1525**. The numbers run to 50 because #43 isn't used.

---

## 8. Verification

1. Targeted: `pytest tests/test_pattern_library.py tests/test_dmx_tester.py tests/test_main_window_attributes.py tests/test_attribute_tester.py tests/test_style.py -q`.
2. Full `pytest -q` ×3 (**1525**); `ruff check .`; `git diff --stat tests/golden` is empty.
3. `git grep -n "ASSUMPTION(Q2[3-7])"` finds each of Q23–Q27 at least once in `pattern_library.py`.
4. A styled screenshot of the Patterns tab (`scratchpad/shots9.py`, offscreen, `tagged`, Power on, 'tunnel 3' loaded) is looked at for clipping and overlap and kept for review. It isn't committed.
5. **Regression table.** Break each item, run the named tests, and confirm they fail; then restore the file byte for byte (`scratchpad/regress9.py`):

| Broken | Must fail |
|---|---|
| `_render` sends no explicit power 'off' (unset) | #10 |
| `_render` puts the raw values on every layer | #11 |
| `set_rig` refollows on every refresh | #35 |
| `set_rig` never refollows | #24, #30 |
| `_follow` clears the category on an untagged pattern | #17 |
| `_save` doesn't check the button (Enter on "no pattern") | #18 |
| `_save` drops ratings on scales not shown | #26 |
| `LevelRow.value()` always rounds to a level | #3, #27 |
| `_save` appends instead of replacing (`replacing=None`) | #22 |
| Delete without the confirm | #29 |
| `_list_chosen` doesn't resend | #37 |
| `_fill_list` not quiet (selection browses) | #38 |
| `_on_binding_edited` doesn't refresh (`_show_fixtures` removed) | #46 |
| `_on_binding_edited` doesn't catch `OSError` | #49 |
| `reset()` keeps the views | #40, #42 |

6. **Manual and hardware (you)**, from the design note:
   1. Tag three Gruolin patterns in two categories, with ratings.
   2. Restart: they're listed.
   3. In the Attributes tab, By category and By name light them on the laser.
   4. The shipped binding file is unchanged.

   Also check the screenshot's look.

---

## 9. Checklist

- [ ] `LevelRow`, `ask_delete` and `delete_box` + 7.1
- [ ] The tab: groups A–G + 7.2
- [ ] Style rule; `dmx_tester.py`; `__init__.py`; 7.3
- [ ] `main_window.py` handlers; 7.4
- [ ] The suite ×3, ruff, golden unchanged, ASSUMPTION grep, screenshot, regression table
- [ ] Design note brought in line (in the plan commit); AUDIT row 2; PLAN Task 9 DONE; HANDOFF

---

## 10. Decisions in this plan (beyond the design's Q23–Q27)

- **The tab's signals carry a short change text** (`'tagged "fan"'`) for the log line. `MainWindow` can't tell an add from an edit from a delete by looking at the binding.
- **The form refollows on `set_rig` only if this pattern's tag changed** (or the fixture or type did). Otherwise adding a category, or Settings reloading the library, would throw away unsaved edits.
- **A `LevelRow` keeps an untouched stored value as is**, so saving an entry never rounds a hand-edited rating the user didn't touch. Ratings on scales the form doesn't show, and a category not in your list, are kept for the same reason.
- **Power is sent as 'off'**, not left unset, so the tab stays dark even on a fixture whose profile defaults to on.
- **The list is a `QTreeWidget`** with a new `list` style role, rather than rows of widgets like the Fixtures list. It's read-only and can hold many entries (the Gruolin has hundreds of patterns), so it needs no per-row widgets.
- **The window title stays "DMX Channel Tester"**, unchanged until component 12's docs pass. Renaming it is a one-line change if you want it sooner.

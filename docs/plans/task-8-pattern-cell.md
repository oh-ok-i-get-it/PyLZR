# Task 8: the pattern cell on its own, one wheel guard, one combo helper (I5, I6, I9): implementation plan

Branch `hayden/components-pt3`. Baseline: `pytest -q` gives **1451 passed**.

- Task text: `PLAN.md`, Task 8.
- Design: `docs/design/d2-patterns-tab.md`, "Part 1".
- Audit: `docs/AUDIT.md` I5, I6, I9.

This is component 11, part 1. It's a refactor with no new behaviour, so that Task 9's Patterns tab starts from reusable pieces. There are two intended visible changes, both in the Settings status row (section 2.5):

- the status details are shortened to their width, which fixes a long audio name that is clipped mid-letter today;
- the Audio In detail's tooltip shows the full name when there's no reason to show.

Everything else must look and behave the same. The Attributes tab is screenshot-compared before and after (section 7).

---

## 1. What's there today (checked in this planning step)

| What | Where | Today |
|---|---|---|
| Pattern cell | `gui/attribute_tester.py:222-428` | `_PatternCell(_Cell)`: the source dropdown, plus a stacked page each for category, name and untagged; `default_raw` is `_default_raw` at `:227-235`. The untagged page (`_raw_page`, `:317-345`, with `_segment_chosen` and `_set_raw` at `:362-383`) is the piece Task 9 browses with. |
| Wheel guards | `attribute_tester.py:69-94` | Three subclasses, `_Slider`, `_Combo(ElidedComboBox)` and `_Spin`, each with the same `wheelEvent`: ignore the wheel unless focused. Each creation site also sets `Qt.StrongFocus` (`:99`, `:149`, `:329`). |
| Combo helpers, tester | `attribute_tester.py:97-109` | `_combo(items, tip)` builds a `_Combo` and adds the items. `_select(combo, data)` selects `max(0, findData(data))` with signals blocked. |
| Combo helpers, Settings | `settings_panel.py:75-98` | `_fill_combo(combo, items, current, fallback_row)` clears and refills with signals blocked. It cuts names over 32 characters to 30 + '…' and gives each item its full name as tooltip. `_select_data(combo, value)` selects the item if it's found, and emits. |
| Status details | `settings_panel.py:184`, `:398-416` | Plain `QLabel`s cut by character count: Audio In at 24, MIDI and DMX at 22, then '…'. Measured on 8 Dec with the real style: the Audio In cut (24 × 'A' + '…') is 202 px wide but gets 149 px, so it's clipped and the '…' never shows. 'PyLZR-MIDI (virtual)' is 106 px. The panel is 560 px (`_W`). |
| Global plot option | `spectrum_widget.py:88` | `pg.setConfigOptions(antialias=True)` in `SpectrumWidget.__init__`. `style.apply` (`style.py:429`) sets the other global options, and runs before any window (`__main__.py:32`). |
| Who uses the names | `attribute_label`, `choice_label` (`attribute_tester.py:57-66`) | The pattern cell needs `attribute_label` for scale names. Leaving it in the tester would make `pattern_cell` and `attribute_tester` import each other. Tests import it from `attribute_tester`. |

---

## 2. Changes by file

### 2.1 `src/pylzr/gui/widgets.py` (new helpers; docstring list updated)

```python
class _WheelGuard(QObject):
    """Lets a wheel over an unfocused control scroll the page instead (see scroll_safe)."""

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Wheel and not watched.hasFocus():
            event.ignore()               # Qt then offers the wheel to the parent: the page scrolls
            return True                  # the control never sees it
        return False


def scroll_safe(widget: W) -> W:
    """A control on a scrolling page that a wheel only changes once it has
    focus (clicked or tabbed to); otherwise the page scrolls, so scrolling
    never moves a laser setting. Returns the widget."""
    widget.setFocusPolicy(Qt.StrongFocus)
    widget.installEventFilter(_WheelGuard(widget))   # parented to the widget: lives as long as it
    return widget
```

- `W = TypeVar('W', bound=QWidget)`.
- **Why it behaves like the subclasses.** For a real (spontaneous) wheel event, `QApplication::notify` goes up the parents until a receiver both handles the event and accepts it. Returning True with the event ignored hands it on to the parent, as the old `event.ignore()` in `wheelEvent` did.
- **Testing it.** A wheel event sent by the tests (not spontaneous) is not passed to parents. So the tests check what the filter does to the control (value unchanged, event not accepted), not the page scrolling. The current test does the same (`test_attribute_tester.py:279-284`).

```python
def fill_combo(combo: QComboBox, items: Sequence[tuple[str, object]], current: object = None,
               fallback_row: int = -1, max_chars: int | None = None) -> None:
    """Replace a combo's items without emitting signals.
    items are (name, value) pairs; combo.itemData() gives the value back.
    Selects the item whose value == current, else fallback_row (-1: none).
    max_chars: a longer name is cut to max_chars - 2 characters + '…', and
    every item gets its full name as tooltip; None keeps names whole and
    sets no item tooltips."""
    blocked = combo.blockSignals(True)
    combo.clear()
    for text, value in items:
        if max_chars is not None and len(text) > max_chars:
            combo.addItem(text[:max_chars - 2] + '…', value)
        else:
            combo.addItem(text, value)
        if max_chars is not None:
            combo.setItemData(combo.count() - 1, text, Qt.ToolTipRole)
    row = combo.findData(current) if current is not None else -1
    combo.setCurrentIndex(row if row >= 0 else fallback_row)
    combo.blockSignals(blocked)


def select_data(combo: QComboBox, value: object, fallback_row: int | None = None, quiet: bool = False) -> None:
    """Select the item whose value is `value`; if there's none, fallback_row
    (None: leave the selection as it is). Emits like a user's pick, unless
    quiet."""
    row = combo.findData(value)
    if row < 0:
        if fallback_row is None:
            return
        row = fallback_row
    blocked = combo.blockSignals(quiet or combo.signalsBlocked())
    combo.setCurrentIndex(row)
    combo.blockSignals(blocked)


def scroll_safe_combo(items: Sequence[tuple[str, object]] = (), tip: str = '') -> ElidedComboBox:
    """An ElidedComboBox for a scrolling page (scroll_safe) holding `items`, the first selected."""
    combo = scroll_safe(ElidedComboBox())
    fill_combo(combo, items, fallback_row=0)
    combo.setToolTip(tip)
    return combo
```

These are the same as the code they replace:

- `fill_combo(..., max_chars=32)` is `_fill_combo` exactly.
- `select_data(c, v)` is `_select_data`.
- `select_data(c, v, fallback_row=0, quiet=True)` is the tester's `_select`. `max(0, findData)` picks row 0 when nothing is found; on an empty combo `setCurrentIndex(0)` leaves it at -1, as before.
- `scroll_safe_combo(items, tip)` is the tester's `_combo`. QComboBox selects row 0 when the first item is added, which is what `fallback_row=0` does.
- The one difference: the signal blocking now puts back the earlier state rather than always ending unblocked. That's safer, and the same in practice, since nothing else blocks these combos.

### 2.2 `src/pylzr/gui/panel_style.py`

- Move `attribute_label` and `choice_label` here from `attribute_tester.py`, unchanged.
- Docstring: "Small helpers shared by the settings panel, its sections and the tester tabs".
- `attribute_tester.py` imports them from here and uses them, so `from pylzr.gui.attribute_tester import attribute_label` in the tests keeps working with no change.

### 2.3 `src/pylzr/gui/pattern_cell.py` (new, about 230 lines)

Module docstring: "One layer's pattern in the tester: none, a tagged request, or an untagged pick of raw pattern-channel values. RawPatternPicker, the untagged pick on its own, is also the Patterns tab's browser."

- `SOURCES`, `NO_TAGS` (was `_NO_TAGS`; `attribute_tester` keeps nothing pattern-related).
- `default_raw(channels, none)`: `_default_raw`, unchanged apart from its name.
- `class RawPatternPicker(QWidget)`: the old `_raw_page`, as a widget.
  - `changed = pyqtSignal()`
  - `__init__(channels: tuple[PatternChannel, ...])`: the same widgets, layout and spacing as `_raw_page`:
    - per channel, a `label(channel.name)`, then a row with a segment dropdown (`scroll_safe_combo`, same item texts and tooltip) and a `scroll_safe(QSpinBox())` box (same settings and role);
    - `v.setContentsMargins(0, 0, 0, 0)`, `setSpacing(4)`.
  - `parts: dict[str, tuple[ElidedComboBox, QSpinBox]]`: was `raw_parts`.
  - `values() -> dict[str, int]`.
  - `set_values(values)`: the old `_set_raw`, quiet.
  - `_segment_chosen(channel)`: unchanged, and emits `changed`.
  - The spin box's `valueChanged` emits `changed`.
- `class PatternCell(QWidget)`: the old `_PatternCell`.
  - **Base class.** It no longer derives from `_Cell` (which stays in the tester), so neither module imports the other. It keeps `_Cell`'s interface:
    - `changed = pyqtSignal()`;
    - `setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)` in `__init__`, as `_Cell.__init__` did;
    - `value()`, `set_value()`, `set_ignored()` (still a no-op), `set_matched()`.
  - **Untagged page.** `self.pages.addWidget(self.raw)`, where `self.raw = RawPatternPicker(self._channels)`; `self.raw.changed.connect(self.changed)`.
  - **Old attribute names kept.** `self.raw_parts = self.raw.parts`, the same dict, so tests and readers keep the name.
  - **Calls that change.** `_set_raw(...)` becomes `self.raw.set_values(...)`. The untagged `value()` returns `self.raw.values()`.
  - **Widgets.** `_combo` becomes `scroll_safe_combo`. `_select(c, d)` becomes `select_data(c, d, fallback_row=0, quiet=True)`.
  - **Unchanged.** The `_form_row`, `_category_page` and `_name_page` methods, and the texts.

### 2.4 `src/pylzr/gui/attribute_tester.py` (789 → about 560 lines)

- Delete `attribute_label` and `choice_label` (now imported from `panel_style`), the three wheel subclasses, `_combo`, `_select`, `SOURCES`, `_default_raw`, `_PatternCell` and `_NO_TAGS`.
- **Module docstring.** Unchanged, plus one line: the pattern cell is in `pattern_cell.py`.
- **`_SliderCell`.** `self.slider = scroll_safe(QSlider(Qt.Horizontal))`; drop its `setFocusPolicy` line.
- **`_OptionCell`.** `scroll_safe_combo(...)`, and `select_data(self.combo, value, fallback_row=0, quiet=True)`.
- **Fixture dropdown** (`:478`). `scroll_safe_combo([], tip)`.
- **Pattern cells.** `_patterns: dict[str, PatternCell]`, and `_build_grid` makes `PatternCell(...)`. The `pattern_cell()` read-back's return type changes to match.
- **Imports.** Drop `QAbstractSpinBox`, `QSpinBox` and `QStackedWidget` if nothing else uses them (ruff will say), and `PatternChannel`, `LEVELS` and `level_value` if unused.

### 2.5 `src/pylzr/gui/settings_panel.py`

- Delete `_fill_combo` and `_select_data`; import `fill_combo`, `select_data` and `ElidedLabel` from `.widgets`.
- `NAME_CHARS = 32  # longer device and port names are cut in the open list (full name as tooltip)`. Every `fill_combo` call passes `max_chars=NAME_CHARS`. Those calls are in `_dropdown` (`:377`), `set_audio_devices` (`:426`) and `set_midi_ports` (`:431`).
- `_select_data(...)` becomes `select_data(...)` at `:419`, `:448` and `:451`.
- **Status details** (`:184`):

  ```python
  val = ElidedLabel('—')
  val.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)   # its text's width, up to DETAIL_W
  val.setMaximumWidth(DETAIL_W)
  ```

  with `DETAIL_W = 120  # each status detail's most room: the three fit the 560 px panel with their dots and names`.

  **Why the cap is needed.** When the row is short of room, Qt's box layout takes the shortfall *equally* from every item that can shrink (`qGeomCalc`). Without the cap, a long audio name would also cut 'PyLZR-MIDI (virtual)'. With it, the shortfall can't happen. 106 px for the MIDI name and about 90 px for 'via 10.201.6.50' fit. The fit is checked by test 6.5 #18.

  **Why not Ignored.** `ElidedLabel`'s default Ignored policy would give the labels 0 px next to the row's stretches.
- **`set_audio_status`.**

  ```python
  self._audio_val.setText(text)
  self._audio_val.setToolTip(reason or text)
  ```

  - The dot's tooltip is still `reason`.
  - Changed: with no reason, the detail's tooltip is the full name (today it's empty). This is the second intended visible change.
- **`set_midi_status`.** `setText(text)`; the tooltip is then the full text (new; `ElidedLabel` does it).
- **`set_dmx_status`.** `setText(detail)`; the explicit `setToolTip(detail)` goes, since `ElidedLabel.setText` sets it.

### 2.6 `src/pylzr/gui/spectrum_widget.py` and `src/pylzr/gui/style.py` (I9)

- `spectrum_widget.py:88`: delete the `pg.setConfigOptions(antialias=True)` line.
- `style.apply`: `pg.setConfigOptions(background=theme.BG, foreground=theme.AXIS, antialias=True)`.
- The docstring line "pyqtgraph reads its colours when a plot is created" becomes "its colours and antialiasing".
- **In the app:** identical, since `apply` runs before `MainWindow` is built.
- **In the tests:** unstyled tests now build plots without antialiasing. No test reads pixels from a plot.

### 2.7 `tests/conftest.py`

`styled_app` also saves `pg.getConfigOption('antialias')` and puts it back, as it does for background and foreground.

### 2.8 `tests/shipped.py`

Move `tagged_gruolin()` here from `test_attribute_tester.py:30-35`: the Gruolin renderer with a few tagged patterns. The new `test_pattern_cell.py` uses it too. `test_attribute_tester.py` then imports it from `shipped`.

### 2.9 Docs

- `docs/AUDIT.md`: the I5, I6 and I9 rows are set to done (commit pending review).
- `PLAN.md`: Task 8 is marked DONE, with the new test count.
- `HANDOFF.md`: current state, results, and deviations if any.
- `docs/design/d2-patterns-tab.md`: only if something differed from it.
- `README.md`: no change.

---

## 3. New and changed names

| Name | Where | Notes |
|---|---|---|
| `scroll_safe`, `scroll_safe_combo`, `fill_combo`, `select_data` | `gui/widgets.py` | new public helpers |
| `attribute_label`, `choice_label` | `gui/panel_style.py` | moved, still importable from `attribute_tester` |
| `PatternCell`, `RawPatternPicker`, `default_raw`, `SOURCES`, `NO_TAGS` | `gui/pattern_cell.py` | new module; `_PatternCell` and `_default_raw` are gone |
| `NAME_CHARS`, `DETAIL_W` | `gui/settings_panel.py` | new constants |
| removed | `_Slider`, `_Combo`, `_Spin`, `_combo`, `_select` (tester); `_fill_combo`, `_select_data` (Settings) | no other users (grep) |

---

## 4. Edge cases

- **Wheel over the spin box's text field.** The receiver is the spin box's inner line edit, which ignores the wheel, so Qt offers it to the spin box. The filter on the spin box then sees it, at the same point where the old `_Spin.wheelEvent` ran.
- **A combo's open list.** It's a popup window. The filter is on the combo itself, so wheeling inside the open list scrolls it as before.
- **`select_data` with `value=None`.** The tester's '—' items hold None. `findData(None)` behaves as it did in `_select`, and `fallback_row=0` gives the same row.
- **`fill_combo` with no items and `fallback_row=0`.** `setCurrentIndex(0)` on an empty combo leaves it at -1, as the tester's empty fixture dropdown has today.

---

## 5. Order of work

1. **Screenshots before** (section 7, step 1), on the unchanged code.
2. `widgets.py` helpers and their tests (6.1).
3. `panel_style.py` names; `pattern_cell.py`; `attribute_tester.py` (6.2, 6.3); `tests/shipped.py`.
4. `settings_panel.py` (6.4, 6.5).
5. I9 (6.6, 6.7); `conftest.py`.
6. The full suite ×3, ruff, the regression table, screenshots after, docs.

---

## 6. Tests

Baseline 1451. **25 new tests, giving 1476.** One test is replaced by three cases (+2); four existing assertions change.

### 6.1 `tests/test_widgets.py`, new section `# ── scroll_safe, fill_combo, select_data (I5, I6) ──`

| # | Test | Checks |
|---|---|---|
| 1–3 | `test_an_unfocused_control_lets_the_wheel_through[slider\|combo\|spin]` | `scroll_safe(widget)` sets `Qt.StrongFocus`. A `QWheelEvent` sent with `QApplication.sendEvent` leaves the value unchanged and is not accepted. |
| 4–6 | `test_a_focused_control_takes_the_wheel[slider\|combo\|spin]` | `monkeypatch.setattr(widget, 'hasFocus', lambda: True)`; the same event changes the value. The combo has two items and starts on the second, so a wheel up moves it to the first. |
| 7 | `test_fill_combo_replaces_items_without_emitting` | The old items are gone, `itemData` gives the values back, and `currentIndexChanged` was not emitted. |
| 8 | `test_fill_combo_selects_current_else_the_fallback` | A known current is selected; an unknown one gives `fallback_row`; `-1` selects nothing. |
| 9 | `test_fill_combo_cuts_long_names_only_when_asked` | `max_chars=32`: `'X' * 40` shows as `'X' * 30 + '…'`, with the full name as the item tooltip; a short name still gets a tooltip. `None`: names whole, `itemData(i, Qt.ToolTipRole)` is None. |
| 10 | `test_select_data_emits_like_a_pick` | It emits once, selecting the same again doesn't emit, and an unknown value leaves the selection as it was. |
| 11 | `test_select_data_quietly_with_a_fallback` | `quiet=True`: no emit. Unknown value with `fallback_row=0`: row 0. Signals are unblocked afterwards. |
| 12 | `test_scroll_safe_combo_is_filled_and_scroll_safe` | Items, the first selected, the tooltip, and a sent wheel event not accepted. |

### 6.2 `tests/test_pattern_cell.py` (new)

Uses `shipped.renderer(GRUOLIN)` and `shipped.tagged_gruolin()`.

| # | Test | Checks |
|---|---|---|
| 13 | `test_raw_picker_shows_values_without_emitting` | `set_values({'Pattern Group': 40, 'Pattern Selection': 7})`: the group dropdown is on "Line patterns, folder 3 · 32–47", the box's range is 32–47, `values()` gives the same dict back, and `changed` was not emitted. |
| 14 | `test_choosing_a_segment_starts_at_its_first_value` | Picking the segment 48–63: the box shows 48, its range is 48–63, and `changed` was emitted once. |
| 15 | `test_typing_a_value_emits_changed` | The box's `setValue(5)`: `changed` once, and `values()` has 5. |
| 16 | `test_default_raw_skips_no_pattern` | Gruolin: `{'Pattern Group': 0, 'Pattern Selection': 1}`. A channel with no "none" value gets its first segment's start. |
| 17–20 | `test_pattern_cell_shows_what_it_is_given[none\|category\|name\|raw]` | With `tagged_gruolin()`: `set_value(v)` then `value() == v`, the source dropdown shows the matching source, and nothing was emitted. |

### 6.3 `tests/test_attribute_tester.py`

- **Replaced:** `test_scrolling_over_a_control_does_not_change_it`. It called `slider.wheelEvent(event)` directly, which an event filter doesn't see.
- **New, cases 21–23:** `test_scrolling_over_a_control_does_not_change_it[size slider|option combo|untagged spin]`. The tab is on the Gruolin; layer A's pattern is set to Untagged for the spin box case. The event goes through `QApplication.sendEvent`. The value, `tab.state()` and `tab.raw_patterns()` are unchanged, and the event is not accepted.
- **Changed:** `tagged_gruolin` is imported from `shipped`.

Every other test in the file, and all of `test_attribute_tester_layout.py`, passes **unchanged**.

### 6.4 `tests/test_settings_panel.py`, changed assertions

| Test | Old assertion | New assertion |
|---|---|---|
| `test_status_indicators`, line 96 | the cut text | `_audio_val.text() == 'A' * 30` (the full text); `shown_text()` is checked in #24 |
| `test_long_dmx_status_is_shortened_with_full_tooltip` | the cut text | `text() == detail` and `toolTip() == detail`; with the panel shown, `shown_text()` ends in '…' |
| `test_audio_status_reason_is_the_tooltip`, last line | `toolTip() == ''` | `toolTip() == 'Mic'` |

`test_long_names_are_truncated` and `test_long_names_keep_the_full_name_as_tooltip` pass unchanged: those are the dropdowns, which keep `max_chars=32`.

### 6.5 New in `tests/test_settings_panel.py`

| # | Test | Checks |
|---|---|---|
| 24 | `test_status_details_fit_their_columns` | With `styled_app`, the panel shown at 560 px. Audio is a 60-character name, MIDI 'PyLZR-MIDI (virtual)', DMX 'via 10.201.6.50'. MIDI and DMX are shown in full (`shown_text() == text()`). Audio's `shown_text()` ends in '…'. Every label is at most `DETAIL_W` wide, each label ends left of the next group's dot, and the DMX label ends inside the panel. |

### 6.6 `tests/test_style.py`

| # | Test | Checks |
|---|---|---|
| 25 | `test_antialiasing_is_set_with_the_other_plot_options` | With `styled_app`: `pg.getConfigOption('antialias') is True`. |

### 6.7 `tests/test_spectrum_widget.py`

| # | Test | Checks |
|---|---|---|
| 26 | `test_building_a_spectrum_changes_no_global_plot_option` | Set `antialias` False (restored afterwards), build a `SpectrumWidget`: still False. |

The count: 12 (6.1) + 8 (6.2) + 2 (6.3, three cases replacing one test) + 1 (#24) + 1 (#25) + 1 (#26) = **25 new tests**, so **1476**. The numbers run to 26 because 21–23 replace one test.

---

## 7. Verification

1. **Screenshots before the change.** `scratchpad/shots8.py` (not committed) renders `grab()` images, with `style.apply`, offscreen, at fixed sizes, to `scratchpad/before/`:
   - The Attributes tab at 560×600 on the Gruolin, in four states:
     - (a) nothing set;
     - (b) layer A Untagged at group 40 / number 7, layer B By name on `tagged_gruolin()`, Power on, size 0.5;
     - (c) the same state scrolled to the bottom;
     - (d) layer B By category, with energy at 4.
   - The Settings panel, with short status texts ('Fake Mic', 'PyLZR-MIDI (virtual)', 'Off').
2. After the change, the same script writes `scratchpad/after/` and compares images pixel by pixel:
   - The Attributes tab must be **identical** in all four states.
   - The Settings panel may differ only inside the status row's three detail labels. `ElidedLabel`'s size hint can differ from `QLabel`'s by a pixel or two, moving the next group. Any difference is listed in HANDOFF.
3. Targeted: `pytest tests/test_widgets.py tests/test_pattern_cell.py tests/test_attribute_tester.py tests/test_attribute_tester_layout.py tests/test_settings_panel.py tests/test_style.py tests/test_spectrum_widget.py tests/test_main_window.py tests/test_main_window_attributes.py -q`.
4. Full `pytest -q` ×3 (**1476**); `ruff check .`; `git diff --stat tests/golden` is empty.
5. `wc -l src/pylzr/gui/attribute_tester.py` is about 560.
6. **Regression table.** Break each item, run the named tests, and confirm they fail; then restore the file byte for byte (`scratchpad/regress8.py`):

| Broken | Must fail |
|---|---|
| `_WheelGuard` returns False for an unfocused wheel (the control takes it) | #1–3, #21–23 |
| `_WheelGuard` swallows the wheel even with focus | #4–6 |
| `RawPatternPicker`'s spin box not `scroll_safe` | #23 |
| `fill_combo` doesn't block signals | #7 |
| `fill_combo` ignores `max_chars` | #9, `test_long_names_are_truncated` |
| `select_data` ignores `quiet` | #11 |
| `select_data` ignores `fallback_row` | #11 |
| `RawPatternPicker.set_values` emits | #13 |
| `PatternCell.set_value` emits (source not selected quietly) | #17–20 |
| Status detail without `setMaximumWidth(DETAIL_W)` | #24 |
| `set_audio_status` tooltip back to `reason` only | `test_audio_status_reason_is_the_tooltip` |
| `style.apply` without `antialias=True` | #25 |
| `SpectrumWidget` still sets `antialias` | #26 |

7. **Manual (you).**
   - In the Attributes tab, scroll over sliders, dropdowns and the untagged value boxes without clicking them: the page scrolls and nothing changes. Click one, then scroll: it changes.
   - Settings with a long audio device name: it ends in '…', and hovering shows the full name.

---

## 8. Checklist

- [ ] Screenshots before (7.1)
- [ ] `widgets.py` helpers + 6.1
- [ ] `panel_style.py` names; `pattern_cell.py`; `attribute_tester.py`; `tests/shipped.py`; 6.2, 6.3
- [ ] `settings_panel.py`; 6.4, 6.5
- [ ] I9; `conftest.py`; 6.6, 6.7
- [ ] Screenshots after; regression table; suite ×3; ruff; golden unchanged
- [ ] AUDIT I5, I6, I9; PLAN Task 8 DONE; HANDOFF

---

## 9. Decisions

- **`PatternCell` is a plain `QWidget`** with the same interface as `_Cell`, not a `_Cell` subclass. Otherwise `pattern_cell.py` and `attribute_tester.py` would import each other. The tab keeps pattern cells in their own dict (`_patterns`), so nothing depends on the common base.
- **`RawPatternPicker` is split out now**, though only Task 9 needs it on its own. It's the same widget tree, so this task's screenshots prove it unchanged before Task 9 builds on it.
- **`attribute_label` and `choice_label` move to `panel_style.py`** rather than a new module. `panel_style` already holds `label()`, which both tester modules use.
- **`DETAIL_W = 120` px is a fixed cap**, not a share worked out at run time. The panel's width is fixed (560 px), and test #24 pins that the three fit.
- **There are no open questions.** This task changes nothing a user decides.

# D2 component 11: the Patterns tab

Written 8 Dec 2026. Component 11 is the last feature of D2 (`ROADMAP.md`, "D2 remainder"). It's built in two tasks:

- **Task 8 (part 1)**: a tidy-up with no feature (audit I5, plus I6 and I9).
- **Task 9 (part 2)**: the Patterns tab itself.

The work plan is `PLAN.md`. The in-depth plans are `docs/plans/task-8-pattern-cell.md` (built as `39dfa7f`) and `docs/plans/task-9-patterns-tab.md`.

Open questions continue the numbering of `safety-phase.md` (Q23 on), so `# ASSUMPTION(Q<n>)` tags in the code stay unique.

## Why

The shipped Gruolin binding has an empty pattern library. Until patterns are tagged, two things are unusable:

- the Attributes tab's "By category" and "By name" pattern choices;
- any later content (D3 scenes, D4, D6 shows), which asks for "a tunnel, energy 4" and never for a pattern number.

Tagging a pattern means writing these into the binding's `patterns.library`:

- the pattern's channel values (on the Gruolin, a group and a number);
- a name, a category and 1–5 ratings.

Everything below the GUI already exists and is tested:

| What | Code |
|---|---|
| Building a library entry | `PatternEntry` |
| Editing the library | `PatternLibrary.with_entry`, `PatternLibrary.without`; checks unique names, unique values and that a pattern isn't the "no pattern" values |
| Putting the library in a binding | `Binding.with_patterns` |
| Saving the binding | `FixtureLibrary.save_binding`; it writes your copy, never the shipped file |
| Categories and scales | `Vocabulary.with_category`, `FixtureLibrary.save_vocabulary` |

So component 11 is GUI only.

## Part 1 (Task 8): no behaviour change, except two status-row fixes

| Item | Change |
|---|---|
| I5 | Move the pattern cell out of `gui/attribute_tester.py` (789 lines) into a new `gui/pattern_cell.py`, as `PatternCell`. Its untagged picker becomes its own widget, `RawPatternPicker`: the Patterns tab browses with it. The three wheel-guard subclasses (`_Slider`, `_Combo`, `_Spin`) become one event filter, `widgets.scroll_safe()`. The tester drops to about 560 lines. |
| I6 | One `fill_combo` / `select_data` pair, in `widgets.py`, replaces two near-duplicate pairs:<br>• `settings_panel._fill_combo` / `_select_data`<br>• `attribute_tester._combo` / `_select`<br>The Settings status details (Audio In, MIDI, DMX) become `ElidedLabel`s, each with a maximum width, instead of cutting the text at 22–24 characters. |
| I9 | `pg.setConfigOptions(antialias=True)` moves from `SpectrumWidget.__init__` to `style.apply`, next to the other global pyqtgraph options. |

The two visible changes, both in the Settings status row:

- **Bug fix.** A long audio device name, cut at 24 characters, is still too wide for its column, so it is clipped mid-letter and its '…' never shows. This was measured on 8 Dec: the cut text is 202 px wide and gets 149 px. The details are now shortened to fit their width, with '…' and the full text in the tooltip.
- **New tooltip.** The Audio In detail's tooltip is the reason when there is one, as now, and otherwise the full name (today it's empty).

Everything else must be pixel-identical: the Attributes tab is screenshot-compared before and after (Task 8 plan, section 7).

## Part 2 (Task 9): the Patterns tab, `gui/pattern_library.py`

A third tab in the tester window, after Channels and Attributes, called **Patterns**. The window's default height is 660 px (was 600) so the form and list show without scrolling; the tab's cards sit in a scroll area, so your own scales scroll instead of growing the window. It follows the tester-tab protocol of components 9 and 10:

- `channels_changed(int, list)`, `resend()` and `reset()`;
- only the visible tab drives the output, through the override layer;
- closing the window resets it.

### Layout

```
Fixture [Laser 1 ▾]  Power [OFF]
Tags are saved for every Gruolin RGB Beam (36ch) (your copy of its binding).
⚠ Values go out live. Keep the laser aimed safely before changing anything.
┌ BROWSE ────────────────────────────────────────────┐
│ Pattern Group                                      │
│ [Line patterns, folder 1 · 0–15          ▾] [  0]  │   ← RawPatternPicker (layer A)
│ Pattern Selection                                  │
│ [Pattern · 1–255                         ▾] [  1]  │
│ Not tagged yet                                     │   or "Tagged as tunnel 3 (tunnel)"
└────────────────────────────────────────────────────┘
┌ TAGS ──────────────────────────────────────────────┐
│ Name        [                ]  placeholder: tunnel 4
│ Category    [tunnel ▾]          … + "New category…"
│ Energy      calm    [1][2][3][4][5]  intense       │   none pressed = unrated
│ Sharpness   smooth  [1][2][3][4][5]  sharp         │
│ Complexity  simple  [1][2][3][4][5]  complex       │   + your own scales
│ [Save]  [Delete]               status / problem    │
└────────────────────────────────────────────────────┘
┌ TAGGED (3) ────────────────────────────────────────┐
│ tunnel 3     tunnel   E4 S2 C—   0 · 14            │   click: browse to it
│ …                                                  │
└────────────────────────────────────────────────────┘
```

### Behaviour

**Fixture.**
- The fixtures offered are the patched, usable ones whose binding has patterns (`renderer.library is not None`). If there are none, the tab says "No patched fixture has patterns to tag: add one in Settings → DMX."
- Tags belong to the fixture's *type*, not the fixture: the library is part of the binding. The line under the fixture selector says so.

**Browsing.**
- The `RawPatternPicker` from Task 8, for layer A's pattern channels: a segment dropdown and a value box per channel, limited to the allowed segments. So no Maintenance or unknown value can be chosen.
- Each change goes out live:
  - `rig.render_fixture(name, {'power': …}, {'a': values})`;
  - layer B shows no pattern (ASSUMPTION(Q23));
  - every other attribute stays at the fixture's default (ASSUMPTION(Q24)). On the Gruolin that is full size, white, centred and still, which was checked on 8 Dec: size channel 0 is the largest and colour 0 is white.
- The Power toggle starts OFF for each fixture, as in the Attributes tab; nothing lights until you turn it on. It is sent as an explicit 'off', so the tab stays dark even on a fixture whose profile defaults to on.
- The line under the picker says "Not tagged yet", "Tagged as <name> (<category>)" (`library.find(values)`), or, on "No pattern", "This is "no pattern": nothing to tag".

**The form follows the browser.**
- Browsing to a tagged pattern loads its name, category and ratings: Save then updates it, and Delete removes it.
- Browsing to an untagged pattern clears the name and keeps the category and ratings from the form, for quick runs of similar patterns (ASSUMPTION(Q25)).
- Edits that haven't been saved are dropped when you browse away; there is no prompt (part of Q25).

**Name.**
- The placeholder suggests "<category> <n>", the lowest unused n.
- Saving with the name empty uses the suggestion.
- Names are checked by `PatternEntry` and `PatternLibrary`: 1–32 characters, unique ignoring case. A clash shows in the form's problem line, e.g. `The name "tunnel 3" is already used`, and nothing is saved.

**Category.**
- The vocabulary's categories (starters, then yours), then "New category…".
- "New category…" opens an inline field with Add and Cancel. Adding saves the vocabulary (`vocabulary.json`) and selects the new category.

**Ratings.**
- One row of 1–5 buttons per scale in the vocabulary: the starters, then yours from `vocabulary.json`.
- Pressing the lit button again clears it, leaving the scale unrated (matching counts an unrated scale as 3; the tooltip says so).
- New scales aren't made in the tab (ASSUMPTION(Q27)).

**Save.**
- Without a loaded entry, Save builds `PatternEntry(name, values, category, ratings)` and adds it at the end of the library.
- With one loaded, Save replaces that entry in place, keeping its position. A rename is a replace.
- The tab emits `binding_edited(Binding, str)` with `renderer.resolved.binding.with_patterns(new_library)` and a short change text for the log line (`'tagged "tunnel 3"'`, `'changed …'`, `'deleted …'`). It doesn't write files itself (like `FixtureList`, which emits the patch). New categories go out the same way, as `vocabulary_edited(Vocabulary, str)`.
- Save keeps what the form doesn't show: an entry's ratings on scales that aren't in the vocabulary, a category that isn't in your list (shown as "<category> (not in your list)"), and a stored rating that isn't a whole level (e.g. 0.5 from a hand-edited file) unless that row is clicked.
- `MainWindow` saves the binding, logs `Patterns: saved "tunnel 3" for Gruolin RGB Beam (36ch)`, and calls `_show_fixtures()`. That hands the new rig to the Attributes and Patterns tabs, so the Attributes tab's By category and By name choices light up.
- The Patterns tab keeps its fixture, browse position and form across that refresh. The form reloads from the library only if the tag at the current values changed (or the fixture or type did), so adding a category or Settings reloading the files never throws away unsaved edits.
- If the save fails (OSError, or ValueError from `save_binding`), `MainWindow`:
  - logs an error;
  - calls `patterns.show_problem(text)`;
  - leaves the library as it was. The tab never shows a tag that wasn't saved, and the form keeps its contents for another try.

**Delete.** Asks to confirm first (ASSUMPTION(Q26)), the same kind of box as removing a fixture (`fixture_list.ask_remove`), then saves the library without the entry.

**The list.**
- One row per tagged pattern, in library order. That order matters: ties in matching go to the earlier entry.
- Columns: name, category, ratings (the scales' initials and levels, "—" for unrated), and values (e.g. "0 · 14", with each channel's segment label in the tooltip).
- Clicking a row browses to its values: it goes out live and the form loads it.

**Reset** (the window closing): Power off, the browser back to its first pick, the form cleared. Nothing is emitted.

**Wiring.**
- `DMXTesterWindow.patterns` is added third.
- `MainWindow` calls `patterns.set_rig(rig, vocabulary)` wherever it calls it for the Attributes tab.
- `MainWindow` connects `binding_edited` and `vocabulary_edited` to new handlers that save through `FixtureLibrary`.

### Safety

- Output only through the tester protocol, which writes the override layer, cleared on close.
- Raw values only from the profile's allowed pattern segments: `Renderer.render` refuses any other value.
- Power starts off.
- "No pattern" can't be tagged: `PatternLibrary` refuses it, and Save is disabled on it.

### Hardware check (you)

1. Tag three Gruolin patterns in two categories, with ratings.
2. Restart PyLZR. The three are listed in the Patterns tab.
3. In the Attributes tab, By category and By name light the right patterns.
4. `bindings/gruolin/rgb-beam-36ch.json` is in your fixtures folder; the shipped file is unchanged.

## Open questions (assumptions until you decide)

| Q | Question | Assumption (most reversible) | Alternative |
|---|---|---|---|
| Q23 | Which layer shows the browsed pattern? | Layer A; layer B shows no pattern | The same pattern on both layers, or a layer choice |
| Q24 | What do the other attributes do while browsing? | The fixture's defaults (Gruolin: full size, white, centred, still) | Take the Attributes tab's settings for that fixture |
| Q25 | What does the form show for an untagged pattern? | Name cleared; category and ratings kept from the form; unsaved edits dropped without a prompt | Clear everything, or ask before dropping edits |
| Q26 | Does Delete ask first? | Yes, like removing a fixture | Delete at once |
| Q27 | Can new scales be made in the tab? | No: only categories ("New category…"); your scales come from `vocabulary.json` | A "New scale…" row (name, low and high labels) |

## Not in component 11

- Reordering the library (matching ties go to the earlier entry, so order matters slightly).
- Tagging on layer B.
- Importing or exporting tags.
- Editing scales.

Component 12 (Task 10) documents the tab in the README ("Fixtures and patterns") and the file formats in `docs/fixtures.md`.

P13 (code only tests use) is decided after this component, as `ROADMAP.md` says. Task 9 used neither `Renderer.defaults` nor `PatternChannel.allows`, since the picker limits values itself, so component 12 (Task 10) removed both, with the other P13 items.

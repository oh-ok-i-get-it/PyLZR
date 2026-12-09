# Task 10: docs and v0.6.0 (component 12), and P13: implementation plan

Branch `hayden/components-pt3`. Baseline: `pytest -q` gives **1526 passed** (at `789f0e8`).

- Task text: `PLAN.md`, Task 10.
- Scope: `ROADMAP.md`, "D2 remainder" (component 12) and "Folded into other work" (P13); `docs/AUDIT.md`, P13 and
  section 5 item 3 (the README's roadmap paragraph points at `ROADMAP.md`).
- No design note: component 12 adds no behaviour. This plan is the whole spec.

Component 12 closes D2. After it, `main` can take the branch as **v0.6.0**: fixture profiles, the patch, and the
Attributes and Patterns tabs.

One new open question, Q28 (section 10). It is built as its assumption. It touches only README prose, so there is no
code marker; the plan and HANDOFF record it.

---

## 1. What's there (checked in this planning step)

### 1.1 The README doesn't describe D2 at all

The README stops at v0.5.0. It describes the DMX output, the node setup and a one-page "Channel tester" (sliders). It
says nothing about:

- the Fixtures list in Settings → DMX (patching lasers, "Open fixtures folder");
- the tester's tabs (Channels, Attributes, Patterns);
- the fixtures folder, its files, and the shipped Gruolin profile and binding.

Stale lines found:

| Where | What's stale |
|---|---|
| `README.md:4` | `**Version:** 0.5.0` |
| `README.md:15` (Features) | DMX bullet mentions only the channel tester |
| `README.md:29`, `:32–40` (Project Structure) | `docs/` described as "Historical notes (original v0.3 README)"; no `fixtures/` package, no `ROADMAP.md` |
| `README.md:198` | "DMX mode sends what the **channel tester** sets": still true, but the tester now has three tabs |
| `README.md:236–243` (Channel tester) | Describes the window as a page of sliders; it is now the Channels tab of three |
| `README.md:287` (Saved Settings) | Doesn't mention the fixtures folder next to `PyLZR.ini` |
| `README.md:330–349` (Creator's Commentary) | "Fixture profiles" is listed as next work (done); the C++ version is "in early development" (cut, audit section 5 item 7); "finalizing support for Windows" (done in v0.4); "via OLA" (not planned); no pointer to `ROADMAP.md` (audit section 5 item 3). See Q28. |

The GUI labels the README must use, checked in the code:
- the button is **Channel tester…** (`dmx_settings.py:106`); the window title is **DMX Channel Tester**
  (`dmx_tester.py:42`); the tabs are **Channels**, **Attributes**, **Patterns**;
- the Fixtures list has **Add** and **Open fixtures folder** (`fixture_list.py:169`);
- the fixtures folder is `fixtures/` next to `PyLZR.ini` (`settings_store.py:103–106`): `%APPDATA%\PyLZR\fixtures`
  on Windows, `~/.config/PyLZR/fixtures` on macOS and Linux.

### 1.2 The file formats are documented only in docstrings

The module docstrings of `pylzr/fixtures/` are accurate and complete enough to build the reference from:

| File | Docstring source |
|---|---|
| Folder layout, shipped vs yours, override by key, never overwritten, `.unreadable.json` | `library.py` |
| Profiles (OFL subset; refused: 16-bit, switching channels, matrix) | `ofl.py` |
| Attributes (kinds, layers, `size@b`, `x_` extras) | `attributes.py`; the core list is `CORE` (26 attributes) |
| Bindings (keys, load vs resolve, safety rules, layers, priority) | `binding.py` |
| Mapping specs (5 types and their keys) | `specs.py` |
| Patterns block (channels, none, library entries, matching) | `patterns.py` |
| `vocabulary.json` (categories, scales, levels stored as 0.2–1.0) | `vocabulary.py`; starters: 9 categories, 3 scales |
| `patch.json` (name, type, address; problems that are kept, not refused) | `patch.py` |
| Strict reading (unknown keys refused with their place), atomic saves, `"version": 1` | `jsonio.py` |

Keys each format reads (from the `required`/`optional` calls):
- binding: `version`, `name`, `comment`?, `profile`, `mode`, `layers`?, `base`?, `extras`?, `mappings`, `patterns`?;
- extra: `name`, `kind`, `options`?, `layered`?, `description`?;
- specs: `type`, `attribute`, `comment`?; linear: `channel`, `segment`?, `invert`?, `max`?, `zero`?; bipolar: `channel`,
  `segment`?, `centre`, `limit`?, `invert`?; direction: `channel`, `forward`, `reverse`, `deadband`?; options:
  `values`; selected: `selector`, `default`, `choices`;
- patterns: `channels`, `none`, `library`; entry: `name`, `values`, `category`, `scales`?;
- vocabulary: `version`, `categories`?, `scales`? (each `name`, `low`, `high`);
- patch: `version`, `fixtures` (each `name`, `type`, `address`).

(? = optional.) The build re-reads `specs.py` for each spec type's exact keys and defaults before writing them down.

### 1.3 The version is in three files

`pyproject.toml:7`, `README.md:4` and `uv.lock:140` (the `pylzr` package entry) say `0.5.0`. `pylzr.__version__`
comes from the installed metadata (`src/pylzr/__init__.py`), so the `.venv` reports 0.5.0 until it's synced.
`ROADMAP.md:12–13` say v0.5.0 for D1 and D1.5, which stays true. `.github/check_package_data.py:30` has
`pylzr-0.5.0/…` in a comment as an example of a name; it stays. There is no changelog file and no git tag.

### 1.4 P13: all five items are still used only by tests

Checked with `git grep` over `src/` and `tests/`:

| Item | App use | Test use | Notes |
|---|---|---|---|
| `PatternChannel.allows` (`renderer.py:67`) | none | `test_renderer.py:257` (one line) | The picker limits itself through `segments`; `Renderer._raw_values` checks values with `check_value`. Task 9 didn't need it. |
| `Renderer.defaults` (`renderer.py:152–155`) | none (the renderer uses `self._defaults` itself) | `test_renderer.py:26, 28, 159, 277`; `test_patch.py:178` | `render({}).values` is the same bytes (`test_renderer.py:28` asserts exactly that). Task 9 didn't need it. |
| `FixtureLibrary.source` (`library.py:190–192`) and `_sources` (`:116–123`, `:233`) | none | `test_library.py:55, 68, 84, 205, 207, 216` | Every case is also visible through the type's name, the problem list or the file on disk. The Patterns tab's note says "your copy" in both cases, which is right: saving always writes your copy. |
| `AttributeSet.validate_state` (`attributes.py:261–270`) | none (`Renderer.render` validates key by key) | `test_attributes.py:188–203` | Its "given twice" check is duplicated in `render` and tested there (`test_renderer.py:116`). The per-key `AttributeSet.validate` it calls has no direct test. |
| `Tone.NOTICE` (`app_logger.py:33`) | colour entries only (`app_logger.py:54`, `theme.py:72`); nothing logs with it | none | |

The ROADMAP rule: "decided after component 11 …; whatever is still unused is removed in component 12". All five are
still unused, so all five go.

---

## 2. Changes by file

### 2.1 P13 removals (code)

| File | Change |
|---|---|
| `src/pylzr/fixtures/renderer.py` | Delete `PatternChannel.allows` and the `Renderer.defaults` property. `_defaults` stays (the renderer uses it). The `PatternChannel` docstring ("the segments a raw pattern may set it to") stays. |
| `src/pylzr/fixtures/library.py` | Delete `source()`. `reload` stops building `sources` (`chosen[1]` only), `self._sources` goes, and so does the line in `save_binding`. As built: with `_sources` gone nothing reads the source half of `_choose`'s `(source, value)`, so `_choose` returns the value alone (None if no candidate works), and `_Candidate` loses its `source` field. `YOURS`/`SHIPPED` stay (used by `_candidates`). |
| `src/pylzr/fixtures/attributes.py` | Delete `validate_state`. If `Mapping` and `Any` are then unused, remove the imports (ruff will say). |
| `src/pylzr/core/app_logger.py` | Delete `Tone.NOTICE` and its `_TONE_COLORS` entry. |
| `src/pylzr/gui/theme.py` | Delete the `Tone.NOTICE: WARN` line from `LOG_TONES`. |

`fixtures/__init__.py` exports none of these names, so its `__all__` doesn't change.

### 2.2 P13: the tests that used them

| File | Change |
|---|---|
| `tests/test_renderer.py` | Line 26: `list(r.render({}).values) == …`; line 28 drops its now-redundant `result.values == r.defaults` half (keeps `unsupported == ignored == ()`). Line 159: `r.render({}).values == bytes([7, 0, 0])`. Line 277: the channel's profile default, `r.resolved.profile.channels[r.resolved.channel('Pattern', 'b')].default_value == 0` (as built: `render({})` can't stand in here, since layer b's pattern mapping sends its "no pattern" value, 5). Line 257 becomes `assert b[0].segments[-1].end == 99`: the same fact ("layer b has fewer patterns") through the segments the picker uses. The line above it already checks the ranges, so the new line can simply go; keep it only if it reads better. |
| `tests/test_patch.py` | Line 178: `enumerate(renderer().render({}).values, 1)`. |
| `tests/test_library.py` | Each `library.source(GRUOLIN) == …` becomes the observable fact: line 55, dropped (only shipped files exist); line 68, already checked by `types()`; line 84, `library.types() == [(GRUOLIN, 'Gruolin RGB Beam (36ch)')]` (the shipped name, since yours didn't read); line 205, dropped (the file check and `renderers[GRUOLIN] is renderer` stay); line 207, `reloaded.types() == …` is not enough (same name), so it keeps the existing tag check on the next line, which only your copy has; line 216, dropped (`not yours.exists()` stays). |
| `tests/test_attributes.py` | `test_validate_state_normalises_keys_and_values` becomes `test_validate_normalises_keys_and_values`: `AttributeSet().validate(key, value)` for `size`/`1`, `pos_x@b`/`-0.5`, `power`/`'on'`, each giving an `AttrKey` and the value (`1.0` for size). `test_bad_states` becomes `test_bad_keys_and_values` over 4 cases (`power@b`, `sise`, `size`/`2`, `size@B`) with `validate(key, value)`. The "given twice" case is dropped: it was about whole states, and `render` checks it (`test_renderer.py:116`). |

Net: one test fewer (the "given twice" parameter).

### 2.3 `README.md`

**Version and overview.**
- Line 4: `**Version:** 0.6.0`.
- Features: the DMX bullet keeps its text. A new bullet after it: **Fixture profiles and patterns**: PyLZR knows what
  each of your laser's channels does (a profile in the Open Fixture Library format, plus a binding), so you can patch
  lasers at their addresses, try them attribute by attribute (size, colour, position, …), and tag their patterns by
  category and feel. Ships with the Gruolin RGB Beam (36ch).
- Project Structure: `docs/` becomes "Design notes, task plans, the audit and the fixture file reference"; add
  `ROADMAP.md` ("Phases and standing decisions"); add `fixtures/` under `src/pylzr/` ("Profiles, bindings, patterns,
  patch and rendering (no GUI); shipped data in `fixtures/data/`"); `gui/` becomes "Main window, panels, plots, the
  tester and its tabs, saved settings".

**DMX section.**
- Line 198's note: "In this version DMX mode sends what the tester sets (below)." The rest of the sentence stays.
- "Channel tester" (`:236`) becomes "### The tester" with one sentence before the existing text: **Channel tester…**
  opens a window with three tabs: **Channels** (raw values, below), and **Attributes** and **Patterns** (see
  [Fixtures and patterns](#fixtures-and-patterns)). Only the tab in front sends. The existing bullets stay, worded for
  the Channels tab, and the closing bullet says closing the window releases every tab.
  (The anchor `#channel-tester` isn't linked from anywhere: checked with `grep`.)

**New section `## Fixtures and patterns`**, after "Firewall", before "Dependencies". Plain user steps, the same
voice as the DMX section:

1. Opening paragraph: PyLZR describes a laser in two files, a **profile** (what every DMX value does, in the Open
   Fixture Library format) and a **binding** (how PyLZR's attributes, such as size, colour or position, map onto that
   profile, plus its pattern tags). Together they're a *fixture type*. Shows and, later, scenes speak attributes
   only, so a different laser needs only its own binding. The Gruolin RGB Beam (36ch) ships with PyLZR.
2. `### Patch your lasers`: Settings (⚙) → DMX → **FIXTURES** → **Add**: a name, a type and a start address (1–512).
   One row per laser. Overlaps, running past channel 512 and a missing type are allowed but shown under the row, and
   that fixture is skipped until fixed. The patch is saved as `patch.json`.
3. `### Try a laser: the Attributes tab`: pick the fixture; Power starts OFF; one row per attribute the laser has, a
   column per pattern output (the Gruolin has two, A and B); "—" means untouched (the laser's default); THIS LASER
   lists its own extras; the Pattern cell: Untagged (group and number), By category, By name (these need tags).
4. `### Tag patterns: the Patterns tab`: browse (group and number go out live on output A, B stays dark); the line
   says whether it's tagged; name (empty takes the suggestion, e.g. "tunnel 4"), category (or New category…), 1–5
   per scale (click again to clear); Save adds or updates; Delete asks first; the TAGGED list, click to go back to
   one. Browsing to an untagged pattern keeps the category and ratings, so a run of similar patterns is quick; unsaved
   changes are dropped when you browse away. Tags belong to the fixture type: every Gruolin you patch shares them.
5. `### Your fixtures folder`: where it is per OS (`%APPDATA%\PyLZR\fixtures`, `~/.config/PyLZR/fixtures`), and
   **Open fixtures folder** opens it. What's in it: `patch.json`, `vocabulary.json` (your categories and scales),
   `bindings/…` (your copy of a binding, made the first time you tag a pattern), and `profiles/…` for your own
   lasers. A file of yours overrides the shipped one of the same name; PyLZR updates never overwrite your files. A
   file that can't be read is listed in Settings with the exact place of the problem, and the shipped one is used
   instead. The formats: [`docs/fixtures.md`](docs/fixtures.md).
6. The laser-safety callout, as in the Channel tester section: both tabs send live.

**Saved Settings** (`:287`): add "Fixtures, tags and your own categories are kept in a `fixtures` folder next to it
(see [Your fixtures folder](#your-fixtures-folder))."

**Creator's Commentary**: Q28 (section 10). Built as its assumption:
- The "Recent versions have" list gets a fourth bullet: "added fixture profiles (in the Open Fixture Library
  format): PyLZR now knows what each of a laser's channels does, so you can patch lasers, drive them by attribute,
  and tag their patterns by category and feel".
- The existing fourth bullet (Art-Net) stays.
- "DMX mode can't play scenes yet …" list: drop the done "Fixture profiles" bullet; the other four stay as written.
  After the list, one line: "The full plan, with what's done and the decisions behind it, is in
  [ROADMAP.md](ROADMAP.md)."
- The paragraph "A C++ version is also in early development …" and the one after it ("Multiple expanded
  functionalities … via OLA … finalizing support for Windows") are replaced by one paragraph: "An earlier plan for a
  C++ version is shelved: the time-critical parts measured at well under a millisecond in Python, and the latency
  that matters comes from the audio chunk size and the averaging window, which the dynamic sound mode work fixes
  directly."
- Everything else in the section (the hobby, what I've tested on, contributions, the college-budget paragraph) stays
  word for word.

### 2.4 `docs/fixtures.md` (new): the format reference

For someone writing or fixing a profile, binding, `patch.json` or `vocabulary.json` by hand. Written from the
docstrings in 1.2; each statement is checked against the code it comes from.

Sections:
1. **Where files live.** Shipped (`pylzr/fixtures/data/`) and yours (the fixtures folder); the folder tree; a file's
   *key* is its path without `.json`; yours overrides the shipped one with the same key; saving never writes shipped
   files; a binding saved over an unreadable file of yours keeps the old one as `<name>.unreadable.json`.
2. **Reading rules.** UTF-8 JSON (a Windows BOM is fine); every file has `"version": 1`; unknown keys are errors (a
   typo like `"centr"` names its place, e.g. `mappings[3].centr`); problems are listed in Settings and the rest keeps
   working; saves are atomic, with stable formatting.
3. **Attributes.** The kinds (continuous 0–1, bipolar −1–1, option, pattern, event) and a table of the 26 core
   attributes (name, kind, whole fixture or per layer, choices), generated from `CORE` while writing and checked by a
   test (section 7). Layers: `size@b`; plain `size` is `size@a`. Extras: `x_…`, declared in a binding.
4. **Profiles.** The OFL format, where to get one (open-fixture-library.org, a fixture's JSON download), the parts
   PyLZR reads (`availableChannels`, capabilities with `dmxRange` and `type`, `modes`), and what it refuses (16-bit
   channels, switching channels, matrix fixtures).
5. **Bindings.** The top-level keys table; `layers` (offsets; a layer's channels must have the same segments as
   layer a's, except pattern channels); `base`; `extras` (keys); `mappings` in priority order, then one sub-section
   per spec type with its keys and one example each; segments (picked by any DMX value inside them; left out when the
   channel has one); the safety rules (every value on a described segment, never Maintenance, NoFunction only for off
   values) and that a binding breaking one is refused when loading.
6. **Patterns.** The `patterns` block: `channels`, `none` (the "no pattern" values), `library` entries (`name`,
   `values`, `category`, `scales` stored as 0.2–1.0 for levels 1–5); how a request matches (by name; by category,
   nearest on the named scales, unrated counts as 3, ties to the earlier entry); the Patterns tab writes this block.
7. **`vocabulary.json`.** `categories` and `scales` (`name`, `low`, `high`); the starters (9 categories, 3 scales)
   are always there and yours are added after them; naming rules (lowercase, up to 32 characters; labels up to 24).
8. **`patch.json`.** `fixtures` (`name`, `type` = a binding key, `address` 1–512); names unique ignoring case; the
   kept-but-shown problems (type missing, past 512, overlapping).

Examples: three complete files, each in a ```json block preceded by a marker comment that names its kind:
- `<!-- example: patch -->`: two Gruolins at 1 and 37;
- `<!-- example: vocabulary -->`: one category, one scale;
- `<!-- example: binding -->`: a small binding for the shipped Gruolin profile in its 36-channel mode: power, size,
  pos_x, color, and a `patterns` block with one entry. It must resolve against the shipped profile.

Fragments (one mapping spec each, the `patterns` block on its own) are plain ```json blocks with no marker; they must
still be valid JSON, so no `…` inside them. Section 7's tests hold this.

### 2.5 Version 0.6.0

- `pyproject.toml:7`: `version = "0.6.0"`.
- `README.md:4`: as in 2.3.
- `uv.lock`: run `uv lock --offline`. Expected diff: the one `version = "0.6.0"` line of the `pylzr` entry. If uv
  needs the network or changes anything else, revert the lock and edit that one line by hand, then check with
  `uv lock --check --offline`.
- Refresh the local `.venv` metadata so `pylzr.__version__` says 0.6.0: `uv sync --offline --inexact` (it touches
  only `.venv`, nothing committed; `--inexact` so nothing extra installed is removed). If that fails offline, skip it
  and say so in HANDOFF: the version test (section 7) reads the files, not the installed metadata.

### 2.6 Planning docs

| File | Change |
|---|---|
| `ROADMAP.md` | "Updated …" line: today's date and "after component 12". Done table: "D2 parts 0–10" becomes **D2** (components 0–12) and a new row **D2.5** (fail-safe output: P1–P7), both "v0.6.0"; the Patterns tab added to D2's text. "Next" loses "D2 remainder" and the D2.5 sub-section, except its open hardware check (the CR011R on DMX loss), which moves to a short "Open checks" list under Done, with the Patterns tags check. "Folded into other work": the P13 bullet says "done in component 12: all five removed". |
| `docs/design/d2-patterns-tab.md` | Last paragraph: "Task 9 used neither, so component 12 (Task 10) removed both, with the other P13 items." |
| `docs/AUDIT.md` | P13 row: decision "folded in", where "ROADMAP 'Folded into other work'; PLAN task 10; `docs/plans/task-10-docs-v060.md`", status "done (commit pending review)". Section 5 row 3: where adds "README Creator's Commentary points at it (task 10)". |
| `PLAN.md` | Task 10 → DONE; the counts line gets "1533 after Task 10"; "After task 10": the D3 prep refactors, and merging the branch as v0.6.0 (your call). |
| `HANDOFF.md` | Current state: Task 10 built, not committed, with results; Q28 in the assumptions list; next task. |

---

## 3. New and changed names

| Name | Where | Status |
|---|---|---|
| `PatternChannel.allows` | `fixtures/renderer.py` | removed |
| `Renderer.defaults` | `fixtures/renderer.py` | removed (`_defaults` stays) |
| `FixtureLibrary.source`, `_sources` | `fixtures/library.py` | removed |
| `AttributeSet.validate_state` | `fixtures/attributes.py` | removed |
| `Tone.NOTICE` | `core/app_logger.py` (+ `theme.LOG_TONES`, `_TONE_COLORS`) | removed |
| `tests/test_docs.py` | new | section 7 |

No public name in `fixtures/__init__.py`'s `__all__` changes.

---

## 4. Safety

Nothing here changes what is sent. The removed code is never called by the app (section 1.4). The golden files
(`tests/golden/pipeline.json`, `tests/golden/gruolin_renders.json`) must come out unchanged: that's the check that
`render` still sends the same bytes without the `defaults` property.

The README keeps both laser-safety callouts and adds one to the new section.

---

## 5. Edge cases

- **`uv lock` offline.** The lock records the project's own version; with the cache warm it shouldn't need the
  network. Fallback in 2.5.
- **The `.venv` still says 0.5.0** if `uv sync` is skipped: only `pylzr.__version__` at run time; the CI installs fresh.
  Recorded in HANDOFF if it happens.
- **Doc examples drifting from the code.** That's what the example tests are for: a renamed key or a new required
  one fails `test_docs.py`.
- **README anchors.** GitHub makes `## Fixtures and patterns` into `#fixtures-and-patterns` and `### Your fixtures
  folder` into `#your-fixtures-folder`. The link test (section 7) checks files, not anchors; the anchors are checked
  by hand in the build (each target heading exists, spelled the same).
- **CRLF.** Source and test files keep their line endings (edited with scripts that preserve them); the new doc and
  `test_docs.py` follow their folders (docs LF, tests CRLF, as the working tree has them).

---

## 6. Order of work

1. P13 code and tests (2.1, 2.2). Run the five test files, then the full suite and ruff. The goldens must be
   unchanged.
2. `tests/test_docs.py` with its tests (section 7), failing where the docs aren't written yet.
3. Version bump (2.5). The version test passes.
4. `docs/fixtures.md` (2.4). The example and attribute tests pass.
5. README (2.3). The link test passes; anchors checked by hand.
6. Planning docs (2.6).
7. Verification (section 8).

---

## 7. Tests

New `tests/test_docs.py`, about 70 lines. It reads files from the repository root (`Path(__file__).parents[1]`) and
needs no Qt.

| # | Test | Checks |
|---|---|---|
| 1 | `test_the_version_is_the_same_everywhere` | `pyproject.toml`'s version (`tomllib`), README's `**Version:**` line and `uv.lock`'s `pylzr` entry are equal. |
| 2–4 | `test_fixture_doc_examples_load[patch / vocabulary / binding]` | Each marked example parses and loads: `load_patch`, `Vocabulary.from_json`, and `load_binding(…).resolve(profile)` with the shipped Gruolin profile. The binding example also renders: `Renderer(resolved).render({'power': 'on'})` doesn't raise. |
| 5 | `test_every_json_block_is_valid_json` | Every ```json block in `docs/fixtures.md` parses, and exactly three carry a marker (one per kind). |
| 6 | `test_every_core_attribute_is_documented` | Each name in `CORE` appears in the attribute table as `` `name` `` at the start of a row. |
| 7–8 | `test_relative_links_point_at_files[README.md / docs/fixtures.md]` | Every markdown link that isn't `http(s):`, `mailto:` or a bare `#anchor` points at a file or folder that exists (the `#…` part removed). |

Count: 1526 − 1 (2.2) + 8 = **1533**.

Changed tests (2.2) keep their meaning: each removed assertion's fact is either checked another way or already
checked by a line next to it.

---

## 8. Verification

1. `pytest tests/test_renderer.py tests/test_patch.py tests/test_library.py tests/test_attributes.py
   tests/test_logging.py tests/test_docs.py -q`.
2. `git grep -nE "\.allows\(|\.defaults\b|validate_state|\.source\(|_sources|NOTICE" -- src tests` finds nothing
   (except unrelated names such as `self.source` in `pattern_cell.py`, which the pattern excludes or the build lists).
3. `pytest -q` three runs in a row: **1533 passed**. `ruff check .` clean. `tests/golden/` unchanged
   (`git diff --stat tests/golden` empty).
4. Regression table: break each item, run its test, see it fail, restore byte for byte (`scratchpad/regress10.py`, as
   for Task 9):

   | Break | Must fail |
   |---|---|
   | README back to `0.5.0` | #1 |
   | `uv.lock`'s pylzr entry back to `0.5.0` | #1 |
   | The patch example's `"address"` renamed `"adress"` | #2 |
   | The binding example's `"mode"` changed to `"16ch"` (doesn't fit) | #4 |
   | A `…` inside a fragment | #5 |
   | The `scan_speed` row removed from the attribute table | #6 |
   | README link `docs/fixtures.md` → `docs/fixture.md` | #7 |

5. `uv lock --check --offline` passes; `git diff uv.lock` is one line.
6. By hand: read the README top to bottom as a new user, and `docs/fixtures.md` against the shipped binding; every
   in-page anchor link lands on a heading.
7. Not run (yours): nothing new. The open hardware checks (the CR011R on DMX loss, the Patterns tags) stay open.

---

## 9. Checklist

- [ ] P13: five items removed; tests rewritten; goldens unchanged.
- [ ] `tests/test_docs.py` (8 tests).
- [ ] Version 0.6.0 in `pyproject.toml`, README, `uv.lock`; `.venv` synced or the skip noted.
- [ ] `docs/fixtures.md`.
- [ ] README: version, Features, Project Structure, DMX note, the tester, Fixtures and patterns, Saved Settings,
      Creator's Commentary (Q28).
- [ ] ROADMAP, the design note, AUDIT (P13, section 5 row 3), PLAN, HANDOFF.
- [ ] Suite ×3 (1533), ruff, regression table.
- [ ] Commit message (plain text), then stop for review.

---

## 10. Decisions in this plan

**Q28 (open): how much of the README's "Creator's Commentary" to change.** The section is in your own voice, and
parts of it are out of date (1.1).

| | |
|---|---|
| Assumption (built) | Correct only what's factually stale: add the v0.6.0 bullet, drop "Fixture profiles" from the next-work list, point at `ROADMAP.md`, and replace the two C++/OLA/Windows paragraphs with one short paragraph saying the C++ version is shelved and why (audit section 5 item 7). Every other sentence stays word for word. |
| Alternative A | Leave the section entirely to you: change nothing in it, and only add the `ROADMAP.md` pointer. |
| Alternative B | Rewrite the section as a whole. |

Reversible: it's prose in one section; the build's diff shows every changed sentence.

**Other choices (mine, to confirm in review):**
1. **P13: remove all five.** The rule in `ROADMAP.md` says so, and nothing in Task 9 used any of them. `source` is the
   only one with a plausible future caller (showing "yours"/"shipped" in the Fixtures list); it's a few lines to bring
   back if that's ever wanted.
2. **`test_docs.py`** is new scope beyond "write the docs": it keeps the version in step across three files and stops
   the format reference from drifting from the loaders. It's small and has no Qt.
3. **No design note for component 12**: it changes no behaviour. If you want one, it would be a copy of sections 2.3
   and 2.4.
4. **The CR011R DMX-loss result** isn't in the README yet: it needs your hardware check. The README's DMX section
   gets it when you've run it.
5. **No git tag.** The version bump makes the branch v0.6.0; tagging is yours when it's merged.

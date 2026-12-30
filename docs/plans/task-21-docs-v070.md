# Task 21: docs and v0.7.0 (D3 step 6): implementation plan

Branch `hayden/scenes`, at `5170e58` (Task 20, the cue grid and blackout). Baseline: `pytest -q` gives **1913
passed**.

- Task text: `PLAN.md`, Task 21.
- Design: `docs/design/d3-scenes.md` (Migration step 6). No new behaviour, so no design changes beyond "As built".
- Audit: P4 and I10 rows (their Task 17 "commit pending review" notes get the hash).
- The model for this task: Task 10 (`docs/plans/task-10-docs-v060.md`), which closed D2 as v0.6.0.

Task 21 closes D3. After it, `main` can take the branch as **v0.7.0**: scenes in DMX mode, fades, and the Scenes and
Cues tabs.

No new open questions. The README's "Creator's Commentary" changes under Q28's rule (Task 10, still open): correct
only what's factually stale (section 2.1).

---

## 1. What's there (checked in this planning step)

### 1.1 The README already describes scenes

Tasks 17–20 wrote the scene docs as they went. The DMX section has a **Scenes** part (cues, the starter book, the
stall, entering and leaving DMX, fades, keys, Blackout, the tester overriding), and Fixtures and patterns has **Make
scenes: the Scenes tab** and **Map cues: the Cues tab**. PLAN's "the DMX section's 'scenes come in a later version'
note goes" was done in Task 17 (it now says "In DMX mode, Sound Mode and the keyboard play scenes").

So PLAN's "a Scenes section (making scenes, the cue grid, the stall, the tester still overriding)" exists. What's
left is stale lines elsewhere, plus one thing no task wrote: the steps from nothing to a show are spread over four
sections.

Stale lines found:

| Where | What's stale |
|---|---|
| `README.md:4` | `**Version:** 0.6.0` |
| Features (`:15–16`) | Nothing about scenes: the DMX bullet says only "with a channel tester for exploring a fixture's channels" |
| Project Structure (`:22–45`) | No `show/` package (the scene player) |
| Usage, Sound Mode Toggle (`:374`) | "Activate or deactivate **MIDI note** triggering" (in DMX mode it plays scenes) |
| Usage, Keyboard Controls (`:375`) | "keyboard mappings for **MIDI note** outputs"; "Holding a key sends its note once" |
| Usage, Saved Settings (`:376`) | "Your patch, pattern tags and categories are kept in a `fixtures` folder": scenes are there too |
| Usage, DMX Late (`:381`) | "(and does until scenes arrive in v0.7.0)" |
| Creator's Commentary (`:420–433`) | "Recent version have" (`:420`) has no v0.7.0 bullet; `:429`: "DMX mode can't play scenes yet. That is what I'm working on next …"; the **Scenes** bullet is done |

Left as it is: "For shows, I still recommend MIDI mode for now: map PyLZR's MIDI notes to scenes in software …"
(`:427`). It's your recommendation, not a fact, and the hardware check for DMX scenes hasn't been run. See 9.1.

### 1.2 `docs/fixtures.md` §9 is complete

Checked against the code: the scene keys and limits (`name` 1–32, `fade` 0–60 = `MAX_FADE`, `keep` = `KEEP`), keep
modes, fades (Task 18's rules), values, cue keys, the dual fallback, the starter book, and the example (loaded by
`test_docs.py`). The note at the top already names the Scenes and Cues tabs (Task 20).

One thing is checked by hand only: **the keyboard's slot table** (`K0`–`K47` → keys). It's right today (checked
against `midi.KEY_NAMES`), but nothing would catch it drifting. Section 7 adds a test.

### 1.3 The design note's Interfaces have drifted

`docs/design/d3-scenes.md`, "Interfaces", against the code:

| What | The note | The code |
|---|---|---|
| `ScenePlayer` | no `rig`, `book`, `cue` | `rig`, `book` (Task 16) and `cue` (Task 20) properties |
| `show/player.py` | no `render_look` | `render_look(rig, look) -> dict[int, int]` (Task 19; the player and Try share it) |
| Ownership: the cue handler | "installs `player.on_cue` as the DMX cue handler" | `App._play_cue`: `player.on_cue`, then `scene_changed` (Task 20) |
| Ownership: entering DMX | "`App` resets sound mode, so the current mode's cue goes out again at the next averaging window" | `AudioEngine.resend_cue()` after `start()` (Task 17; the "Updated 20 Dec" list says so, the Ownership bullet doesn't) |
| App | not listed | `player`, `rig`, `save_scenes`, `scene_changed`, `playing()`, `scene_blackout()` |

Migration step 6 says nothing yet. "Tests", Hardware: "blackout from the keyboard" (SPACE plays the starter book's
Blackout scene; there's now also the Cues tab's button).

There is no "As built" summary. `docs/design/app-object.md` has one under Migration (Task 13), which is the model.

### 1.4 The version is in three files

`pyproject.toml:7`, `README.md:4` and `uv.lock:140` (the `pylzr` entry) say `0.6.0`; `test_docs.py` checks the three
agree. `pylzr.__version__` comes from the installed metadata. `ROADMAP.md` keeps v0.6.0 for D2 and D2.5 (true).
`dist/` holds old 0.5.0 builds; it's ignored by git, and stays. `.github/check_package_data.py:30`'s `pylzr-0.5.0/…`
is an example in a comment, and stays.

### 1.5 ROADMAP

D3 prep (merged as PR #21) and D3 are both under **Next**. The "Updated …" line says 8 Dec 2026. The standing
decision "Folders" says "later `scenes.json` and shows there too". The open hardware checks list D2.5 and D2
component 11, not D3's.

### 1.6 AUDIT

Two rows still say Task 17's commit is pending: **P4** ("built in PLAN task 17, commit pending review") and **I10**
("since PLAN task 17 the one rig is `App.rig` … (commit pending review)"). Task 17 is `a92b202`. No audit item is
about D3 itself.

---

## 2. Changes by file

### 2.1 `README.md`

**Version and overview.**
- Line 4: `**Version:** 0.7.0`.
- Features: a new bullet after "Fixture profiles and patterns": **Scenes in DMX mode**: Sound Mode and the keyboard
  play named looks on every patched laser, with fades, and with no other lighting software. Make them, and choose
  which cue plays which, in the tester.
- Project Structure: `show/` after `fixtures/`: "The scene player: cues → looks → DMX frames (no GUI)".

**DMX Output → Scenes.** A short **Your first show** list at the top of the section, linking the steps that are
already written:
1. Patch your lasers ([Patch your lasers](#patch-your-lasers)).
2. Tag a few patterns ([the Patterns tab](#tag-patterns-the-patterns-tab)): scenes ask for patterns by tag.
3. Make scenes ([the Scenes tab](#make-scenes-the-scenes-tab)).
4. Map them to cues ([the Cues tab](#map-cues-the-cues-tab)): at least the quiet cell, and a few mode cells or keys.
5. Close the tester, set Control Mode to DMX and turn Sound Mode on (Shift).

The rest of the section stays as it is.

**Usage Instructions.**
- Sound Mode Toggle: "Activate or deactivate cue triggering based on audio analysis via [SHIFT]: MIDI notes, or
  scenes in DMX mode." The rest stays.
- Keyboard Controls: "Each mapped key sends a cue: a MIDI note, or its scene in DMX mode. Holding a key sends it
  once."
- Saved Settings: "Your patch, pattern tags, categories and scenes are kept in a `fixtures` folder next to it …"
- DMX Late: "It should stay at 0, fades included." (Task 18 measured a fade frame well inside the 10 ms budget.)

**Creator's Commentary** (Q28's rule: only what's factually stale; every other sentence word for word):
- "Recent version have" (its wording stays): a sixth bullet: "added scenes: in DMX mode, Sound Mode and the keyboard now play named
  looks on the lasers directly, with fades, made and mapped to cues in the tester".
- "DMX mode can't play scenes yet. That is what I'm working on next in development (roughly in this order):" becomes
  "What I'm working on next in development (roughly in this order):", and the **Scenes** bullet goes. The other three
  stay as written.
- The MIDI recommendation (`:427`) stays (9.1).

### 2.2 `docs/fixtures.md`

No change to the text (1.2). The new test (section 7) reads its slot table.

### 2.3 Version 0.7.0

As in Task 10:
- `pyproject.toml:7`: `version = "0.7.0"`.
- `README.md:4`: as in 2.1.
- `uv.lock`: `uv lock --offline`. Expected diff: the one `version = "0.7.0"` line of the `pylzr` entry. If uv needs
  the network or changes anything else, revert the lock and edit that line by hand, then check with
  `uv lock --check --offline`.
- `uv sync --offline --inexact`, so the local `.venv` reports 0.7.0 (touches only `.venv`). If it fails offline, skip
  it and say so in HANDOFF: the version test reads the files.

### 2.4 `docs/design/d3-scenes.md`

- **Interfaces** brought in line with the code (1.3):
  - `ScenePlayer`: the `rig`, `book` and `cue` properties (`cue`: the key of the cue that started the scene
    playing; None when dark or after a `go()` that wasn't a cue).
  - `show/player.py`: `render_look(rig, look) -> dict[int, int]`.
  - A new `# src/pylzr/app.py` block: `player`, `rig`, `save_scenes(book, change) -> str | None`,
    `scene_changed(cue_key, scene_name)`, `playing() -> (cue_key, scene_name)`, `scene_blackout()`.
  - Ownership: the cue handler is `App._play_cue` (`player.on_cue`, then `scene_changed` if the pair changed);
    entering DMX mode calls `AudioEngine.resend_cue()` after `start()`; leaving it calls `player.blackout()` and
    says Dark.
- **Migration step 6:** "**Built** as planned in `docs/plans/task-21-docs-v070.md`: …" (what 2.1–2.6 did).
- **"As built (Tasks 15–21)"**, a paragraph under Migration (the `app-object.md` model): D3 was built in the six
  steps planned, each its own commit, the suite green after each (1658 → 1914). Where the end state differs from
  this note as first written, the "Updated …" lists at the top say so; the main ones are keep modes (Q42), fades
  starting from the look on the laser, the dual fallback in the grid, the Cues tab of its own (Q43 refined) with its
  keys in three columns, and Blackout as a button (Q50). The open questions still built as assumptions: Q41, Q43,
  Q44, Q46–Q50.
- **Tests**, Hardware: "blackout from the keyboard" → "Blackout from the Cues tab, and SPACE (the starter book's
  Blackout scene)".

### 2.5 `ROADMAP.md`

- "Updated …" line: "Updated 28 Dec 2026, when D3 was finished (v0.7.0)." (the 8 Dec sentence stays before it).
- Done table: two new rows after the GUI restyle row:
  - **D3 prep** | v0.7.0 | the cue abstraction (I2), the non-GUI app object (I3, with I10 and P11), the pull-model
    frame clock (I4); merged as PR #21;
  - **D3** | v0.7.0 | `scenes.json` (named looks in attributes, a cue→scene map, the starter book), the scene player
    (keep modes, fades, the frame source), DMX mode playing scenes, the Scenes and Cues tabs, Blackout
    (`docs/design/d3-scenes.md`).
- Open checks: a **D3** bullet: two Gruolins, a cue grid of four scenes; fades look right; the tester still
  overrides; Blackout from the Cues tab and from SPACE; map a key in the grid and press it; watch the grid follow
  sound mode (Tasks 17–20).
- Next: the "D3 prep" and "D3" sub-sections go (they're in Done). D4 is first.
- Standing decisions, Folders: "… `patch.json`, `vocabulary.json`, `scenes.json` there too, and later shows".

### 2.6 `docs/AUDIT.md`

- P4: "built in PLAN task 17, commit pending review" → "built in PLAN task 17, `a92b202`".
- I10: "(commit pending review)" → "(`a92b202`)".

### 2.7 Planning docs

| File | Change |
|---|---|
| `PLAN.md` | Task 21 → DONE with the count; the counts line gets "1914 after Task 21"; Task 21's text in line with this plan (1.1: the Scenes section exists; the test). "After Task 21" stays. |
| `HANDOFF.md` | Current state: Task 21 built, not committed, with results; D3 done; still open from D3: Q41, Q43, Q44, Q46–Q50 (assumptions) and the hardware check; next: merging `hayden/scenes` (your call), then D4. |

---

## 3. New and changed names

| Name | Where | Status |
|---|---|---|
| `test_the_key_slot_table_matches_the_keyboard` | `tests/test_docs.py` | new |

No code changes.

---

## 4. Safety

Nothing here changes what is sent: docs, the version, and one docs test. The golden files must come out unchanged.
The README keeps every laser-safety callout. The new "Your first show" list ends with turning Sound Mode on in DMX
mode, and the Scenes section's callout ("a scene lights the lasers the moment its cue comes …") stays right under it.

---

## 5. Edge cases

- **`uv lock` offline:** fallback in 2.3. Task 10's ran offline with one line of diff.
- **README anchors:** the new list links four headings (`#patch-your-lasers`, `#tag-patterns-the-patterns-tab`,
  `#make-scenes-the-scenes-tab`, `#map-cues-the-cues-tab`). The link test checks files, not anchors; each is checked
  by hand against its heading.
- **CRLF:** edit with scripts that keep each file's line endings (the working tree is CRLF throughout; `.json` is
  LF by `.gitattributes`). Task 20's regression script needed CRLF-aware edits, and so will this one.
- **The slot table's spelling:** TAB, SPACE and ENTER aren't in backticks, and the other keys are. The test reads
  both forms (section 7).

---

## 6. Order of work

1. `tests/test_docs.py`: the slot-table test; it passes on today's doc.
2. Version 0.7.0 (2.3); the version test passes.
3. README (2.1); the link test passes; the anchors checked by hand.
4. The design note (2.4), ROADMAP (2.5), AUDIT (2.6).
5. PLAN and HANDOFF (2.7).
6. Verification (section 8).

---

## 7. Tests (+1: 1913 → 1914)

| # | Test | Checks |
|---|---|---|
| 1 | `test_the_key_slot_table_matches_the_keyboard` | `docs/fixtures.md` §9's slot table, read row by row (slots `K0`–`K11` or `K46`, `K47`; keys in backticks, or TAB, SPACE, ENTER bare), lists `midi.KEY_NAMES` in order: every slot once, from `K0` to `K47`, each with its key |

Existing tests that cover the rest: `test_the_version_is_the_same_everywhere` (the three files),
`test_fixture_doc_examples_load[scenes]`, `test_relative_links_point_at_files[README.md]`.

---

## 8. Verification

1. `python -m pytest tests/test_docs.py -q`.
2. `pytest -q` three runs in a row: **1914 passed**, `PYTHONDONTWRITEBYTECODE=1`. `ruff check .` clean.
   `tests/golden/` unchanged.
3. `uv lock --check --offline` passes; `git diff uv.lock` is one line. `.venv`'s `pylzr.__version__` says 0.7.0 (or
   the skip noted).
4. Regression table (`scratchpad/regress21.py`, CRLF-aware):

   | Break | Must fail |
   |---|---|
   | README back to `0.6.0` | `test_the_version_is_the_same_everywhere` |
   | `uv.lock`'s pylzr entry back to `0.6.0` | `test_the_version_is_the_same_everywhere` |
   | `q` and `w` swapped in the slot table | #1 |
   | the `K46`, `K47` row removed | #1 |
   | a README link to `docs/fixtures.md` → `docs/fixture.md` | `test_relative_links_point_at_files[README.md]` |

5. By hand: read the README top to bottom as a new user who wants a show in DMX mode; every in-page link lands on a
   heading; `git grep -n "0\.6\.0\|v0\.7\.0\|can't play scenes"` finds only what should stay (ROADMAP's v0.6.0 rows,
   HANDOFF's history, old plans).
6. Not run (yours): the D3 hardware check (2.5's Open checks).

---

## 9. Decisions in this plan

### 9.1 The MIDI recommendation in the Creator's Commentary

"For shows, I still recommend MIDI mode for now …" stays. Under Q28's rule (Task 10, still open), only what's
factually stale changes, and this is your view, not a fact. Once the hardware check passes you may want to say DMX
mode can run a show on its own. Your call; it's one sentence.

### 9.2 Other choices (mine, to confirm in review)

1. **A "Your first show" list** in the Scenes section (2.1). It's new prose, not a fix: the steps exist in four
   sections, and nothing tells a new user the order. It only links them; it repeats no detail. The alternative: none.
2. **One new test** (the slot table). It's the one table in §9 that a person checks by eye and that could drift if
   a key is added. The tester's five tab names in the README could be checked too, but that needs Qt in
   `test_docs.py`, which has none; left out.
3. **D3 prep gets its own Done row** (v0.7.0), not folded into D3's: it was its own PR (#21) and audit items (I2–I4).
4. **No git tag.** The version bump makes the branch v0.7.0; tagging is yours when it's merged.

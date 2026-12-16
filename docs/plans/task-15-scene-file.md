# Task 15: the scene file (D3 step 1): implementation plan

Branch `hayden/scenes`, from `main` at `1542541` (PR #21 merged: D3 prep, Tasks 12–14). Baseline: `pytest -q` gives
**1658 passed** (checked 15 Dec 2026).

- Task text: `PLAN.md`, Task 15.
- Design: `docs/design/d3-scenes.md` (updated in this planning step, see section 9).
- Audit: none. D3 is a roadmap phase, not an audit item.

This task adds `scenes.json`: named looks written in attributes, and a map from cues to scenes. It is pure data. The
file is loaded, checked, edited and saved, and nothing plays it yet: Task 16 adds the player, Task 17 installs it. So
the app behaves exactly as before, except that a broken `scenes.json` is listed with the other fixture problems.

What it adds:
- `fixtures/scenes.py`: `Scene`, `SceneBook`, the cue keys (`cue_key`, `parse_cue_key`, `CUE_KEYS`),
  `load_scenes` / `read_scenes` / `write_scenes`, and the starter book;
- `SceneError` in `fixtures/errors.py`;
- `FixtureLibrary.scenes` and `save_scenes`;
- `SPACE_KEY` in `core/cues.py`, checked by `key_map`;
- a `scenes.json` section in `docs/fixtures.md`.

The guards:
- `tests/test_library.py`, `tests/test_patch.py` and `tests/test_docs.py` pass with only the additions listed here;
- `tests/test_architecture.py`: `fixtures/` stays pure;
- `tests/test_portability.py`: dataclass defaults (Python 3.11);
- the golden files unchanged.

---

## 1. What's there today (checked in this planning step)

| What | Where | Today |
|---|---|---|
| Cues | `core/cues.py` | `ModeCue(low, high, dual)`, 0–3 each, and the quiet cue (0, 0) can't be dual. `KeyCue(index, name)`, index 0–47; `name` isn't compared (Q29). Pure: imports only `dataclasses` (`test_architecture.py:85-88`) |
| The SPACE key | `midi/key_map.py:28` | slot 46 of `_KEYS`. Nothing outside `midi/` names that number |
| Attribute checks | `fixtures/attributes.py:221-259` | `AttributeSet().validate(key, value)` checks a core name (with a "did you mean"), the layer rule (`power@b` is refused) and the value's kind. Numbers come back as float. An `x_` name is unknown to an `AttributeSet` with no extras |
| Pattern requests | `attributes.py:54-89` | `PatternRequest(category, scales, name)`: a category with scales, or an entry by name. No JSON form exists: bindings store pattern *entries*, not requests |
| The event kind | `attributes.py:215` | `blackout`, whole fixture, value `True`. No binding maps it (the Gruolin's doesn't), so a renderer reports it as unsupported |
| Names | `patch.py:44-47`, `patterns.py:57-59` | `clean_name` (trimmed, single spaces), 1–`MAX_NAME` (32) characters, unique ignoring case |
| The model to copy | `patch.py:161-195` | `load_patch(data)` (`upgrade`, `ObjectReader`, `PatchError.within`), `read_patch(path)` (`in_file`), `write_patch(path, patch)` (`write_file`, atomic) |
| Your files | `library.py:122-124, 171-181, 199-214` | `patch.json` and `vocabulary.json` load through `_load_own` (missing: the default; unreadable: a problem and the default). Saving goes through `_target`, which sets an unreadable file of yours aside first |
| Dataclass defaults | `tests/test_portability.py` | a default must be a constant, a tuple, a name or `field(…)`. `MappingProxyType({})` as a default broke Python 3.11 (Task 11) |
| Docs | `docs/fixtures.md` §1 (folder tree), §3 (kinds: "event … used by scenes (a later version)"), §7–8 | `tests/test_docs.py` loads each `<!-- example: kind -->` block and expects exactly `binding`, `patch`, `vocabulary` |

What the design note misses (fixed in it, see section 9):
1. **The dual cue's key.** The design gives `'L2H0'` and `'K17'`, with no form for dual mode. Here a dual cue is
   `'L2H0D'`.
2. **Checking extras.** The design checks values "against `CORE` kinds" when loading, and leaves a binding's extras
   to be "validated at render → source failure → emergency stop after 3". So one typo in a hand-written `x_` value
   would stop the output. The file can check only an extra's form (text, a number, `true` or a pattern request). The
   player (Task 16) checks each fixture's extras against its binding when it prepares a scene, and drops and reports
   a bad one, as it does an unsupported key. Content never stops the output.
3. **What `states` holds.** It is keyed by `AttrKey` rather than by text, so `size` and `size@a` are one key and given
   twice is an error, as in the renderer.
4. **How a pattern request is written.** `{"category": "tunnel", "scales": {"energy": 0.8}}` or
   `{"entry": "tunnel 3"}`. These are the same words a binding's library entry uses, plus `entry` for "this one by
   name".
5. **Blackout as content.** The `blackout` event in a scene's state (`"blackout": true`) is how a look is "dark".
   The player renders it as every channel of that fixture at 0 (Task 16). And a book that doesn't exist yet starts
   with a "Blackout" scene on the quiet cue and the SPACE key, as MIDI mode's SPACE is SoundSwitch's blackout look.
   This is ASSUMPTION(Q46).

---

## 2. Changes by file

### 2.1 `src/pylzr/fixtures/errors.py`

```python
class SceneError(FixtureError):
    """A problem in the scenes (scenes.json)."""
```

### 2.2 `src/pylzr/core/cues.py`

```python
SPACE_KEY = 46     # the SPACE key's slot (midi/key_map._KEYS): SoundSwitch's blackout look over MIDI
```
`midi/key_map.py`, next to the existing length check: `assert _KEYS[SPACE_KEY][1] == 'SPACE'`. Nothing else
changes; `cues.py` still imports only `dataclasses`.

### 2.3 `src/pylzr/fixtures/scenes.py` (new, pure)

Imports: `math`, `re`, `collections.abc`, `dataclasses`, `pathlib`, `types`, `typing`; `..core.cues`; and from this
package `attributes`, `errors`, `jsonio`, `patterns.clean_name`, `vocabulary.MAX_NAME`.

```python
VERSION  = 1
STAR     = '*'          # a state for every fixture
MAX_FADE = 60.0         # seconds

# ── Cue keys: a cue's text form in the file ─────────────────────────────
#   ModeCue(2, 0)            'L2H0'     ModeCue(2, 0, dual=True)  'L2H0D'
#   KeyCue(17, 'w')          'K17'
def cue_key(cue: Cue) -> str
def parse_cue_key(text: str) -> Cue                   # ValueError naming the forms; only the canonical spelling
CUE_KEYS: tuple[str, ...]                             # all 79: L0H0, L0H1, L0H1D, …, L3H3D, then K0 … K47
```
- `parse_cue_key` matches `L([0-3])H([0-3])(D?)\Z` or `K(0|[1-9][0-9]?)\Z`, and builds the cue, so `L0H0D` (the
  quiet cue has no dual) and `K48` are refused by the cue's own check. No leading zeros or lowercase letters are
  accepted: one cue has one key. The message is
  `"L4H0" is not a cue: L<low 0–3>H<high 0–3> (D for dual mode) or K<key 0–47>`.
- `CUE_KEYS` is the canonical order: modes by low, then high, each plain then dual, then the keys. It is 16 plain +
  15 dual + 48 keys = 79. The cue grid (Task 20) and the file's `cues` order both use it.

```python
State = Mapping[AttrKey, Any]

@dataclass(frozen=True)
class Scene:
    """A named look: an attribute state for every fixture ('*') and/or for
    fixtures by name; a fixture's own entries win over '*'. Whatever it
    doesn't set is the fixture's default (the renderer's rule;
    ASSUMPTION(Q42): a scene is a whole look, it never leaves a layer as it was)."""
    name:   str
    states: Mapping[str, State] = field(default_factory=lambda: MappingProxyType({}))
    fade:   float = 0.0

    def state_for(self, fixture: str) -> dict[AttrKey, Any]     # '*' then the fixture's own (ignoring case)
    @property
    def targets(self) -> tuple[str, ...]                         # the keys of `states`, in order
```

`Scene.__post_init__` checks and tidies. Errors are `SceneError` with their place:
- **`name`:** text; `clean_name` gives 1–`MAX_NAME` characters. Place `name`.
- **`fade`:** a number, not a bool, from 0 to `MAX_FADE`; it is stored as a float. Place `fade`.
- **`states`:** a mapping of target → state.
  - A target is `'*'` or a fixture name: text whose `clean_name` is 1–`MAX_NAME` characters. It is stored tidied,
    with case kept.
  - Two targets equal ignoring case are an error (`states.<target>`).
  - Each state is a mapping of key → value. A key is an `AttrKey` or its text, and `AttrKey.parse` errors are
    reported at `states.<target>.<key>`.
  - Each value is checked by `_check(key, value)` (below), and the key is stored as an `AttrKey`.
  - The same `AttrKey` twice in one state is an error: `"size" is given twice` (`size` and `size@a`).
  - Each state is stored as a `MappingProxyType`, and `states` too, in the order given.
- **`_check(key, value)`:**
  - A **core** name goes through a module-level `AttributeSet()`'s `validate`. That checks the layer rule and the
    kind; numbers become float, and the event `blackout` accepts only `True`.
  - An **`x_` name** (more than `x_`): the value may be
    - an option name (text matching `NAME_RE`);
    - a finite number, not a bool, stored as a float;
    - `True`;
    - a `PatternRequest`.

    Its kind and range depend on the binding, so the player checks it per fixture (Task 16, section 1 item 2).
  - **Any other name:** the `AttributeSet`'s "unknown attribute … (did you mean …)" message.

`state_for(fixture)` returns `dict(states['*'])` updated with the entries of the target equal to `fixture` ignoring
case (after `clean_name`). A fixture with no target of its own gets the `'*'` state, and a book with no `'*'` gives
it `{}`.

```python
@dataclass(frozen=True)
class SceneBook:
    """Every scene, and which cue plays which (scenes.json)."""
    scenes: tuple[Scene, ...] = ()
    cues:   Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))   # cue key → scene name

    def scene(self, name: str) -> Scene | None                  # ignoring case and extra spaces
    def for_cue(self, cue: Cue) -> Scene | None
    @property
    def names(self) -> tuple[str, ...]
    # Editing: each returns a new book
    def with_scene(self, scene: Scene, replacing: str | None = None) -> 'SceneBook'
    def without(self, name: str) -> 'SceneBook'
    def with_cue(self, cue: 'Cue | str', name: str | None) -> 'SceneBook'
    def to_json(self) -> dict
```

`SceneBook.__post_init__`:
- **`scenes`:** a tuple of `Scene`, names unique ignoring case. Place `scenes[i].name`.
- **`cues`:**
  - Each key goes through `parse_cue_key`; a `ValueError` becomes `SceneError` at `cues.<key>`.
  - Each value must be text naming a scene (ignoring case) and is stored as that scene's spelling. Otherwise:
    `no scene called "…"` at `cues.<key>`.
  - It is stored in `CUE_KEYS` order, so the file's order doesn't depend on the order of edits.

`for_cue(cue)`:
- the scene of `cue_key(cue)`;
- else, for a dual `ModeCue`, the scene of the same cue without dual (ASSUMPTION(Q41): a dual cue with no scene of
  its own plays its plain cue's, so 16 cells are enough to cover sound mode);
- else `None`.

Editing:
- **`with_scene(scene)`** appends it; a name already used is a `SceneError`, as in the constructor.
- **`with_scene(scene, replacing=old)`** puts it in `old`'s place, and the cues that named `old` now name the new
  scene, so a rename carries its cues. `KeyError` if `old` isn't there.
- **`without(name)`** drops the scene and every cue naming it; `KeyError` if it isn't there.
- **`with_cue(cue, name)`** maps a cue (a `Cue` or its key) to a scene, or with `None` unmaps it. An unknown scene is
  a `KeyError`; a bad key is a `ValueError`.

**JSON form** (`to_json`, `load_scenes`):
```json
{
  "version": 1,
  "scenes": [
    {"name": "Red tunnel", "fade": 0.5, "states": {
      "*": {"power": "on", "pattern": {"category": "tunnel", "scales": {"energy": 0.8}}, "color": "red", "size": 0.6},
      "Laser R": {"color": "blue", "pos_x@b": -0.2}}},
    {"name": "Blackout", "states": {"*": {"blackout": true}}}
  ],
  "cues": {"L0H0": "Blackout", "L2H0": "Red tunnel", "K46": "Blackout"}
}
```
- A scene's keys are `name` (required), `fade` (optional, written only when it isn't 0) and `states` (optional,
  always written). `cues` at the top is optional and always written. Unknown keys are errors with a "did you mean"
  (`ObjectReader.finish`).
- Values:
  - a number, text or `true` as is;
  - a pattern request as an object: either `category` (text) plus an optional `scales` (an object of scale →
    number), or `entry` (text);
  - anything else (`false`, `null`, a list) is an error at its place.
- A pattern object with both `category` and `entry`, with neither, or with `scales` and `entry` is refused with
  `PatternRequest`'s message, and so is a scale outside 0–1.
- Written: keys as `str(AttrKey)`, so plain `size` for layer a. A `PatternRequest` is written as
  `{"category": …, "scales": {…}}` (no `scales` when empty) or `{"entry": …}`.

```python
def load_scenes(data: Any) -> SceneBook           # SceneError naming the place
def read_scenes(path: Path | str) -> SceneBook    # … and the file
def write_scenes(path: Path | str, book: SceneBook)   # write_file: atomic, stable

STARTER = SceneBook(
    (Scene('Blackout', {STAR: {'blackout': True}}),),
    {'L0H0': 'Blackout', f'K{SPACE_KEY}': 'Blackout'})
```
`STARTER` is ASSUMPTION(Q46). It is the book you have before you've saved one: the quiet cue and SPACE play a
blackout, as SPACE does in SoundSwitch over MIDI. With Q45 (a stall plays the quiet cue's scene), a dead
microphone in DMX mode then goes dark out of the box. Remap the quiet cue to a calm scene to change that.

### 2.4 `src/pylzr/fixtures/library.py`

- `SCENES_FILE = 'scenes.json'`.
- In `reload()`: `self.scenes = self._load_own(SCENES_FILE, read_scenes, STARTER)`.
  - Missing: the starter book.
  - Unreadable: the problem `scenes.json: <place>: <message> (starting without it)`, and the starter book.
  - With no folder: the starter book.
- `save_scenes(book)`: `write_scenes(self._target(SCENES_FILE), book)`, then `self.scenes = book`. An unreadable
  file of yours is set aside first, as for the patch.
- The module docstring lists `scenes.json` with your files.

### 2.5 `src/pylzr/fixtures/__init__.py`

Adds `scenes` to the docstring's list, and to the exports: `Scene`, `SceneBook`, `SceneError`, `CUE_KEYS`, `cue_key`,
`parse_cue_key`, `load_scenes`, `read_scenes`, `write_scenes`. `STARTER` stays in `fixtures.scenes`, used by the
library.

### 2.6 `docs/fixtures.md`

- §1's tree gains `scenes.json   your scenes, and which cue plays which`.
- §3's kinds table: event becomes "momentary, `true`: used in scenes (`blackout`, section 9)".
- A new `## 9. scenes.json`:
  - what a scene is; targets (`*` and fixture names; the fixture's own entries win);
  - values, including the pattern-request object;
  - `fade` (seconds, 0–60; played from Task 18);
  - the cue keys, with a table of the 48 keys' letters by index;
  - the dual fallback;
  - the starter book;
  - what happens to keys a laser lacks (skipped and listed);
  - a complete `<!-- example: scenes -->`.
- A line under the section heading says PyLZR reads the file in this version and starts playing it in DMX mode in
  v0.7.0. Task 17 removes that line.

---

## 3. New and changed names

| Name | Kind |
|---|---|
| `pylzr.fixtures.scenes`: `Scene`, `SceneBook`, `cue_key`, `parse_cue_key`, `CUE_KEYS`, `load_scenes`, `read_scenes`, `write_scenes`, `STARTER`, `STAR`, `MAX_FADE`, `VERSION` | new |
| `pylzr.fixtures.errors.SceneError` | new |
| `FixtureLibrary.scenes`, `FixtureLibrary.save_scenes`, `library.SCENES_FILE` | new |
| `pylzr.core.cues.SPACE_KEY` | new |

---

## 4. Edge cases

- **A fixture called `*`:** the patch allows it, but in a scene `*` always means every fixture, so such a fixture
  can't be targeted on its own. That's documented in §9, and not worth a patch rule.
- **A target naming no patched fixture:** allowed and kept. The file doesn't know the patch, so the player skips it
  and lists it (Task 16).
- **A scene with no states:** allowed. Every fixture gets its defaults: on the Gruolin, power off.
- **`'*'` and a fixture both setting a key:** the fixture's value wins for that key only. The rest of `'*'` still
  applies.
- **Fixture names in targets differing only in case or spaces from the patch:** they match, as `Patch.entry` does.
- **`fade` given as `1`:** stored as `1.0` and written `1.0`.
- **NaN or infinity in a hand-written file** (Python's JSON reader accepts `NaN`): refused. Core numbers fail their
  range check, and extras need `math.isfinite`.
- **A cue naming a scene in another case** (`"red tunnel"`): accepted and stored as the scene's spelling, so a save
  rewrites it.
- **Renaming a scene to a name another scene has:** `SceneError` from the new book's check. The library is untouched.
- **Scenes not hashable:** `states` holds mapping proxies, so `Scene` and `SceneBook` compare equal by value but
  can't go in a set. Nothing needs that.
- **A newer file version:** refused by `upgrade` ("made by a newer PyLZR"), then the starter book and a problem.

---

## 5. Order of work (the suite green after each step)

1. `SceneError`, `SPACE_KEY` with the `key_map` assert, and the cue keys, with their tests (6.1 #1–4).
2. `Scene` with its checks and `state_for` (6.1 #5–12).
3. `SceneBook`: checks, lookup, `for_cue`, editing (6.1 #13–19).
4. The file: `to_json`, `load_scenes`, `read_scenes`, `write_scenes`, `STARTER` (6.1 #20–25).
5. `FixtureLibrary.scenes` and `save_scenes` (6.2); exports; the architecture test (6.4).
6. `docs/fixtures.md` §9 and `test_docs` (6.3).

---

## 6. Tests (+74: 1658 → 1732)

### 6.1 `tests/test_scenes.py` (new, 68)

| # | Test | Checks |
|---|---|---|
| 1 | `test_cue_keys` (6 ids) | `ModeCue(0, 0)` → `L0H0`; `(2, 0)` → `L2H0`; `(2, 0, True)` → `L2H0D`; `(3, 3, True)` → `L3H3D`; `KeyCue(0)` → `K0`; `KeyCue(47, 'ENTER')` → `K47` |
| 2 | `test_every_cue_key_parses_back` | `cue_key(parse_cue_key(k)) == k` for all of `CUE_KEYS` |
| 3 | `test_cue_keys_are_complete_and_in_order` | 79 keys, no repeats; the first four `L0H0 L0H1 L0H1D L0H2`; `K0` follows `L3H3D`; the last is `K47` |
| 4 | `test_bad_cue_keys` (10 ids) | `L4H0`, `L0H0D`, `K48`, `K-1`, `k1`, `L2H0d`, `L02H0`, `K07`, `X1`, `''` → `ValueError` naming the forms |
| 5 | `test_a_scene_is_tidied` | `'  Red   tunnel '` → `'Red tunnel'`; `fade=1` → `1.0`; `{'size': 1}` → `{AttrKey('size'): 1.0}`; target `' Laser  R'` → `'Laser R'` |
| 6 | `test_bad_scenes` (16 ids: where, message) | name `''`; name of 33 characters; fade −0.5; fade 61; fade `True`; target `''`; targets `Laser L` and `laser l`; `sise` (did you mean "size"); `power@b`; `size` 2; `color` `'pink'`; `blackout` `False`; `size` and `size@a`; `x_thing` `False`; `x_thing` `None`; `pattern` `'tunnel'` |
| 7 | `test_state_for_merges_star_with_the_fixture` | `*` sets size 0.5 and color red, `laser r` sets color blue → `state_for('Laser R')` is size 0.5, color blue |
| 8 | `test_state_for_another_fixture_is_the_star_state` | `state_for('Laser L')` is the `*` state; with no `*`, `{}` |
| 9 | `test_extras_keep_their_form_unchecked` | `x_a` `'water_3'`, `x_b` `2` → `2.0`, `x_c` `True`, `x_d` a `PatternRequest` are all kept; `x_e` `'Water 3'` (not an option name) and `x_f` NaN are refused |
| 10 | `test_scene_states_cannot_be_changed` | `states['*']` and `states` are read-only (`TypeError` on assignment); `Scene` is frozen |
| 11 | `test_pattern_requests_in_the_file` (3 ids) | `{"category": "tunnel", "scales": {"energy": 0.8}}`, `{"category": "line"}`, `{"entry": "tunnel 3"}` load as the matching `PatternRequest` and are written back the same |
| 12 | `test_bad_pattern_requests` (5 ids) | category and entry; neither; scales with entry; scale 1.5; `categroy` (did you mean "category") → `SceneError` at `scenes[0].states.*.pattern…` |
| 13 | `test_scene_names_are_unique_ignoring_case` | `Red` and `red` → `SceneError` at `scenes[1].name` |
| 14 | `test_finding_a_scene_ignores_case_and_spaces` | `scene(' red  tunnel ')` finds `Red tunnel`; an unknown name → `None` |
| 15 | `test_for_cue` | mapped `ModeCue(2, 0)` and `KeyCue(17)` → their scenes; unmapped `ModeCue(1, 1)` → `None` |
| 16 | `test_a_dual_cue_falls_back_to_its_plain_scene` | only `L2H0` mapped → `ModeCue(2, 0, True)` plays it; `L2H0D` mapped too → its own (ASSUMPTION(Q41)) |
| 17 | `test_cues_take_the_scenes_spelling` | `{'L2H0': 'red tunnel'}` → `'Red tunnel'` |
| 18 | `test_adding_and_replacing_scenes` | `with_scene` appends; a used name → `SceneError`; `replacing='Red'` keeps its place and moves its cues to the new name; replacing a missing scene → `KeyError` |
| 19 | `test_removing_a_scene_drops_its_cues` | `without('Red')` → no `Red`, no cue naming it, other cues kept; missing → `KeyError` |
| 20 | `test_setting_and_clearing_cues` | `with_cue(ModeCue(1, 0), 'Red')` and `with_cue('K3', 'Red')` set; `with_cue('K3', None)` clears; unknown scene → `KeyError`; `with_cue('L9H9', …)` → `ValueError` |
| 21 | `test_load_and_round_trip` | a book with two scenes (one with a fade, a pattern, `*` and a fixture), cues out of order → `write_scenes` → the text is `dumps(book.to_json())`, cues in `CUE_KEYS` order, no `fade` on the cut scene; `read_scenes` gives an equal book |
| 22 | `test_an_empty_book_and_optional_keys` | `{"version": 1, "scenes": []}` → `SceneBook()`; `SceneBook().to_json()` is `{"version": 1, "scenes": [], "cues": {}}`; a scene with only a name loads with no states |
| 23 | `test_file_errors_name_their_place` (9 ids) | `version` missing; version 2 ("newer PyLZR"); top key `scene` (did you mean "scenes"); `scenes[0]` key `fades` (did you mean "fade"); `scenes[1].name` repeated; `scenes[0].states.Laser L.size` 2; `cues.L4H0`; `cues.L2H0` naming no scene; a cue's value `3` (must be text) |
| 24 | `test_file_errors_name_the_file` | `read_scenes(path)` with a bad file → the message starts with the path |
| 25 | `test_the_starter_book` | one scene, `Blackout`, whose `*` state is `{blackout: True}`; `for_cue(ModeCue(0, 0))` and `for_cue(KeyCue(SPACE_KEY))` give it; `key_cue(Qt.Key_Space).index == SPACE_KEY` |

The counts: #1 6 ids, #4 10, #6 16, #11 3, #12 5, #23 9, and 19 single tests: 49 + 19 = 68.

### 6.2 `tests/test_library.py` (+4)

| Test | Checks |
|---|---|
| `test_scenes_are_read_from_your_folder` | `put(yours, 'scenes.json', …)` → `library.scenes` has its scene and cue |
| `test_without_a_scenes_file_you_get_the_starter_book` | a folder with no file, and `FixtureLibrary(None)` → `STARTER`; no problem listed |
| `test_unreadable_scenes_start_from_the_starter_book_and_are_kept_when_saving` | a bad file → `STARTER`, the problem `scenes.json: cues.L4H0: … (starting without it)`; `save_scenes` → `scenes.unreadable.json` holds the old text; a new library reads the saved book |
| `test_saving_scenes` | `save_scenes(book)` → `library.scenes == book`, and a new library reads it; with no folder → `RuntimeError` |

### 6.3 `tests/test_docs.py` (+1)

- `load_example` handles `'scenes'` with `load_scenes`.
- `test_fixture_doc_examples_load` gains the `scenes` id.
- `test_every_json_block_is_valid_json` expects `['binding', 'patch', 'scenes', 'vocabulary']` (no new id).

### 6.4 `tests/test_architecture.py` (+1)

`test_fixtures_import_only_pure_core_modules`: every `pylzr.core…` import under `fixtures/` is `pylzr.core.cues` or
`pylzr.core.clock`. The two purity tests already pin those modules to the standard library. `fixtures/scenes.py` is
then covered by the existing package tests (the glob), with no change to them.

### 6.5 Must pass unchanged

- `test_patch.py`, `test_attributes.py`, `test_jsonio.py`;
- `test_library.py` (everything not listed above);
- `test_key_map.py`, `test_cues.py`;
- `test_portability.py` (the `default_factory` defaults);
- `test_pipeline_golden.py`, `test_gruolin_renders.py` and `tests/golden/` byte for byte.

---

## 7. Verification

1. **Targeted:** `python -m pytest tests/test_scenes.py tests/test_library.py tests/test_docs.py
   tests/test_architecture.py tests/test_portability.py tests/test_key_map.py tests/test_cues.py -q`.
2. **Full suite three runs in a row:** `python -m pytest -q` → **1732 passed** each time. `ruff check .` clean.
   `tests/golden/` unchanged.
3. **Nothing plays it yet:** `git grep -n "scenes" src/pylzr/app.py src/pylzr/gui` finds nothing.
4. **Regression table** (`scratchpad/regress15.py`: break, run the named tests, restore byte for byte):

| Break | Must fail |
|---|---|
| `for_cue` without the dual fallback | 6.1 #16 |
| `state_for` applies `*` after the fixture's entries | 6.1 #7 |
| `state_for` matches the fixture's name with case | 6.1 #7 |
| Scene names compared with case | 6.1 #13 |
| Cues stored in the given order (not `CUE_KEYS`) | 6.1 #21 |
| Cue values stored as given (not the scene's spelling) | 6.1 #17 |
| `without` keeps cues naming the removed scene | 6.1 #19 |
| `with_scene(…, replacing=)` leaves the cues on the old name | 6.1 #18 |
| `parse_cue_key` accepts lowercase `d` | 6.1 `bad_cue_keys[L2H0d]` |
| `MAX_FADE` check removed | 6.1 `bad_scenes[fade-61]` |
| Extras accept `False` | 6.1 `bad_scenes[x_thing-False]` |
| `fade` always written | 6.1 #21 |
| The library ignores `scenes.json` (always `STARTER`) | 6.2 `test_scenes_are_read_from_your_folder` |
| `save_scenes` writes without `_target` (no set-aside) | 6.2 `unreadable…kept_when_saving` |
| `Scene.states` default `MappingProxyType({})` (no factory) | `test_portability.py` |

5. **Manual (you, optional):** put the §9 example in your fixtures folder as `scenes.json`, start PyLZR, and see no
   fixture problem in Settings → DMX. Change `L2H0` to `L4H0`, press reload, and see the problem listed.

---

## 8. Docs (with the build)

- `docs/fixtures.md`, as in section 2.6.
- `docs/design/d3-scenes.md`: migration step 1 marked built, with the as-built names.
- `PLAN.md` Task 15 DONE with the count; `HANDOFF.md`.
- README: nothing yet. Scenes reach the README when they play (Task 17).

---

## 9. Decisions and open questions

D3's design questions continue the global numbering (Q39 was Task 14). The full table, with the tasks each question
affects, is in `docs/design/d3-scenes.md`. These are the ones this task builds on:

| Q | Question | Built as | Alternative |
|---|---|---|---|
| Q41 (design Q2) | Which cues can have scenes? | All 79: 31 mode cues and 48 keys. A dual cue with no scene of its own plays its plain cue's | only the 16 cells; or dual always separate |
| Q42 (design Q3) | Can a scene leave a layer as it was? | No: a scene is a whole look, and what it doesn't set is the fixture's default (the renderer's rule) | a "keep" marker per layer, merged with the previous scene |
| Q44 (design Q5) | Can a scene hold raw (untagged) patterns? | No: content speaks only attributes (standing decision). Capturing a layer that shows a raw pattern asks you to tag it first (Task 19) | raw values per scene, tied to one laser |
| Q46 (new) | How is "dark" written in content, and what does a new book hold? | `"blackout": true` in a state (the core event attribute). A book you haven't saved yet starts with a "Blackout" scene on the quiet cue and SPACE | a reserved cue target; an empty starter book (no cue does anything until mapped) |

Other decisions (no question; each is a design-note fix, said in the commit):
- **The dual cue's key** is `L<low>H<high>D` (section 1, item 1).
- **Extras are checked by form in the file and by kind in the player** (item 2), so content never stops the output.
- **States are keyed by `AttrKey`** (item 3).
- **The pattern-request object** (item 4).
- **`MAX_FADE` is 60 s.** That's long enough for any look change, and a typo like 500 is caught.
- **`cues` and `states` are optional when reading and always written; `fade` is written only when it isn't 0.**
- **`SPACE_KEY` lives in `core/cues.py`,** so the pure starter book can name the SPACE key without importing `midi`.

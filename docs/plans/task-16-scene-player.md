# Task 16: the scene player, cuts only, with keep modes (D3 step 2): implementation plan

Branch `hayden/scenes`, at `a39d696` (Task 15, the scene file). Baseline: `pytest -q` gives **1732 passed** (checked
17 Dec 2026, after deleting one stale `.pyc`: see section 1, item 6).

- Task text: `PLAN.md`, Task 16.
- Design: `docs/design/d3-scenes.md` (updated in this planning step, see section 9).
- Audit: none. D3 is a roadmap phase, not an audit item.

This task adds the **scene player**: the Qt-free object that turns cues into DMX frames. It takes a rig (the patch with
its renderers) and a scene book (Task 15). `on_cue(cue)` picks the cue's scene. `frame(t)` is a `FrameSource`
(Task 14): it returns `{channel: value}` for every usable fixture after a change, and `None` while nothing changed.
This task does cuts only: a new scene shows in full at the next frame. Fades are Task 18.

It also adds **keep modes** (Q42, decided 17 Dec 2026: both behaviours, chosen per scene). A scene's `keep` says what
happens to what it doesn't set:

| `keep` | What the scene doesn't set | For |
|---|---|---|
| `nothing` (default; Task 15's rule) | the fixture's default | whole looks, e.g. sound mode's: the same whatever came before |
| `layers` | a layer the scene doesn't touch keeps what it shows, and so does a whole-fixture setting it doesn't set (power); a layer it touches is a whole look on that layer | "change layer b, leave layer a alone" |
| `everything` | every key keeps its value | changes on top of the look: "all white", "strobe on" |

So the player keeps track of the look being shown, in attributes, and not only of which scene is playing.

Nothing installs the player yet (Task 17 does), so the app behaves exactly as before.

What it adds:
- `Scene.keep` in `fixtures/scenes.py` (a small follow-up to Task 15), written in `scenes.json` as `"keep"`;
- a new package `src/pylzr/show/` (pure: no Qt, no other app layer):
  - `prepare_scene(rig, scene, shown)`: a scene made ready for one rig, over the look shown, with what each fixture
    can't use;
  - `ScenePlayer`;
- a golden file of the frames for a cue sequence on two Gruolins, then on a Gruolin and an EL-400;
- architecture tests that keep `show/` pure.

The guards:
- `tests/test_architecture.py`: `show/` loads nothing heavy and imports no other layer, and `fixtures/` doesn't import
  `show/`;
- `tests/test_scenes.py`: everything passes as before, a book without `keep` reads and writes byte for byte as before;
- `tests/golden/gruolin_renders.json` and `tests/golden/pipeline.json` unchanged;
- `tests/golden/scenes_cut.json` new, on purpose.

---

## 1. What's there today (checked in this planning step)

| What | Where | Today |
|---|---|---|
| The frame source | `core/clock.py:20-21` | `FrameSource = Callable[[FrameTime], Mapping[int, int] \| None]`. `FrameTime(seconds, frame, dt)` is pure |
| How DMX asks for it | `dmx/dmx_output.py:376-388` | `_pull(t)`: the source's mapping goes to `universe.set_channels` (all or nothing, ints only, channels 1–512). An exception is a **source failure**: the look holds, and 3 in a row call `panic()`. `None` keeps the base layer |
| How DMX hands it cues | `dmx_output.py:349-357` | `send(cue)` calls the cue handler only while sending. An exception from the handler is **not caught**: it reaches the exception hook (emergency stop) |
| The rig | `fixtures/patch.py:200-245` | `Rig(patch, renderers)`: `usable` (patch order, problems left out), `problems`, `renderer(name)`, `render_fixture(name, state) → (address, Render)`, `patch.entry(name)` (ignoring case) |
| Rendering | `fixtures/renderer.py:208-266` | Keys the fixture has no mapping for, and options it doesn't offer (except `off`/`none`), are reported in `Render.unsupported`. But a **wrong value** for a key it does have raises `ValueError`. Checked: `x_bright_scan: 'fast'` raises `x_bright_scan must be a number from 0 to 1, not 'fast'` |
| What a renderer tells | `renderer.py:122-160` | `supports(key)`, `choices(key)`, `attributes` (core plus the binding's extras: `validate(key, value)`, `name in attributes`, `attributes[name].layered`), `layers`, `footprint` |
| Blackout | `attributes.py:215` | `blackout` is a whole-fixture event, value `True`. No binding maps it: `renderer().supports('blackout')` is False |
| Whole-fixture attributes | `attributes.py` | `layered=False`: `power` and `blackout` in the core; a binding's extra may be too. Their key is written without a layer (`AttrKey('power')`, layer `a`) |
| Gruolin defaults | `tests/golden/gruolin_renders.json` "nothing set" | not all 0: each layer's position channels sit at 128. So "nothing set" and "dark" are different frames. Power unset is off |
| A pattern nothing matches | checked | `PatternRequest.of('nosuch')` renders "no pattern" on that layer. It is not in `unsupported` and doesn't raise |
| Scenes | `fixtures/scenes.py` | `Scene(name, states, fade)`; `state_for(fixture)` (`*` with the fixture's own entries over it); `SceneBook.for_cue(cue)` (dual fallback, Q41), `scene(name)`; `STAR`, `cue_key`. `fade` is checked in `__post_init__`, written only when it isn't 0 (`_scene_json`), read with `item.optional('fade', float, 0.0)`. The docstring carries `ASSUMPTION(Q42)` |
| Scenes in the docs | `docs/fixtures.md` §9 | the scene table (`name`, `fade`, `states`) and "a scene is always a whole look"; an `<!-- example: scenes -->` that `test_docs.py` loads |
| Logging | `core/app_logger.py` | `get_logger(name)`, `Tone`. It imports only `logging`, `sys`, `enum` and `core.text_styles` (which imports nothing). `core/__init__` loads `config` (no imports). So `show/` can log without Qt |
| Purity tests | `tests/test_architecture.py` | Written for `fixtures/` only. `imported_modules(path)` resolves relative imports as if every file were in `pylzr.fixtures` |
| Test lasers | `tests/shipped.py`, `tests/el400.py` | `tagged_gruolin()` (36 channels, layers a and b, patterns `tunnel 3` and `calm line`); `el400.renderer()` (9 channels, one layer, no power, four colours, extra `x_dynamic_speed`, an empty pattern library) |

What the design note and PLAN leave open or get wrong (fixed in the note, see section 9):
1. **Where preparing and rendering happen.** PLAN says a scene is prepared "on `go`, `set_rig`, `set_book`". If
   `on_cue` also rendered, a renderer bug would raise inside `DMXOutput.send` and reach the exception hook, and
   the design's "rendering still raises → a source failure, the look holds" would not hold. So **preparing** (cheap,
   content-safe, pure) happens on `go`/`set_rig`/`set_book`, and **rendering** happens only in `frame(t)`, inside
   the source's failure guard. Task 18's fades render per frame there anyway.
2. **Preparing is a pure function, `prepare_scene(rig, scene, shown)`.** The Scenes tab (Task 19) needs "what of this
   scene won't play here" for any scene, not only the one playing. The player uses the same function.
3. **Preparing drops options a fixture doesn't offer too,** with the renderer's rule (not in `choices(key)` and not
   `off`/`none`). Then `unsupported()` is complete as soon as a scene is prepared, and a prepared state always renders
   with `Render.unsupported == ()`. A test pins that.
4. **A new player starts dark.** Its first frame sets every usable fixture's channels to 0. Task 17 relies on "dark
   until a cue" after start.
5. **`unsupported()` lists targets naming no fixture.** The note says such a target is "skipped and reported in
   `unsupported`", but `unsupported` is keyed by fixture. It is listed under the target's name with all its keys. A
   fixture that *is* patched but has a problem isn't listed: the Fixtures list already shows its problem.
6. **Stale bytecode (found while checking the baseline).** `pytest -q` at `a39d696` gave 2 failures in
   `test_library.py`, both in `save_scenes`. The cached `library.cpython-312.pyc` was still Task 15's regression
   break (`self.folder / SCENES_FILE`). That line is the same length as the real one (`self._target(SCENES_FILE)`),
   and the restore landed in the same second, so Python's size-and-mtime check kept the stale cache. The committed
   code is right. The cache file was deleted, and the suite gives 1732. This task's regression script runs every
   broken version with `PYTHONDONTWRITEBYTECODE=1` (section 7.6).
7. **Q42 is decided:** both behaviours, per scene (`keep`). The note's alternative was "a keep marker per layer,
   merged with the previous scene". Built here as three modes, merged with the look shown (sections 2.1, 2.3).

---

## 2. Changes by file

### 2.1 `src/pylzr/fixtures/scenes.py` (Task 15 follow-up: `keep`)

```python
KEEP = ('nothing', 'layers', 'everything')     # what a scene does with what it doesn't set

@dataclass(frozen=True)
class Scene:
    name:   str
    states: Mapping[str, State] = field(default_factory=lambda: MappingProxyType({}))
    fade:   float = 0.0
    keep:   str = 'nothing'
```
- The docstring's `ASSUMPTION(Q42)` paragraph becomes the decided rule: "What a scene doesn't set is the fixture's
  default (`keep` 'nothing'), or what the fixture shows: on layers the scene doesn't touch ('layers'), or everywhere
  ('everything'). The player does the merging (show/player.py)."
- `__post_init__`: `keep` must be one of `KEEP`. Otherwise `SceneError` at `keep`:
  `must be one of nothing, layers, everything, not 'some'`. Checked after `fade`.
- JSON: `keep` is optional when reading (`item.optional('keep', str, 'nothing')`), and written after `fade` only when it
  isn't `nothing`. So every file Task 15 wrote reads and writes byte for byte as before.
- `KEEP` is exported from `pylzr.fixtures` next to `Scene`.

### 2.2 `src/pylzr/show/__init__.py` (new)

```python
"""Shows: what plays fixtures over time (docs/design/d3-scenes.md).

Pure like pylzr.fixtures: no Qt and no other app layer, so it is tested
with plain data and can run on any thread that owns it.
"""

from .player import Prepared, ScenePlayer, prepare_scene

__all__ = ['Prepared', 'ScenePlayer', 'prepare_scene']
```

### 2.3 `src/pylzr/show/player.py` (new, pure): `prepare_scene`

Imports: `logging`, `collections.abc`, `dataclasses`, `types`, `typing`; `..core.app_logger` (`Tone`, `get_logger`),
`..core.clock.FrameTime`, `..core.cues.Cue`; `..fixtures.attributes` (`AttrKey`, `Kind`),
`..fixtures.mappings.OFF_CHOICES`, `..fixtures.patch.Rig`, `..fixtures.renderer.Renderer`, `..fixtures.scenes`
(`STAR`, `Scene`, `SceneBook`, `cue_key`).

```python
log = get_logger('show')

BLACKOUT = AttrKey('blackout')

State = Mapping[AttrKey, Any]
Look  = Mapping[str, State | None]      # fixture → the state it shows; None (or missing): dark, nothing to keep


@dataclass(frozen=True)
class Prepared:
    """A scene made ready for one rig.

    states: every usable fixture (the rig's order) → the state to render,
            or None for dark (nothing playing, or `blackout: true`)
    unsupported: fixture → the keys of the scene's state for it that it
            can't use (skipped), in the state's order; also a target naming
            no fixture in the patch → all its keys
    notes: (logging level, message) for what was skipped
    """
    states:      Look
    unsupported: Mapping[str, tuple[AttrKey, ...]]
    notes:       tuple[tuple[int, str], ...]


def prepare_scene(rig: Rig, scene: Scene | None, shown: Look | None = None) -> Prepared
```

`prepare_scene(rig, scene, shown)`. `shown` is the look the scene goes over (the player passes it; `None` or a missing
fixture: nothing to keep):
- **`scene` is None** (nothing playing): every usable fixture is dark; nothing unsupported; no notes.
- For each name in `rig.usable`, with `renderer = rig.renderer(name)`:
  1. **The scene's own state:** `own = scene.state_for(name)`. If `own.get(BLACKOUT) is True`, the fixture is dark,
     whatever `keep` says. Its other keys are neither rendered nor listed: dark is the whole fixture.
  2. **Merged with the look shown** (`kept = shown.get(name)`; if it's None, `wanted = own`):
     - `nothing`: `wanted = own`.
     - `everything`: `wanted = kept` with `own` over it.
     - `layers`:
       - the layers `own` **touches**: the layer of each key whose attribute the fixture knows
         (`key.name in renderer.attributes`) and is layered. A known extra with a bad value still touches its layer
         (the author meant that layer). Another laser's extra, unknown here, touches nothing;
       - `wanted` = the kept keys that are layered on an untouched layer, and the kept whole-fixture keys (`power`,
         non-layered extras) that `own` doesn't set, with `own` over them;
       - so on a touched layer only `own`'s keys remain: the rest of that layer goes to its defaults.
       - A kept key the fixture doesn't know (it came from another fixture type, after a rig change) is dropped.
  3. **Filtered**, each key of `wanted` in turn:
     - not `renderer.supports(key)` → **skipped** (another laser's extra, a layer it lacks);
     - `renderer.attributes.validate(key, value)` raises `ValueError` → **bad value** (an extra whose value doesn't
       fit this fixture's attribute: `x_bright_scan: 'fast'`, `x_move_style: 'zigzag'`, `x_shift_x: 2.0`);
     - an option attribute whose value is not in `renderer.choices(key)` and not in `OFF_CHOICES` → **skipped**
       (the renderer's own rule: `color_effect: 'fade'` on the Gruolin);
     - otherwise kept, with its value as is.
  4. `states[name]` is a `MappingProxyType` of what passed, in `wanted`'s order.
  5. **Reported, for the scene's own keys only.** A kept key that doesn't fit (after a rig change) is dropped
     silently: it was reported when its own scene was prepared.
     - `unsupported[name]` (only if any): the scene's skipped and bad keys, in `own`'s order;
     - one INFO note for the skipped keys: `Scene "Portable": Laser L can't use color_effect, x_other, size@c (skipped)`;
     - one WARNING note per bad value: `Scene "Portable": Laser L skips x_bright_scan: x_bright_scan must be a number
       from 0 to 1, not 'fast'`.
- Then each target of the scene other than `*` that names no fixture in the patch (`rig.patch.entry(target) is None`):
  - `unsupported[target]` is all its keys;
  - an INFO note: `Scene "Portable": no fixture called "Laser Q" in the patch (skipped)`.
  - A target naming a fixture that is patched but has a problem is not listed: it isn't rendered, and the Fixtures
    list shows why.
- `states` and `unsupported` are stored as `MappingProxyType`; `notes` as a tuple.

So a prepared state never raises when rendered, whatever the content: core values were checked by `Scene`, and
extras and kept keys here. The renderer can still raise on a bug, and then it is a source failure (section 2.4).

### 2.4 `src/pylzr/show/player.py`: `ScenePlayer`

```python
class ScenePlayer:
    """Plays scenes on a rig: cues choose scenes, and frame() is the DMX
    frame source (docs/design/d3-scenes.md).

    Cuts only: a new scene shows in full at the next frame (fades: Task 18).
    A scene goes over the look being shown, which its `keep` mode may keep
    parts of. Preparing a scene (go, set_rig, set_book) never fails on
    content: keys a fixture can't use are skipped and listed in
    unsupported(). Rendering happens only in frame(), so a renderer bug is a
    frame-source failure (the look holds, and DMXOutput stops after three).

    Single-threaded: use it from the thread that owns it (the GUI thread
    today: cues come from _on_spectrum and key presses, frames from DMX's
    tick). After D4 moves cues to the analysis thread, on_cue must be queued
    onto the owner's thread.
    """

    def __init__(self, rig: Rig, book: SceneBook)
    @property
    def rig(self) -> Rig
    @property
    def book(self) -> SceneBook
    @property
    def current(self) -> Scene | None              # None: dark
    @property
    def shown(self) -> Look                        # the look being shown, in attributes (read-only)
    def unsupported(self) -> Mapping[str, tuple[AttrKey, ...]]   # for the scene playing; {} when dark

    def go(self, scene: Scene) -> None             # shows at the next frame(t), over the look shown
    def blackout(self) -> None                     # dark at the next frame(t); the scene forgotten
    def on_cue(self, cue: Cue) -> None             # book.for_cue → go(); no scene → the look holds
    def set_rig(self, rig: Rig) -> None
    def set_book(self, book: SceneBook) -> None
    def frame(self, t: FrameTime) -> dict[int, int] | None    # the FrameSource
```

State it keeps:
- `_rig`, `_book`;
- `_scene: Scene | None`: what is playing, None for dark;
- `_base: Look`: the look shown just before `_scene` went on, which it was merged with. Kept so that preparing the same
  scene again (an edited book, a new rig) gives the same merge, and a key the edit removed doesn't linger;
- `_prepared: Prepared`: `prepare_scene(_rig, _scene, _base)`. Its `states` is the look shown (`shown`);
- `_changed: bool`: the next frame must send;
- `_written: frozenset[int]`: the channels the last sent frame held;
- `_logged: set[str]`: notes already logged (never cleared: a note is logged once in the player's life);
- `_unmapped: set[str]`: cue keys with no scene already logged at DEBUG (cleared by `set_book`).

Behaviour:
- **`__init__`:** nothing playing, `_base` empty, prepared, `_changed = True`. So the first frame is dark: every
  usable fixture's channels at 0.
- **`go(scene)`:** `_base = shown` (the look being shown now), `_scene = scene`, prepare (log new notes),
  `_changed = True`. Nothing is rendered.
  - Every `go()` is a change, also to the scene already playing. For a cut that re-sends the same look (a `keep`
    scene merged over itself gives itself). Whether it restarts a fade is Task 18's question.
  - "Shown" is the last prepared look, also when no frame has rendered it yet (two cues in one tick): the second
    scene goes over the look the first one asked for.
- **`blackout()`:** `_scene = None`, prepare, `_changed = True`. The look shown is then dark everywhere, so a `keep`
  scene after a blackout keeps nothing: it goes over the fixtures' defaults (ASSUMPTION(Q47), section 9).
- **`on_cue(cue)`:**
  - `scene = book.for_cue(cue)` (with the dual fallback, Q41);
  - found: one INFO line `Scene: Red tunnel (L2H0)` (tone `MODE`, the cue's own key, so `L2H0D` for a dual cue
    playing its plain cue's scene), then `go(scene)`;
  - not found: the look holds (nothing changes), and one DEBUG line per cue key: `Scene: nothing for L1H2 (the look
    holds)`.
- **`set_rig(rig)`:** the new rig; the current scene (or dark) prepared again for it over the same `_base`;
  `_changed = True`. `_base` is by fixture name, so a fixture that is new to the patch has nothing to keep, and a
  moved fixture keeps its look.
- **`set_book(book)`:** the new book; `_unmapped` cleared.
  - Nothing playing: nothing else.
  - `book.scene(current.name)` found: it becomes the current scene (it may have been edited, `keep` included), is
    prepared over the same `_base`, and `_changed = True`.
  - Not found (deleted or renamed): **the look holds** until the next cue. `current` stays the old `Scene`, so a
    later `set_rig` carries that look onto the new rig.
- **`frame(t)`:**
  - not `_changed` → `None`;
  - otherwise, for each fixture in `_prepared.states` (the rig's usable fixtures):
    - dark: `entry.address` … `+ footprint - 1` at 0;
    - otherwise `rig.render_fixture(name, state)`: its values from its address;
  - channels in `_written` that aren't in this frame (a fixture removed, moved or given a problem) are added at 0;
  - only then `_written` becomes this frame's fixture channels and `_changed` False, so a render that raises leaves
    both as they were: the next frame tries again, and still zeros the stale channels;
  - returns the dict.
  - `t` is not used by cuts. It is the source's signature, and Task 18 uses it.
- **`unsupported()`:** `_prepared.unsupported` (read-only).

### 2.5 `docs/fixtures.md` §9

- The scene table gains `keep` (no; `nothing`, `layers` or `everything`; left out: `nothing`).
- "A scene is always a whole look" becomes a short subsection **What a scene doesn't set**:
  - the three modes, as in the table at the top of this plan;
  - what "touches a layer" means: the scene sets a layered attribute on it; `power` and other whole-fixture settings
    belong to no layer, and `layers` keeps them unless the scene sets them;
  - a `blackout` state is dark whatever `keep` says;
  - after a blackout there is nothing to keep;
  - a tip: whole looks for sound mode's cues (it jumps between them, and a stall should land somewhere known), `keep`
    scenes for the keyboard.
- The example gains a `keep` scene (`Blue accent`, `"keep": "layers"`, on `K20`). `test_docs.py` loads it unchanged.

### 2.6 `tests/test_architecture.py`

- `imported_modules(path, package=('pylzr', 'fixtures'))`: the package to resolve relative imports in is a
  parameter. Existing calls are unchanged.
- `OTHER_LAYERS` gains `'show'`, so `fixtures/` can't import it.
- Three new tests (section 6.4).

---

## 3. New and changed names

| Name | Kind |
|---|---|
| `pylzr.fixtures.scenes.KEEP`, `Scene.keep` (exported: `KEEP`) | new |
| `pylzr.show`: `ScenePlayer`, `prepare_scene`, `Prepared` | new |
| `pylzr.show.player.BLACKOUT`, `Look`, `log` (`pylzr.show`) | new |
| `tests/test_architecture.imported_modules(…, package=)` | changed (keyword added) |

---

## 4. Edge cases

- **`blackout: true` on `*` and a fixture's own `blackout`:** both mean dark. No state can turn it off for one
  fixture (the event only takes `true`). To leave one fixture lit, don't put `blackout` on `*`.
- **A dark fixture whose 0s aren't "off"** (a profile where 0 means something lit): dark is all 0, the same frame as
  `DMXOutput`'s blackout. That is the design's rule (Q46), and the Gruolin and EL-400 are off at 0.
- **A `layers` scene setting only `power`:** it touches no layer, so both layers keep and power changes. That is the
  way to write "laser on/off, look unchanged".
- **A `layers` scene with a state only for `Laser R`:** Laser L's `own` is `{}`, so Laser L keeps everything. With
  `nothing`, Laser L would go to its defaults (dark on the Gruolin).
- **An `everything` scene can't put a key back to its default** (there's no "unset" value). Use `layers` and set the
  layer's keys you want, or a whole look.
- **A `keep` scene first after start:** nothing is shown yet (dark), so it keeps nothing.
- **A pattern request nothing in the library matches:** that layer shows no pattern. It is not listed as unsupported,
  since the fixture does support `pattern`. Pattern fallbacks are D5.
- **Two cues for the same scene in a row** (sound mode L2H0, then dual L2H0D falling back to it): a second cut to the
  same look. The frame is sent again with equal values.
- **A cue while the player is dark:** plays its scene as usual. `blackout()` forgets the scene, it doesn't lock the
  player.
- **`set_book` while the playing scene was renamed:** the look holds (the new name is a different scene to the
  player). The next cue plays from the new book. Task 19's rename can call `go()` itself if it wants the new name to
  show.
- **A rig with no usable fixture:** the frame holds only the stale channels at 0, or is `{}`. `set_channels({})` is
  allowed (all of nothing).
- **A fixture changes type** (Laser R from a Gruolin to an EL-400): its kept keys the EL-400 doesn't have are dropped
  silently; the scene's own are listed.
- **The same fixture name in the scene with other case or spaces:** `state_for` and `patch.entry` both ignore them.
- **`go()` to a scene not in the book** (Task 19's "try" before saving): allowed; it plays, and `set_book` then
  treats it like a deleted scene.
- **After `DMXOutput.panic()`:** frames aren't pulled, so the player stays `_changed` or not as it was, and the
  universe keeps its base layer. Getting dark on the way back is Task 17's (leaving DMX mode calls `blackout()`).
  Noted for Task 17's plan.

---

## 5. Order of work (the suite green after each step)

1. `Scene.keep`: the check, the file, the export, with its `test_scenes.py` tests (6.5).
2. `show/__init__.py` and `player.py` with `Prepared` and `prepare_scene` for `keep` 'nothing', plus the architecture
   tests (6.1 #1–11, 6.4).
3. The keep merge in `prepare_scene` (6.1 #12–21).
4. `ScenePlayer`: construction, `go`, `blackout`, `frame` with `_written` (6.1 #22–25, #30–31).
5. `on_cue` and its logging (6.1 #26–29).
6. `set_rig` and `set_book`, `unsupported()` and the notes' logging (6.1 #32–42); `_base` and the player's keep tests
   (#43–47).
7. The two DMX integration tests (6.2).
8. The golden scenario, generated, then checked by hand (6.3, 7.3); `test_player_golden.py`.
9. `docs/fixtures.md` §9 (2.5).

---

## 6. Tests (+65: 1732 → 1797)

Common to `test_player.py`:
- `GRUOLIN = tagged_gruolin()` (once, at module level) and `EL400 = el400.renderer()`;
- `rig(*entries)` → `Rig(Patch(PatchEntry(*e) …), {gruolin key: GRUOLIN, el400.KEY: EL400})`;
- `TWO = rig(('Laser L', GRUOLIN_KEY, 1), ('Laser R', GRUOLIN_KEY, 37))`;
- `BOOK`, built in Python:
  - `Red tunnel`: `*` power on, pattern `PatternRequest.of('tunnel', energy=0.8)`, color red, size 0.6;
    `Laser R` color blue, `pos_x@b` −0.2;
  - `Calm`: `*` power on, pattern `of('line')`, color green, scan_speed 0.3;
  - `Strobe hit`: `*` power on, pattern `PatternRequest.entry('tunnel 3')`, color white, strobe 0.8;
  - `Portable`: `*` power on, size 0.4, `color_effect` 'fade', `x_other` 1, `size@c` 0.5, `x_bright_scan` 'fast';
    `Laser Q` color red;
  - `Blue accent` (keep `layers`): `*` `pattern@b` `of('line')`, `color@b` blue;
  - `All white` (keep `everything`): `*` color white, `color@b` white;
  - `Blackout`: `*` blackout;
  - cues `L0H0` Blackout, `L1H1` Calm, `L2H0` Red tunnel, `L3H3` Portable, `K17` Strobe hit, `K20` Blue accent,
    `K21` All white, `K46` Blackout;
- `T = FrameTime(0.0, 0, 0.0)` where the time doesn't matter;
- `expected(rig, states)` → `rig.render(states)`, the frame worked out independently of the player;
- `red(rig)` → `prepare_scene(rig, BOOK.scene('Red tunnel')).states`, a look to keep from.

### 6.1 `tests/test_player.py` (new, 52)

**`prepare_scene`** (pure)

| # | Test | Checks |
|---|---|---|
| 1 | `test_each_fixture_gets_star_with_its_own_over_it` | `Red tunnel` on `TWO`: Laser L color red, Laser R color blue and `pos_x@b` −0.2; both size 0.6 and the pattern |
| 2 | `test_a_fixture_the_scene_doesnt_name_gets_its_defaults` | a scene (keep `nothing`) with only a `Laser R` state: Laser L's state is `{}` (rendered: "nothing set", power off) |
| 3 | `test_keys_a_fixture_cant_use_are_skipped_and_listed` | `Portable` on `TWO`: `color_effect`, `x_other`, `size@c` are not in the state; `unsupported['Laser L']` is `color_effect, x_other, size@c, x_bright_scan` (the state's order; the last is a bad value, #4); one INFO note `can't use color_effect, x_other, size@c`; `size` 0.4 and `power` kept |
| 4 | `test_extras_that_dont_fit_the_fixture_are_skipped_and_listed` (3 ids) | `x_bright_scan` 'fast', `x_move_style` 'zigzag', `x_shift_x` 2.0: dropped, listed, a WARNING note naming the reason; `x_bright_scan` 0.5 in the same scene is kept |
| 5 | `test_off_choices_are_kept` | `color_effect` 'none' on the Gruolin (not in its choices) is kept, not listed |
| 6 | `test_a_prepared_state_always_renders_cleanly` | for every scene in `BOOK`, over nothing and over `red(…)`, on `TWO` and on Gruolin + EL-400: rendering each prepared state raises nothing and gives `Render.unsupported == ()` |
| 7 | `test_a_target_naming_no_fixture_is_listed_with_its_keys` | `Portable`: `unsupported['Laser Q'] == (AttrKey('color'),)`, and the INFO note `no fixture called "Laser Q" in the patch` |
| 8 | `test_a_fixture_with_a_patch_problem_is_skipped_and_not_listed` | a third Gruolin overlapping Laser L, named in the scene: not in `states`, not in `unsupported` |
| 9 | `test_blackout_makes_every_fixture_dark` | `Blackout`, and a scene with `blackout` plus `size` 0.5 and `x_other` 1 on `*`: every state None, `unsupported` empty |
| 10 | `test_blackout_on_one_fixture` | `{'*': {power on}, 'Laser R': {blackout}}`: Laser L a state, Laser R None |
| 11 | `test_nothing_playing_is_dark` | `prepare_scene(TWO, None)`: both None; no unsupported, no notes |

**Keep modes** (pure)

| # | Test | Checks |
|---|---|---|
| 12 | `test_keep_nothing_ignores_the_look_shown` | `Calm` over `red(TWO)`: exactly Calm's state, nothing of Red tunnel |
| 13 | `test_keep_everything_keeps_every_key_the_scene_doesnt_set` | `All white` over `red(TWO)`: Red tunnel's state with `color` and `color@b` white (Laser R's `pos_x@b` −0.2 kept) |
| 14 | `test_keep_layers_keeps_the_layers_the_scene_doesnt_touch` | `Blue accent` over `red(TWO)`: layer a's keys and power as Red tunnel's; layer b only `pattern@b`, `color@b` |
| 15 | `test_keep_layers_resets_the_rest_of_a_touched_layer` | over a look with `size@b` 0.25 and `pos_x@b` −0.2: `Blue accent` drops both (layer b touched) |
| 16 | `test_keep_layers_keeps_whole_fixture_settings_unless_set` | `power` on kept by `Blue accent`; a `layers` scene setting `power` off and `color@b` → power off, layer a kept |
| 17 | `test_a_bad_extra_still_touches_its_layer` | a `layers` scene with only `x_bright_scan@b` 'fast': layer b reset to defaults, layer a kept; the key dropped and listed |
| 18 | `test_another_lasers_extra_touches_no_layer` | a `layers` scene with only `x_other@b` 1: both layers kept; `x_other@b` listed |
| 19 | `test_keeping_over_dark_keeps_nothing` (2 ids: `layers`, `everything`) | `Blue accent` / `All white` with `shown` None for every fixture, and with `shown` omitted: exactly the scene's own state |
| 20 | `test_kept_keys_a_fixture_cant_use_are_dropped_unlisted` | `All white` over `red(TWO)`, on a rig where Laser R is an EL-400: Laser R's kept `power`, `size`, `pos_x@b` dropped; `unsupported` lists only `color@b` (the scene's own key the EL-400 lacks); no note about the kept keys |
| 21 | `test_blackout_in_a_keep_scene_is_dark` | a `layers` and an `everything` scene with `blackout` on `*`, over `red(TWO)`: every state None |

**`ScenePlayer`**

| # | Test | Checks |
|---|---|---|
| 22 | `test_a_new_player_starts_dark` | first frame `== {c: 0 for c in 1..72}` exactly; the next is None; `shown` all None |
| 23 | `test_go_shows_the_scene_at_the_next_frame` | `go(Red tunnel)`, frame `== expected(TWO, …state_for…)` for channels 1–72 exactly; then None; `current` is it |
| 24 | `test_go_renders_nothing_until_the_next_frame` | a rig whose `render_fixture` raises: `go()` doesn't raise, `frame()` does |
| 25 | `test_every_go_is_a_change` | `go(Calm)` twice, a frame after each: two equal dicts, not None |
| 26 | `test_a_cue_plays_its_scene` (3 ids) | `ModeCue(2, 0)` → Red tunnel; `ModeCue(1, 1, dual=True)` → Calm (fallback); `KeyCue(17)` → Strobe hit; the frame is that scene's |
| 27 | `test_a_cue_with_no_scene_holds_the_look` | after Red tunnel, `on_cue(ModeCue(1, 2))`: frame None, `current` still Red tunnel |
| 28 | `test_a_cue_with_no_scene_is_logged_once_per_key` | `ModeCue(1, 2)` twice, then `KeyCue(3)`: two DEBUG records (`nothing for L1H2`, `nothing for K3`); after `set_book(BOOK)`, `ModeCue(1, 2)` logs again |
| 29 | `test_a_scene_change_is_logged` | `on_cue(ModeCue(2, 0, dual=True))` → one INFO `Scene: Red tunnel (L2H0D)`, tone `MODE` |
| 30 | `test_blackout_is_dark_at_the_next_frame_and_forgets_the_scene` | after Red tunnel, `blackout()`: frame all 0 on 1–72; `current` None; `unsupported()` empty |
| 31 | `test_a_scene_after_a_blackout_plays` | `blackout()`, `on_cue(ModeCue(1, 1))` → Calm's frame |
| 32 | `test_a_removed_fixture_goes_to_zero_once` | Calm playing, `set_rig` with Laser L only: frame = Laser L's Calm on 1–36 and 0 on 37–72; next None; the next change sends 1–36 only |
| 33 | `test_a_moved_fixture_zeros_its_old_channels` | Laser R moved to 101: 37–72 at 0, Calm on 101–136 |
| 34 | `test_a_fixture_given_a_problem_goes_to_zero` | Laser R's type swapped for one not in the renderers: its channels at 0, not rendered; Laser L rendered |
| 35 | `test_an_added_fixture_plays_the_current_scene` | Calm on Laser L alone, then `TWO`: frame holds both, Laser R's from Calm |
| 36 | `test_a_new_rig_prepares_the_scene_again` | Red tunnel on `TWO`, then Laser R as an EL-400 at 37: `unsupported()['Laser R']` lists `power`, `size`, `pos_x@b` (the EL-400 has no power, size or layer b); its frame is the EL-400's render |
| 37 | `test_a_new_book_plays_the_edited_scene` | Calm playing; a book whose Calm is blue: next frame has the blue render; `current` is the new Calm |
| 38 | `test_a_new_book_without_the_scene_holds_the_look` | Calm playing; `set_book(BOOK.without('Calm'))`: frame None, `current` still the old Calm; `on_cue(ModeCue(2, 0))` then plays Red tunnel |
| 39 | `test_a_new_book_while_dark_changes_nothing` | dark (first frame taken), `set_book(…)`: frame None |
| 40 | `test_unsupported_is_for_the_scene_playing` | after `Portable`: `Laser L`, `Laser R` and `Laser Q` listed; read-only (`TypeError` on assignment); after `go(Calm)`: `{}` |
| 41 | `test_skipped_keys_are_logged_once_per_scene_and_fixture` | `go(Portable)` twice: one INFO per fixture (`can't use`), one WARNING per fixture (`x_bright_scan`), one INFO for Laser Q; a different scene with the same problem logs its own |
| 42 | `test_a_failing_render_is_tried_again_next_frame` | Calm on `TWO`, `set_rig` without Laser R, and `render_fixture` patched to raise once: `frame()` raises; the next frame returns Laser L's Calm and 37–72 at 0 (the stale channels weren't forgotten) |

**Keep modes in the player**

| # | Test | Checks |
|---|---|---|
| 43 | `test_a_keep_scene_plays_over_the_look_shown` | Red tunnel, then `on_cue(KeyCue(20))`: the frame is `expected(TWO, …)` of #14's merged states; `shown` is that look |
| 44 | `test_keep_scenes_build_on_each_other` | Red tunnel, Blue accent, All white: layer a from Red tunnel (colour white), layer b Blue accent's line in white |
| 45 | `test_after_a_blackout_a_keep_scene_keeps_nothing` | Red tunnel, `blackout()`, Blue accent: exactly Blue accent's own state (power unset: off). ASSUMPTION(Q47) |
| 46 | `test_an_edited_keep_scene_goes_over_the_same_look_again` | Red tunnel, then an `everything` scene setting `color` white and `strobe` 0.5; `set_book` with the scene's `strobe` removed: `strobe` is gone (merged over `_base`, not over the look it made); colour still white, the rest Red tunnel's |
| 47 | `test_a_new_rig_keeps_the_look_by_fixture_name` | Red tunnel, Blue accent; Laser R moved to 101 and Laser N (Gruolin) added at 201: Laser R keeps Red tunnel's layer a at 101–136; Laser N has nothing to keep (Blue accent's own state only) |

### 6.2 `tests/test_player.py`: with `DMXOutput` (2, `qapp`)

`DMXOutput(socket_factory=FakeSocket, clock=FrameClock(now=FakeClock()))`, `set_frame_source(player.frame)`,
`set_cue_handler(player.on_cue)`, closed at the end. Packets are read with `helpers.dmx_packets`, as
`test_dmx_output.py` does.

| # | Test | Checks |
|---|---|---|
| 48 | `test_the_player_drives_dmx_output` | `start()`: the first packet is all 0; `send(ModeCue(2, 0))`, `_tick()`: the packet's 1–72 are Red tunnel's frame, 73–512 are 0; another `_tick()` sends the same |
| 49 | `test_content_never_trips_the_source_failure_stop` | a book whose only scene has `x_bright_scan` 'fast', `x_other` 1 and a `Laser Q` target, on `L2H0`: `send`, then 5 ticks: no emergency stop (`_panicked` False), no `frame source failed` record |

### 6.3 `tests/test_player_golden.py` (new, 1) and `tests/golden/scenes_cut.json` (new, on purpose)

`test_cut_sequence_matches_golden`: the steps below on `BOOK`, with `FrameTime(i / 40, i, 1 / 40)` for step `i`
(the time doesn't change a cut). Each step records `{"do": …, "scene": current name or null, "frame": runs or null}`,
plus `"unsupported"` when it isn't empty (keys as text). `runs(frame, rig)` splits the frame into runs of consecutive
channels, also breaking where a usable fixture of the step's rig starts. Each run is written `"1-36": [36 values]`,
so the file is exact and readable. `PYLZR_UPDATE_GOLDEN=1` rewrites it, as for the other golden files.

| Step | Do | Frame |
|---|---|---|
| 1 | a new player on `TWO` | 1–36, 37–72 at 0 |
| 2 | tick | null |
| 3 | cue `L2H0` | Red tunnel on both |
| 4 | tick | null |
| 5 | cue `K20` | Blue accent (`layers`): power and layer a as Red tunnel's; layer b a blue line |
| 6 | cue `K21` | All white (`everything`): as step 5 with both layers white |
| 7 | cue `L1H2` (no scene) | null, scene still All white |
| 8 | cue `L1H1D` (dual fallback) | Calm (a whole look: layer b back to its defaults) |
| 9 | cue `K17` | Strobe hit (pattern `tunnel 3` by entry) |
| 10 | cue `L3H3` | Portable, with its `unsupported` |
| 11 | cue `K46` | Blackout: all 0 |
| 12 | cue `L2H0` | Red tunnel |
| 13 | `blackout()` | all 0, scene null |
| 14 | cue `K20` | Blue accent over dark: only its own state (power off: Q47) |
| 15 | cue `L1H1` | Calm |
| 16 | `set_rig`: Laser R (Gruolin) at 101, Laser E (EL-400) at 201; Laser L removed | 1–72 at 0, Calm on 101–136 and 201–209; `unsupported` `Laser E: power` |
| 17 | tick | null |
| 18 | `set_book`: Calm's color blue | 101–136 and 201–209 only (nothing stale) |

### 6.4 `tests/test_architecture.py` (+3)

| Test | Checks |
|---|---|
| `test_show_package_loads_nothing_heavy` | in a fresh interpreter, importing `pylzr.show` and its modules adds nothing from `HEAVY` (as the fixtures test does) |
| `test_show_modules_import_only_fixtures_and_pure_core` | static: no `HEAVY`, no other layer; from `pylzr.core` only `cues`, `clock`, `app_logger` |
| `test_logger_module_is_pure` | `core/app_logger.py` imports only `logging`, `sys`, `enum`, `pylzr.core.text_styles`; `text_styles.py` imports nothing |

And with `'show'` in `OTHER_LAYERS`, `test_fixtures_modules_import_no_other_layer` also keeps `fixtures/` from
importing `show/` (no new id).

### 6.5 `tests/test_scenes.py` (+7)

| Test | Checks |
|---|---|
| `test_keep_modes` (3 ids) | `keep` `nothing`, `layers`, `everything` stored as given; a scene without it has `nothing` |
| `test_bad_keep` (2 ids) | `keep` `'some'`, `keep` `True` → `SceneError` at `keep`, naming the three modes |
| `test_keep_in_the_file` | a book with a `layers` scene and a `nothing` scene: written as `"keep": "layers"` after `fade` for the first, no `keep` for the second; read back equal |
| `test_file_errors_name_their_place` (+1 id) | `scenes[0]` key `keeps` → did you mean "keep" |

`test_load_and_round_trip` and the docs example test pass unchanged: no `keep` written for a whole look.

### 6.6 The count

6.1: 47 rows; three have more than one id (#4: 3, #19: 2, #26: 3), so 52. 6.2: 2. 6.3: 1. 6.4: 3. 6.5: 7.
52 + 2 + 1 + 3 + 7 = **65**. 1732 + 65 = **1797**.

### 6.7 Must pass unchanged

- every existing test file, apart from the additions to `test_scenes.py` and the `imported_modules` keyword and
  `OTHER_LAYERS` in `test_architecture.py`;
- `test_portability.py` (`Prepared` has no defaults; `Scene.keep`'s is a constant);
- `test_gruolin_renders.py`, `test_pipeline_golden.py`, and `tests/golden/gruolin_renders.json`, `pipeline.json` byte
  for byte.

---

## 7. Verification

1. **Targeted:** `python -m pytest tests/test_player.py tests/test_player_golden.py tests/test_architecture.py
   tests/test_scenes.py tests/test_library.py tests/test_docs.py tests/test_patch.py tests/test_portability.py -q`.
2. **Full suite three runs in a row:** `python -m pytest -q` → **1797 passed** each time. `ruff check .` clean.
   `tests/golden/`: only `scenes_cut.json` new.
3. **The new golden file, checked by hand before it is trusted:**
   - steps 1, 11 and 13 are all 0, and step 16's 1–72 are 0;
   - in step 3, Laser L and Laser R differ only in layer a's colour channel and layer b's position channel;
   - step 3's Laser L has power 255, pattern 64/15 (`tunnel 3`, the only tunnel), and the size and colour values
     `gruolin_renders.json` gives for the same settings;
   - step 5's channels 1–19 equal step 3's (power and layer a kept), and its layer b has pattern 0/6 (`calm line`)
     and Laser R's layer b position back at 128;
   - step 6 differs from step 5 only in the two colour channels of each fixture;
   - step 14's power channel is 0;
   - step 16's EL-400 run is 9 values, and step 18 has no run on 1–72.
4. **Nothing plays it yet:** `git grep -n "pylzr.show\|\.show import\|ScenePlayer" src` finds only
   `src/pylzr/show/`.
5. **Speed (measured, not a test):** the frame after a `go()` on `TWO`, 1000 times, and `prepare_scene` of `All
   white` over `red(TWO)`, 1000 times. Expect about 0.2 ms for the frame (the design's 0.085 ms per fixture), and less
   for preparing. Recorded in `HANDOFF.md`.
6. **Regression table** (`scratchpad/regress16.py`: break, run the named tests, restore byte for byte). Every run uses
   `PYTHONDONTWRITEBYTECODE=1`, and the script deletes the touched package's `__pycache__` after each restore (section
   1, item 6).

| Break | Must fail |
|---|---|
| `prepare_scene` uses only the `*` state | 6.1 #1 |
| bad extra values kept | 6.1 #4, #6; 6.2 #49 |
| unoffered options kept | 6.1 #3, #6 |
| targets naming no fixture not listed | 6.1 #7, #40 |
| `blackout: true` rendered like any state | 6.1 #9, #10, #21; golden |
| `keep` 'everything' handled as 'nothing' | 6.1 #13, #44; golden |
| `keep` 'layers' handled as 'everything' (touched layers not reset) | 6.1 #14, #15; golden |
| `keep` 'layers' drops whole-fixture settings it doesn't set | 6.1 #16; golden (step 5's power) |
| touched layers worked out after the filter (a bad extra touches nothing) | 6.1 #17 |
| a key the fixture doesn't know touches its layer | 6.1 #18 |
| kept keys listed in `unsupported` | 6.1 #20 |
| a new player starts unchanged (not dark) | 6.1 #22; golden |
| `frame` returns the frame on every tick | 6.1 #23, #27; golden |
| `go` renders at once | 6.1 #24 |
| stale channels not zeroed | 6.1 #32, #33, #34; golden |
| `_written` set before the render succeeds | 6.1 #42 |
| a cue with no scene blacks out | 6.1 #27; golden |
| `on_cue` looks up `book.cues` itself (no dual fallback) | 6.1 `a_cue_plays_its_scene[dual]`; golden |
| `set_book` goes dark when the scene is gone | 6.1 #38 |
| `set_book` keeps the old version of an edited scene | 6.1 #37; golden |
| `set_book` merges over the look shown, not `_base` | 6.1 #46 |
| `set_rig` doesn't prepare again | 6.1 #36 |
| `set_rig` prepares over nothing (forgets `_base`) | 6.1 #47 |
| unmapped cues logged every time | 6.1 #28 |
| notes logged every time | 6.1 #41 |
| `Scene.keep` written when it is 'nothing' | 6.5 `test_keep_in_the_file`; `test_scenes.py` round trip |
| `keep` not checked | 6.5 `test_bad_keep` |
| `import PyQt5` added to `player.py` | 6.4 both `show` tests |

7. **Manual:** none. Nothing in the app uses the player until Task 17, which has the hardware check.

---

## 8. Docs (with the build)

- `docs/fixtures.md` §9, as in section 2.5.
- `docs/design/d3-scenes.md`: migration step 2 marked built, with the as-built names.
- `PLAN.md` Task 16 DONE with the count; `HANDOFF.md` (with the speed measured).
- README: nothing. Scenes reach it when they play (Task 17).

---

## 9. Decisions and open questions

| Q | Question | Built as here | Alternative |
|---|---|---|---|
| Q42 | Can a scene leave a layer as it was? | **Decided 17 Dec 2026:** both, per scene. `keep`: `nothing` (default: the fixture's defaults), `layers` (untouched layers and unset whole-fixture settings keep), `everything` (every unset key keeps) | — |
| Q47 (new) | After a blackout, does a `keep` scene keep the look from before it? | ASSUMPTION(Q47): no. Dark is the look shown, so a `keep` scene after a blackout goes over the fixtures' defaults (on the Gruolin: power off unless it sets power) | blackout as a mute: `keep` scenes build on the look before the blackout |
| Q41 | Which cues can have scenes? | `on_cue` uses `book.for_cue`, so a dual cue falls back to its plain cue's scene | — |
| Q46 | How is "dark" written? | `blackout: true` in a fixture's state renders all its channels at 0, whatever `keep` says | — |
| Q40 | Fades in D3? | Not here: cuts only. `go()`, `shown` and `frame(t)` are shaped for Task 18 | — |

Other decisions (design-note fixes, said in the commit), from section 1:
- **Preparing happens on `go`/`set_rig`/`set_book`; rendering only in `frame(t)`** (item 1), so a renderer bug is a
  source failure (the look holds, three in a row stop), not an exception out of `DMXOutput.send`.
- **`prepare_scene(rig, scene, shown)` is public and pure** (item 2), for the Scenes tab.
- **Preparing drops options a fixture doesn't offer** (item 3), so `unsupported()` is complete at once.
- **A new player starts dark** (item 4).
- **`unsupported()` lists targets naming no fixture**, under the target's name (item 5).
- **Keep modes:**
  - "Touches a layer" means the scene sets an attribute the fixture knows on that layer. A bad extra value still
    touches its layer; another laser's extra doesn't.
  - `layers` keeps whole-fixture settings (power) unless the scene sets them, so a layer-b scene can't turn the
    laser off.
  - A scene goes over the look shown when it starts (`_base`). An edited book or a new rig prepares it again over
    that same look, so a key the edit removed doesn't linger.
  - The look shown is the last prepared one, also before a frame has rendered it.
  - Only the scene's own keys are reported. Kept keys that a new fixture type can't use are dropped silently.
- **Every `go()` is a change**, also to the scene playing.
- **A book without the playing scene holds the look** until the next cue (PLAN's rule). `current` stays the old scene.
- **Logging:**
  - a scene chosen by a cue: INFO `Scene: <name> (<cue key>)`, tone `MODE`, next to sound mode's own line;
  - a cue with no scene: DEBUG, once per key per book;
  - skipped keys: INFO once per scene, fixture and keys; a bad extra value: WARNING once.

For the later tasks (in the design note too):
- **Task 17:** after `DMXOutput.panic()` no frames are pulled, so the base layer keeps its look; leaving DMX mode calls
  `blackout()`. Its plan checks the panic → MIDI → DMX path comes back dark.
- **Task 18:** a fade goes from the look shown mid-fade to the merged target. Kept keys are equal on both sides, so
  they don't move. A `keep` scene arriving mid-fade merges over the running fade's target look (`shown`), not over
  the mid-fade values.
- **Task 19:** the Scenes tab gets a Keep choice. For `layers` and `everything`, capture should take only what you pick
  (layers, or keys), not the whole Attributes state. The plan decides how.
- **Task 20:** the cue grid marks `keep` scenes, so changes on top stand out from whole looks.

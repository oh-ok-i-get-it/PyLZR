# Design: D3 scenes

PLAN Tasks 15–21; in-depth plans `docs/plans/task-15-scene-file.md` onward. Updated 15 Dec 2026 while planning D3,
for what D3 prep built (`core/cues.py`, `core/clock.py`, `App`, `DMXOutput.set_frame_source` / `set_cue_handler`).
The changes:
- **The dual cue has a key:** `L2H0D`.
- **A binding's extras are checked in two places.** The file checks only their form. The player checks their kind,
  per fixture, when it prepares a scene, and drops and reports a bad value, as it does an unsupported key. The note
  said they were "validated at render → source failure → emergency stop", so a typo in content could stop the
  output.
- **`states` is keyed by `AttrKey`.** A pattern request has a JSON form.
- **`go(scene)` takes no time.** `on_cue` has no `FrameTime`, so a change starts at the next `frame(t)`.
- **The player zeros channels it wrote that are no longer patched.**
- **`App` blacks the player out on leaving DMX mode,** so the base layer isn't still lit on the next `start()`. It
  resets sound mode on entering DMX mode, so the current mode's scene plays. (Task 17 resends the cue instead: see
  below.)
- **"Dark" in content is the `blackout` event in a state,** and a book you haven't saved starts with a Blackout scene
  on the quiet cue and SPACE (Q46, new).
- **The open questions continue the global numbering** (Q40–Q45, then Q46).

Updated 17 Dec 2026 while planning Task 16 (`docs/plans/task-16-scene-player.md`):
- **Preparing and rendering are apart.** A scene is prepared (made ready for the rig, content dropped and listed) on
  `go`, `set_rig` and `set_book`, and rendered only in `frame(t)`. `DMXOutput.send` doesn't catch a cue handler's
  exception, so rendering in `on_cue` would make a renderer bug an exception-hook stop rather than a source failure.
- **`prepare_scene(rig, scene)` is a pure, public function,** so the Scenes tab can show what won't play for any
  scene. It also drops options a fixture doesn't offer (the renderer's rule), so `unsupported()` is complete at once
  and a prepared state always renders cleanly.
- **A new player starts dark:** its first frame sets every usable fixture to 0.
- **`unsupported()` also lists a target naming no fixture** in the patch, under the target's name.
- **Every `go()` is a change.** A book without the playing scene holds the look until the next cue.
- **Q42 is decided: keep modes, per scene.** `Scene.keep` is `nothing` (default: what a scene doesn't set is the
  fixture's default), `layers` (layers it doesn't touch, and whole-fixture settings it doesn't set, keep what they
  show) or `everything` (every key it doesn't set keeps). So the player keeps the look shown, in attributes, and the
  look each scene went over. Q47 (new): a `keep` scene after a blackout keeps nothing.

Updated 20 Dec 2026 while planning Task 17 (`docs/plans/task-17-playback-in-the-app.md`):
- **Q45 is decided:** a stall plays the quiet cue's scene, through the cue map.
- **Entering DMX mode resends the current cue at once** (`AudioEngine.resend_cue()`, after `dmx_out.start()`). The
  note said `App` "resets sound mode on entering it". After a reset the next window sends the cue, but a stalled input
  has no windows, so DMX would stay dark rather than play the quiet scene.
- **Every way back to sending passes through leaving DMX mode** (the emergency stop asks for MIDI and back), so
  `player.blackout()` there also makes DMX resume dark after a stop.

Updated 20 Dec 2026 while planning Task 18 (`docs/plans/task-18-fades.md`):
- **A fade starts from the look on the laser** (`displayed`: the states of the last frame sent), not from `shown`,
  which stays the target that keep modes merge over.
- **A key on only one side of a fade switches at the start** (Q48, new): there's no default in attribute space.
- **A `go()` to the scene playing, with the same target, doesn't restart its fade.**
- **`set_rig` and `set_book` keep a running fade's timing,** so opening Settings mid-fade doesn't jump it.
- **Dark cuts both ways,** the first scene after entering DMX mode included (Task 17's plan said it would fade in).

Updated 20 Dec 2026 while planning Task 19 (`docs/plans/task-19-scenes-tab.md`):
- **Try covers every fixture with one span,** from the first usable channel to the last, unused channels between at
  0. The player never lights those either, so the override needs no dict form.
- **Picking what a `keep` scene sets is "capture, then trim":** Capture takes the Attributes tab's touched state for
  `*` or one fixture; Remove drops a key, a layer or a target from the scene.
- **Try shows a scene as its cue would** (over the look playing, Q49, new) and is a cut; the tab and the player share
  `render_look(rig, look)`.
- **Rename is "Save changes" with a new name,** as in the Patterns tab; there's no Rename button.
- **`App.save_scenes(book, change)`** saves, logs and calls `_fixtures_changed`; the tab never writes files.

Updated 20 Dec 2026 while planning Task 20 (`docs/plans/task-20-cue-grid.md`):
- **The cue grid gets its own tester tab, Cues** (Q43 refined): the Scenes tab is full at 660 px, and a tab that
  never overrides the output is where you watch the show while you map it.
- **Each cell saves at once,** through `App.save_scenes` (the grid is the file's `cues`, edited in place).
- **The player keeps the cue that started the scene** (`ScenePlayer.cue`), and `App` emits
  `scene_changed(cue_key, scene_name)` when that pair changes; `App` wraps the cue handler to do it.
- **Blackout is dark until the next cue** (Q50, new): a button in the Cues tab, `App.scene_blackout()`.
- **Key names are public** (`midi/key_map.KEY_NAMES`), so the grid labels its keys from the keyboard's own table.

Updated 28 Dec 2026 while building Task 20:
- **The keys are in three columns (16 rows), not four:** at the tester's width, four columns leave each dropdown
  about 100 px, too narrow for most scene names; three give about 150 px, as wide as the mode cells. The tab scrolls
  a little further.

## Scope
Named looks written in attributes, a map from cues to scenes, and playback through the frame source, so sound mode
and the keyboard drive the laser directly in DMX mode.
- **Several fixtures:** a scene state for `*` applies to every usable fixture, and a named fixture's state overrides
  it key by key.
- **The `blackout` event.**
- **Keep modes (Q42):** a scene is a whole look, or a change on top of the look shown (untouched layers, or every
  unset key).
- **Simple timed fades between scenes:** continuous and bipolar attributes interpolate; options, patterns, power and
  events switch at the start.

Out of scope:
- timelines (D6);
- sound-driven modulation inside a scene (D4);
- a scene *editor* beyond "capture what the Attributes tab shows";
- pattern fallbacks (D5);
- MIDI-mode behaviour (unchanged).

## Interfaces
```python
# src/pylzr/fixtures/scenes.py  (pure; same rules as patch.py: versioned, strict, atomic)
def cue_key(cue: Cue) -> str                     # 'L2H0' (ModeCue low 2 high 0), 'L2H0D' (dual), 'K17' (KeyCue)
def parse_cue_key(text: str) -> Cue              # canonical spelling only; ValueError
CUE_KEYS: tuple[str, ...]                        # all 79 in canonical order: modes (plain, dual), then keys

@dataclass(frozen=True)
class Scene:
    name:   str                                  # 1–MAX_NAME chars, unique ignoring case
    states: Mapping[str, Mapping[AttrKey, Any]]  # target ('*' or fixture name) → {AttrKey('size'): 0.5, …}
    fade:   float = 0.0                          # seconds, 0–MAX_FADE (60); 0 = cut
    keep:   str = 'nothing'                      # KEEP: 'nothing' | 'layers' | 'everything' (Q42); written only if not 'nothing'
    def state_for(self, fixture: str) -> dict[AttrKey, Any]     # '*' with the fixture's own entries over it

@dataclass(frozen=True)
class SceneBook:                                 # scenes.json
    scenes:  tuple[Scene, ...]
    cues:    Mapping[str, str]                   # cue key → scene name, in CUE_KEYS order
    def scene(self, name: str) -> Scene | None
    def for_cue(self, cue: Cue) -> Scene | None  # a dual cue with no scene falls back to its plain cue's (Q41)
    def with_scene(self, scene, replacing=None) -> 'SceneBook'; def without(self, name); def with_cue(self, cue, name)

def load_scenes(data) -> SceneBook; read_scenes(path); write_scenes(path, book)
STARTER: SceneBook                               # 'Blackout' ({'*': {blackout: True}}) on L0H0 and K46 (Q46)

# src/pylzr/fixtures/library.py
class FixtureLibrary:
    scenes: SceneBook                            # your scenes.json; missing or unreadable → STARTER (unreadable: a problem)
    def save_scenes(self, book: SceneBook) -> None

# src/pylzr/show/player.py  (Qt-free; drives the frame source)
Look = Mapping[str, State | None]                # fixture → the state it shows; None: dark (nothing to keep)
@dataclass(frozen=True)
class Prepared:                                  # a scene made ready for one rig
    states:      Look                            # usable fixture → state to render; None: dark
    unsupported: Mapping[str, tuple[AttrKey, ...]]   # fixture (or a target naming none) → the scene's keys skipped
    notes:       tuple[tuple[int, str], ...]     # (logging level, message)
def prepare_scene(rig: Rig, scene: Scene | None, shown: Look | None = None) -> Prepared
                                                 # pure; merged over `shown` as scene.keep says; None: every fixture dark
def blend(renderer: Renderer, start: State | None, target: State | None, p: float) -> State | None
                                                 # pure; p of the way in attribute space (numbers move, the rest switches)
def render_look(rig: Rig, look: Look) -> dict[int, int]
                                                 # {channel: value}; a None state is the fixture's footprint at 0.
                                                 # What the player sends, and what the Scenes tab's Try sends

class ScenePlayer:
    def __init__(self, rig: Rig, book: SceneBook)
    def set_rig(self, rig: Rig) -> None;  def set_book(self, book: SceneBook) -> None
    def go(self, scene: Scene) -> None           # starts at the next frame(t): a cut, or a fade from `displayed`
    def blackout(self) -> None                   # dark at the next frame, scene and fade forgotten
    def on_cue(self, cue: Cue) -> None           # book.for_cue → go(); unknown → hold (logged at DEBUG once per key)
    def frame(self, t: FrameTime) -> Mapping[int, int] | None   # the FrameSource: every tick of a fade; else None
                                                                # while unchanged
    @property
    def current(self) -> Scene | None; def unsupported(self) -> Mapping[str, tuple[AttrKey, ...]]   # per fixture, for the UI
    @property
    def shown(self) -> Look                      # the target look, in attributes (keep modes merge over it)
    @property
    def displayed(self) -> Look                  # the look on the laser: the states of the last frame sent
    @property
    def fading(self) -> bool
    @property
    def cue(self) -> str | None                  # the key of the cue that started the scene playing ('L2H0D' for a
                                                 # dual cue playing its plain cue's scene); None when dark, or after
                                                 # a go() that wasn't a cue
    @property
    def rig(self) -> Rig; def book(self) -> SceneBook

# src/pylzr/app.py
class App(QObject):
    player: ScenePlayer; rig: Rig                # one rig per fixtures refresh, shared with the Fixtures list and tester
    scene_changed = pyqtSignal(str, str)         # (cue key, scene name), '' for none; only when the pair changes
    def playing(self) -> tuple[str, str]         # that pair now, for a view opened later
    def save_scenes(self, book: SceneBook, change: str) -> str | None   # writes scenes.json; the reason if it can't
    def scene_blackout(self) -> None             # DMX mode only: player.blackout(), dark until the next cue (Q50)
```

The file's JSON form (written by `to_json`, read by `load_scenes`):
```json
{"version": 1,
 "scenes": [{"name": "Red tunnel", "fade": 0.5,
             "states": {"*": {"power": "on", "pattern": {"category": "tunnel", "scales": {"energy": 0.8}}},
                        "Laser R": {"color": "blue"}}},
            {"name": "Blue accent", "keep": "layers",
             "states": {"*": {"pattern@b": {"category": "line"}, "color@b": "blue"}}}],
 "cues": {"L2H0": "Red tunnel", "K20": "Blue accent"}}
```
A pattern request is `{"category": …, "scales": {…}}` or `{"entry": …}`.

What the file checks and what the player checks:
- **The file:** core values by kind (`size` 2 is refused); `x_` extras only by form (an option name, a number, `true`
  or a pattern request).
- **The player** (`prepare_scene`, when the player prepares a scene for a rig), per fixture:
  - drops keys the fixture doesn't support;
  - drops options it doesn't offer (except `off`/`none`), as the renderer would;
  - drops extras whose value doesn't fit that fixture's attribute;
  - lists all three in `unsupported()`, and a target naming no fixture in the patch under its own name.

  So `frame()` never fails on content.

**`blackout: true`** in a fixture's state renders it as all its channels at 0, the same dark that `DMXOutput`'s
blackout sends.

**Ownership:**
- `App` creates the player, installs `player.frame` as the DMX frame source and `App._play_cue` as the DMX cue
  handler (`DMXOutput.set_frame_source`, `set_cue_handler`), and calls `set_rig`/`set_book` in `_fixtures_changed`.
  `_play_cue` is `player.on_cue`, then `scene_changed` if the cue or scene playing changed.
- On leaving DMX mode, `App` calls `player.blackout()`, and says Dark (`scene_changed('', '')`) if a scene was
  playing.
- On entering DMX mode, `App` calls `AudioEngine.resend_cue()` after `dmx_out.start()`: with sound mode on, the
  current cue's scene plays at once (an audio stall included).

**GUI:**
- A Scenes tab in the tester window (Q43). It captures the Attributes tab's state as a scene (for `*` or one
  fixture, replacing that target's state), trims it (Remove a key, a layer or a target), names it, sets its fade
  and keep, saves (a new name renames), deletes (asks first) and tries scenes. It emits `book_edited(SceneBook,
  str)`; `App.save_scenes` writes `scenes.json`.
- Try: the scene over the look playing (Q49), rendered with `render_look`, sent as one override span; off, the tab
  clears the override so the show plays.
- A Cues tab in the tester window (Q43): 4×4 mode cells with a Dual toggle, and the 48 keys, each a dropdown saved
  at once. A dual cell with none shows its plain cell's scene greyed (Q41); keep scenes and the quiet cell (Q45) are
  marked; the playing cue's cell is highlighted live (`App.scene_changed`).
- A Blackout button in the Cues tab: dark until the next cue (Q50).
- The tester's override layer still wins over a playing scene (testing a fixture while a show runs).

## Threading / timing
`on_cue` and `frame` run on the GUI thread today (the cue from `_on_spectrum`, the frame from `_tick`).
- `go()` records the scene. The next `frame(t)` starts the change at `t`: the fade keeps its start look (`displayed`,
  the states of the last frame sent, so a cue mid-fade starts from where the fade is), `t0` and its length; the
  target is the prepared scene (`shown`).
- `to_state` is the scene merged as its `keep` says, over the look the player shows (`shown`: the target of a running
  fade, not its mid-fade values). Kept keys are equal on both sides, so they don't move.
- `frame(t)` renders each fixture once per tick while a fade runs (0.085 ms each, measured), then returns `None`
  until the next change.
- Interpolation is in attribute space (0..1 / −1..1), then rendered, so binding limits and safety hold at every
  intermediate frame.
- The deadline is the source budget from `frame-clock.md` (10 ms), which covers about 50 fixtures. A fade allocates
  nothing per frame beyond the render.

After D4 moves cues to the analysis thread, `on_cue` must become a queued call onto the thread that owns the player
(GUI, or the output thread): the player is single-threaded by design.

## Failure modes
| Failure | Safe state |
|---|---|
| Scene names a fixture not in the patch, or an attribute the fixture lacks | skipped and reported in `unsupported`, never an error (renderer's portability rule) |
| Scene has a wrong core value (e.g. size 2) | refused at load/save (`Scene.__post_init__`): the file is listed as a problem and the starter book is used |
| A binding extra whose value doesn't fit that fixture (e.g. `x_bright_scan: 'fast'`) | dropped when the player prepares the scene, reported in `unsupported`, logged once; the rest of the scene plays |
| Rendering still raises (a bug, not content) | a source failure: the look holds, and 3 in a row → emergency stop (`frame-clock.md`) |
| Cue with no scene | hold the current look; logged once per cue key |
| Fixture with a patch problem | not rendered (Rig skips it), shown in the Fixtures list as today; channels the player wrote for it before go to 0 once |
| `scenes.json` unreadable | starter book, problem listed, app runs; saving sets the bad file aside (library rule) |
| Leaving DMX mode / closing | blackout as today; `App` calls `player.blackout()`, so the base layer is dark on the next `start()` |
| Audio stall in DMX mode | sound mode's quiet cue → the quiet cue's scene (Q45); the starter book maps it to Blackout |

## Migration (each step leaves the app working)
1. `fixtures/scenes.py` with load/save and `cue_key`; `FixtureLibrary.scenes/save_scenes` (the `patch.json` pattern in
   `library.py`); the architecture test allows only `core.cues`/`core.clock` from outside `fixtures/`. PLAN Task 15.
   **Built** as in the interfaces above, plus:
   - `Scene.targets`, `SceneBook.names`, `STAR`, `MAX_FADE`, `SceneError` and `library.SCENES_FILE`;
   - `SPACE_KEY` (46) in `core/cues.py`, checked against `key_map`;
   - `docs/fixtures.md` §9.
2. `show/player.py` with cut-only `go()` and `frame()`; a golden test of a two-fixture scenario → exact frames.
   PLAN Task 16. **Built** as in the interfaces above (plan: `docs/plans/task-16-scene-player.md`), plus:
   - `Scene.keep` and `KEEP` in `fixtures/scenes.py`, written in `scenes.json` only when it isn't `nothing`;
   - `show/player.py`: `prepare_scene`, `Prepared`, `Look`, `BLACKOUT`, and `ScenePlayer` with `rig` and `book`
     properties; the package logs as `pylzr.show`;
   - `tests/golden/scenes_cut.json`: 18 steps, from two Gruolins to a Gruolin and an EL-400;
   - architecture tests: `show/` loads nothing heavy and imports only `fixtures/` and the pure core modules (`cues`,
     `clock`, `app_logger`); `fixtures/` can't import `show/`.
3. `App` installs the source and the cue handler; the keyboard and sound mode now light the laser in DMX mode with a
   hand-written `scenes.json`. Hardware check here. Q45 decided first (20 Dec 2026). PLAN Task 17. **Built** as
   planned in `docs/plans/task-17-playback-in-the-app.md`:
   - `App.player`, DMX's frame source and cue handler, given the rig and book in every `_fixtures_changed`;
   - `App.rig`, one per refresh, shared by the player, the Fixtures list and the tester (I10);
   - leaving DMX mode calls `player.blackout()`; entering it calls `AudioEngine.resend_cue()` after `start()`;
   - `DMXOutput.send` logs "DMX isn't sending" for a cue while stopped;
   - the README's DMX Output section has a Scenes part.
4. Fades (interpolate in attribute space; `fade` per scene). PLAN Task 18. **Built** as planned in
   `docs/plans/task-18-fades.md`:
   - `blend(renderer, start, target, p)`: numbers move, the rest switches at the start (Q48), start values that don't
     fit switch;
   - `ScenePlayer.displayed` (the look on the laser, where a fade starts) and `fading`;
   - `go()` starts no fade from dark or to dark, and doesn't restart the scene already fading;
   - `frame(t)` renders every tick of a fade, timed by `FrameTime.seconds`; `set_rig`/`set_book` keep its timing;
   - a new golden file `scenes_fade.json`.
5. GUI, in two tasks:
   - the Scenes tab (capture from `AttributeTester.state()`), PLAN Task 19. **Built** as planned in
     `docs/plans/task-19-scenes-tab.md`: `gui/scenes_tab.py` (list, form, capture then trim, save/delete, Try),
     `render_look` in `show/` (shared by Try and the player), `App.save_scenes`;
   - the cue grid and the Blackout button, PLAN Task 20. **Built** as planned in `docs/plans/task-20-cue-grid.md`:
     `gui/cues_tab.py` (the mode grid with Dual, the keys, the marks, Playing, Blackout), `ScenePlayer.cue`,
     `App.scene_changed` / `playing()` / `scene_blackout()`, `ScenesTab.show_playing`, `midi.KEY_NAMES`.
6. README section; v0.7.0. PLAN Task 21. **Built** as planned in `docs/plans/task-21-docs-v070.md`: the README's
   scene docs (written in Tasks 17–20) gained a "Your first show" list, a Features bullet, `show/` in Project
   Structure and fixed Usage lines; version 0.7.0; this note's Interfaces brought in line with the code; ROADMAP and
   AUDIT; a test that `docs/fixtures.md`'s keyboard slot table is the keyboard's.

As built (Tasks 15–21): D3 was built in the six steps above, each its own commit after its own plan, the suite green
after each (1658 tests at the start, 1914 at the end). Where the end state differs from this note as first written,
the "Updated …" lists at the top say so. The main ones:
- keep modes (Q42), so a scene is a whole look or a change on top of the look playing;
- fades start from the look on the laser (`displayed`), and dark cuts both ways;
- a dual cue with no scene plays its plain cue's (Q41), and the grid shows that greyed;
- the cue grid has a tab of its own, Cues (Q43 refined), with the keys in three columns;
- Blackout is a button, dark until the next cue (Q50);
- entering DMX mode resends the current cue rather than resetting sound mode.

Still built as assumptions, for you to decide: Q41, Q43, Q44, Q46, Q47, Q48, Q49, Q50 (the table below).

## Tests
CI:
- the scene file's round trip and every validation error; `for_cue` keys, including the dual fallback;
- player golden frames for cut and fade (injected `FrameTime`s, exact bytes at t = 0, mid, end);
- `*` + override merge; unsupported reporting, including a bad extra; a cue with no scene holds; a removed fixture's
  channels go to 0;
- window tests: a `ModeCue` in DMX mode changes the frame, and in MIDI mode changes nothing.

Hardware: two Gruolins, a cue grid of four scenes, fades look right, the tester still overrides, Blackout from the
Cues tab, and SPACE (the starter book's Blackout scene).

## Dependencies
Cue abstraction (cue keys), app object (ownership), frame clock (source + time). The safety phase's stop handles
source failures.

## Open questions (assumptions until you decide)
| Q | Question | Built as | Alternative | Affects |
|---|---|---|---|---|
| Q40 (was Q1) | Fades in D3, or cut-only first and fades with D4? (Fades are where the frame clock earns its keep.) | In D3, as their own task after cut playback works | fades with D4 (drop Task 18) | Task 18 |
| Q41 (was Q2) | Cue grid scope: only the 16 mode cells + dual, or also the 48 keyboard keys? (Cue Q29.) | All 79 cues can have scenes. A dual cue with no scene of its own plays its plain cue's, so 16 cells cover sound mode | only mode cues; or dual always separate | Tasks 15, 20 |
| Q42 (was Q3) | Per-layer scenes: is a scene always both layers, or can it leave a layer untouched (today "unset" means the fixture's default, and for `pattern` it means dark)? | **Decided 17 Dec 2026: both, per scene.** `keep`: `nothing` (default; unset is the fixture's default), `layers` (layers the scene doesn't touch and whole-fixture settings it doesn't set keep what they show), `everything` (every unset key keeps). Merged over the look shown when the scene starts | — | Tasks 16, 18, 19, 20 |
| Q43 (was Q4) | Where scenes are edited: a tab in the tester window (reuses the Attributes grid) or a new window? And the cue grid: Settings → DMX or the tester? | Two tabs in the tester window: Scenes, and Cues for the grid (Task 20: the Scenes tab is full) | a new window; the grid in Settings → DMX, or under the Scenes form | Tasks 19, 20 |
| Q44 (was Q5) | Should a scene remember raw (untagged) patterns, or only tagged requests? Raw ties a scene to one laser. | Only requests (content speaks only attributes); capture asks you to tag a raw pattern first | raw values per scene | Tasks 15, 19 |
| Q45 (was Q6) | What does an audio stall do in DMX mode once scenes drive the laser: hold the current scene, play the quiet scene (the LOW 0 / HIGH 0 cue's scene, which D2.5 Task 6's quiet cue reaches through the cue→scene map unchanged), or black out? An unattended show with a dead microphone is the case it is for (`safety-phase.md` Q15). | **Decided 20 Dec 2026: the quiet cue's scene**, through the cue map, with no new code; with no quiet scene the look holds. With Q46's starter book that is a blackout | — | Task 17 |
| Q46 (new) | How is "dark" written in content, and what does a book you haven't saved hold? | `"blackout": true` in a state (the core event attribute), rendered as the fixture's channels at 0. The starter book is a "Blackout" scene on the quiet cue and SPACE, as SPACE is SoundSwitch's blackout look over MIDI | a reserved cue target instead of a scene; an empty starter book | Tasks 15, 16, 17 |
| Q47 (new) | After a blackout, does a `keep` scene keep the look from before it? | No: dark is the look shown, so a `keep` scene after a blackout goes over the fixtures' defaults (on the Gruolin: power off unless it sets power) | blackout as a mute: `keep` scenes build on the look before the blackout | Task 16 |
| Q48 (new) | What does a fade do with a key set on only one side (no default exists in attribute space)? | It switches at the start: a key only in the target is there at once, one only in the start goes to the fixture's default at once | bipolar keys fade to or from 0 (their centre or "none" in the core vocabulary) | Task 18 |
| Q49 (new) | What does the Scenes tab's Try show a `keep` scene over? | The look the player shows now (`App.player.shown`); over the defaults when nothing plays | always over the defaults (an accent that doesn't set power tries dark) | Task 19 |
| Q50 (new) | Blackout: where, and for how long? | A button in the tester's Cues tab, dark until the next cue (`player.blackout()`) | latched until released; a button in the main window | Task 20 |

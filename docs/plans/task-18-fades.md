# Task 18: fades (D3 step 4): implementation plan

Branch `hayden/scenes`, at `a92b202` (Task 17, playback in the app). Baseline: `pytest -q` gives **1816 passed**.

- Task text: `PLAN.md`, Task 18.
- Design: `docs/design/d3-scenes.md` (updated in this planning step, see section 9).
- Audit: none.

This task makes a scene's `fade` play. Today every scene cuts: `go()` prepares the target look and the next frame
shows it in full. With this task, a scene with `fade` > 0 glides from the look on the laser to its own over that many
seconds. The fade runs in attribute space and every frame is rendered, so binding limits and safety hold all the way:
- numbers (continuous and bipolar attributes, a binding's numeric extras) move in a straight line on
  `FrameTime.seconds`;
- everything else (options, patterns, power, events, extras that aren't numbers) switches at the start;
- dark cuts both ways: a fade never starts from or ends in `blackout: true`, or nothing playing.

It changes only `show/player.py`, its tests and the docs. `App` is unchanged: DMX already pulls a frame every tick.

The guards:
- `tests/golden/scenes_cut.json` unchanged (all its scenes cut), and every Task 16–17 test passes as is;
- `tests/golden/scenes_fade.json`, new, on purpose;
- a fade frame for two Gruolins stays far inside DMX's 10 ms source budget (a test through `DMXOutput`).

---

## 1. What's there today (checked in this planning step)

| What | Where | Today |
|---|---|---|
| `Scene.fade` | `fixtures/scenes.py` | Seconds, 0–60, checked; written only when not 0; `docs/fixtures.md` §9 says fades play "from a later step of v0.7.0" |
| The player | `show/player.py` | `go()` prepares the target (`prepare_scene`, over `_base`) and sets `_changed`; `frame(t)` renders the prepared states once and returns `None` after; `t` unused. `shown` is the target look (what keep modes merge over) |
| What a frame sends | `ScenePlayer.frame` | Every usable fixture's render (dark: its channels at 0), plus the channels of the last frame no longer used, at 0. `_written` and `_changed` only change after every render succeeded |
| Frame time | `core/clock.py` | `FrameTime(seconds, frame, dt)`: `seconds` since `start()`, never goes back while running, **restarts at 0 on every `start()`** (Q39) |
| The source budget | `dmx/dmx_output.py` | `SOURCE_BUDGET_MS = 10`; a slower pull emits `frame_overrun` (DMX "Late" in Settings → Performance) |
| Render cost | Task 16, measured | One frame for two Gruolins: 0.065 ms |
| Attribute kinds | `fixtures/attributes.py` | `Kind.CONTINUOUS` (0..1), `Kind.BIPOLAR` (−1..1), `OPTION`, `PATTERN`, `EVENT`. A binding's extras have a kind per fixture (`renderer.attributes[name].kind`); the Gruolin's `x_bright_scan`, `x_zoom_pulse_2` are continuous, `x_shift_x/y` bipolar |
| No default in attribute space | `fixtures/renderer.py` | An unset key renders the profile's DMX default; there's no attribute value that means "default" |
| App | `app.py` (Task 17) | Leaving DMX calls `player.blackout()`; entering DMX sends a frame (dark) and then resends the cue; `set_rig`/`set_book` on every fixtures refresh, so each time Settings opens |

What PLAN and the design note leave open or get wrong (fixed in the note, see section 9):
1. **"From the look being shown":** `shown` is the target of the scene playing (keep modes merge over it, Task 16).
   A fade needs the look actually on the laser, mid-fade included. The player keeps a second look,
   **`displayed`**: the attribute states of the last frame it sent. A new fade starts from it. It is at most one tick
   (25 ms) behind the exact interpolation at the cue's moment, which is what the laser shows anyway.
2. **A key set on only one side** (PLAN leaves it to this plan): it **switches at the start**. A key only in the
   target is there from the first frame; a key only in the look on the laser is dropped at the first frame (the
   fixture's default). There's no default in attribute space to fade to or from. ASSUMPTION(Q48), new; the
   alternative is to fade bipolar keys to or from 0 (every core bipolar attribute's centre or "none").
3. **Two cues for the same scene** (sound mode playing `L2H0`, then dual mode's `L2H0D` falling back to it) would
   restart its fade each time, so a slow fade might never arrive. **A `go()` to the scene playing, with the same
   target look, doesn't restart its fade.** The frame is still sent again (Task 16: every `go()` is a change).
4. **A refresh mid-fade** (`set_rig`, `set_book`): Task 17 calls both each time Settings opens. A cut there would make
   opening Settings jump a running fade to its end. They **keep the running fade's timing** and fade on to the
   re-prepared target; a fixture new to the patch has nothing to fade from, so it cuts.
5. **A clock restart mid-fade:** `seconds` restarts at 0 on every `start()`. Every way back to sending goes through
   `blackout()` (Task 17), which ends the fade, so it can't happen in the app. The player still guards it: a `t`
   before the fade's start restarts the fade at `t`.
6. **Task 17's note** "the first scene fades in from dark" contradicts PLAN's "dark cuts". Dark cuts (the Gruolin has
   no dimmer attribute; a fade from dark would switch everything at the start anyway). Fixed in the note.
7. **`blackout()` then `go()` before a frame:** the laser still shows the old look, but the scene should start from
   dark. `blackout()` sets `displayed` to dark too, so the scene cuts.

---

## 2. Changes by file

### 2.1 `src/pylzr/show/player.py`

New, module level:
```python
NUMBERS = (Kind.CONTINUOUS, Kind.BIPOLAR)


def blend(renderer: Renderer, start: State | None, target: State | None, p: float) -> State | None:
    """The state `p` (0..1) of the way from `start` to `target`, in
    attribute space. None (dark) on either side, or p >= 1: `target`.
    A key of `target` whose attribute is a number on this fixture, with a
    number in `start` that fits it, moves in a straight line; every other
    key of `target` has its target value from the start. Keys only in
    `start` are dropped. ASSUMPTION(Q48): a key on one side switches at the
    start (the alternative: bipolar keys fade to or from 0)."""
```
- "Fits it": `renderer.attributes.validate(key, value)` doesn't raise. A value from another fixture type (after a
  rig change), out of this attribute's range, switches rather than produce an out-of-range value on the way. Both
  ends in range and the ranges are intervals, so every value between is in range: `blend` never makes a value the
  renderer refuses.
- Numbers: `a + (b - a) * p`, as floats. `bool` is not a number here.
- The result keeps `target`'s key order.

```python
@dataclass
class _Fade:
    start:   Look            # the look on the laser when the fade began (displayed)
    seconds: float           # the scene's fade
    t0:      float | None    # FrameTime.seconds of its first frame; None until that frame
```

`ScenePlayer` gains:
- `_displayed: dict[str, State | None]`: the states of the last frame sent (`{}` at first: dark);
- `_fade: _Fade | None`;
- properties `displayed` (read-only, the look on the laser in attributes) and `fading` (bool).

Changed behaviour:
- **`go(scene)`:**
  - `same = scene == self._scene` (before re-preparing), then as today (`_base = shown`, prepare, `_changed`);
  - if `same` and the new target equals the old one: `_fade` stays as it is (a running fade isn't restarted);
  - otherwise `_fade = _Fade(dict(self._displayed), scene.fade, None)` if `scene.fade > 0`, else `None`.
- **`blackout()`:** also `_fade = None` and `_displayed = {}` (item 7).
- **`set_rig`, `set_book`:** unchanged; `_fade` stays, so a running fade goes on to the re-prepared target with its
  own start look, timing and length (item 4). A new value of the scene's `fade` applies from its next `go()`.
- **`frame(t)`:**
  - nothing changed and no fade: `None`;
  - a fade: `t0` set to `t.seconds` on its first frame, or again if `t.seconds < t0` (a restarted clock, item 5);
    `p = min(1, (t.seconds - t0) / seconds)`;
  - each fixture's state: `blend(renderer, fade.start.get(name), target, p)`, or `target` without a fade;
  - rendered as today (dark fixtures at 0, stale channels at 0);
  - only after every render succeeded: `_written`, `_displayed` (the blended states), `_changed = False`, and
    `_fade = None` if `p >= 1`. A render that raises leaves them all, and the next frame tries again (Task 16's rule;
    the fade's clock goes on, so a fade isn't lengthened by a failure).
  - While a fade runs every frame is returned (never `None`), the last one with `p` = 1 (the target, exactly).
- The class docstring: "Cuts only" → a scene with `fade` > 0 fades (the rules above, in two lines).

`__all__` in `show/__init__.py` gains `blend`.

### 2.2 `tests/player_rigs.py`

- `runs(frame, rig)` moves here from `test_player_golden.py` (both golden tests use it; `scenes_cut.json` unchanged).
- Fading scenes, on top of `BOOK` (new names, so Task 16's tests and golden are untouched):
  - `GLIDE` (fade 1.0): `*` power on, pattern `LINE`, color green, size 0.2, scan_speed 0.8, pos_x −0.5,
    `x_bright_scan` 0.6;
  - `RED_SCAN` (cut): `RED`'s `*` plus scan_speed 0.2, pos_x 0.5, `x_bright_scan` 0.2 (so every number of `GLIDE`
    has a start value);
  - `FLASH` (keep `everything`, fade 0.5): `*` color white, size 1.0;
  - `FADE_BOOK = BOOK` with those three, on `K30`, `K31`, `K32`.

### 2.3 `docs/fixtures.md` §9

- The `fade` row: "Seconds to fade from the look on the laser to this one, 0–60. Left out: 0, a cut".
- A short subsection **Fades**, after "What a scene doesn't set":
  - numbers glide in a straight line; options, patterns, power and the rest switch at the start, so a fade to a scene
    with another pattern changes the pattern at once and then glides its size and position;
  - an attribute set on only one side switches at the start too;
  - dark cuts: a `blackout` scene is dark at once, and a scene after it (or after entering DMX mode) shows at once;
  - a cue during a fade starts the new scene's fade from where the laser is; a cue for the scene already fading to
    doesn't restart it;
  - a `keep` scene keeps the target of the fade it arrives in, and fades the kept attributes on from where they are.

### 2.4 `README.md`, DMX Output → Scenes

One bullet: "A scene's `fade` (seconds) glides its numbers (size, position, speeds) from the look on the laser;
patterns, colours and power switch at the start. See docs/fixtures.md §9."

---

## 3. New and changed names

| Name | Kind |
|---|---|
| `pylzr.show.blend`, `pylzr.show.player.NUMBERS` | new |
| `ScenePlayer.displayed`, `ScenePlayer.fading` | new |
| `tests/player_rigs.py`: `runs` (moved), `GLIDE`, `RED_SCAN`, `FLASH`, `FADE_BOOK` | new |

---

## 4. Edge cases

- **`fade` 0:** a cut, exactly as today (`scenes_cut.json` pins it).
- **A fade whose numbers don't change** (only options differ): it still runs, sending the same values each tick
  until it ends. Cheap, and not worth a special case.
- **Power:** an option, so it switches at the start. A fade to a scene with power off is dark at once.
- **Pattern requests with scales:** switch at the start (a pattern is a choice, not a number).
- **A fixture new to the patch mid-fade:** nothing to fade from: cuts. A removed one: its channels go to 0 once.
- **A fixture that changed type mid-fade:** its start values that don't fit the new type switch (`blend`'s validate).
- **A key whose kind differs between start and target fixture types:** only the target's kind counts.
- **A cue for a scene with no state for a fixture** (keep `nothing`): that fixture's target is `{}`, so every key is
  only in the start: dropped at the first frame (its defaults). With keep `layers`/`everything` its keys are kept and
  stay put.
- **A cue every tick during a fade** (e.g. a key held with auto-repeat): the same scene doesn't restart; different
  scenes restart from the look on the laser each time.
- **The fade's first frame** comes at the first tick after `go()` (≤ 25 ms), and its last at `t0 + fade` or the
  first tick after.
- **A render failure mid-fade:** that frame isn't sent; the next tries again at its own `t`, so the fade keeps its
  length. Three in a row stop DMX (Task 14).
- **DMX paused** (MIDI mode): no frames, no cues. Leaving DMX blacks out, which ends the fade.

---

## 5. Order of work (the suite green after each step)

1. `blend` and its tests (6.1 #1–6).
2. `_displayed`, `_fade`, `displayed`, `fading`; `go`, `blackout`, `frame` (6.1 #7–19).
3. `set_rig`/`set_book` mid-fade (6.1 #20–22).
4. `runs` moved; the fading scenes; the golden scenario, generated and checked by hand (6.3, 7.3).
5. The two DMX tests (6.2).
6. `docs/fixtures.md` §9, README.

---

## 6. Tests (+27: 1816 → 1843)

New file `tests/test_player_fades.py`. `T(s)` is `FrameTime(s, round(s * 40), 0.025)`; `at(player, s)` takes a frame at
`s` seconds; `dmx(states)` renders on `TWO`.

### 6.1 Pure (24)

**`blend`**

| # | Test | Checks |
|---|---|---|
| 1 | `test_numbers_move_in_a_straight_line` (3 ids: p 0, 0.25, 1) | size 0.6 → 0.2, pos_x@b −0.2 → 0.6: exact values at p |
| 2 | `test_everything_else_switches_at_the_start` | color, pattern, power, `x_move_style` at p 0: the target's |
| 3 | `test_numeric_extras_move` | `x_bright_scan` (continuous) and `x_shift_x` (bipolar) on the Gruolin |
| 4 | `test_a_key_on_one_side_switches_at_the_start` | only in start: gone at p 0; only in target: there at p 0. ASSUMPTION(Q48) |
| 5 | `test_a_start_value_that_doesnt_fit_switches` | start size −0.5 (not a continuous value), target 0.5: p 0.5 gives 0.5, not 0.0 |
| 6 | `test_dark_on_either_side_is_the_target` | `blend(…, None, target, 0)` is target; `blend(…, start, None, 0.5)` is None |

**Fades in the player**

| # | Test | Checks |
|---|---|---|
| 7 | `test_a_fade_starts_at_the_next_frame_and_ends_on_time` | `RED_SCAN` (cut), `go(GLIDE)` (1 s): frames at 10.0, 10.5, 11.0 are `dmx` of `blend` at 0, 0.5, 1; the frame at 11.025 is None; `fading` True then False |
| 8 | `test_every_frame_of_a_fade_is_sent` | 41 ticks from 10.0 to 11.0: none None; then None |
| 9 | `test_dt_jitter_doesnt_change_a_fades_length` | ticks at irregular times (10.0, 10.04, 10.31, 10.62, 10.999, 11.0003): the values depend only on `seconds`; the fade ends at the first tick ≥ 11.0 |
| 10 | `test_displayed_is_the_look_on_the_laser` | mid-fade: `displayed['Laser L'][size]` is 0.4; `shown` is still `GLIDE`'s target |
| 11 | `test_a_cue_mid_fade_fades_from_the_look_on_the_laser` | `GLIDE` at 10.0, frame at 10.5, `go(RED_SCAN)` → a cut to it; again with a fading scene (its first frame at 10.5): it starts from the 10.5 look |
| 12 | `test_a_keep_scene_mid_fade_keeps_the_target_and_fades_from_the_laser` | `GLIDE` at 10.0, frame at 10.5, `go(FLASH)` (keep everything, 0.5 s), its first frame at 10.5: at 10.75 size halfway from 0.4 to 1.0, scan_speed halfway from 0.5 to 0.8 (kept from `GLIDE`'s target); at 11.0 `FLASH` over `GLIDE` exactly |
| 13 | `test_the_scene_playing_doesnt_restart_its_fade` | `go(GLIDE)` at 10.0, `go(GLIDE)` again at 10.5: the fade still ends at 11.0 |
| 14 | `test_the_first_scene_cuts` | a new player (dark), `go(GLIDE)`: the first frame is `GLIDE`'s target |
| 15 | `test_a_scene_after_a_blackout_cuts` | `RED_SCAN`, `blackout()`, `go(GLIDE)` with no frame between: `GLIDE`'s target at once |
| 16 | `test_a_blackout_mid_fade_is_dark_at_once` | mid-fade `blackout()`: the next frame is all 0, `fading` False, then None |
| 17 | `test_a_fade_to_a_blackout_scene_cuts` | a `blackout` scene with fade 2.0: dark at its first frame, then None |
| 18 | `test_a_clock_restart_mid_fade_starts_it_again` | `GLIDE` at 10.0, frame at 10.5, then a frame at 0.1: `p` 0 from the 10.5 look, ends at 1.1 |
| 19 | `test_a_failing_render_mid_fade_keeps_its_length` | render raises at 10.5: no frame; the next at 10.525 is `blend` at 0.525; `displayed` unchanged by the failure |
| 20 | `test_a_new_rig_mid_fade_keeps_its_timing` | mid-fade, Laser R moved to 101 and Laser N added at 201: Laser R fades on and ends at 11.0; Laser N is `GLIDE`'s target at once; 37–72 at 0 once |
| 21 | `test_a_new_book_mid_fade_fades_on_to_the_edited_scene` | mid-fade, `GLIDE` edited (size 0.0, fade 3.0): fades from the start look to the new target, still ending at 11.0 |
| 22 | `test_a_new_type_mid_fade_switches_what_doesnt_fit` | mid-fade to `MIXED` (Laser R an EL-400): renders cleanly every frame (`Render.unsupported == ()`), ends at 11.0 |

(#1 has 3 ids: 22 rows → 24 tests. Corrected at build: this said 21 rows → 23.)

### 6.2 With `DMXOutput` (2, `qapp`)

| # | Test | Checks |
|---|---|---|
| 23 | `test_a_fade_through_dmx_output` | `FrameClock(now=FakeClock())`, the clock moved 25 ms before each `_tick()`: after `send(KeyCue(30))` the size channel steps down every packet and is `GLIDE`'s at the end; then packets repeat |
| 24 | `test_a_fade_stays_inside_the_source_budget` | the real clock: two Gruolins, 80 ticks through a 60 s fade: `frame_overrun` never emitted (each pull < 10 ms; measured 0.065 ms a frame) |

### 6.3 Golden (1): `tests/golden/scenes_fade.json` (new, on purpose)

`test_fade_sequence_matches_golden`, in `test_player_fades.py`, on `TWO` with `FADE_BOOK`, as `scenes_cut.json` is
written (runs split where a fixture starts; `PYLZR_UPDATE_GOLDEN=1`). Each step also records `"t"`.

| Step | t | Do | Frame |
|---|---|---|---|
| 1 | 0.0 | a new player | dark |
| 2 | 0.025 | cue `K31` (`RED_SCAN`, cut) | `RED_SCAN` |
| 3 | 0.05 | cue `K30` (`GLIDE`, 1 s) | p 0: pattern, colour switched; numbers at `RED_SCAN`'s |
| 4 | 0.55 | tick | p 0.5 |
| 5 | 1.05 | tick | p 1: `GLIDE` |
| 6 | 1.075 | tick | null |
| 7 | 1.1 | cue `K31` | `RED_SCAN` (cut) |
| 8 | 1.125 | cue `K30` | p 0 |
| 9 | 1.625 | tick | p 0.5 |
| 10 | 1.65 | cue `K32` (`FLASH`, keep everything, 0.5 s) | from step 9's look: colour white at once |
| 11 | 1.9 | tick | halfway |
| 12 | 2.15 | tick | `FLASH` over `GLIDE` |
| 13 | 2.175 | tick | null |
| 14 | 2.2 | cue `K46` (Blackout) | dark |

### 6.4 The count, and what must pass unchanged

6.1: 22 rows, #1 with 3 ids: 24. 6.2: 2. 6.3: 1. **27**; 1816 + 27 = **1843**. (Corrected at build: the plan
miscounted 6.1 as 21 rows, so it said 26 and 1842.)

Unchanged: all of `test_player.py` (every `BOOK` scene cuts; `test_every_go_is_a_change` still gets two equal
frames), `test_player_golden.py` and `scenes_cut.json` (only `runs` moves to `player_rigs.py`), the app, window and
safety tests.

---

## 7. Verification

1. **Targeted:** `python -m pytest tests/test_player_fades.py tests/test_player.py tests/test_player_golden.py
   tests/test_app.py tests/test_main_window_dmx.py tests/test_docs.py -q`.
2. **Full suite three runs in a row:** **1843 passed** each time, `PYTHONDONTWRITEBYTECODE=1`. `ruff check .` clean.
   `tests/golden/`: only `scenes_fade.json` new.
3. **The new golden file, checked by hand:**
   - step 3's pattern and colour channels equal step 5's, and its size and scan channels equal step 2's;
   - step 4's size channel is halfway between steps 2 and 5 (to within one DMX step);
   - Laser R's `pos_x@b` channel (from `RED`'s −0.2, only in the start) is at 128 from step 3 on (Q48);
   - step 10's colour is white and its size channel is step 9's;
   - step 12 equals `FLASH` over `GLIDE` rendered directly; step 14 is all 0.
4. **Speed (measured, not a test):** a fade frame for two Gruolins, 1000 times; expected about 0.08 ms (render plus
   `blend`). Recorded in `HANDOFF.md`.
5. **Regression table** (`scratchpad/regress18.py`, as before):

| Break | Must fail |
|---|---|
| numbers switch at the start (no interpolation) | #1, #3, #7; golden |
| options switch at the end (p = 1) instead of the start | #2, #7; golden |
| keys only in the start kept | #4; golden |
| no validate in `blend` | #5, #22 |
| a fade starts from `shown` (the target) instead of `displayed` | #11, #12; golden |
| the scene playing restarts its fade | #13 |
| `blackout()` doesn't reset `displayed` | #15 |
| `blackout()` doesn't end the fade | #16 |
| `t0` from `go()` time instead of the first frame / no restart guard | #18 |
| `_displayed` updated before the renders succeed | #19 |
| `set_rig` ends the fade (a cut) | #20 |
| `set_book` restarts the fade | #21 |
| `frame()` returns None mid-fade when nothing else changed | #8; golden |
| `p` from frame counts (`t.frame`) instead of `seconds` | #9 |

6. **Hardware check (you, with Task 17's):** a scene with `"fade": 2` after a lit one: size and position glide,
   pattern and colour switch at the start; a cue mid-fade continues from where the laser is; Settings opened mid-fade
   doesn't jump it.

---

## 8. Docs (with the build)

- `docs/fixtures.md` §9 (2.3); README (2.4).
- `docs/design/d3-scenes.md`: migration step 4 marked built.
- `PLAN.md` Task 18 DONE with the count; `HANDOFF.md`.

---

## 9. Decisions and open questions

| Q | Question | Built as here | Alternative |
|---|---|---|---|
| Q40 | Fades in D3? | Yes, this task (ASSUMPTION(Q40) as before) | fades with D4 |
| Q48 (new) | What does a fade do with a key set on only one side? | ASSUMPTION(Q48): it switches at the start (a key only in the target is there at once; one only in the start goes to the default at once) | bipolar keys fade to or from 0 (their centre or "none" in the core vocabulary) |

Other decisions (design-note fixes, said in the commit), from section 1:
- **A fade starts from `displayed`,** the look of the last frame sent (≤ 25 ms behind), not from `shown`, the target
  that keep modes merge over (item 1).
- **A `go()` to the scene playing, with the same target, doesn't restart its fade** (item 3).
- **`set_rig` and `set_book` keep a running fade's timing** and fade on to the re-prepared target (item 4).
- **Dark cuts both ways,** also for the first scene after entering DMX mode (item 6; corrects Task 17's note).
- **`blackout()` resets `displayed` to dark** (item 7).
- **A clock restart mid-fade restarts the fade** at the new `t` (item 5; can't happen in the app today).

For the later tasks:
- **Task 19 (the Scenes tab):** the fade field is seconds, 0–60; "try" plays the fade. `displayed` is what a
  "capture what the laser shows" would take, if wanted.
- **Task 20 (the cue grid):** the cell playing can show `fading`.

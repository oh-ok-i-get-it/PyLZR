# Task 12: cues instead of MIDI note numbers (D3 prep 1, audit I2): implementation plan

Branch `hayden/scenes-prep-refactors`, from `main` at `f5f4232` (v0.6.0). Baseline: `pytest -q` collects **1535**
tests.

- Task text: `PLAN.md`, Task 12.
- Design: `docs/design/cue-abstraction.md` (updated in this planning step, see section 9).
- Audit: `docs/AUDIT.md` I2.

This is a refactor with no behaviour change. Sound mode and the keyboard stop producing MIDI note numbers and produce a
`Cue` instead. The MIDI output turns cues into the same notes as today. D3's scenes will then key on cues rather than
reverse-map note numbers.

The guard is the golden pipeline test (`tests/test_pipeline_golden.py`): the same Note ONs in the same order. The other
guard is every SPACE test from Tasks 3 and 6 (`tests/test_safety.py`, `tests/test_midi_output.py`).

There is one intended visible change: two console lines lose the note number (Q31, decided 15 Dec 2026).
- `SoundMode: LOW=2 HIGH=0 | DualMode=2 | MIDI=82` becomes `SoundMode: LOW=2 HIGH=0 | DualMode=2`.
- `Key: q → MIDI 73` becomes `Key: q`.
- The note is still logged, at DEBUG, by the MIDI output that sends it: `MIDI: KeyCue(index=13, name='q') → note 73`.
  In DMX mode the old lines named a MIDI note that was never sent.

---

## 1. What's there today (checked in this planning step)

| What | Where | Today |
|---|---|---|
| Sound mode's note table | `analysis/sound_mode.py:25-31` | `SoundMode.MODE_MAP[low][high]` → base note; `[0][0]` is `MIDI_SPACE_NOTE` (106) |
| Sound mode's cue | `sound_mode.py:58-74` | `update_mode()` adds `DM_SEMITONE_OFFSET` (15) unless dual mode is off or the base is SPACE. It sets `dm_mode_label` 1 or 2. It calls `press_note(note, skip_if_last=note == MIDI_SPACE_NOTE)` (Task 6, ASSUMPTION(Q21)), then logs `SoundMode: LOW=… HIGH=… \| DualMode=… \| MIDI=…` (tone MODE) |
| Keyboard table | `midi/key_map.py:10-35` | `_KEYS`: 48 `(Qt key, name)` pairs in note order. `_KEY_TO_NOTE`: `{qt key: (60 + index, name)}`. `BLACKOUT_NOTE = _KEY_TO_NOTE[Key_Space][0]` (106) |
| Keyboard cue | `key_map.py:48-55` | `handle_key`: unless blocked (sound mode on), logs `Key: q → MIDI 73` (tone KEY), then `press_note(note)`. It never asks to skip |
| Protocol | `core/protocols.py:4-8` | `NoteOutput.press_note(note, *, skip_if_last=False)` |
| Switch | `core/output_switch.py:39-40` | `press_note` forwards to the active output, with `skip_if_last` |
| MIDI output | `midi/midi_output.py:123-147` | `press_note`: Note ON now, under the send lock, skipped if `skip_if_last` and `note == last_note`. Note OFF 50 ms later on a `QTimer`. `panic(note)` (`:149-189`) also skips a repeat |
| DMX output | `dmx/dmx_output.py:296-298` | `press_note` logs `DMX: cue <note> (no scenes yet — nothing to show)` at DEBUG and ignores `skip_if_last` |
| Engine | `engine.py:13, 54, 63` | `output: NoteOutput`, passed to `SoundMode` |
| Window | `gui/main_window.py:14, 85, 95, 437` | Imports `BLACKOUT_NOTE` from `..midi`, builds `OutputSwitch({'MIDI': …, 'DMX': …})`, passes it to the engine and the `KeyboardMapper`. `_midi_emergency_stop` calls `midi_out.panic(BLACKOUT_NOTE …)` |
| Test doubles with `press_note` | `test_sound_mode.py:20-27`, `test_key_map.py:23-28`, `test_output_switch.py:6-13`, `test_engine.py:16-23` | Record notes (and `skip_if_last`) |
| Tests calling `press_note` on real outputs | `test_midi_output.py` (14 calls), `test_dmx_output.py:95, 126-130` | |
| Log text in tests | `test_logging.py:49-58` | Only uses `'Key: q → MIDI 73'` as a sample string for the cp1252 test. No test asserts the sound-mode or key line |

What the design note (written 13 Nov) misses:

1. **`skip_if_last` (Task 6, 24 Nov).** The note's `CueOutput.send(cue)` has no place for it. Sound mode asks to skip
   exactly when its note is 106. That happens only for `(low, high) == (0, 0)`, the quiet cue: dual mode never offsets
   it, and the other mode notes are 60–89. The keyboard never asks. So the rule can be stated in cue terms and moved
   into the MIDI output: **the quiet `ModeCue` is not sent when SPACE is already the last note; a `KeyCue` always is.**
   It is the same Note ONs in every case. No skip keyword crosses the protocol, and DMX no longer has to accept and
   ignore one.
2. **`press_note` on `MIDIOutput`.** The note says to delete it. But it's the note-level primitive that `send()`,
   the Q21 tests and the panic tests share (14 test calls), and sending a note is a MIDI concern. It stays on
   `MIDIOutput`, out of the protocol. It leaves the switch, DMX and the protocol.
3. **`BLACKOUT_NOTE`** is derived from the key table. Once the note arithmetic leaves `key_map`, it moves to
   `midi_output` as `MIDI_SPACE_NOTE`. A test pins that it equals both the SPACE key's note and the quiet cue's.

---

## 2. Changes by file

### 2.1 `src/pylzr/core/cues.py` (new, about 60 lines, stdlib only)

```python
"""What a cue is: the one place that defines it (docs/design/cue-abstraction.md).

Sound mode emits ModeCues, the keyboard KeyCues. Outputs decide what a cue
means: the MIDI output plays a note (midi_output.note_for), the DMX output
hands it to the scene player once there is one (D3). Pure: no Qt, so the
fixtures package (D3's scenes.json) can use it too."""

from dataclasses import dataclass, field

MODES = 4          # each band's mode is 0 (quiet) … 3
KEY_COUNT = 48     # keyboard cue slots: midi/key_map._KEYS


def _index(value, size: int, what: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < size:
        raise ValueError(f'{what} must be a whole number 0–{size - 1}, not {value!r}')


@dataclass(frozen=True)
class ModeCue:
    """Sound mode's cue: the low and high band modes, and whether dual mode
    was on for it. The quiet cue (0, 0) has no dual variant."""
    low:  int
    high: int
    dual: bool = False

    def __post_init__(self):
        _index(self.low, MODES, 'low mode')
        _index(self.high, MODES, 'high mode')
        if self.dual and self.quiet:
            raise ValueError('the quiet cue (low 0, high 0) has no dual-mode variant')

    @property
    def quiet(self) -> bool:
        """LOW 0 / HIGH 0: no music (SoundSwitch's SPACE look)."""
        return (self.low, self.high) == (0, 0)


@dataclass(frozen=True)
class KeyCue:
    """The keyboard's cue: the key's slot (0–47, its place in key_map._KEYS).
    `name` is for logs only. ASSUMPTION(Q29): two key cues with the same
    index are the same cue."""
    index: int
    name:  str = field(default='', compare=False)

    def __post_init__(self):
        _index(self.index, KEY_COUNT, 'key index')


Cue = ModeCue | KeyCue
```

- ASSUMPTION(Q30): `ModeCue` carries no averages (section 9).
- The defaults are a constant and a `field(…)`, which `tests/test_portability.py` allows.

### 2.2 `src/pylzr/core/protocols.py`

```python
from typing import Protocol

from .cues import Cue


class CueOutput(Protocol):
    """Anything cues can go to: MIDIOutput (plays a note), DMXOutput (D3's
    scene player), OutputSwitch (one of them)."""

    def send(self, cue: Cue) -> None: ...
```

`NoteOutput` stays next to it during step 3 only (section 5) and is removed in step 5.

### 2.3 `src/pylzr/core/output_switch.py`

- `from .protocols import CueOutput`. `Mapping[str, CueOutput]`; `current -> CueOutput`.
- The docstring says "A CueOutput that forwards every cue …"; `select()` says "Send cues to …".
- `press_note` → `send(self, cue: Cue)`: `self.current.send(cue)`.

### 2.4 `src/pylzr/midi/midi_output.py`

New module-level names after `_PANIC_LOCK_TIMEOUT_S`:

```python
# Cue → note (design: cue-abstraction.md). Sound mode's 4×4 matrix:
# (low, high) → base note; dual mode adds DM_SEMITONE_OFFSET, except to the quiet cue
MODE_NOTES: Mapping[tuple[int, int], int] = MappingProxyType({
    (0, 0): MIDI_SPACE_NOTE, (0, 1): 60, (0, 2): 61, (0, 3): 62,
    (1, 0): 63,              (1, 1): 64, (1, 2): 65, (1, 3): 66,
    (2, 0): 67,              (2, 1): 68, (2, 2): 69, (2, 3): 70,
    (3, 0): 71,              (3, 1): 72, (3, 2): 73, (3, 3): 74,
})
_FIRST_KEY_NOTE = 60   # C3: the first key's note, each next key a semitone higher (60 → 107)

# SPACE (106): the quiet cue's note and the SPACE key's. SoundSwitch's
# blackout look is mapped to it; the emergency stop sends it in MIDI mode.
BLACKOUT_NOTE = MIDI_SPACE_NOTE


def note_for(cue: Cue) -> int:
    """The MIDI note that plays `cue`."""
    if isinstance(cue, ModeCue):
        return MODE_NOTES[cue.low, cue.high] + (DM_SEMITONE_OFFSET if cue.dual else 0)
    if isinstance(cue, KeyCue):
        return _FIRST_KEY_NOTE + cue.index
    raise TypeError(f'not a cue: {cue!r}')
```

- `ModeCue` refuses the quiet cue with dual set, so `note_for` needs no SPACE special case.
- Imports: `from types import MappingProxyType`, `from collections.abc import Mapping`,
  `from ..core import DM_SEMITONE_OFFSET, MIDI_PORT_NAME, MIDI_SPACE_NOTE`, `from ..core.cues import Cue, KeyCue,
  ModeCue`.

New method, before `press_note`:

```python
def send(self, cue: Cue):
    """Play `cue`'s note (a core.protocols.CueOutput): Note ON now, OFF
    50 ms later. ASSUMPTION(Q21): the quiet cue is not sent when SPACE is
    already the last note on the port (e.g. the emergency stop's); the SPACE
    key always is."""
    note = note_for(cue)                  # first: a wrong cue raises even with no port open
    if self.midiout is None:
        return
    log.debug(f'MIDI: {cue!r} → note {note}')
    self.press_note(note, skip_if_last=isinstance(cue, ModeCue) and cue.quiet)
```

- `press_note` is unchanged. Its docstring says it is the note-level primitive: `send()` uses it, and it can be
  called directly.
- The class docstring:
  - "MIDI output port (a core.protocols.CueOutput)";
  - "Starts disconnected … While disconnected send() and press_note() are no-ops";
  - a paragraph saying `send(cue)` plays `note_for(cue)`;
  - "last_note … the quiet cue (send) and panic() don't repeat it".

### 2.5 `src/pylzr/midi/key_map.py`

```python
from ..core.cues import KEY_COUNT, KeyCue
...
# Keyboard keys in cue order: a key's cue is KeyCue(its index, its name).
# The MIDI output plays index 0 as note 60, each next key one semitone higher
# (midi_output.note_for). Shift is not here: the main window uses it to
# toggle sound mode.
_KEYS = [ … unchanged … ]
assert len(_KEYS) == KEY_COUNT

# Qt key code -> (index, display name)
_KEY_INDEX = {int(key): (i, name) for i, (key, name) in enumerate(_KEYS)}


def key_cue(qt_key: int) -> KeyCue | None:
    """The cue for a Qt key code, or None if the key isn't mapped."""
    mapping = _KEY_INDEX.get(qt_key)
    return None if mapping is None else KeyCue(*mapping)


class KeyboardMapper:
    """Routes Qt key codes to KeyCues via a static lookup table.

    handle_key() is a no-op while is_blocked() returns True (sound mode on).
    """

    def __init__(self, output: CueOutput, is_blocked: Callable[[], bool]): …

    def handle_key(self, key_num: int):
        if self._is_blocked():
            return
        cue = key_cue(key_num)
        if cue is not None:
            log.info(f'Key: {cue.name}', extra={'tone': Tone.KEY})     # Q31: the note is the output's business
            self._output.send(cue)
```

`_FIRST_NOTE`, `_KEY_TO_NOTE` and `BLACKOUT_NOTE` are removed from this file.

### 2.6 `src/pylzr/midi/__init__.py`

```python
from .midi_output import BLACKOUT_NOTE, MIDIOutput, note_for
from .key_map     import KeyboardMapper, key_cue

__all__ = ['MIDIOutput', 'KeyboardMapper', 'BLACKOUT_NOTE', 'note_for', 'key_cue']
```

`main_window.py:14` (`from ..midi import BLACKOUT_NOTE, MIDIOutput, KeyboardMapper`) is unchanged.

### 2.7 `src/pylzr/analysis/sound_mode.py`

- Imports: drop `DM_SEMITONE_OFFSET, MIDI_SPACE_NOTE` and `NoteOutput`; add `from ..core.cues import ModeCue` and
  `from ..core.protocols import CueOutput`.
- Remove `MODE_MAP` (`:25-31`).
- The class docstring: "Maps windowed frequency averages to cues via a 4x4 mode matrix … The (low_mode, high_mode)
  pair, with dual mode, makes a ModeCue, which is sent through the injected CueOutput (the MIDI output turns it into
  a note)." Drop the "Extension point" paragraph: that is what the cue and the switch now are.
- `__init__(…, output: CueOutput, …)`.
- `update_mode()`:

```python
def update_mode(self):
    lm, hm = self.low_mode, self.high_mode
    cue = ModeCue(lm, hm, dual=self.dm_on and (lm, hm) != (0, 0))     # the quiet cue is never dual
    self.dm_mode_label = 2 if cue.dual else 1
    self._output.send(cue)
    log.info(f'SoundMode: LOW={lm} HIGH={hm} | DualMode={self.dm_mode_label}', extra={'tone': Tone.MODE})
```

- `go_quiet()`'s docstring: "(LOW 0 / HIGH 0, which MIDI plays as SPACE) … a MIDI port whose last note is already
  SPACE skips it, Q21". Its code is unchanged.

### 2.8 `src/pylzr/dmx/dmx_output.py`

- `from ..core.cues import Cue`.
- `__init__`: `self._cue_handler: Callable[[Cue], None] | None = None`.
- The `press_note` method (`:296-298`) is replaced, in the Content section:

```python
def set_cue_handler(self, handler: Callable[[Cue], None] | None):
    """What send() hands cues to (D3: the scene player's on_cue). None:
    cues are only logged."""
    self._cue_handler = handler

def send(self, cue: Cue):
    """A cue (a core.protocols.CueOutput). Goes to the cue handler while
    sending; otherwise, or with none installed, it's logged at DEBUG and
    nothing changes. An exception from the handler is not caught here: it
    reaches the exception hook (emergency stop)."""
    if self._cue_handler is not None and self.active:
        self._cue_handler(cue)
    else:
        log.debug(f'DMX: cue {cue!r} (no scene player yet — nothing to show)')
```

- The class docstring: "DMX over Art-Net to one node (a core.protocols.CueOutput)". The last paragraph becomes
  "send() accepts cues so DMX can stand in for MIDI. It hands them to the cue handler (the scene player, D3) and does
  nothing without one."

### 2.9 `src/pylzr/engine.py`

- `from .core.protocols import CueOutput`; `def __init__(self, output: CueOutput, …)`.
- The docstring diagram: `→ AudioAnalyzer → SoundMode → cues → output`.

### 2.10 Tests

See section 6.

### 2.11 Docs (with the build)

- `docs/design/cue-abstraction.md`: the migration marked as built, and anything the build changed.
- `docs/AUDIT.md` I2: done, with the commit.
- `PLAN.md` Task 12: DONE, with the count.
- `HANDOFF.md`.
- `ROADMAP.md`: D3 prep 1 marked done.
- No README change: behaviour is unchanged, and the README never quotes the console lines.

---

## 3. New and changed names

| Name | Where | Kind |
|---|---|---|
| `ModeCue`, `KeyCue`, `Cue`, `MODES`, `KEY_COUNT` | `core/cues.py` | new |
| `CueOutput` | `core/protocols.py` | new, replaces `NoteOutput` |
| `OutputSwitch.send` | `core/output_switch.py` | replaces `press_note` |
| `MODE_NOTES`, `note_for`, `BLACKOUT_NOTE`, `MIDIOutput.send` | `midi/midi_output.py` | new; `BLACKOUT_NOTE` moved from `key_map` |
| `key_cue` | `midi/key_map.py` | new |
| `DMXOutput.send`, `DMXOutput.set_cue_handler` | `dmx/dmx_output.py` | replace `press_note` |
| `SoundMode.MODE_MAP`, `key_map._FIRST_NOTE`, `_KEY_TO_NOTE`, `NoteOutput`, `OutputSwitch.press_note`, `DMXOutput.press_note` | | removed |
| `MIDIOutput.press_note` | | kept (note-level; out of the protocol) |

---

## 4. Edge cases

- **The quiet cue and SPACE (Q21).**
  - Sound mode's quiet cue in MIDI mode is skipped only when 106 is the port's last note.
  - The SPACE key (`KeyCue(46)`, note 106) is never skipped.
  - The emergency stop's SPACE goes through `panic(BLACKOUT_NOTE)` as before.

  Every Task 6 scenario in `test_safety.py:660-746` therefore sends the same Note ONs.
- **Dual mode on the quiet cue.**
  - Sound mode builds `dual=self.dm_on and not quiet`, so it never makes `ModeCue(0, 0, True)`, which is refused.
  - `dm_mode_label` is 1 for the quiet cue, as today (the old code set 1 when the base was SPACE).
- **Modes of −1.**
  - `reset()` sets them, but `update_mode()` only runs after `set_mode()` (`check_mode`) or `go_quiet()`, which set
    0–3.
  - If a bug called it with −1, `ModeCue` raises `ValueError`, which reaches the exception hook. Today it would be a
    `KeyError` from `MODE_MAP`: the same class of failure, and the design's failure table.
- **A wrong cue type** (a bug): `note_for` raises `TypeError` before the port check, so it shows in tests even with
  no port.
- **The port closed between `send`'s check and `press_note`.** `press_note` reads `self.midiout` again and returns.
  Only the DEBUG line was written. That is harmless, and the same race `press_note` already has.
- **DMX mode.**
  - The switch calls `dmx_out.send`. In DMX mode `dmx_out` is active (`_on_control_mode_changed` starts it), and
    there's no handler, so it logs at DEBUG and sends nothing extra.
  - Frames are unchanged (`test_main_window_dmx.py::test_an_audio_stall_leaves_dmx_alone`).
- **Threads.** No change. Cues are made on the GUI thread (`_on_spectrum`, `keyPressEvent`) and consumed
  synchronously. `MIDIOutput.send` uses `press_note`'s lock. `panic()` is untouched.
- **Ordering.** Sound mode still sends before it logs; the keyboard still logs before it sends. The log panel shows
  the same order.

---

## 5. Order of work

The suite and `test_pipeline_golden.py` pass after every step.

1. **Cues.** `core/cues.py`; `tests/test_cues.py` (6.1); the architecture test (6.7).
2. **MIDI.** `MODE_NOTES`, `_FIRST_KEY_NOTE`, `BLACKOUT_NOTE`, `note_for` and `MIDIOutput.send` in `midi_output.py`;
   the new MIDI section (6.2). `key_map.BLACKOUT_NOTE` still exists. `pylzr.midi` keeps exporting it from `key_map`
   until step 5.
3. **Protocol, switch, DMX.** `CueOutput` added (`NoteOutput` kept for now); `OutputSwitch.send` next to
   `press_note`; `DMXOutput.send` and `set_cue_handler` next to `press_note`; tests 6.4 and 6.5.
4. **Producers.**
   - `SoundMode.update_mode` and `KeyboardMapper.handle_key` send cues; `engine.py` types.
   - Test doubles: `test_sound_mode.py`, `test_key_map.py` and `test_engine.py` (6.3, 6.6).
   - The full suite now runs cues end to end; the golden test is the check.
5. **Remove.**
   - `press_note` from the switch and DMX; `NoteOutput`; `MODE_MAP`; `_FIRST_NOTE` / `_KEY_TO_NOTE` /
     `BLACKOUT_NOTE` in `key_map`.
   - `midi/__init__.py` exports from `midi_output`.
   - Remaining test uses: `test_output_switch.py` and `test_dmx_output.py`.
   - Then run `git grep -n "press_note\|NoteOutput\|MODE_MAP\|_KEY_TO_NOTE\|_FIRST_NOTE" -- src tests`. Expected:
     `press_note` only in `midi_output.py` and `test_midi_output.py`, nothing else.
6. **Docs.**
   - 2.11 and the `test_logging.py` comment (6.8).
   - The design note: mark which migration steps are built.

---

## 6. Tests (+61: 1535 → 1596)

### 6.1 `tests/test_cues.py` (new, 15)

| # | Test | Checks |
|---|---|---|
| 1 | `test_every_mode_pair_is_a_cue` | all 16 `(low, high)` build, with `dual` False and True except (0, 0) |
| 2–5 | `test_a_mode_outside_0_to_3_is_refused[(-1,0), (4,0), (0,4), (0,-1)]` | `ValueError` naming the mode |
| 6–8 | `test_a_mode_must_be_a_whole_number[True, 1.0, '1']` | `ValueError` (bool is refused although it's an int) |
| 9 | `test_the_quiet_cue_has_no_dual_variant` | `ModeCue(0, 0, True)` → `ValueError`; `ModeCue(0, 0)` fine |
| 10 | `test_quiet_is_low_0_high_0` | only `(0, 0)` is `quiet` |
| 11–13 | `test_a_key_outside_the_table_is_refused[-1, 48, True]` | `ValueError` |
| 14 | `test_key_cues_compare_by_index_only` | `KeyCue(46, 'SPACE') == KeyCue(46)`, same hash; `KeyCue(1) != KeyCue(2)` |
| 15 | `test_cues_are_frozen_and_hashable` | assigning a field raises `FrozenInstanceError`; cues work as dict keys; `ModeCue(1, 0) != ModeCue(1, 0, True)` |

### 6.2 `tests/test_midi_output.py`: new section `# ── Cues (D3 prep 1) ──` at the end (38)

`BASE_NOTES` and `DUAL_MODE_OFFSET` move here from `test_sound_mode.py`. They are written out as literal numbers, not
read from `MODE_NOTES`, so the table is checked independently.

| # | Test | Checks |
|---|---|---|
| 1–31 | `test_note_for_every_mode_cue[…]` | each valid `ModeCue` (16 pairs × dual, without the quiet dual): `BASE_NOTES[pair] + 15 if dual` |
| 32 | `test_key_cue_notes_run_from_60_to_107` | `[note_for(KeyCue(i)) for i in range(48)] == list(range(60, 108))` |
| 33 | `test_note_for_refuses_what_is_not_a_cue` | `note_for(64)` → `TypeError` |
| 34 | `test_blackout_note_is_the_space_key_and_the_quiet_cue` | `BLACKOUT_NOTE == 106 == note_for(ModeCue(0, 0)) == note_for(key_cue(int(Qt.Key_Space)))` |
| 35 | `test_send_plays_the_cues_note` | `send(ModeCue(2, 0, True))` → `[0x90, 82, 112]`, then `[0x80, 82, 0]` (`wait_for_note_offs`) |
| 36 | `test_send_while_disconnected_sends_nothing` | no port: `send(KeyCue(0))` sends nothing and doesn't raise |
| 37 | `test_only_the_quiet_cue_is_not_repeated` | quiet, quiet → `[106]`; `ModeCue(2, 0, True)`, quiet → `[106, 82, 106]`; SPACE `KeyCue` twice → two more 106s |
| 38 | `test_send_logs_the_note_at_debug` | caplog DEBUG on `pylzr.midi`: one record containing `→ note 73` for `KeyCue(13, 'q')` |

The existing `press_note` and Q21 tests (`:57-80`, `:184-279`) stay as they are: `press_note` remains.

### 6.3 `tests/test_sound_mode.py` (+1)

- `RecordingOutput` → `send(self, cue)` appends to `self.cues`. The `skips` list goes.
- `BASE_NOTES` → `MODE_PAIRS = [(lm, hm) for lm in range(4) for hm in range(4)]`. The notes moved to 6.2.
- `test_note_for_every_mode_pair` → `test_cue_for_every_mode_pair` (same 32 ids):
  `out.cues == [ModeCue(lm, hm, dual=dual_mode_on and (lm, hm) != (0, 0))]`, and
  `sm.dm_mode_label == (2 if that dual else 1)`.
- `test_note_sent_only_when_mode_pair_changes`: `[ModeCue(0, 0), ModeCue(1, 0, True), ModeCue(0, 0)]`.
- `test_reset_makes_next_check_send_even_if_unchanged`: `[ModeCue(0, 0)] * 2`.
- The go_quiet tests:
  - `[ModeCue(2, 0, True), ModeCue(0, 0)]`;
  - `out.cues[-1] == ModeCue(0, 0)`.
- `test_only_the_space_cue_asks_the_port_not_to_repeat_it` → `test_the_quiet_cue_is_never_dual`: the same 32 sends,
  and every quiet cue has `dual=False` (2 of them). The skip itself is now tested in 6.2 #37.
- New `test_mode_log_line_has_no_note` (caplog INFO on `pylzr.soundmode`): after `check_mode` to (2, 0) with dual on,
  the message is exactly `SoundMode: LOW=2 HIGH=0 | DualMode=2`.

### 6.4 `tests/test_output_switch.py` (±0)

- `Recorder.send(cue)` appends to `self.cues`.
- Each `press_note(n)` becomes `send(KeyCue(n - 60))`. The assertions compare cues.
- `test_skip_if_last_is_forwarded_to_the_active_output` → `test_the_cue_is_forwarded_unchanged`: `ModeCue(0, 0)` sent
  through the switch arrives at the active output as the same object (`is`), and the other output gets nothing.

### 6.5 `tests/test_dmx_output.py` (+4)

- `test_stopped_output_never_sends` (`:92-96`): `out.send(KeyCue(0, '1'))`.
- `test_press_note_is_accepted_and_changes_nothing` → `test_a_cue_without_a_handler_changes_nothing`: started, then
  `send(ModeCue(2, 0, True))` and a tick. The frame is still dark, and a DEBUG record contains `no scene player yet`.
- New, after it:
  - `test_the_cue_handler_gets_each_cue_while_sending`: a handler list; started; two sends → both cues, in order, once
    each.
  - `test_the_cue_handler_is_not_called_while_stopped`: installed before `start()`, sent while stopped and again
    after `stop()` → never called.
  - `test_removing_the_cue_handler`: `set_cue_handler(None)` → the next cue is only logged.
  - `test_a_raising_cue_handler_raises_to_the_caller`: the handler raises `RuntimeError`; `send` raises it. The
    exception hook handles it in the app, as the design's failure table says. Frames are unaffected.

### 6.6 `tests/test_key_map.py` (+2)

- `FakeOutput.send(cue)` appends to `self.cues`.
- `test_key_sends_its_note` → `test_key_sends_its_cue` (same 48 ids):
  - `out.cues == [KeyCue(index)]`;
  - `out.cues[0].name` is the key's name;
  - `note_for(out.cues[0]) == 60 + index` (pins the MIDI bytes per key).
- `test_keys_ignored_while_sound_mode_on` and `test_unmapped_keys_ignored`: `out.cues == []`.
- `test_blackout_note_is_space`: `BLACKOUT_NOTE` imported from `pylzr.midi`; SPACE → `[KeyCue(46, 'SPACE')]`;
  `note_for(...) == BLACKOUT_NOTE == 106`.
- New: `test_the_key_table_has_one_key_per_cue_slot`: `len(MAPPED_KEYS) == KEY_COUNT`, and
  `key_cue(int(k)).index == i` for each key.
- New: `test_key_log_line_names_the_key`: caplog INFO on `pylzr.keys`, `q` → exactly `Key: q`.

### 6.7 `tests/test_architecture.py` (+1)

`test_cues_module_is_pure`: `imported_modules(SRC / 'pylzr' / 'core' / 'cues.py')` is a subset of
`{'dataclasses'}`. That is no Qt and no other layer, so D3's `fixtures/scenes.py` can import it. The helper resolves
relative imports as if in `fixtures`. `cues.py` has none, so the result is exact.

### 6.8 `tests/test_engine.py` and `tests/test_logging.py` (±0)

- `test_engine.py` `RecordingOutput` (`:16-23`):
  - `send(cue)` appends to `self.cues`;
  - `notes` becomes a property: `[note_for(c) for c in self.cues]`, so the 15 note assertions (`:53`–`:363`) stay
    word for word;
  - `:228` `assert eng.output.skips[-1] is True` → `assert eng.output.cues[-1] == ModeCue(0, 0)`. The quiet cue
    goes out; skipping is the port's job (6.2 #37).
- `test_logging.py:50`: the docstring "(used in key logs)" → "(used in log lines, e.g. the MIDI output's 'cue → note'
  DEBUG line)". The test is unchanged.

### 6.9 Must pass unchanged

- `test_pipeline_golden.py` (both tests).
- `test_main_window_dmx.py::test_cues_go_only_to_the_chosen_output`, and the rest of that file.
- All of `test_safety.py`: the Q10–Q12 SPACE arm and the Q21 stall/stop tests.
- `test_main_window.py`.

---

## 7. Verification

1. **Targeted:**
   `pytest tests/test_cues.py tests/test_midi_output.py tests/test_sound_mode.py tests/test_key_map.py
   tests/test_output_switch.py tests/test_dmx_output.py tests/test_engine.py tests/test_architecture.py
   tests/test_pipeline_golden.py tests/test_safety.py tests/test_main_window_dmx.py -q`.
2. **Full suite three runs in a row:** `pytest -q` → **1596 passed** each time. Then `ruff check .` clean.
3. **Golden files unchanged:** `git status tests/golden` is clean. No `PYLZR_UPDATE_GOLDEN`.
4. **Names gone:** the `git grep` from step 5 of section 5.
5. **Regression table** (`scratchpad/regress12.py`: apply each break, run the named tests, expect a failure, restore
   the file byte for byte, then check `git diff --stat` is the same as before):

| Break | Must fail |
|---|---|
| `note_for` without the dual offset | 6.2 #1–31 (dual rows), golden |
| Sound mode builds `dual=self.dm_on` (no quiet exclusion) | `ModeCue` raises: 6.3 table (quiet + dual row), `test_the_quiet_cue_is_never_dual`, golden |
| `MIDIOutput.send` with `skip_if_last=False` | 6.2 #37; `test_safety.py` Q21 stall tests (e.g. the port skipping the stall's SPACE, `:713`) |
| `MIDIOutput.send` skipping every cue whose note is 106 (the SPACE key too) | 6.2 #37 |
| `key_cue` index off by one | 6.6 `test_key_sends_its_cue`, golden (73 → 74), `test_cues_go_only_to_the_chosen_output` |
| `DMXOutput.send` calls the handler while stopped | 6.5 `test_the_cue_handler_is_not_called_while_stopped` |
| `OutputSwitch.send` always to the first output | 6.4, `test_cues_go_only_to_the_chosen_output` |
| `MIDI=` left in the sound-mode line | 6.3 `test_mode_log_line_has_no_note` |
| `→ MIDI` left in the key line | 6.6 `test_key_log_line_names_the_key` |
| `ModeCue` accepts `True` as a mode | 6.1 #6 |

6. **Manual (you, optional).** Run the app in MIDI mode with SoundSwitch:
   - sound mode and the keyboard give the same looks as before;
   - the console shows `SoundMode: LOW=… HIGH=… | DualMode=…` and `Key: q`;
   - with the log level at Debug, the MIDI note line follows each.

---

## 8. Checklist

- [ ] Step 1: `cues.py`, 6.1, 6.7
- [ ] Step 2: MIDI table, `note_for`, `send`, `BLACKOUT_NOTE`; 6.2
- [ ] Step 3: `CueOutput`, switch and DMX `send`, `set_cue_handler`; 6.4, 6.5
- [ ] Step 4: sound mode and keyboard emit cues; engine types; 6.3, 6.6, 6.8
- [ ] Step 5: removals; `midi/__init__.py`; `git grep`
- [ ] Suite ×3 (1596), ruff, golden unchanged, regression table
- [ ] Docs: design note "as built", AUDIT I2, PLAN Task 12 DONE, ROADMAP, HANDOFF

---

## 9. Decisions and open questions

The open questions continue the global numbering (Q28 was Task 10), so the `# ASSUMPTION(Q<n>)` tags in the code stay
unique.

| Q | Question | Built as | Alternative |
|---|---|---|---|
| Q29 (design Q1) | In DMX mode, do keyboard cues map to scenes by key (48 slots), or are they ignored? | `KeyCue` carries its slot `index` (its identity) and a `name` for logs that isn't compared. D3 decides what DMX does with key cues | more fields on `KeyCue` |
| Q30 (design Q2) | Should `ModeCue` carry the averages that produced it (for D4 and for logs)? | No. It's built in one place (`update_mode`), so adding `low_avg`/`high_avg` later as `compare=False` fields costs one line there, and scenes keyed on cues aren't affected | add them now |
| Q31 (design Q3) | The console lines, now that sound mode and the keyboard don't know the note | **Decided (15 Dec 2026):** `SoundMode: LOW=2 HIGH=0 \| DualMode=2` and `Key: q`; `MIDIOutput.send` logs `MIDI: <cue> → note <n>` at DEBUG | keep the old text through the switch |

Other decisions (no question):
- **The SPACE repeat rule is the MIDI output's.**
  - It is stated as "the quiet cue isn't repeated, the SPACE key always is". That is exactly today's behaviour
    (section 1). ASSUMPTION(Q21) keeps its tag, now in `MIDIOutput.send`.
  - `CueOutput.send` has no skip keyword, so D3's DMX handler never sees one.
  - The design note said nothing here (it predates Task 6) and is updated.
- **`MIDIOutput.press_note` stays**, out of the protocol.
  - It is the note-level primitive under `send()`, and what the Q21 and panic tests drive.
  - The design note said to delete it and is corrected.
- **`BLACKOUT_NOTE` moves to `midi_output`** (= `MIDI_SPACE_NOTE`). Test 6.2 #34 pins that it is still the SPACE key's
  note and the quiet cue's.
- **The quiet cue has no dual variant** (`ModeCue(0, 0, True)` is refused). That keeps one cue per look: the
  matrix's 31 cues, which is what D3's cue grid shows (d3-scenes Q2). It also keeps "SPACE is never offset" out of
  `note_for`.
- **`DMXOutput.set_cue_handler` is built now** although nothing installs a handler until D3 step 3. It is the design's
  interface, and has a planned user. It's five lines and tested on its own (6.5).
- **`MODE_NOTES` keys are `(low, high)` tuples**, a `MappingProxyType` like the fixtures package's read-only tables.

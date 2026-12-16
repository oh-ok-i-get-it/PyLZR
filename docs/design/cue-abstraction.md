# Design: cues instead of MIDI note numbers (D3 prep 1)

PLAN Task 12; in-depth plan `docs/plans/task-12-cues.md`. Updated 15 Dec 2026 for what D2.5 added after this note was
written (13 Nov): the SPACE repeat rule (`skip_if_last`, Task 6, Q21) now lives in `MIDIOutput.send`, and
`MIDIOutput.press_note` stays as the note-level method. Open questions continue the numbering of `safety-phase.md` and
`d2-patterns-tab.md` (Q29 on), so `# ASSUMPTION(Q<n>)` tags in the code stay unique.

## Scope
Sound mode and the keyboard stop producing MIDI note integers and produce a `Cue`. The MIDI output owns the cue→note
table (today's `MODE_MAP` and the key table), so MIDI bytes stay identical. The DMX output accepts cues and hands them
to whatever D3 installs (a scene map); until then it logs them. Out of scope: scenes themselves, any change to which
cues exist, the dual-mode timing, the GUI.

## Interfaces
```python
# src/pylzr/core/cues.py  (pure)
@dataclass(frozen=True)
class ModeCue:                 # from sound mode; ValueError outside 0–3
    low:  int                  # 0–3
    high: int                  # 0–3
    dual: bool = False         # dual mode on for this cue; the quiet cue (0, 0) has no dual variant (ValueError)
    quiet: bool                # property: (low, high) == (0, 0)

@dataclass(frozen=True)
class KeyCue:                  # from the keyboard
    index: int                 # 0–47 (KEY_COUNT), the key's position in key_map._KEYS
    name:  str = ''            # '1', 'q', 'SPACE', … for logs; not compared (ASSUMPTION(Q29))

Cue = ModeCue | KeyCue

class CueOutput(Protocol):     # replaces core.protocols.NoteOutput
    def send(self, cue: Cue) -> None: ...

# src/pylzr/core/output_switch.py  — unchanged shape, CueOutput instead of NoteOutput, send() instead of press_note()

# src/pylzr/midi/midi_output.py
MODE_NOTES: Mapping[tuple[int, int], int]   # (low, high) → base note; (0, 0) → MIDI_SPACE_NOTE (never offset)
BLACKOUT_NOTE = MIDI_SPACE_NOTE             # moved from key_map: the quiet cue's note and the SPACE key's (106)
def note_for(cue: Cue) -> int               # ModeCue: base (+ DM_SEMITONE_OFFSET if dual); KeyCue: 60 + index; else TypeError
class MIDIOutput:
    def send(self, cue: Cue) -> None        # press_note(note_for(cue), skip_if_last=<cue is the quiet ModeCue>)
    def press_note(self, note, *, skip_if_last=False)   # kept: the note-level method (not in the protocol)

# src/pylzr/dmx/dmx_output.py
class DMXOutput:
    def set_cue_handler(self, handler: Callable[[Cue], None] | None) -> None   # D3's scene map plugs in here
    def send(self, cue: Cue) -> None        # handler(cue) if set and active, else log at DEBUG

# src/pylzr/analysis/sound_mode.py
class SoundMode:                            # MODE_MAP removed; update_mode() builds ModeCue(lm, hm, self.dm_on and not quiet)
    def __init__(self, low_thresholds, high_thresholds, output: CueOutput, dm_toggle_rate=120)

# src/pylzr/midi/key_map.py
def key_cue(qt_key: int) -> KeyCue | None
class KeyboardMapper:                       # emits KeyCue(index, name); the note arithmetic moves to note_for()
```
Ownership: `cues.py` is the only place that defines what a cue is. The MIDI table lives with the MIDI output because
it is a MIDI concern; the "SPACE = quiet" rule (`(0, 0)` is never offset by dual mode) moves with it. So does the
SPACE repeat rule (ASSUMPTION(Q21), D2.5 Task 6): `send()` passes `skip_if_last` only for the quiet `ModeCue`, which is
exactly when sound mode asked for it before (its note was 106 only for (0, 0)); a `KeyCue` (the SPACE key too) never
skips. No skip keyword crosses `CueOutput`, so DMX never sees one. Logging (Q31, decided 15 Dec 2026): sound mode logs
`SoundMode: LOW=2 HIGH=0 | DualMode=2` and the keyboard `Key: q`; `MIDIOutput.send` logs `MIDI: <cue> → note <n>` at
DEBUG. No test asserted the old strings.

## Threading / timing
No change: cues are produced on whichever thread runs `_on_spectrum` (GUI today, the analysis thread after D4) and
consumed synchronously by `OutputSwitch.send`. `MIDIOutput.send` keeps the `QTimer.singleShot` note-off, which needs
an event loop on the calling thread; that holds for the GUI thread and for a `QThread` with `exec()`. `DMXOutput.send`
only stores or forwards the cue; the actual DMX change happens on the next tick through the frame source.

## Failure modes
| Failure | Safe state |
|---|---|
| A cue arrives with DMX chosen and no handler installed (before D3) | logged at DEBUG, nothing sent — the universe keeps its base layer |
| An out-of-range mode (bug) | `ModeCue` raises `ValueError` at construction → the exception hook (safety phase) → blackout; `note_for` of something that isn't a cue raises `TypeError` |
| Handler raises (D3 scene bug) | same hook; D3 decides whether to catch and hold the current scene instead |
| MIDI port closed | `send()` is a no-op, as `press_note()` is (after `note_for`, so a bad cue still raises) |

## Migration (each step leaves the app working; golden MIDI test unchanged throughout)
All five steps built in PLAN Task 12 (15 Dec 2026), as below. `key_cue()` came in step 2 rather than 3, since the
`BLACKOUT_NOTE` test needs it.
1. Add `core/cues.py` and `note_for()` in `midi_output.py`; unit-test `note_for` against every `MODE_MAP` entry and the
   48 keys (table-driven from the current `sound_mode.py:26-31` and `key_map.py:15-32`).
2. `MIDIOutput.send(cue)` calling the existing `press_note(note_for(cue))`; `DMXOutput.send(cue)` logging;
   `OutputSwitch.send`. Keep `press_note` on both for one step so callers still work.
3. `SoundMode.update_mode()` (`sound_mode.py:58-71`) builds a `ModeCue` and calls `output.send`; `KeyboardMapper.handle_key`
   (`key_map.py:45-52`) builds a `KeyCue`. Remove `MODE_MAP` and `_KEY_TO_NOTE`'s note arithmetic.
4. Delete `press_note` from the protocol, the switch and DMX, and `NoteOutput` (`MIDIOutput.press_note` stays, see
   above); update the test doubles (`tests/test_engine.py:16-23` `RecordingOutput` records cues; assert
   `note_for(cue)` where notes were asserted). `main_window.py` needs no change (`BLACKOUT_NOTE` is still exported
   from `pylzr.midi`).
5. `tests/test_pipeline_golden.py` and `tests/test_main_window_dmx.py::test_cues_go_only_to_the_chosen_output` pass
   byte-for-byte.

## Tests
CI only. The golden pipeline file is the contract: same Note ONs in the same order. Add: `note_for` table test; a
`DMXOutput` handler test (handler called once per cue, only while active); `KeyCue` names match the old log text.

## Dependencies
Builds on the safety phase (exceptions in `send` go to the hook). `app-object.md` wires the switch; `d3-scenes.md`
installs the DMX handler.

## Open questions (assumptions until you decide)
| Q | Question | Built as | Alternative |
|---|---|---|---|
| Q29 (was Q1) | In DMX mode, should keyboard cues map to scenes by key (48 slots) or be ignored? | `KeyCue` carries its slot `index` (its identity) and a `name` for logs that isn't compared; D3 decides what DMX does with key cues | more fields on `KeyCue` |
| Q30 (was Q2) | Should `ModeCue` carry the averages that produced it (for D4's modulation and for logging)? | No: it's built in one place (`SoundMode.update_mode`), so `compare=False` fields can be added later at the cost of one line, without changing cue identity | add them now |
| Q31 (was Q3) | Keep sound mode's log line (`… \| MIDI=82`) and the key line (`Key: q → MIDI 73`) exactly? | **Decided 15 Dec 2026:** drop the note from both; `MIDIOutput.send` logs it at DEBUG | |

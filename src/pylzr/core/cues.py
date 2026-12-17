"""What a cue is: the one place that defines it (docs/design/cue-abstraction.md).

Sound mode emits ModeCues, the keyboard KeyCues. Outputs decide what a cue
means: the MIDI output plays a note (midi_output.note_for), the DMX output
hands it to the scene player once there is one (D3). Pure: no Qt, so the
fixtures package (D3's scenes.json) can use it too.
"""

from dataclasses import dataclass, field

MODES = 4          # each band's mode is 0 (quiet) … 3
KEY_COUNT = 48     # keyboard cue slots: midi/key_map._KEYS
SPACE_KEY = 46     # the SPACE key's slot (midi/key_map._KEYS): SoundSwitch's blackout look over MIDI


def _check_index(value, size: int, what: str):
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
        _check_index(self.low, MODES, 'low mode')
        _check_index(self.high, MODES, 'high mode')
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
        _check_index(self.index, KEY_COUNT, 'key index')


Cue = ModeCue | KeyCue

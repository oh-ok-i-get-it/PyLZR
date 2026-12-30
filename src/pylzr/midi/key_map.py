from collections.abc import Callable

from PyQt5.QtCore import Qt

from ..core.app_logger import Tone, get_logger
from ..core.cues import KEY_COUNT, SPACE_KEY, KeyCue
from ..core.protocols import CueOutput

log = get_logger('keys')

# Keyboard keys in cue order: a key's cue is KeyCue(its index, its name).
# The MIDI output plays index 0 as note 60, each next key one semitone higher
# (midi_output.note_for). Shift is not here: the main window uses it to
# toggle sound mode.
_KEYS = [
    (Qt.Key_1, '1'), (Qt.Key_2, '2'), (Qt.Key_3, '3'), (Qt.Key_4, '4'), (Qt.Key_5, '5'),
    (Qt.Key_6, '6'), (Qt.Key_7, '7'), (Qt.Key_8, '8'), (Qt.Key_9, '9'), (Qt.Key_0, '0'),
    (Qt.Key_Minus, '-'), (Qt.Key_Equal, '='), (Qt.Key_Tab, 'TAB'),
    (Qt.Key_Q, 'q'), (Qt.Key_W, 'w'), (Qt.Key_E, 'e'), (Qt.Key_R, 'r'), (Qt.Key_T, 't'),
    (Qt.Key_Y, 'y'), (Qt.Key_U, 'u'), (Qt.Key_I, 'i'), (Qt.Key_O, 'o'), (Qt.Key_P, 'p'),
    (Qt.Key_BracketLeft, '['), (Qt.Key_BracketRight, ']'),
    (Qt.Key_A, 'a'), (Qt.Key_S, 's'), (Qt.Key_D, 'd'), (Qt.Key_F, 'f'), (Qt.Key_G, 'g'),
    (Qt.Key_H, 'h'), (Qt.Key_J, 'j'), (Qt.Key_K, 'k'), (Qt.Key_L, 'l'),
    (Qt.Key_Semicolon, ';'), (Qt.Key_Apostrophe, "'"),
    (Qt.Key_Z, 'z'), (Qt.Key_X, 'x'), (Qt.Key_C, 'c'), (Qt.Key_V, 'v'),
    (Qt.Key_B, 'b'), (Qt.Key_N, 'n'), (Qt.Key_M, 'm'),
    (Qt.Key_Comma, ','), (Qt.Key_Period, '.'), (Qt.Key_Slash, '/'),
    (Qt.Key_Space, 'SPACE'), (Qt.Key_Return, 'ENTER'),
]

assert len(_KEYS) == KEY_COUNT
assert _KEYS[SPACE_KEY][1] == 'SPACE'

# The keys' names in cue order: KEY_NAMES[i] is KeyCue(i)'s key (the tester's Cues tab labels its keys with them)
KEY_NAMES: tuple[str, ...] = tuple(name for _key, name in _KEYS)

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

    def __init__(self, output: CueOutput, is_blocked: Callable[[], bool]):
        self._output = output
        self._is_blocked = is_blocked

    def handle_key(self, key_num: int):
        if self._is_blocked():
            return
        cue = key_cue(key_num)
        if cue is not None:
            log.info(f'Key: {cue.name}', extra={'tone': Tone.KEY})     # Q31: the note is the output's business
            self._output.send(cue)

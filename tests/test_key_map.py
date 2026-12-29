import pytest
from PyQt5.QtCore import Qt

from pylzr.core.cues import KEY_COUNT, SPACE_KEY, KeyCue
from pylzr.midi import BLACKOUT_NOTE, KEY_NAMES, KeyboardMapper, key_cue, note_for

# Every mapped key in order: its cue is KeyCue(its index); MIDI plays notes from 60 up.
MAPPED_KEYS = [
    Qt.Key_1, Qt.Key_2, Qt.Key_3, Qt.Key_4, Qt.Key_5,
    Qt.Key_6, Qt.Key_7, Qt.Key_8, Qt.Key_9, Qt.Key_0,
    Qt.Key_Minus, Qt.Key_Equal, Qt.Key_Tab,
    Qt.Key_Q, Qt.Key_W, Qt.Key_E, Qt.Key_R, Qt.Key_T,
    Qt.Key_Y, Qt.Key_U, Qt.Key_I, Qt.Key_O, Qt.Key_P,
    Qt.Key_BracketLeft, Qt.Key_BracketRight,
    Qt.Key_A, Qt.Key_S, Qt.Key_D, Qt.Key_F, Qt.Key_G,
    Qt.Key_H, Qt.Key_J, Qt.Key_K, Qt.Key_L,
    Qt.Key_Semicolon, Qt.Key_Apostrophe,
    Qt.Key_Z, Qt.Key_X, Qt.Key_C, Qt.Key_V, Qt.Key_B, Qt.Key_N, Qt.Key_M,
    Qt.Key_Comma, Qt.Key_Period, Qt.Key_Slash,
    Qt.Key_Space, Qt.Key_Return,
]


class FakeOutput:
    def __init__(self):
        self.cues = []

    def send(self, cue):
        self.cues.append(cue)


def make_mapper(sound_mode_on=False):
    """Single construction point — update here if the constructor changes."""
    out = FakeOutput()
    return KeyboardMapper(out, is_blocked=lambda: sound_mode_on), out


@pytest.mark.parametrize('index, key', list(enumerate(MAPPED_KEYS)))
def test_key_sends_its_cue(index, key):
    mapper, out = make_mapper()
    mapper.handle_key(int(key))
    assert out.cues == [KeyCue(index)]
    assert out.cues[0].name
    assert note_for(out.cues[0]) == 60 + index             # the MIDI bytes per key are unchanged


def test_keys_ignored_while_sound_mode_on():
    mapper, out = make_mapper(sound_mode_on=True)
    for key in MAPPED_KEYS:
        mapper.handle_key(int(key))
    assert out.cues == []


@pytest.mark.parametrize('key', [Qt.Key_F1, Qt.Key_Escape, Qt.Key_Backspace, Qt.Key_Control,
                                 Qt.Key_Shift])   # Shift toggles sound mode in the main window
def test_unmapped_keys_ignored(key):
    mapper, out = make_mapper()
    mapper.handle_key(int(key))
    assert out.cues == []


def test_blackout_note_is_space():
    assert BLACKOUT_NOTE == 106
    mapper, out = make_mapper()
    mapper.handle_key(int(Qt.Key_Space))
    assert out.cues == [KeyCue(46, 'SPACE')] and out.cues[0].name == 'SPACE'
    assert note_for(out.cues[0]) == BLACKOUT_NOTE


def test_the_key_table_has_one_key_per_cue_slot():
    assert len(MAPPED_KEYS) == KEY_COUNT
    assert [key_cue(int(key)).index for key in MAPPED_KEYS] == list(range(KEY_COUNT))



def test_key_names_are_the_keys_in_cue_order():
    assert len(KEY_NAMES) == KEY_COUNT
    for key in MAPPED_KEYS:
        cue = key_cue(int(key))
        assert KEY_NAMES[cue.index] == cue.name
    assert KEY_NAMES[SPACE_KEY] == 'SPACE' and KEY_NAMES[:3] == ('1', '2', '3') and KEY_NAMES[17] == 't'


def test_key_log_line_names_the_key(caplog):
    mapper, _ = make_mapper()
    with caplog.at_level('INFO', logger='pylzr'):
        mapper.handle_key(int(Qt.Key_Q))
    assert [r.getMessage() for r in caplog.records if r.name == 'pylzr.keys'] == ['Key: q']

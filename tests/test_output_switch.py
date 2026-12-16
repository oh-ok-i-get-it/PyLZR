import pytest

from pylzr.core.cues import KeyCue, ModeCue
from pylzr.core.output_switch import OutputSwitch


class Recorder:
    def __init__(self):
        self.cues = []

    def send(self, cue):
        self.cues.append(cue)


@pytest.fixture
def midi():
    return Recorder()


@pytest.fixture
def dmx():
    return Recorder()


@pytest.fixture
def switch(midi, dmx):
    return OutputSwitch({'MIDI': midi, 'DMX': dmx}, 'MIDI')


def test_cues_go_only_to_the_active_output(switch, midi, dmx):
    switch.send(KeyCue(0))
    assert midi.cues == [KeyCue(0)] and dmx.cues == []
    assert switch.active == 'MIDI' and switch.current is midi


def test_select_reroutes_later_cues(switch, midi, dmx):
    switch.select('DMX')
    switch.send(KeyCue(1))
    switch.select('MIDI')
    switch.send(KeyCue(2))
    assert midi.cues == [KeyCue(2)] and dmx.cues == [KeyCue(1)]


def test_unknown_name_is_rejected_and_keeps_the_current_output(switch, midi):
    with pytest.raises(KeyError, match='DMX2'):
        switch.select('DMX2')
    switch.send(KeyCue(3))
    assert switch.active == 'MIDI' and midi.cues == [KeyCue(3)]


def test_initial_output_must_exist(midi):
    with pytest.raises(KeyError):
        OutputSwitch({'MIDI': midi}, 'DMX')


def test_needs_an_output():
    with pytest.raises(ValueError):
        OutputSwitch({}, 'MIDI')


def test_names_in_given_order(switch):
    assert switch.names == ['MIDI', 'DMX']


def test_later_changes_to_the_given_dict_dont_leak_in(midi, dmx):
    outputs = {'MIDI': midi}
    switch = OutputSwitch(outputs, 'MIDI')
    outputs['DMX'] = dmx
    with pytest.raises(KeyError):
        switch.select('DMX')


def test_the_cue_is_forwarded_unchanged(switch, midi, dmx):
    quiet = ModeCue(0, 0)
    switch.send(quiet)
    assert len(midi.cues) == 1 and midi.cues[0] is quiet
    assert dmx.cues == []

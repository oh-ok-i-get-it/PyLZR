"""Cues (docs/design/cue-abstraction.md): what sound mode and the keyboard emit."""

import dataclasses

import pytest

from pylzr.core.cues import KEY_COUNT, MODES, KeyCue, ModeCue


def test_every_mode_pair_is_a_cue():
    cues = {ModeCue(low, high, dual)
            for low in range(MODES) for high in range(MODES) for dual in (False, True)
            if not (dual and (low, high) == (0, 0))}
    assert len(cues) == 31


@pytest.mark.parametrize('low, high', [(-1, 0), (4, 0), (0, 4), (0, -1)])
def test_a_mode_outside_0_to_3_is_refused(low, high):
    with pytest.raises(ValueError, match='mode must be a whole number 0–3'):
        ModeCue(low, high)


@pytest.mark.parametrize('mode', [True, 1.0, '1'])
def test_a_mode_must_be_a_whole_number(mode):
    with pytest.raises(ValueError):
        ModeCue(mode, 0)


def test_the_quiet_cue_has_no_dual_variant():
    with pytest.raises(ValueError, match='no dual-mode variant'):
        ModeCue(0, 0, True)
    assert ModeCue(0, 0).dual is False


def test_quiet_is_low_0_high_0():
    quiet = [(cue.low, cue.high) for cue in (ModeCue(low, high) for low in range(4) for high in range(4))
             if cue.quiet]
    assert quiet == [(0, 0)]


@pytest.mark.parametrize('index', [-1, KEY_COUNT, True])
def test_a_key_outside_the_table_is_refused(index):
    with pytest.raises(ValueError, match='key index'):
        KeyCue(index)


def test_key_cues_compare_by_index_only():
    assert KeyCue(46, 'SPACE') == KeyCue(46)
    assert hash(KeyCue(46, 'SPACE')) == hash(KeyCue(46))
    assert KeyCue(1) != KeyCue(2)


def test_cues_are_frozen_and_hashable():
    cue = ModeCue(1, 0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        cue.low = 2
    scenes = {ModeCue(1, 0): 'a', ModeCue(1, 0, True): 'b', KeyCue(13, 'q'): 'c'}
    assert scenes[ModeCue(1, 0)] == 'a' and scenes[KeyCue(13)] == 'c'
    assert ModeCue(1, 0) != ModeCue(1, 0, True)

"""Scenes (pylzr.fixtures.scenes): cue keys, scenes and their checks, the
'*' + fixture merge, the scene book (lookup, cues, editing) and scenes.json."""

import copy
import json
import math
from dataclasses import FrozenInstanceError

import pytest
from PyQt5.QtCore import Qt

from pylzr.core.cues import SPACE_KEY, KeyCue, ModeCue
from pylzr.fixtures import (
    CUE_KEYS, KEEP, AttrKey, PatternRequest, Scene, SceneBook, SceneError, cue_key, load_scenes, parse_cue_key,
    read_scenes, write_scenes,
)
from pylzr.fixtures.jsonio import dumps
from pylzr.fixtures.scenes import STARTER
from pylzr.midi.key_map import key_cue

DATA = {'version': 1, 'scenes': [
    {'name': 'Red', 'fade': 0.5, 'states': {'*': {'power': 'on'}, 'Laser L': {'size': 0.5}}},
    {'name': 'Blue', 'states': {}},
], 'cues': {'L2H0': 'Red'}}


def book(*scenes, **cues):
    return SceneBook(tuple(Scene(name) for name in scenes), cues)


def with_pattern(value):
    """DATA's first scene asking for the pattern `value` (as written in the file)."""
    data = copy.deepcopy(DATA)
    data['scenes'][0]['states']['*']['pattern'] = value
    return data


# ── Cue keys ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize('cue, key', [
    (ModeCue(0, 0), 'L0H0'),
    (ModeCue(2, 0), 'L2H0'),
    (ModeCue(2, 0, True), 'L2H0D'),
    (ModeCue(3, 3, True), 'L3H3D'),
    (KeyCue(0), 'K0'),
    (KeyCue(47, 'ENTER'), 'K47'),
])
def test_cue_keys(cue, key):
    assert cue_key(cue) == key and parse_cue_key(key) == cue


def test_every_cue_key_parses_back():
    assert [cue_key(parse_cue_key(key)) for key in CUE_KEYS] == list(CUE_KEYS)


def test_cue_keys_are_complete_and_in_order():
    assert len(CUE_KEYS) == 79 == len(set(CUE_KEYS))
    assert CUE_KEYS[:4] == ('L0H0', 'L0H1', 'L0H1D', 'L0H2')
    assert CUE_KEYS[CUE_KEYS.index('L3H3D') + 1] == 'K0' and CUE_KEYS[-1] == 'K47'


@pytest.mark.parametrize('text', ['L4H0', 'L0H0D', 'K48', 'K-1', 'k1', 'L2H0d', 'L02H0', 'K07', 'X1', ''])
def test_bad_cue_keys(text):
    with pytest.raises(ValueError, match=r'is not a cue: L<low 0–3>H<high 0–3> \(D for dual mode\) or K<key 0–47>'):
        parse_cue_key(text)


# ── Scenes ───────────────────────────────────────────────────────────────

def test_a_scene_is_tidied():
    scene = Scene('  Red   tunnel ', {' Laser  R': {'size': 1}}, fade=1)
    assert scene.name == 'Red tunnel' and scene.fade == 1.0 and isinstance(scene.fade, float)
    assert scene.targets == ('Laser R',)
    state = scene.states['Laser R']
    assert dict(state) == {AttrKey('size'): 1.0} and isinstance(state[AttrKey('size')], float)


@pytest.mark.parametrize('name, states, fade, where, message', [
    ('', {}, 0, 'name', 'needs a name of 1–32'),
    ('x' * 33, {}, 0, 'name', 'needs a name of 1–32'),
    ('S', {}, -0.5, 'fade', 'from 0 to 60'),
    ('S', {}, 61, 'fade', 'from 0 to 60'),
    ('S', {}, True, 'fade', 'from 0 to 60'),
    ('S', {'': {}}, 0, 'states', 'or a fixture name of 1–32'),
    ('S', {'Laser L': {}, 'laser l': {}}, 0, 'states.laser l', '"laser l" is given twice'),
    ('S', {'*': {'sise': 0.5}}, 0, 'states.*.sise', 'did you mean "size"'),
    ('S', {'*': {'power@b': 'on'}}, 0, 'states.*.power@b', 'belongs to the whole fixture'),
    ('S', {'*': {'size': 2}}, 0, 'states.*.size', 'from 0 to 1'),
    ('S', {'*': {'color': 'pink'}}, 0, 'states.*.color', 'must be one of'),
    ('S', {'*': {'blackout': False}}, 0, 'states.*.blackout', 'is an event'),
    ('S', {'*': {'size': 0.5, 'size@a': 0.6}}, 0, 'states.*.size@a', '"size" is given twice'),
    ('S', {'*': {'x_thing': False}}, 0, 'states.*.x_thing', r'\(an extra\) must be'),
    ('S', {'*': {'x_thing': None}}, 0, 'states.*.x_thing', r'\(an extra\) must be'),
    ('S', {'*': {'pattern': 'tunnel'}}, 0, 'states.*.pattern', 'must be a PatternRequest'),
])
def test_bad_scenes(name, states, fade, where, message):
    with pytest.raises(SceneError, match=message) as info:
        Scene(name, states, fade)
    assert info.value.where == where


@pytest.mark.parametrize('keep', KEEP)
def test_keep_modes(keep):
    assert Scene('S', keep=keep).keep == keep
    assert Scene('S').keep == 'nothing'


@pytest.mark.parametrize('keep', ['some', True])
def test_bad_keep(keep):
    with pytest.raises(SceneError, match='must be one of nothing, layers, everything') as info:
        Scene('S', keep=keep)
    assert info.value.where == 'keep'


def test_state_for_merges_star_with_the_fixture():
    scene = Scene('S', {'*': {'size': 0.5, 'color': 'red'}, 'laser r': {'color': 'blue'}})
    assert scene.state_for('Laser R') == {AttrKey('size'): 0.5, AttrKey('color'): 'blue'}
    assert scene.state_for(' LASER   r ') == scene.state_for('Laser R')


def test_state_for_another_fixture_is_the_star_state():
    scene = Scene('S', {'*': {'size': 0.5}, 'Laser R': {'color': 'blue'}})
    assert scene.state_for('Laser L') == {AttrKey('size'): 0.5}
    assert Scene('S', {'Laser R': {'color': 'blue'}}).state_for('Laser L') == {}


def test_extras_keep_their_form_unchecked():
    tunnel = PatternRequest.of('tunnel')
    scene = Scene('S', {'*': {'x_a': 'water_3', 'x_b': 2, 'x_c': True, 'x_d': tunnel}})
    assert dict(scene.states['*']) == {AttrKey('x_a'): 'water_3', AttrKey('x_b'): 2.0, AttrKey('x_c'): True,
                                       AttrKey('x_d'): tunnel}
    for value in ('Water 3', math.nan):
        with pytest.raises(SceneError, match=r'\(an extra\) must be'):
            Scene('S', {'*': {'x_e': value}})


def test_scene_states_cannot_be_changed():
    scene = Scene('S', {'*': {'size': 0.5}})
    with pytest.raises(TypeError):
        scene.states['*'][AttrKey('size')] = 1.0
    with pytest.raises(TypeError):
        scene.states['Laser L'] = {}
    with pytest.raises(FrozenInstanceError):
        scene.name = 'T'


@pytest.mark.parametrize('written, request_', [
    ({'category': 'tunnel', 'scales': {'energy': 0.8}}, PatternRequest.of('tunnel', energy=0.8)),
    ({'category': 'line'}, PatternRequest.of('line')),
    ({'entry': 'tunnel 3'}, PatternRequest.entry('tunnel 3')),
])
def test_pattern_requests_in_the_file(written, request_):
    loaded = load_scenes(with_pattern(written))
    assert loaded.scene('Red').states['*'][AttrKey('pattern')] == request_
    assert loaded.to_json()['scenes'][0]['states']['*']['pattern'] == written


@pytest.mark.parametrize('written, message', [
    ({'category': 'tunnel', 'entry': 'tunnel 3'}, 'a category or an entry name'),
    ({}, 'a category or an entry name'),
    ({'entry': 'tunnel 3', 'scales': {'energy': 0.5}}, 'scales only go with a category'),
    ({'category': 'tunnel', 'scales': {'energy': 1.5}}, 'from 0 to 1'),
    ({'categroy': 'tunnel'}, r'unknown key "categroy" \(did you mean "category"\?\)'),
])
def test_bad_pattern_requests(written, message):
    with pytest.raises(SceneError, match=message) as info:
        load_scenes(with_pattern(written))
    assert info.value.where == 'scenes[0].states.*.pattern'


# ── The scene book ───────────────────────────────────────────────────────

def test_scene_names_are_unique_ignoring_case():
    with pytest.raises(SceneError, match='"red" is already used') as info:
        book('Red', 'red')
    assert info.value.where == 'scenes[1].name'


def test_finding_a_scene_ignores_case_and_spaces():
    b = book('Red tunnel', 'Blue')
    assert b.scene(' red  TUNNEL ') is b.scenes[0] and b.scene('Green') is None
    assert b.names == ('Red tunnel', 'Blue')


def test_for_cue():
    b = book('Red', 'Blue', L2H0='Red', K17='Blue')
    assert b.for_cue(ModeCue(2, 0)).name == 'Red' and b.for_cue(KeyCue(17, 't')).name == 'Blue'
    assert b.for_cue(ModeCue(1, 1)) is None and b.for_cue(KeyCue(18)) is None


def test_a_dual_cue_falls_back_to_its_plain_scene():
    assert book('Red', L2H0='Red').for_cue(ModeCue(2, 0, True)).name == 'Red'          # ASSUMPTION(Q41)
    assert book('Red', 'Blue', L2H0='Red', L2H0D='Blue').for_cue(ModeCue(2, 0, True)).name == 'Blue'
    assert book('Red', L2H0D='Red').for_cue(ModeCue(2, 0)) is None                      # never the other way


def test_cues_take_the_scenes_spelling():
    assert dict(book('Red tunnel', L2H0=' red  TUNNEL').cues) == {'L2H0': 'Red tunnel'}


def test_adding_and_replacing_scenes():
    b = book('Red', 'Blue', L2H0='Red', K3='Blue')
    added = b.with_scene(Scene('Green'))
    assert added.names == ('Red', 'Blue', 'Green') and b.names == ('Red', 'Blue')
    with pytest.raises(SceneError, match='already used'):
        b.with_scene(Scene('BLUE'))
    renamed = b.with_scene(Scene('Crimson', fade=2), replacing='red')
    assert renamed.names == ('Crimson', 'Blue') and renamed.scene('Crimson').fade == 2.0
    assert dict(renamed.cues) == {'L2H0': 'Crimson', 'K3': 'Blue'}
    with pytest.raises(KeyError, match='no scene called "Green"'):
        b.with_scene(Scene('Green'), replacing='Green')


def test_removing_a_scene_drops_its_cues():
    b = book('Red', 'Blue', L2H0='Red', L3H0='Red', K3='Blue')
    without = b.without('RED')
    assert without.names == ('Blue',) and dict(without.cues) == {'K3': 'Blue'}
    with pytest.raises(KeyError, match='no scene called "Green"'):
        b.without('Green')


def test_setting_and_clearing_cues():
    b = book('Red').with_cue(ModeCue(1, 0), 'red').with_cue('K3', 'Red')
    assert dict(b.cues) == {'L1H0': 'Red', 'K3': 'Red'}
    assert dict(b.with_cue('K3', None).cues) == {'L1H0': 'Red'}
    assert b.with_cue('K4', None) == b                                    # clearing an unmapped cue changes nothing
    with pytest.raises(KeyError, match='no scene called "Blue"'):
        b.with_cue('K4', 'Blue')
    with pytest.raises(ValueError, match='is not a cue'):
        b.with_cue('L9H9', 'Red')


# ── scenes.json ──────────────────────────────────────────────────────────

def test_load_and_round_trip(tmp_path):
    red = Scene('Red tunnel', {'*': {'power': 'on', 'pattern': PatternRequest.of('tunnel', energy=0.8),
                                     'size': 0.6},
                               'Laser R': {'color': 'blue', 'pos_x@b': -0.2}}, fade=0.5)
    cut = Scene('Cut', {'*': {'blackout': True}})
    b = SceneBook((red, cut), {'K3': 'Cut', 'L2H0D': 'Red tunnel', 'L0H0': 'Cut', 'L2H0': 'red tunnel'})
    path = tmp_path / 'fixtures' / 'scenes.json'
    write_scenes(path, b)
    data = json.loads(path.read_text(encoding='utf-8'))
    assert path.read_bytes() == dumps(b.to_json()).encode('utf-8')
    assert list(data['cues']) == ['L0H0', 'L2H0', 'L2H0D', 'K3']
    assert data['scenes'][0]['fade'] == 0.5 and 'fade' not in data['scenes'][1]
    assert data['scenes'][0]['states']['Laser R'] == {'color': 'blue', 'pos_x@b': -0.2}
    assert read_scenes(path) == b


def test_keep_in_the_file(tmp_path):
    accent = Scene('Accent', {'*': {'color@b': 'blue'}}, fade=0.5, keep='layers')
    whole = Scene('Whole', {'*': {'color': 'red'}})
    b = SceneBook((accent, whole))
    data = b.to_json()
    assert list(data['scenes'][0]) == ['name', 'fade', 'keep', 'states'] and data['scenes'][0]['keep'] == 'layers'
    assert 'keep' not in data['scenes'][1]
    path = tmp_path / 'scenes.json'
    write_scenes(path, b)
    assert read_scenes(path) == b


def test_an_empty_book_and_optional_keys():
    assert load_scenes({'version': 1, 'scenes': []}) == SceneBook()
    assert SceneBook().to_json() == {'version': 1, 'scenes': [], 'cues': {}}
    assert load_scenes({'version': 1, 'scenes': [{'name': 'X'}]}).scenes == (Scene('X'),)


@pytest.mark.parametrize('change, where, message', [
    (lambda d: d.pop('version'), '', '"version" is missing'),
    (lambda d: d.update(version=2), '', 'newer PyLZR'),
    (lambda d: d.update(scene=[]), '', r'unknown key "scene" \(did you mean "scenes"\?\)'),
    (lambda d: d['scenes'][0].update(fades=1), 'scenes[0]', r'unknown key "fades" \(did you mean "fade"\?\)'),
    (lambda d: d['scenes'][0].update(keeps='layers'), 'scenes[0]', r'unknown key "keeps" \(did you mean "keep"\?\)'),
    (lambda d: d['scenes'][1].update(name='RED'), 'scenes[1].name', 'already used'),
    (lambda d: d['scenes'][0]['states']['Laser L'].update(size=2), 'scenes[0].states.Laser L.size', 'from 0 to 1'),
    (lambda d: d['cues'].update(L4H0='Red'), 'cues.L4H0', 'is not a cue'),
    (lambda d: d['cues'].update(L2H0='Green'), 'cues.L2H0', 'no scene called "Green"'),
    (lambda d: d['cues'].update(L2H0=3), 'cues.L2H0', 'must be text'),
])
def test_file_errors_name_their_place(change, where, message):
    data = copy.deepcopy(DATA)
    change(data)
    with pytest.raises(SceneError, match=message) as info:
        load_scenes(data)
    assert info.value.where == where


def test_file_errors_name_the_file(tmp_path):
    path = tmp_path / 'scenes.json'
    path.write_text('{"version": 1}', encoding='utf-8')
    with pytest.raises(SceneError, match='"scenes" is missing') as info:
        read_scenes(path)
    assert str(info.value).startswith(str(path))


def test_the_starter_book():
    assert STARTER.names == ('Blackout',)
    assert STARTER.scenes[0].states == {'*': {AttrKey('blackout'): True}}
    assert STARTER.for_cue(ModeCue(0, 0)) is STARTER.scenes[0]
    assert STARTER.for_cue(KeyCue(SPACE_KEY)) is STARTER.scenes[0]
    assert key_cue(Qt.Key_Space).index == SPACE_KEY

"""The scene player (pylzr.show): preparing a scene for a rig (the '*' +
fixture merge, keep modes, what's skipped and listed), and ScenePlayer
(cues, frames, blackout, a new rig or book, logging), alone and driving
DMXOutput."""

import logging

import pytest

from fakes.udp import FakeSocket
from helpers import FakeClock, dmx_packets
from player_rigs import (
    ACCENT, BLACKOUT, BOOK, CALM, EL400, GRUOLIN, L_ONLY, MIXED, PORTABLE, RED, STROBE, TWO, WHITE, keys, rig, zeros,
)
from pylzr.core.app_logger import Tone
from pylzr.core.clock import FrameClock, FrameTime
from pylzr.core.cues import KeyCue, ModeCue
from pylzr.dmx import DMXOutput
from pylzr.fixtures import AttrKey, Rig, Scene, SceneBook
from pylzr.show import ScenePlayer, prepare_scene, render_look

T = FrameTime(0.0, 0, 0.0)       # a cut doesn't depend on the time
NAMES = ('Laser L', 'Laser R')


def expected(r: Rig, states) -> dict[int, int]:
    """The frame for `states`, worked out without the player."""
    return r.render(states)


def red(r: Rig = TWO):
    """Red tunnel's look on `r`: a look to keep from."""
    return prepare_scene(r, RED).states


def own(scene: Scene, names=NAMES) -> dict:
    return {name: scene.state_for(name) for name in names}


def started(r: Rig = TWO, book: SceneBook = BOOK) -> ScenePlayer:
    """A player whose first (dark) frame has been taken."""
    player = ScenePlayer(r, book)
    player.frame(T)
    return player


def playing(scene: Scene, r: Rig = TWO) -> ScenePlayer:
    """A player showing `scene`, its frame taken."""
    player = started(r)
    player.go(scene)
    player.frame(T)
    return player


class BrokenRig(Rig):
    """A rig whose rendering fails `failures` times (forever: None)."""

    def __init__(self, r: Rig, failures: int | None = None):
        super().__init__(r.patch, {GRUOLIN.key: GRUOLIN, EL400.key: EL400})
        self.failures = failures

    def render_fixture(self, name, state, raw_patterns=None):
        if self.failures is None or self.failures > 0:
            if self.failures:
                self.failures -= 1
            raise RuntimeError('renderer bug')
        return super().render_fixture(name, state)


def show_records(caplog, level=None):
    return [r for r in caplog.records if r.name == 'pylzr.show' and (level is None or r.levelno == level)]


# ── prepare_scene ────────────────────────────────────────────────────────

def test_each_fixture_gets_star_with_its_own_over_it():
    p = prepare_scene(TWO, RED)
    common = {'power': 'on', 'pattern': RED.states['*'][AttrKey('pattern')], 'size': 0.6}
    assert dict(p.states['Laser L']) == keys({**common, 'color': 'red'})
    assert dict(p.states['Laser R']) == keys({**common, 'color': 'blue', 'pos_x@b': -0.2})
    assert p.unsupported == {} and p.notes == ()


def test_a_fixture_the_scene_doesnt_name_gets_its_defaults():
    p = prepare_scene(TWO, Scene('Right', {'Laser R': {'color': 'blue'}}))
    assert dict(p.states['Laser L']) == {}
    assert dict(p.states['Laser R']) == keys({'color': 'blue'})
    assert GRUOLIN.render(p.states['Laser L']).values == GRUOLIN.render({}).values     # nothing set: power off


def test_keys_a_fixture_cant_use_are_skipped_and_listed():
    p = prepare_scene(TWO, PORTABLE)
    assert dict(p.states['Laser L']) == keys({'power': 'on', 'size': 0.4})
    assert p.unsupported['Laser L'] == tuple(keys({'color_effect': 0, 'x_other': 0, 'size@c': 0, 'x_bright_scan': 0}))
    assert (logging.INFO, 'Scene "Portable": Laser L can\'t use color_effect, x_other, size@c (skipped)') in p.notes


@pytest.mark.parametrize('key, value, reason', [
    ('x_bright_scan', 'fast', "x_bright_scan must be a number from 0 to 1, not 'fast'"),
    ('x_move_style', 'zigzag', "x_move_style must be one of wrap, gap, not 'zigzag'"),
    ('x_shift_x', 2.0, 'x_shift_x must be a number from -1 to 1, not 2.0'),
])
def test_extras_that_dont_fit_the_fixture_are_skipped_and_listed(key, value, reason):
    p = prepare_scene(TWO, Scene('Odd', {'*': {'power': 'on', key: value, 'x_bright_scan@b': 0.5}}))
    assert dict(p.states['Laser L']) == keys({'power': 'on', 'x_bright_scan@b': 0.5})
    assert p.unsupported['Laser L'] == (AttrKey(key),)
    assert (logging.WARNING, f'Scene "Odd": Laser L skips {key}: {reason}') in p.notes


def test_off_choices_are_kept():
    p = prepare_scene(TWO, Scene('Plain', {'*': {'color_effect': 'none'}}))
    assert 'none' not in GRUOLIN.choices('color_effect')
    assert dict(p.states['Laser L']) == keys({'color_effect': 'none'}) and p.unsupported == {}


def test_a_prepared_state_always_renders_cleanly():
    """On two Gruolins, and on a Gruolin and an EL-400."""
    for r in (TWO, MIXED):
        for scene in BOOK.scenes:
            for shown in (None, red(r)):
                for name, state in prepare_scene(r, scene, shown).states.items():
                    if state is not None:
                        assert r.render_fixture(name, state)[1].unsupported == (), (scene.name, name)


def test_a_target_naming_no_fixture_is_listed_with_its_keys():
    p = prepare_scene(TWO, PORTABLE)
    assert p.unsupported['Laser Q'] == (AttrKey('color'),)
    assert list(p.unsupported) == ['Laser L', 'Laser R', 'Laser Q']
    assert (logging.INFO, 'Scene "Portable": no fixture called "Laser Q" in the patch (skipped)') in p.notes


def test_a_fixture_with_a_patch_problem_is_skipped_and_not_listed():
    r = rig(('Laser L', GRUOLIN.key, 1), ('Laser R', GRUOLIN.key, 37), ('Laser X', GRUOLIN.key, 10))
    assert [problem.name for problem in r.problems] == ['Laser X']
    p = prepare_scene(r, Scene('S', {'*': {'power': 'on'}, 'Laser X': {'color': 'red'}}))
    assert list(p.states) == ['Laser L', 'Laser R'] and p.unsupported == {}


def test_blackout_makes_every_fixture_dark():
    for scene in (BOOK.scene('Blackout'), Scene('Dark', {'*': {'blackout': True, 'size': 0.5, 'x_other': 1}})):
        p = prepare_scene(TWO, scene)
        assert dict(p.states) == {'Laser L': None, 'Laser R': None}
        assert p.unsupported == {} and p.notes == ()


def test_blackout_on_one_fixture():
    p = prepare_scene(TWO, Scene('Half', {'*': {'power': 'on'}, 'Laser R': {'blackout': True}}))
    assert dict(p.states['Laser L']) == keys({'power': 'on'}) and p.states['Laser R'] is None


def test_nothing_playing_is_dark():
    p = prepare_scene(TWO, None)
    assert dict(p.states) == {'Laser L': None, 'Laser R': None}
    assert p.unsupported == {} and p.notes == ()


# ── Keep modes ───────────────────────────────────────────────────────────

def test_keep_nothing_ignores_the_look_shown():
    assert dict(prepare_scene(TWO, CALM, red()).states) == dict(prepare_scene(TWO, CALM).states)


def test_keep_everything_keeps_every_key_the_scene_doesnt_set():
    p = prepare_scene(TWO, WHITE, red())
    for name in NAMES:
        assert dict(p.states[name]) == {**red()[name], **keys({'color': 'white', 'color@b': 'white'})}
    assert p.states['Laser R'][AttrKey('pos_x', 'b')] == -0.2


def test_keep_layers_keeps_the_layers_the_scene_doesnt_touch():
    p = prepare_scene(TWO, ACCENT, red())
    common = {'power': 'on', 'pattern': RED.states['*'][AttrKey('pattern')], 'size': 0.6,
              'pattern@b': ACCENT.states['*'][AttrKey('pattern', 'b')], 'color@b': 'blue'}
    assert dict(p.states['Laser L']) == keys({**common, 'color': 'red'})
    assert dict(p.states['Laser R']) == keys({**common, 'color': 'blue'})      # its pos_x@b is gone: layer b touched


def test_keep_layers_resets_the_rest_of_a_touched_layer():
    shown = {'Laser L': keys({'power': 'on', 'size': 0.5, 'size@b': 0.25, 'pos_x@b': -0.2})}
    p = prepare_scene(TWO, ACCENT, shown)
    assert dict(p.states['Laser L']) == {**keys({'power': 'on', 'size': 0.5}), **ACCENT.states['*']}


def test_keep_layers_keeps_whole_fixture_settings_unless_set():
    shown = {'Laser L': keys({'power': 'on', 'color': 'red'})}
    assert prepare_scene(TWO, ACCENT, shown).states['Laser L'][AttrKey('power')] == 'on'
    off = Scene('Off b', {'*': {'power': 'off', 'color@b': 'green'}}, keep='layers')
    assert dict(prepare_scene(TWO, off, shown).states['Laser L']) == keys(
        {'power': 'off', 'color': 'red', 'color@b': 'green'})


LOOK_AB = {'Laser L': keys({'power': 'on', 'color': 'red', 'size@b': 0.3, 'color@b': 'blue'})}


def test_a_bad_extra_still_touches_its_layer():
    p = prepare_scene(TWO, Scene('Odd b', {'*': {'x_bright_scan@b': 'fast'}}, keep='layers'), LOOK_AB)
    assert dict(p.states['Laser L']) == keys({'power': 'on', 'color': 'red'})
    assert p.unsupported['Laser L'] == (AttrKey('x_bright_scan', 'b'),)


def test_another_lasers_extra_touches_no_layer():
    p = prepare_scene(TWO, Scene('Other b', {'*': {'x_other@b': 1}}, keep='layers'), LOOK_AB)
    assert dict(p.states['Laser L']) == LOOK_AB['Laser L']
    assert p.unsupported['Laser L'] == (AttrKey('x_other', 'b'),)


@pytest.mark.parametrize('scene', [ACCENT, WHITE], ids=['layers', 'everything'])
def test_keeping_over_dark_keeps_nothing(scene):
    for shown in ({'Laser L': None, 'Laser R': None}, None):
        states = prepare_scene(TWO, scene, shown).states
        assert {name: dict(state) for name, state in states.items()} == own(scene)


def test_kept_keys_a_fixture_cant_use_are_dropped_unlisted():
    p = prepare_scene(MIXED, WHITE, red(TWO))                       # Laser R is now an EL-400
    assert dict(p.states['Laser R']) == keys({'pattern': RED.states['*'][AttrKey('pattern')], 'color': 'white'})
    assert p.unsupported == {'Laser R': (AttrKey('color', 'b'),)}
    assert p.notes == ((logging.INFO, 'Scene "All white": Laser R can\'t use color@b (skipped)'),)


def test_blackout_in_a_keep_scene_is_dark():
    for keep in ('layers', 'everything'):
        p = prepare_scene(TWO, Scene('Dark', {'*': {'blackout': True}}, keep=keep), red())
        assert dict(p.states) == {'Laser L': None, 'Laser R': None}


# ── ScenePlayer ──────────────────────────────────────────────────────────

def test_a_new_player_starts_dark():
    player = ScenePlayer(TWO, BOOK)
    assert player.frame(T) == zeros(1, 72)
    assert player.frame(T) is None
    assert dict(player.shown) == {'Laser L': None, 'Laser R': None} and player.current is None


def test_go_shows_the_scene_at_the_next_frame():
    player = started()
    player.go(RED)
    assert player.frame(T) == expected(TWO, own(RED))
    assert sorted(expected(TWO, own(RED))) == list(range(1, 73))
    assert player.frame(T) is None
    assert player.current is RED


def test_go_renders_nothing_until_the_next_frame():
    player = started(BrokenRig(TWO))
    player.go(RED)                                  # doesn't raise
    with pytest.raises(RuntimeError, match='renderer bug'):
        player.frame(T)


def test_every_go_is_a_change():
    player = started()
    player.go(CALM)
    first = player.frame(T)
    player.go(CALM)
    assert first is not None and player.frame(T) == first


@pytest.mark.parametrize('cue, scene', [
    (ModeCue(2, 0), RED), (ModeCue(1, 1, dual=True), CALM), (KeyCue(17), STROBE),
], ids=['mode', 'dual falls back', 'key'])
def test_a_cue_plays_its_scene(cue, scene):
    player = started()
    player.on_cue(cue)
    assert player.current is scene
    assert player.frame(T) == expected(TWO, own(scene))


def test_a_cue_with_no_scene_holds_the_look():
    player = playing(RED)
    player.on_cue(ModeCue(1, 2))
    assert player.frame(T) is None and player.current is RED


def test_a_cue_with_no_scene_is_logged_once_per_key(caplog):
    player = started()
    with caplog.at_level(logging.DEBUG, logger='pylzr'):
        player.on_cue(ModeCue(1, 2))
        player.on_cue(ModeCue(1, 2))
        player.on_cue(KeyCue(3))
        assert [r.getMessage() for r in show_records(caplog)] == [
            'Scene: nothing for L1H2 (the look holds)', 'Scene: nothing for K3 (the look holds)']
        player.set_book(BOOK)
        player.on_cue(ModeCue(1, 2))
    assert len(show_records(caplog, logging.DEBUG)) == 3


def test_a_scene_change_is_logged(caplog):
    player = started()
    with caplog.at_level(logging.DEBUG, logger='pylzr'):
        player.on_cue(ModeCue(2, 0, dual=True))
    [record] = show_records(caplog)
    assert (record.levelno, record.getMessage(), record.tone) == (logging.INFO, 'Scene: Red tunnel (L2H0D)', Tone.MODE)


def test_the_cue_that_played_the_scene_is_kept():
    player = started()
    assert player.cue is None
    player.on_cue(ModeCue(2, 0))
    assert player.cue == 'L2H0'
    player.on_cue(ModeCue(2, 0, dual=True))                  # no scene of its own: Red tunnel, through L2H0
    assert (player.cue, player.current) == ('L2H0D', RED)
    player.on_cue(ModeCue(1, 2))                             # no scene: the look holds, and so does the cue
    assert (player.cue, player.current) == ('L2H0D', RED)
    player.go(CALM)                                          # not a cue
    assert (player.cue, player.current) == (None, CALM)
    player.on_cue(KeyCue(17))
    assert player.cue == 'K17'
    player.blackout()
    assert player.cue is None


def test_blackout_is_dark_at_the_next_frame_and_forgets_the_scene():
    player = playing(RED)
    player.blackout()
    assert player.frame(T) == zeros(1, 72)
    assert player.current is None and player.unsupported() == {}


def test_a_scene_after_a_blackout_plays():
    player = playing(RED)
    player.blackout()
    player.on_cue(ModeCue(1, 1))
    assert player.frame(T) == expected(TWO, own(CALM))


def test_a_removed_fixture_goes_to_zero_once():
    player = playing(CALM)
    player.set_rig(L_ONLY)
    assert player.frame(T) == {**expected(L_ONLY, own(CALM, ['Laser L'])), **zeros(37, 72)}
    assert player.frame(T) is None
    player.go(RED)
    assert sorted(player.frame(T)) == list(range(1, 37))


def test_a_moved_fixture_zeros_its_old_channels():
    moved = rig(('Laser L', GRUOLIN.key, 1), ('Laser R', GRUOLIN.key, 101))
    player = playing(CALM)
    player.set_rig(moved)
    assert player.frame(T) == {**zeros(37, 72), **expected(moved, own(CALM))}
    assert sorted(expected(moved, own(CALM)))[36:] == list(range(101, 137))


def test_a_fixture_given_a_problem_goes_to_zero():
    broken = rig(('Laser L', GRUOLIN.key, 1), ('Laser R', 'nobody/nothing', 37))
    player = playing(CALM)
    player.set_rig(broken)
    assert list(player.shown) == ['Laser L']
    assert player.frame(T) == {**expected(L_ONLY, own(CALM, ['Laser L'])), **zeros(37, 72)}


def test_an_added_fixture_plays_the_current_scene():
    player = playing(CALM, L_ONLY)
    player.set_rig(TWO)
    assert player.frame(T) == expected(TWO, own(CALM))


def test_a_new_rig_prepares_the_scene_again():
    player = playing(RED)
    player.set_rig(MIXED)
    assert player.unsupported()['Laser R'] == tuple(keys({'power': 0, 'size': 0, 'pos_x@b': 0}))
    el400_state = keys({'pattern': RED.states['*'][AttrKey('pattern')], 'color': 'blue'})
    assert player.frame(T) == {**zeros(46, 72),
                               **expected(MIXED, {'Laser L': RED.state_for('Laser L'), 'Laser R': el400_state})}


def test_a_new_book_plays_the_edited_scene():
    player = playing(CALM)
    blue = Scene('Calm', {'*': {**{str(k): v for k, v in CALM.states['*'].items()}, 'color': 'blue'}})
    player.set_book(BOOK.with_scene(blue, replacing='Calm'))
    assert player.frame(T) == expected(TWO, own(blue))
    assert player.current is blue


def test_a_new_book_without_the_scene_holds_the_look():
    player = playing(CALM)
    player.set_book(BOOK.without('Calm'))
    assert player.frame(T) is None and player.current is CALM
    player.on_cue(ModeCue(2, 0))
    assert player.frame(T) == expected(TWO, own(RED))


def test_a_new_book_while_dark_changes_nothing():
    player = started()
    player.set_book(BOOK.without('Calm'))
    assert player.frame(T) is None


def test_unsupported_is_for_the_scene_playing():
    player = started()
    player.go(PORTABLE)
    assert list(player.unsupported()) == ['Laser L', 'Laser R', 'Laser Q']
    with pytest.raises(TypeError):
        player.unsupported()['Laser L'] = ()
    player.go(CALM)
    assert player.unsupported() == {}


def test_skipped_keys_are_logged_once_per_scene_and_fixture(caplog):
    player = started()
    with caplog.at_level(logging.DEBUG, logger='pylzr'):
        player.go(PORTABLE)
        player.go(PORTABLE)
        assert [(r.levelno, r.getMessage()) for r in show_records(caplog)] == [
            (logging.INFO, 'Scene "Portable": Laser L can\'t use color_effect, x_other, size@c (skipped)'),
            (logging.WARNING, 'Scene "Portable": Laser L skips x_bright_scan: x_bright_scan must be a number '
                              "from 0 to 1, not 'fast'"),
            (logging.INFO, 'Scene "Portable": Laser R can\'t use color_effect, x_other, size@c (skipped)'),
            (logging.WARNING, 'Scene "Portable": Laser R skips x_bright_scan: x_bright_scan must be a number '
                              "from 0 to 1, not 'fast'"),
            (logging.INFO, 'Scene "Portable": no fixture called "Laser Q" in the patch (skipped)'),
        ]
        player.go(Scene('Portable 2', PORTABLE.states))
    assert len(show_records(caplog)) == 10


def test_a_failing_render_is_tried_again_next_frame():
    player = playing(CALM)
    player.set_rig(BrokenRig(L_ONLY, failures=1))
    with pytest.raises(RuntimeError):
        player.frame(T)
    assert player.frame(T) == {**expected(L_ONLY, own(CALM, ['Laser L'])), **zeros(37, 72)}


# ── Keep modes in the player ─────────────────────────────────────────────

def test_a_keep_scene_plays_over_the_look_shown():
    player = playing(RED)
    player.on_cue(KeyCue(20))
    merged = prepare_scene(TWO, ACCENT, red()).states
    assert dict(player.shown) == dict(merged)
    assert player.frame(T) == expected(TWO, merged)


def test_keep_scenes_build_on_each_other():
    player = playing(RED)
    player.go(ACCENT)
    player.go(WHITE)
    assert dict(player.shown['Laser L']) == keys({
        'power': 'on', 'pattern': RED.states['*'][AttrKey('pattern')], 'color': 'white', 'size': 0.6,
        'pattern@b': ACCENT.states['*'][AttrKey('pattern', 'b')], 'color@b': 'white'})
    assert player.frame(T) == expected(TWO, player.shown)


def test_after_a_blackout_a_keep_scene_keeps_nothing():
    """ASSUMPTION(Q47): a blackout leaves nothing to keep."""
    player = playing(RED)
    player.blackout()
    player.go(ACCENT)
    assert {name: dict(state) for name, state in player.shown.items()} == own(ACCENT)
    frame = player.frame(T)
    assert frame == expected(TWO, own(ACCENT)) and frame[1] == 0          # power unset: off


def test_an_edited_keep_scene_goes_over_the_same_look_again():
    player = playing(RED)
    player.go(Scene('Flash', {'*': {'color': 'white', 'strobe': 0.5}}, keep='everything'))
    assert player.shown['Laser L'][AttrKey('strobe')] == 0.5
    player.set_book(BOOK.with_scene(Scene('Flash', {'*': {'color': 'white'}}, keep='everything')))
    assert dict(player.shown['Laser L']) == {**red()['Laser L'], AttrKey('color'): 'white'}


def test_a_new_rig_keeps_the_look_by_fixture_name():
    player = playing(RED)
    player.go(ACCENT)
    before = dict(player.shown['Laser R'])
    player.set_rig(rig(('Laser L', GRUOLIN.key, 1), ('Laser R', GRUOLIN.key, 101), ('Laser N', GRUOLIN.key, 201)))
    assert dict(player.shown['Laser R']) == before
    assert dict(player.shown['Laser N']) == ACCENT.state_for('Laser N')
    frame = player.frame(T)
    assert frame[101] == 255 and frame[201] == 0                           # Laser R kept power on; Laser N had none


def test_render_look_is_what_the_player_sends():
    for r in (TWO, MIXED):
        for scene in (RED, BLACKOUT, PORTABLE):
            player = ScenePlayer(r, BOOK)
            player.go(scene)
            assert render_look(r, prepare_scene(r, scene).states) == player.frame(T), scene.name
        dark = render_look(r, prepare_scene(r, BLACKOUT).states)
        assert dark == zeros(1, 36 + r.renderer('Laser R').footprint)          # every fixture's footprint at 0
    assert render_look(TWO, {}) == {}


# ── With DMXOutput ───────────────────────────────────────────────────────

@pytest.fixture
def dmx(qapp):
    output = DMXOutput(socket_factory=FakeSocket, clock=FrameClock(now=FakeClock()))
    yield output
    output.close()


def test_the_player_drives_dmx_output(dmx):
    player = ScenePlayer(TWO, BOOK)
    dmx.set_frame_source(player.frame)
    dmx.set_cue_handler(player.on_cue)
    dmx.start()
    assert dmx_packets()[0]['data'] == bytes(512)
    dmx.send(ModeCue(2, 0))
    dmx._tick()
    red_frame = expected(TWO, own(RED))
    assert dmx_packets()[-1]['data'] == bytes(red_frame[c] for c in range(1, 73)) + bytes(440)
    dmx._tick()
    assert dmx_packets()[-1]['data'] == dmx_packets()[-2]['data']


def test_content_never_trips_the_source_failure_stop(dmx, caplog):
    odd = Scene('Odd', {'*': {'power': 'on', 'x_bright_scan': 'fast', 'x_other': 1}, 'Laser Q': {'color': 'red'}})
    player = ScenePlayer(TWO, SceneBook((odd,), {'L2H0': 'Odd'}))
    dmx.set_frame_source(player.frame)
    dmx.set_cue_handler(player.on_cue)
    with caplog.at_level(logging.DEBUG, logger='pylzr'):
        dmx.start()
        dmx.send(ModeCue(2, 0))
        for _ in range(5):
            dmx._tick()
    assert not dmx._panicked
    assert not [r for r in caplog.records if 'frame source failed' in r.getMessage()]
    assert dmx_packets()[-1]['data'][0] == 255                         # Odd's power on went out

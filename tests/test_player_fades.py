"""Fades in the scene player (pylzr.show, Task 18): blend in attribute
space, a fade from the look on the laser rendered every frame, what cuts
(dark both ways), a cue, a blackout, a new rig or book mid-fade, timing
by frame seconds; driving DMXOutput; and the golden fade sequence.

To regenerate the golden file (on purpose, and say so in the commit):
    PYLZR_UPDATE_GOLDEN=1 pytest tests/test_player_fades.py
"""

import json
import os
import statistics
import time
from dataclasses import replace
from pathlib import Path

import pytest

from fakes.udp import FakeSocket
from helpers import FakeClock, dmx_packets
from player_rigs import (
    FADE_BOOK, FLASH, GLIDE, GRUOLIN, MIXED, RED_SCAN, TWO, keys, rig, runs, zeros,
)
from pylzr.core.clock import FrameClock, FrameTime
from pylzr.core.cues import KeyCue
from pylzr.dmx import DMXOutput
from pylzr.dmx.dmx_output import SOURCE_BUDGET_MS
from pylzr.fixtures import AttrKey, Rig, Scene, SceneBook, parse_cue_key
from pylzr.fixtures.jsonio import dumps
from pylzr.show import ScenePlayer, blend, prepare_scene

GOLDEN = Path(__file__).parent / 'golden' / 'scenes_fade.json'
NAMES = ('Laser L', 'Laser R')
SIZE, SCAN = AttrKey('size'), AttrKey('scan_speed')


def T(seconds: float) -> FrameTime:
    return FrameTime(seconds, round(seconds * 40), 0.025)


def at(player: ScenePlayer, seconds: float) -> dict[int, int] | None:
    return player.frame(T(seconds))


def target(scene: Scene, r: Rig = TWO, shown=None) -> dict:
    return dict(prepare_scene(r, scene, shown).states)


def blended(start: dict, end: dict, p: float, r: Rig = TWO) -> dict:
    """The states `p` of the way from `start` to `end`, fixture by fixture."""
    return {name: blend(r.renderer(name), start.get(name), state, p) for name, state in end.items()}


def dmx(states: dict, r: Rig = TWO) -> dict[int, int]:
    return r.render(states)


def gliding(r: Rig = TWO) -> ScenePlayer:
    """Red scan on the laser (its frame taken at 9.975), then go(Glide): its
    first frame is the next one taken."""
    player = ScenePlayer(r, FADE_BOOK)
    player.go(RED_SCAN)
    at(player, 9.975)
    player.go(GLIDE)
    return player


RED_LOOK, GLIDE_LOOK = target(RED_SCAN), target(GLIDE)


# ── blend ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('p', [0.0, 0.25, 1.0])
def test_numbers_move_in_a_straight_line(p):
    start = keys({'size': 0.6, 'pos_x@b': -0.2})
    end = keys({'size': 0.2, 'pos_x@b': 0.6})
    state = blend(GRUOLIN, start, end, p)
    assert state[SIZE] == pytest.approx(0.6 - 0.4 * p)
    assert state[AttrKey('pos_x', 'b')] == pytest.approx(-0.2 + 0.8 * p)


def test_everything_else_switches_at_the_start():
    start = RED_LOOK['Laser L'] | keys({'x_move_style': 'wrap'})
    end = GLIDE_LOOK['Laser L'] | keys({'power': 'off', 'x_move_style': 'gap'})
    state = blend(GRUOLIN, start, end, 0.0)
    for key in ('color', 'pattern', 'power', 'x_move_style'):
        assert state[AttrKey(key)] == end[AttrKey(key)], key
    assert state[SIZE] == 0.6                                              # the numbers haven't moved yet


def test_numeric_extras_move():
    start = keys({'x_bright_scan': 0.2, 'x_shift_x': -1.0})
    end = keys({'x_bright_scan': 0.6, 'x_shift_x': 1.0})
    state = blend(GRUOLIN, start, end, 0.5)
    assert state[AttrKey('x_bright_scan')] == pytest.approx(0.4)
    assert state[AttrKey('x_shift_x')] == pytest.approx(0.0)


def test_a_key_on_one_side_switches_at_the_start():
    # ASSUMPTION(Q48): no default exists in attribute space to fade to or from
    state = blend(GRUOLIN, keys({'size': 0.6, 'pos_x@b': -0.2}), keys({'size': 0.2, 'zoom': 0.8}), 0.0)
    assert dict(state) == keys({'size': 0.6, 'zoom': 0.8})


def test_a_start_value_that_doesnt_fit_switches():
    state = blend(GRUOLIN, keys({'size': -0.5}), keys({'size': 0.5}), 0.5)
    assert state[SIZE] == 0.5


def test_dark_on_either_side_is_the_target():
    end = GLIDE_LOOK['Laser L']
    assert blend(GRUOLIN, None, end, 0.0) is end
    assert blend(GRUOLIN, RED_LOOK['Laser L'], None, 0.5) is None


# ── Fades in the player ──────────────────────────────────────────────────

def test_a_fade_starts_at_the_next_frame_and_ends_on_time():
    player = gliding()
    for seconds, p in ((10.0, 0.0), (10.5, 0.5)):
        assert at(player, seconds) == dmx(blended(RED_LOOK, GLIDE_LOOK, p))
        assert player.fading
    assert at(player, 11.0) == dmx(GLIDE_LOOK)
    assert not player.fading
    assert at(player, 11.025) is None


def test_every_frame_of_a_fade_is_sent():
    player = gliding()
    frames = [at(player, 10 + i / 40) for i in range(41)]
    assert None not in frames
    assert frames[-1] == dmx(GLIDE_LOOK)
    assert at(player, 11.025) is None


def test_dt_jitter_doesnt_change_a_fades_length():
    player = gliding()
    times = (10.0, 10.04, 10.31, 10.62, 10.999, 11.0003)
    for i, seconds in enumerate(times):
        frame = player.frame(FrameTime(seconds, i, 0.3 if i % 2 else 0.001))        # frame and dt: nonsense
        assert frame == dmx(blended(RED_LOOK, GLIDE_LOOK, min(1.0, seconds - 10.0))), seconds
        assert player.fading == (seconds < 11.0)
    assert player.frame(FrameTime(11.1, 6, 0.1)) is None


def test_displayed_is_the_look_on_the_laser():
    player = gliding()
    at(player, 10.0)
    at(player, 10.5)
    assert player.displayed['Laser L'][SIZE] == pytest.approx(0.4)
    assert player.displayed == blended(RED_LOOK, GLIDE_LOOK, 0.5)
    assert dict(player.shown) == GLIDE_LOOK


def test_a_cue_mid_fade_fades_from_the_look_on_the_laser():
    player = gliding()
    at(player, 10.0)
    at(player, 10.5)
    player.go(RED_SCAN)                                                     # a cut: Red scan at once
    assert at(player, 10.525) == dmx(RED_LOOK)

    slow_red = replace(RED_SCAN, name='Slow red', fade=1.0)
    player = gliding()
    at(player, 10.0)
    at(player, 10.5)
    laser = dict(player.displayed)
    player.go(slow_red)
    assert at(player, 10.5) == dmx(blended(laser, RED_LOOK, 0.0))
    assert at(player, 11.0) == dmx(blended(laser, RED_LOOK, 0.5))
    assert at(player, 11.5) == dmx(RED_LOOK)


def test_a_keep_scene_mid_fade_keeps_the_target_and_fades_from_the_laser():
    player = gliding()
    at(player, 10.0)
    at(player, 10.5)
    laser = dict(player.displayed)
    player.go(FLASH)
    flash = target(FLASH, shown=GLIDE_LOOK)                                 # Flash over Glide's target
    assert flash['Laser L'][SCAN] == 0.8
    at(player, 10.5)
    assert at(player, 10.75) == dmx(blended(laser, flash, 0.5))
    assert player.displayed['Laser L'][SIZE] == pytest.approx(0.7)          # 0.4 → 1.0
    assert player.displayed['Laser L'][SCAN] == pytest.approx(0.65)         # 0.5 → 0.8, kept from Glide's target
    assert at(player, 11.0) == dmx(flash)
    assert not player.fading


def test_the_scene_playing_doesnt_restart_its_fade():
    player = gliding()
    at(player, 10.0)
    at(player, 10.25)
    player.go(GLIDE)
    assert at(player, 10.5) == dmx(blended(RED_LOOK, GLIDE_LOOK, 0.5))
    assert at(player, 11.0) == dmx(GLIDE_LOOK)
    assert not player.fading


def test_the_first_scene_cuts():
    player = ScenePlayer(TWO, FADE_BOOK)
    assert at(player, 0.0) == zeros(1, 72)
    player.go(GLIDE)
    assert at(player, 0.025) == dmx(GLIDE_LOOK)
    assert not player.fading
    assert at(player, 0.05) is None


def test_a_scene_after_a_blackout_cuts():
    player = ScenePlayer(TWO, FADE_BOOK)
    player.go(RED_SCAN)
    at(player, 0.0)
    player.blackout()
    player.go(GLIDE)
    assert at(player, 0.025) == dmx(GLIDE_LOOK)
    assert not player.fading


def test_a_blackout_mid_fade_is_dark_at_once():
    player = gliding()
    at(player, 10.0)
    at(player, 10.5)
    player.blackout()
    assert not player.fading
    assert at(player, 10.525) == zeros(1, 72)
    assert at(player, 10.55) is None


def test_a_fade_to_a_blackout_scene_cuts():
    player = gliding()
    at(player, 10.0)
    player.go(Scene('Fade out', {'*': {'blackout': True}}, fade=2.0))
    assert not player.fading
    assert at(player, 10.025) == zeros(1, 72)
    assert at(player, 10.05) is None


def test_a_clock_restart_mid_fade_starts_it_again():
    player = gliding()
    at(player, 10.0)
    halfway = at(player, 10.5)
    laser = dict(player.displayed)
    assert at(player, 0.1) == halfway                                       # DMXOutput.start(): p 0 from the laser
    assert at(player, 0.6) == dmx(blended(laser, GLIDE_LOOK, 0.5))
    assert player.fading
    assert at(player, 1.1) == dmx(GLIDE_LOOK)
    assert not player.fading


class FlakyRig(Rig):
    """A rig whose rendering fails while `broken`."""

    def __init__(self, r: Rig):
        super().__init__(r.patch, {GRUOLIN.key: GRUOLIN})
        self.broken = False

    def render_fixture(self, name, state, raw_patterns=None):
        if self.broken:
            raise RuntimeError('renderer bug')
        return super().render_fixture(name, state)


def test_a_failing_render_mid_fade_keeps_its_length():
    flaky = FlakyRig(TWO)
    player = gliding(flaky)
    at(player, 10.0)
    before = dict(player.displayed)
    flaky.broken = True
    with pytest.raises(RuntimeError):
        at(player, 10.5)
    assert dict(player.displayed) == before
    flaky.broken = False
    assert at(player, 10.525) == dmx(blended(RED_LOOK, GLIDE_LOOK, 0.525))
    assert at(player, 11.0) == dmx(GLIDE_LOOK)
    assert not player.fading


def test_a_new_rig_mid_fade_keeps_its_timing():
    moved = rig(('Laser L', GRUOLIN.key, 1), ('Laser R', GRUOLIN.key, 101), ('Laser N', GRUOLIN.key, 201))
    player = gliding()
    at(player, 10.0)
    at(player, 10.25)
    player.set_rig(moved)
    new = target(GLIDE, moved)
    states = blended(RED_LOOK, new, 0.5, moved)
    assert states['Laser N'] == new['Laser N']                              # new to the patch: nothing to fade from
    assert at(player, 10.5) == dmx(states, moved) | zeros(37, 72)
    assert at(player, 10.75) == dmx(blended(RED_LOOK, new, 0.75, moved), moved)        # 37–72 at 0 once
    assert at(player, 11.0) == dmx(new, moved)
    assert not player.fading


def test_a_new_book_mid_fade_fades_on_to_the_edited_scene():
    edited = Scene('Glide', {'*': {**{str(k): v for k, v in GLIDE.states['*'].items()}, 'size': 0.0}}, fade=3.0)
    player = gliding()
    at(player, 10.0)
    at(player, 10.25)
    player.set_book(FADE_BOOK.with_scene(edited, replacing='Glide'))
    new = target(edited)
    assert at(player, 10.5) == dmx(blended(RED_LOOK, new, 0.5))
    assert player.displayed['Laser L'][SIZE] == pytest.approx(0.3)          # 0.6 → 0.0
    assert at(player, 11.0) == dmx(new)                                     # the fade's own timing, not 3 s
    assert not player.fading


def test_a_new_type_mid_fade_switches_what_doesnt_fit():
    player = gliding()
    at(player, 10.0)
    at(player, 10.25)
    player.set_rig(MIXED)                                                   # Laser R is now an EL-400
    for seconds in (10.5, 10.75, 11.0):
        assert at(player, seconds) is not None
        for name, state in player.displayed.items():
            assert MIXED.render_fixture(name, state)[1].unsupported == (), (seconds, name)
    assert player.displayed == target(GLIDE, MIXED)
    assert not player.fading


# ── With DMXOutput ───────────────────────────────────────────────────────

def size_channel() -> int:
    """Laser L's size channel: the one that differs between two sizes."""
    lit = keys({'power': 'on', 'size': 0.2})
    a = TWO.render({'Laser L': lit})
    b = TWO.render({'Laser L': lit | {SIZE: 0.8}})
    (channel,) = [c for c in a if a[c] != b[c]]
    return channel


def test_a_fade_through_dmx_output(qapp):
    clock = FakeClock()
    output = DMXOutput(socket_factory=FakeSocket, clock=FrameClock(now=clock))
    try:
        player = ScenePlayer(TWO, FADE_BOOK)
        output.set_frame_source(player.frame)
        output.set_cue_handler(player.on_cue)
        output.start()
        output.send(KeyCue(31))                                             # Red scan, a cut
        clock.t += 0.025
        output._tick()
        output.send(KeyCue(30))                                             # Glide, 1 s
        channel = size_channel() - 1
        sizes = []
        for _ in range(41):
            clock.t += 0.025
            output._tick()
            sizes.append(dmx_packets()[-1]['data'][channel])
        red, glide = dmx(RED_LOOK), dmx(GLIDE_LOOK)
        assert sizes[0] == red[channel + 1] and sizes[-1] == glide[channel + 1]
        assert sizes == sorted(sizes, reverse=sizes[0] > sizes[-1])         # 0.6 → 0.2, never back
        assert len(set(sizes)) > 30                                         # a glide, not a jump
        assert dmx_packets()[-1]['data'][:72] == bytes(glide[c] for c in range(1, 73))
        clock.t += 0.025
        output._tick()
        assert dmx_packets()[-1]['data'] == dmx_packets()[-2]['data']
    finally:
        output.close()


def test_a_fade_stays_inside_the_source_budget(qapp):
    """Each pull timed with the real clock. The median, with a tenfold
    margin: a busy machine's pauses land on single frames and are no cost of
    the player's (the worst frame made this test fail 19 times in 300 under
    load, Task 19)."""
    slow = replace(GLIDE, name='Slow glide', fade=60.0)
    output = DMXOutput(socket_factory=FakeSocket)                           # the real clock
    player = ScenePlayer(TWO, SceneBook((RED_SCAN, slow), {'K30': 'Slow glide', 'K31': 'Red scan'}))
    pulls: list[float] = []

    def timed(t):
        start = time.perf_counter()
        values = player.frame(t)
        pulls.append(time.perf_counter() - start)
        return values
    try:
        output.set_frame_source(timed)
        output.set_cue_handler(player.on_cue)
        output.start()
        output.send(KeyCue(31))
        output._tick()
        output.send(KeyCue(30))
        del pulls[:]
        for _ in range(80):
            output._tick()
        assert player.fading and len(pulls) == 80
        assert statistics.median(pulls) * 1000 < SOURCE_BUDGET_MS / 10
    finally:
        output.close()


# ── Golden ───────────────────────────────────────────────────────────────

STEPS: list[tuple[float, str, str | None]] = [
    (0.0, 'a new player', None),
    (0.025, 'cue K31: Red scan (a cut)', 'K31'),
    (0.05, 'cue K30: Glide (fade 1 s)', 'K30'),
    (0.55, 'tick: halfway', None),
    (1.05, 'tick: Glide', None),
    (1.075, 'tick: nothing changes', None),
    (1.1, 'cue K31: Red scan (a cut)', 'K31'),
    (1.125, 'cue K30: Glide (fade 1 s)', 'K30'),
    (1.625, 'tick: halfway', None),
    (1.65, 'cue K32: Flash (keep everything, fade 0.5 s) from the halfway look', 'K32'),
    (1.9, 'tick: halfway', None),
    (2.15, 'tick: Flash over Glide', None),
    (2.175, 'tick: nothing changes', None),
    (2.2, 'cue K46: Blackout', 'K46'),
]


def play() -> list[dict]:
    player = ScenePlayer(TWO, FADE_BOOK)
    steps = []
    for seconds, text, cue in STEPS:
        if cue is not None:
            player.on_cue(parse_cue_key(cue))
        frame = at(player, seconds)
        steps.append({'t': seconds, 'do': text, 'scene': None if player.current is None else player.current.name,
                      'frame': runs(frame, player.rig)})
    return steps


def test_fade_sequence_matches_golden():
    actual = {'steps': play()}
    if os.environ.get('PYLZR_UPDATE_GOLDEN'):
        GOLDEN.write_text(dumps(actual), encoding='utf-8', newline='\n')
        pytest.skip(f'golden file updated: {GOLDEN}')
    golden = json.loads(GOLDEN.read_text(encoding='utf-8'))
    assert len(actual['steps']) == len(golden['steps'])
    for i, (got, want) in enumerate(zip(actual['steps'], golden['steps'], strict=True), start=1):
        assert got == want, f'step {i}: {got["do"]}'

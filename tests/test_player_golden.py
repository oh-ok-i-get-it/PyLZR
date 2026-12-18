"""Golden frames of the scene player: a fixed sequence of cues and changes
on two Gruolins, then on a Gruolin and an EL-400, and the frame each step
sends, stored in tests/golden/scenes_cut.json and compared exactly. A
frame is written as runs of channels ("1-36": its 36 values), split where a
fixture starts. A change to the player, the renderer or the bindings that
alters what the lasers receive shows up here, value by value.

If a change is MEANT to alter the output, regenerate and review the diff:

    PYLZR_UPDATE_GOLDEN=1 pytest tests/test_player_golden.py
"""

import json
import os
from pathlib import Path

import pytest
from player_rigs import BOOK, CALM, EL400, GRUOLIN, TWO, rig

from pylzr.core.clock import FrameTime
from pylzr.fixtures import Rig, Scene, parse_cue_key
from pylzr.fixtures.jsonio import dumps
from pylzr.show import ScenePlayer

GOLDEN = Path(__file__).parent / 'golden' / 'scenes_cut.json'

MOVED = rig(('Laser R', GRUOLIN.key, 101), ('Laser E', EL400.key, 201))
BLUE_CALM = BOOK.with_scene(
    Scene('Calm', {'*': {**{str(k): v for k, v in CALM.states['*'].items()}, 'color': 'blue'}}), replacing='Calm')

# (what the step does, as written in the file; what it does to the player)
STEPS = [
    ('a new player on two Gruolins', None),
    ('tick', None),
    ('cue L2H0', 'L2H0'),
    ('tick', None),
    ('cue K20 (keep layers)', 'K20'),
    ('cue K21 (keep everything)', 'K21'),
    ('cue L1H2 (no scene)', 'L1H2'),
    ('cue L1H1D (falls back to L1H1)', 'L1H1D'),
    ('cue K17', 'K17'),
    ('cue L3H3', 'L3H3'),
    ('cue K46', 'K46'),
    ('cue L2H0', 'L2H0'),
    ('blackout()', lambda player: player.blackout()),
    ('cue K20 over dark', 'K20'),
    ('cue L1H1', 'L1H1'),
    ('set_rig: Laser R (Gruolin) at 101, Laser E (EL-400) at 201, Laser L gone',
     lambda player: player.set_rig(MOVED)),
    ('tick', None),
    ('set_book: Calm in blue', lambda player: player.set_book(BLUE_CALM)),
]


def runs(frame: dict[int, int] | None, r: Rig) -> dict[str, list[int]] | None:
    """The frame as runs of consecutive channels, split where a fixture starts."""
    if frame is None:
        return None
    starts = {r.patch.entry(name).address for name in r.usable}
    result: dict[str, list[int]] = {}
    first = previous = None
    values: list[int] = []
    for channel in sorted(frame):
        if previous is not None and (channel != previous + 1 or channel in starts):
            result[f'{first}-{previous}'] = values
            first, values = None, []
        if first is None:
            first = channel
        values.append(frame[channel])
        previous = channel
    if values:
        result[f'{first}-{previous}'] = values
    return result


def play() -> list[dict]:
    player = ScenePlayer(TWO, BOOK)
    steps = []
    for i, (text, action) in enumerate(STEPS):
        if isinstance(action, str):
            player.on_cue(parse_cue_key(action))
        elif action is not None:
            action(player)
        frame = player.frame(FrameTime(i / 40, i, 1 / 40 if i else 0.0))
        step = {'do': text, 'scene': None if player.current is None else player.current.name,
                'frame': runs(frame, player.rig)}
        if player.unsupported():
            step['unsupported'] = {name: [str(key) for key in found] for name, found in player.unsupported().items()}
        steps.append(step)
    return steps


def test_cut_sequence_matches_golden():
    actual = {'steps': play()}
    if os.environ.get('PYLZR_UPDATE_GOLDEN'):
        GOLDEN.write_text(dumps(actual), encoding='utf-8', newline='\n')
        pytest.skip(f'golden file updated: {GOLDEN}')
    golden = json.loads(GOLDEN.read_text(encoding='utf-8'))
    assert len(actual['steps']) == len(golden['steps'])
    for i, (got, want) in enumerate(zip(actual['steps'], golden['steps'], strict=True), start=1):
        assert got == want, f'step {i}: {got["do"]}'

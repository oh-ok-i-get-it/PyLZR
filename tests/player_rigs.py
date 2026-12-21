"""Rigs and a scene book for the scene player's tests (test_player.py,
test_player_golden.py): two tagged Gruolins, or a Gruolin and an EL-400.
And a patch and a book written to the fixtures folder, for the app, window
and safety tests (write_show), which run the shipped Gruolin binding."""

import re
from pathlib import Path
from typing import Any

import el400
from pylzr.fixtures import (
    CUE_KEYS, AttrKey, Patch, PatchEntry, PatternRequest, Rig, Scene, SceneBook, write_patch, write_scenes,
)
from shipped import tagged_gruolin

GRUOLIN = tagged_gruolin()
EL400   = el400.renderer()
RENDERERS = {GRUOLIN.key: GRUOLIN, EL400.key: EL400}


def rig(*entries: tuple[str, str, int]) -> Rig:
    """A rig of (name, type, address) entries, with both test renderers."""
    return Rig(Patch(tuple(PatchEntry(*entry) for entry in entries)), RENDERERS)


TWO    = rig(('Laser L', GRUOLIN.key, 1), ('Laser R', GRUOLIN.key, 37))
MIXED  = rig(('Laser L', GRUOLIN.key, 1), ('Laser R', EL400.key, 37))
L_ONLY = rig(('Laser L', GRUOLIN.key, 1))

TUNNEL = PatternRequest.of('tunnel', energy=0.8)
LINE   = PatternRequest.of('line')

RED      = Scene('Red tunnel', {'*': {'power': 'on', 'pattern': TUNNEL, 'color': 'red', 'size': 0.6},
                                'Laser R': {'color': 'blue', 'pos_x@b': -0.2}})
CALM     = Scene('Calm', {'*': {'power': 'on', 'pattern': LINE, 'color': 'green', 'scan_speed': 0.3}})
STROBE   = Scene('Strobe hit', {'*': {'power': 'on', 'pattern': PatternRequest.entry('tunnel 3'), 'color': 'white',
                                      'strobe': 0.8}})
PORTABLE = Scene('Portable', {'*': {'power': 'on', 'size': 0.4, 'color_effect': 'fade', 'x_other': 1,
                                    'size@c': 0.5, 'x_bright_scan': 'fast'},
                              'Laser Q': {'color': 'red'}})
ACCENT   = Scene('Blue accent', {'*': {'pattern@b': LINE, 'color@b': 'blue'}}, keep='layers')
WHITE    = Scene('All white', {'*': {'color': 'white', 'color@b': 'white'}}, keep='everything')
BLACKOUT = Scene('Blackout', {'*': {'blackout': True}})

BOOK = SceneBook((RED, CALM, STROBE, PORTABLE, ACCENT, WHITE, BLACKOUT),
                 {'L0H0': 'Blackout', 'L1H1': 'Calm', 'L2H0': 'Red tunnel', 'L3H3': 'Portable',
                  'K17': 'Strobe hit', 'K20': 'Blue accent', 'K21': 'All white', 'K46': 'Blackout'})


def keys(state: dict[str, Any]) -> dict[AttrKey, Any]:
    """{'size@b': 0.5} → {AttrKey('size', 'b'): 0.5}, for readable expectations."""
    return {AttrKey.parse(key): value for key, value in state.items()}


def zeros(first: int, last: int) -> dict[int, int]:
    return dict.fromkeys(range(first, last + 1), 0)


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


# ── Fading scenes (test_player_fades.py) ──

RED_SCAN = Scene('Red scan', {'*': {**{str(k): v for k, v in RED.states['*'].items()},
                                    'scan_speed': 0.2, 'pos_x': 0.5, 'x_bright_scan': 0.2},
                              'Laser R': {'color': 'blue', 'pos_x@b': -0.2}})
GLIDE    = Scene('Glide', {'*': {'power': 'on', 'pattern': LINE, 'color': 'green', 'size': 0.2, 'scan_speed': 0.8,
                                 'pos_x': -0.5, 'x_bright_scan': 0.6}}, fade=1.0)
FLASH    = Scene('Flash', {'*': {'color': 'white', 'size': 1.0}}, fade=0.5, keep='everything')

FADE_BOOK = SceneBook(BOOK.scenes + (GLIDE, RED_SCAN, FLASH),
                      {**BOOK.cues, 'K30': 'Glide', 'K31': 'Red scan', 'K32': 'Flash'})


# ── A show in the fixtures folder (the app reads it through its library) ──

ONE = Patch((PatchEntry('Laser 1', GRUOLIN.key, 1),))

LIT   = Scene('Lit', {'*': {'power': 'on', 'color': 'green', 'size': 0.5}})
QUIET = Scene('Quiet', {'*': {'power': 'on', 'color': 'blue', 'size': 0.2}})
KEYED = Scene('Keyed', {'*': {'power': 'on', 'color': 'red'}})

# The 15 plain mode cues other than the quiet one: dual cues fall back to them (Q41), so a test needn't know which
# cue its audio makes
PLAIN_LIT_CUES = tuple(key for key in CUE_KEYS if re.fullmatch(r'L\dH\d', key) and key != 'L0H0')

SHOW = SceneBook((LIT, QUIET, KEYED, BLACKOUT),
                 {**dict.fromkeys(PLAIN_LIT_CUES, 'Lit'), 'L0H0': 'Quiet', 'K17': 'Keyed', 'K46': 'Blackout'})


def write_show(folder: Path, book: SceneBook | None = SHOW, patch: Patch = ONE):
    """patch.json and (unless `book` is None) scenes.json in the fixtures folder."""
    folder.mkdir(parents=True, exist_ok=True)
    write_patch(folder / 'patch.json', patch)
    if book is not None:
        write_scenes(folder / 'scenes.json', book)


def look(app, scene: Scene, name: str = 'Laser 1') -> bytes:
    """Channels 1–36: `scene` on the patch's first laser, rendered by the app's own library."""
    rig = app.library.rig()
    start = rig.patch.entry(name).address
    frame = rig.render({name: scene.state_for(name)})
    return bytes(frame[c] for c in range(start, start + 36))

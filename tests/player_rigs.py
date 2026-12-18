"""Rigs and a scene book for the scene player's tests (test_player.py,
test_player_golden.py): two tagged Gruolins, or a Gruolin and an EL-400."""

from typing import Any

import el400
from pylzr.fixtures import AttrKey, Patch, PatchEntry, PatternRequest, Rig, Scene, SceneBook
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

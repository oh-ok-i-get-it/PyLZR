"""Scenes: named looks written in attributes, and which cue plays which
(scenes.json, in your fixtures folder; docs/design/d3-scenes.md).

    {"version": 1,
     "scenes": [{"name": "Red tunnel", "fade": 0.5, "states": {
                   "*": {"power": "on", "pattern": {"category": "tunnel"}, "color": "red"},
                   "Laser R": {"color": "blue"}}}],
     "cues": {"L2H0": "Red tunnel", "K46": "Red tunnel"}}

A scene's state for '*' applies to every fixture; a fixture's own state
(by name, ignoring case) wins over it key by key. What a scene doesn't set
is the fixture's default, or what the fixture shows if the scene's "keep"
says so (Scene). A cue is written as its
key: 'L2H0' for sound mode's LOW 2 / HIGH 0, 'L2H0D' for the same in dual
mode, 'K17' for keyboard slot 17.

Core attribute values are checked here (size 2 is refused). A binding's
extras (x_…) can only be checked against that binding, so here they're
checked by form only, and the scene player checks them per fixture.
"""

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any

from ..core.cues import KEY_COUNT, MODES, SPACE_KEY, Cue, KeyCue, ModeCue
from .attributes import EXTRA_PREFIX, NAME_RE, AttrKey, AttributeSet, PatternRequest
from .errors import SceneError, join_where
from .jsonio import ObjectReader, check_type, describe, read_file, upgrade, write_file
from .patterns import clean_name
from .vocabulary import MAX_NAME

VERSION  = 1
STAR     = '*'          # the state for every fixture
MAX_FADE = 60.0         # seconds
KEEP     = ('nothing', 'layers', 'everything')     # what a scene does with what it doesn't set

State = Mapping[AttrKey, Any]


# ── Cue keys: a cue's text form in the file ─────────────────────────────────

_MODE_KEY = re.compile(rf'L([0-{MODES - 1}])H([0-{MODES - 1}])(D?)\Z')
_KEY_KEY  = re.compile(r'K(0|[1-9][0-9]?)\Z')        # no leading zeros: one cue, one key


def cue_key(cue: Cue) -> str:
    """'L2H0' (ModeCue(2, 0)), 'L2H0D' (dual mode), 'K17' (KeyCue(17))."""
    if isinstance(cue, ModeCue):
        return f'L{cue.low}H{cue.high}' + ('D' if cue.dual else '')
    if isinstance(cue, KeyCue):
        return f'K{cue.index}'
    raise TypeError(f'not a cue: {cue!r}')


def parse_cue_key(text: str) -> Cue:
    """The cue a key stands for; ValueError unless it's a cue's key as
    cue_key() writes it."""
    if isinstance(text, str):
        try:
            if match := _MODE_KEY.match(text):
                return ModeCue(int(match[1]), int(match[2]), dual=bool(match[3]))
            if match := _KEY_KEY.match(text):
                return KeyCue(int(match[1]))
        except ValueError:                  # the quiet cue has no dual variant; K48 and up aren't keys
            pass
    raise ValueError(f'"{text}" is not a cue: L<low 0–{MODES - 1}>H<high 0–{MODES - 1}> (D for dual mode) '
                     f'or K<key 0–{KEY_COUNT - 1}>')


def _all_cue_keys() -> tuple[str, ...]:
    keys = []
    for low in range(MODES):
        for high in range(MODES):
            keys.append(cue_key(ModeCue(low, high)))
            if (low, high) != (0, 0):
                keys.append(cue_key(ModeCue(low, high, dual=True)))
    keys += [cue_key(KeyCue(index)) for index in range(KEY_COUNT)]
    return tuple(keys)


CUE_KEYS: tuple[str, ...] = _all_cue_keys()       # every cue, in the order files list them
_ORDER = {key: i for i, key in enumerate(CUE_KEYS)}


# ── Scenes ──────────────────────────────────────────────────────────────────

_CORE = AttributeSet()


def _check(key: AttrKey, value: Any) -> Any:
    """`value` checked for `key` (numbers as float); ValueError if it can't be right."""
    if key.name.startswith(EXTRA_PREFIX) and len(key.name) > len(EXTRA_PREFIX):
        # Only the fixture's binding knows an extra's kind: the player checks it per fixture
        if value is True or isinstance(value, PatternRequest):
            return value
        if isinstance(value, str) and NAME_RE.match(value):
            return value
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            return float(value)
        raise ValueError(f'{key.name} (an extra) must be an option name, a number, true or a pattern request, '
                         f'not {value!r}')
    return _CORE.validate(key, value)[1]


def _checked_state(state: Any, where: str) -> dict[AttrKey, Any]:
    if not isinstance(state, Mapping):
        raise SceneError(f'must be an attribute state, not {state!r}', where)
    checked: dict[AttrKey, Any] = {}
    for raw_key, value in state.items():
        place = join_where(where, str(raw_key))
        try:
            if not isinstance(raw_key, (str, AttrKey)):
                raise ValueError(f'{raw_key!r} is not an attribute name')
            key = AttrKey.parse(raw_key)
            if key in checked:
                raise ValueError(f'"{key}" is given twice')
            checked[key] = _check(key, value)
        except ValueError as e:
            raise SceneError(str(e), place) from None
    return checked


def _name_ok(text: Any) -> bool:
    return isinstance(text, str) and 0 < len(clean_name(text)) <= MAX_NAME


@dataclass(frozen=True)
class Scene:
    """A named look: an attribute state for every fixture ('*') and/or for
    fixtures by name; a fixture's own entries win over '*'. `fade` is in
    seconds (0: a cut).

    What a scene doesn't set (Q42, decided): the fixture's default with
    `keep` 'nothing' (a whole look); what the fixture shows on layers the
    scene doesn't touch, and its whole-fixture settings the scene doesn't
    set, with 'layers'; what it shows for every key with 'everything'. The
    scene player does the merging (show/player.py).
    """

    name:   str
    states: Mapping[str, State] = field(default_factory=lambda: MappingProxyType({}))
    fade:   float = 0.0
    keep:   str = 'nothing'

    def __post_init__(self):
        if not _name_ok(self.name):
            raise SceneError(f'a scene needs a name of 1–{MAX_NAME} characters, not {self.name!r}', 'name')
        object.__setattr__(self, 'name', clean_name(self.name))
        fade = self.fade
        if isinstance(fade, bool) or not isinstance(fade, (int, float)) or not 0 <= fade <= MAX_FADE:
            raise SceneError(f'must be a number of seconds from 0 to {MAX_FADE:g}, not {fade!r}', 'fade')
        object.__setattr__(self, 'fade', float(fade))
        if not isinstance(self.keep, str) or self.keep not in KEEP:
            raise SceneError(f'must be one of {", ".join(KEEP)}, not {self.keep!r}', 'keep')
        if not isinstance(self.states, Mapping):
            raise SceneError(f'must map "*" or fixture names to states, not {self.states!r}', 'states')
        states: dict[str, State] = {}
        for target, state in self.states.items():
            where = join_where('states', str(target))
            if not _name_ok(target):
                raise SceneError(f'a state is for "*" or a fixture name of 1–{MAX_NAME} characters, '
                                 f'not {target!r}', where)
            target = clean_name(target)
            if any(target.casefold() == other.casefold() for other in states):
                raise SceneError(f'"{target}" is given twice', where)
            states[target] = MappingProxyType(_checked_state(state, where))
        object.__setattr__(self, 'states', MappingProxyType(states))

    @property
    def targets(self) -> tuple[str, ...]:
        return tuple(self.states)

    def state_for(self, fixture: str) -> dict[AttrKey, Any]:
        """The '*' state with the fixture's own entries (its name ignoring
        case and extra spaces) over it."""
        state = dict(self.states.get(STAR, {}))
        wanted = clean_name(fixture).casefold()
        own = next((s for target, s in self.states.items() if target != STAR and target.casefold() == wanted), None)
        if own is not None:
            state.update(own)
        return state


# ── The scene book ──────────────────────────────────────────────────────────

@dataclass(frozen=True)
class SceneBook:
    """Every scene, and which cue plays which (cue key → scene name). The
    cues are kept in CUE_KEYS order, each naming a scene in its spelling."""

    scenes: tuple[Scene, ...] = ()
    cues:   Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self):
        scenes = tuple(self.scenes)
        names: dict[str, str] = {}                       # casefold → as spelled
        for i, scene in enumerate(scenes):
            if not isinstance(scene, Scene):
                raise SceneError(f'must be a scene, not {scene!r}', f'scenes[{i}]')
            if scene.name.casefold() in names:
                raise SceneError(f'the name "{scene.name}" is already used', f'scenes[{i}].name')
            names[scene.name.casefold()] = scene.name
        object.__setattr__(self, 'scenes', scenes)
        if not isinstance(self.cues, Mapping):
            raise SceneError(f'must map cue keys to scene names, not {self.cues!r}', 'cues')
        cues: dict[str, str] = {}
        for key, name in self.cues.items():
            where = join_where('cues', str(key))
            try:
                parse_cue_key(key)
            except ValueError as e:
                raise SceneError(str(e), where) from None
            if not isinstance(name, str):
                raise SceneError(f'needs a scene name, not {name!r}', where)
            if clean_name(name).casefold() not in names:
                raise SceneError(f'no scene called "{name}"', where)
            cues[key] = names[clean_name(name).casefold()]
        object.__setattr__(self, 'cues', MappingProxyType(dict(sorted(cues.items(), key=lambda kv: _ORDER[kv[0]]))))

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(scene.name for scene in self.scenes)

    def scene(self, name: str) -> Scene | None:
        """The scene called `name` (ignoring case and extra spaces)."""
        if not isinstance(name, str):
            return None
        wanted = clean_name(name).casefold()
        return next((s for s in self.scenes if s.name.casefold() == wanted), None)

    def for_cue(self, cue: Cue) -> Scene | None:
        """The scene `cue` plays. ASSUMPTION(Q41): a dual-mode cue with no
        scene of its own plays its plain cue's, so 16 cells cover sound mode."""
        name = self.cues.get(cue_key(cue))
        if name is None and isinstance(cue, ModeCue) and cue.dual:
            name = self.cues.get(cue_key(replace(cue, dual=False)))
        return None if name is None else self.scene(name)

    # ── Editing (each returns a new book) ───────────────────────────────

    def with_scene(self, scene: Scene, replacing: str | None = None) -> 'SceneBook':
        """`scene` added at the end, or in the place of the scene called
        `replacing`, whose cues then play the new one (a rename keeps its cues)."""
        if replacing is None:
            return SceneBook(self.scenes + (scene,), self.cues)
        old = self._existing(replacing)
        scenes = tuple(scene if s is old else s for s in self.scenes)
        cues = {key: scene.name if name == old.name else name for key, name in self.cues.items()}
        return SceneBook(scenes, cues)

    def without(self, name: str) -> 'SceneBook':
        """The scene called `name` removed, with every cue that played it."""
        old = self._existing(name)
        return SceneBook(tuple(s for s in self.scenes if s is not old),
                         {key: n for key, n in self.cues.items() if n != old.name})

    def with_cue(self, cue: 'Cue | str', name: str | None) -> 'SceneBook':
        """`cue` (a cue or its key) plays the scene called `name`; None: nothing."""
        key = cue if isinstance(cue, str) else cue_key(cue)
        parse_cue_key(key)
        cues = dict(self.cues)
        if name is None:
            cues.pop(key, None)
        else:
            cues[key] = self._existing(name).name
        return SceneBook(self.scenes, cues)

    def _existing(self, name: str) -> Scene:
        scene = self.scene(name)
        if scene is None:
            raise KeyError(f'no scene called "{name}"')
        return scene

    # ── scenes.json ─────────────────────────────────────────────────────

    def to_json(self) -> dict:
        return {'version': VERSION, 'scenes': [_scene_json(scene) for scene in self.scenes], 'cues': dict(self.cues)}


def _value_json(value: Any) -> Any:
    if isinstance(value, PatternRequest):
        if value.name:
            return {'entry': value.name}
        data: dict[str, Any] = {'category': value.category}
        if value.scales:
            data['scales'] = dict(value.scales)
        return data
    return value


def _scene_json(scene: Scene) -> dict:
    data: dict[str, Any] = {'name': scene.name}
    if scene.fade:
        data['fade'] = scene.fade
    if scene.keep != KEEP[0]:
        data['keep'] = scene.keep
    data['states'] = {target: {str(key): _value_json(value) for key, value in state.items()}
                      for target, state in scene.states.items()}
    return data


def _pattern(reader: ObjectReader) -> PatternRequest:
    """A pattern request: {"category": …, "scales": {…}} or {"entry": …}."""
    category = reader.optional('category', str, '')
    entry = reader.optional('entry', str, '')
    scales = {}
    scales_reader = reader.child('scales', required=False)
    if scales_reader is not None:
        for scale, value in scales_reader.rest().items():
            scales[scale] = check_type(value, float, scales_reader.path(scale), SceneError)
    reader.finish()
    try:
        return PatternRequest(category=category, scales=tuple(scales.items()), name=entry)
    except ValueError as e:
        raise reader.fail(str(e)) from None


def _state(reader: ObjectReader) -> dict[str, Any]:
    """One state's values as read: objects become pattern requests; the
    values themselves are checked by Scene."""
    state = {}
    for key, value in reader.rest().items():
        if isinstance(value, dict):
            value = _pattern(ObjectReader(value, reader.path(key), SceneError))
        elif value is None or isinstance(value, list):
            raise SceneError(f'must be a number, text, true or a pattern request, not {describe(value)}',
                             reader.path(key))
        state[key] = value
    return state


def load_scenes(data: Any) -> SceneBook:
    """A SceneBook from JSON data (already parsed). Raises SceneError."""
    reader = ObjectReader(upgrade(data, VERSION, error=SceneError), error=SceneError)
    reader.required('version', int)
    scenes = []
    for item in reader.each('scenes'):
        name = item.required('name', str)
        fade = item.optional('fade', float, 0.0)
        keep = item.optional('keep', str, KEEP[0])
        states = {}
        holder = item.child('states', required=False)
        if holder is not None:
            for target in holder.keys():
                states[target] = _state(holder.child(target))
        item.finish()
        try:
            scenes.append(Scene(name, states, fade, keep))
        except SceneError as e:
            raise e.within(item.where) from None
    cues = {}
    cues_reader = reader.child('cues', required=False)
    if cues_reader is not None:
        for key, value in cues_reader.rest().items():
            cues[key] = check_type(value, str, cues_reader.path(key), SceneError)
    reader.finish()
    return SceneBook(tuple(scenes), cues)


def read_scenes(path: Path | str) -> SceneBook:
    """The scenes in the file at `path`. Problems raise SceneError naming the file."""
    data = read_file(path, SceneError)
    try:
        return load_scenes(data)
    except SceneError as e:
        raise e.in_file(str(path)) from None


def write_scenes(path: Path | str, book: SceneBook):
    """Save `book` at `path` (atomically)."""
    write_file(path, book.to_json())


# The book you have before you've saved one. ASSUMPTION(Q46): the quiet cue
# and SPACE play a blackout, as SPACE is SoundSwitch's blackout look over
# MIDI; so with Q45, an audio stall in DMX mode goes dark until you map the
# quiet cue to another scene.
STARTER = SceneBook((Scene('Blackout', {STAR: {'blackout': True}}),),
                    {'L0H0': 'Blackout', f'K{SPACE_KEY}': 'Blackout'})

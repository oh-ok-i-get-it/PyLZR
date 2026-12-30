"""The scene player: cues choose scenes, and its frame() is DMXOutput's
frame source (docs/design/d3-scenes.md).

A scene with `fade` 0 cuts: it shows in full at the next frame. One with
`fade` > 0 fades from the look on the laser (`displayed`) over that many
seconds of frame time, in attribute space, rendered every frame (blend):
numbers move in a straight line, everything else switches at the start,
and dark cuts both ways.

A scene goes over the look being shown. Its `keep` says what happens to
what it doesn't set (Q42): the fixture's default ('nothing'), what the
fixture shows on the layers the scene doesn't touch, and its whole-fixture
settings the scene doesn't set ('layers'), or what it shows for every key
('everything').

Preparing a scene for a rig (prepare_scene) never fails on content: keys a
fixture can't use, and values that don't fit it, are skipped and listed.
Rendering happens only in ScenePlayer.frame(), so a renderer bug is a
frame-source failure: DMXOutput holds the look, and stops after three.
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from ..core.app_logger import Tone, get_logger
from ..core.clock import FrameTime
from ..core.cues import Cue
from ..fixtures.attributes import AttrKey, Kind
from ..fixtures.mappings import OFF_CHOICES
from ..fixtures.patch import Rig
from ..fixtures.renderer import Renderer
from ..fixtures.scenes import STAR, Scene, SceneBook, cue_key

log = get_logger('show')

BLACKOUT = AttrKey('blackout')

State = Mapping[AttrKey, Any]
Look  = Mapping[str, State | None]      # fixture → the state it shows; None (or missing): dark, nothing to keep

_NOTHING_SHOWN: Look = MappingProxyType({})

NUMBERS = (Kind.CONTINUOUS, Kind.BIPOLAR)      # the attribute kinds a fade moves; the rest switch at the start


@dataclass(frozen=True)
class Prepared:
    """A scene made ready for one rig.

    states: every usable fixture (the rig's order) → the state to render,
            or None for dark (nothing playing, or `blackout: true`)
    unsupported: fixture → the keys of the scene's state for it that it
            can't use (skipped), in the state's order; also a target naming
            no fixture in the patch → all its keys
    notes: (logging level, message) for what was skipped
    """

    states:      Look
    unsupported: Mapping[str, tuple[AttrKey, ...]]
    notes:       tuple[tuple[int, str], ...]


def _merged(renderer: Renderer, own: State, kept: State | None, keep: str) -> dict[AttrKey, Any]:
    """The scene's own state over what its keep mode keeps of `kept`."""
    if not kept or keep == 'nothing':
        return dict(own)
    if keep == 'everything':
        return {**kept, **own}
    # 'layers': a layer the scene touches is a whole look on that layer. A key touches its layer if the fixture
    # knows its attribute (a known extra with a bad value still does: the author meant that layer)
    attributes = renderer.attributes
    touched = {key.layer for key in own if key.name in attributes and attributes[key.name].layered}
    wanted = {key: value for key, value in kept.items()
              if key.name in attributes and not (attributes[key.name].layered and key.layer in touched)}
    wanted.update(own)
    return wanted


def _filtered(renderer: Renderer, wanted: State) -> tuple[dict[AttrKey, Any], list[AttrKey], dict[AttrKey, str]]:
    """(what the fixture can render, keys it can't use, keys with a value
    that doesn't fit it → why), by the renderer's own rules."""
    state: dict[AttrKey, Any] = {}
    skipped: list[AttrKey] = []
    bad: dict[AttrKey, str] = {}
    for key, value in wanted.items():
        if not renderer.supports(key):
            skipped.append(key)
            continue
        try:
            _, checked = renderer.attributes.validate(key, value)
        except ValueError as e:
            bad[key] = str(e)
            continue
        if (renderer.attributes[key.name].kind == Kind.OPTION and checked not in renderer.choices(key)
                and checked not in OFF_CHOICES):
            skipped.append(key)
            continue
        state[key] = value
    return state, skipped, bad


def _keys(keys) -> str:
    return ', '.join(str(key) for key in keys)


def prepare_scene(rig: Rig, scene: Scene | None, shown: Look | None = None) -> Prepared:
    """`scene` made ready for `rig`, over the look `shown` (None, or a
    fixture missing from it: nothing to keep). `scene` None: every fixture
    dark. Only the scene's own keys are listed as unsupported: a kept key a
    fixture can't use (after a rig change) is dropped silently."""
    shown = shown or _NOTHING_SHOWN
    states: dict[str, State | None] = {}
    unsupported: dict[str, tuple[AttrKey, ...]] = {}
    notes: list[tuple[int, str]] = []
    for name in rig.usable:
        if scene is None:
            states[name] = None
            continue
        own = scene.state_for(name)
        if own.get(BLACKOUT) is True:          # dark is the whole fixture, whatever keep says
            states[name] = None
            continue
        renderer = rig.renderer(name)
        state, skipped, bad = _filtered(renderer, _merged(renderer, own, shown.get(name), scene.keep))
        states[name] = MappingProxyType(state)
        listed = tuple(key for key in own if key in bad or key in skipped)
        if listed:
            unsupported[name] = listed
        cant_use = [key for key in own if key in skipped]
        if cant_use:
            notes.append((logging.INFO, f'Scene "{scene.name}": {name} can\'t use {_keys(cant_use)} (skipped)'))
        notes += [(logging.WARNING, f'Scene "{scene.name}": {name} skips {key}: {bad[key]}')
                  for key in own if key in bad]
    if scene is not None:
        for target, state in scene.states.items():
            if target != STAR and rig.patch.entry(target) is None:
                unsupported[target] = tuple(state)
                notes.append((logging.INFO, f'Scene "{scene.name}": no fixture called "{target}" in the patch '
                                            '(skipped)'))
    return Prepared(MappingProxyType(states), MappingProxyType(unsupported), tuple(notes))


def render_look(rig: Rig, look: Look) -> dict[int, int]:
    """{DMX channel: value} for every fixture in `look` on `rig`; a None
    state is that fixture's footprint at 0 (dark). What the player sends
    for a look, and what the Scenes tab's Try sends."""
    values: dict[int, int] = {}
    for name, state in look.items():
        if state is None:
            address = rig.patch.entry(name).address
            values.update(dict.fromkeys(range(address, address + rig.renderer(name).footprint), 0))
        else:
            start, render = rig.render_fixture(name, state)
            values.update((start + i, value) for i, value in enumerate(render.values))
    return values


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _fits(renderer: Renderer, key: AttrKey, value: Any) -> bool:
    try:
        renderer.attributes.validate(key, value)
    except ValueError:
        return False
    return True


def blend(renderer: Renderer, start: State | None, target: State | None, p: float) -> State | None:
    """The state `p` (0..1) of the way from `start` to `target`, in
    attribute space. None (dark) on either side, or p >= 1: `target`.
    A key of `target` whose attribute is a number on this fixture, with a
    number in `start` that fits it, moves in a straight line; every other
    key of `target` has its target value from the start. Keys only in
    `start` are dropped. ASSUMPTION(Q48): a key on one side switches at the
    start (the alternative: bipolar keys fade to or from 0).

    Both ends fit the attribute and its range is an interval, so every value
    between fits too: blend never makes a value the renderer refuses."""
    if start is None or target is None or p >= 1:
        return target
    attributes = renderer.attributes
    state: dict[AttrKey, Any] = {}
    for key, value in target.items():
        begin = start.get(key)
        if (_number(begin) and _number(value) and key.name in attributes
                and attributes[key.name].kind in NUMBERS and _fits(renderer, key, begin)):
            state[key] = begin + (value - begin) * p
        else:
            state[key] = value
    return MappingProxyType(state)


@dataclass
class _Fade:
    start:   Look                # the look on the laser when the fade began (displayed)
    seconds: float               # the scene's fade
    t0:      float | None = None     # FrameTime.seconds of its first frame; None until that frame


class ScenePlayer:
    """Plays scenes on a rig: cues choose scenes, and frame() is the DMX
    frame source (docs/design/d3-scenes.md).

    A scene with `fade` 0 cuts: it shows in full at the next frame. One with
    `fade` > 0 fades from the look on the laser (`displayed`) to its own
    (`shown`), rendered every frame until it ends (blend). A scene goes over
    the look being shown, which its `keep` mode may keep parts of. Preparing a scene (go, set_rig, set_book) never fails on
    content: keys a fixture can't use are skipped and listed in
    unsupported(). Rendering happens only in frame(), so a renderer bug is a
    frame-source failure (the look holds, and DMXOutput stops after three).

    Single-threaded: use it from the thread that owns it (the GUI thread
    today: cues come from _on_spectrum and key presses, frames from DMX's
    tick). After D4 moves cues to the analysis thread, on_cue must be queued
    onto the owner's thread.
    """

    def __init__(self, rig: Rig, book: SceneBook):
        self._rig = rig
        self._book = book
        self._scene: Scene | None = None          # None: dark
        self._cue: str | None = None               # the key of the cue that started _scene; None: not a cue
        self._base: Look = _NOTHING_SHOWN          # the look shown when _scene went on, which it was merged with
        self._written: frozenset[int] = frozenset()     # the channels the last frame sent held
        self._logged: set[str] = set()             # notes logged (once in the player's life)
        self._unmapped: set[str] = set()           # cue keys with no scene, logged (until set_book)
        self._displayed: dict[str, State | None] = {}   # the states of the last frame sent (missing: dark)
        self._fade: _Fade | None = None
        self._prepare()                            # so the first frame is dark

    # ── What it shows ───────────────────────────────────────────────────

    @property
    def rig(self) -> Rig:
        return self._rig

    @property
    def book(self) -> SceneBook:
        return self._book

    @property
    def current(self) -> Scene | None:
        """The scene playing; None: dark."""
        return self._scene

    @property
    def cue(self) -> str | None:
        """The key of the cue that started the scene playing ('L2H0D' for a
        dual cue that plays its plain cue's scene); None when dark, or when
        the scene was started by go() and not by a cue."""
        return self._cue

    @property
    def shown(self) -> Look:
        """The look being shown, in attributes: fixture → state, None for
        dark. It is the last prepared look, also before a frame sent it."""
        return self._prepared.states

    @property
    def displayed(self) -> Look:
        """The look on the laser, in attributes: the states of the last
        frame sent, mid-fade included; None (or missing): dark. A fade
        starts from it."""
        return MappingProxyType(self._displayed)

    @property
    def fading(self) -> bool:
        """A fade has started and its last frame hasn't been sent yet."""
        return self._fade is not None

    def unsupported(self) -> Mapping[str, tuple[AttrKey, ...]]:
        """What of the scene playing can't be used here (see Prepared); {} when dark."""
        return self._prepared.unsupported

    # ── Changing it ─────────────────────────────────────────────────────

    def go(self, scene: Scene):
        """Show `scene` from the next frame, over the look shown now: a cut,
        or a fade of scene.fade seconds from the look on the laser. Every
        go() is a change, also to the scene already playing; but a go() to
        the scene playing, with the same target, doesn't restart its fade
        (sound mode's dual fallback sends one scene twice)."""
        same, target = scene == self._scene, self._prepared.states
        self._cue = None                           # on_cue sets it after: a go() of its own isn't a cue
        self._base = self.shown
        self._scene = scene
        self._prepare()
        if same and self._prepared.states == target:
            return
        lit = any(state is not None for state in self._displayed.values())
        to_light = any(state is not None for state in self._prepared.states.values())
        # Dark cuts both ways: from dark there's nothing to fade from, and dark has nothing to fade to
        self._fade = _Fade(dict(self._displayed), scene.fade) if scene.fade > 0 and lit and to_light else None

    def blackout(self):
        """Dark from the next frame; the scene is forgotten.
        ASSUMPTION(Q47): dark is then the look shown, so a keep scene after a
        blackout keeps nothing (the alternative: blackout as a mute, and keep
        scenes build on the look before it)."""
        self._scene = None
        self._cue = None
        self._base = _NOTHING_SHOWN
        self._fade = None
        self._displayed = {}                       # a scene after this starts from dark: it cuts
        self._prepare()

    def on_cue(self, cue: Cue):
        """Play the cue's scene (a dual cue falls back to its plain cue's,
        Q41), and keep the cue's key (`cue`). A cue with no scene changes
        nothing: the look holds, and so does `cue`."""
        key = cue_key(cue)
        scene = self._book.for_cue(cue)
        if scene is None:
            if key not in self._unmapped:
                self._unmapped.add(key)
                log.debug(f'Scene: nothing for {key} (the look holds)')
            return
        log.info(f'Scene: {scene.name} ({key})', extra={'tone': Tone.MODE})
        self.go(scene)
        self._cue = key

    def set_rig(self, rig: Rig):
        """Play on `rig` from the next frame: the scene playing (or dark) is
        prepared again over the same look, by fixture name. A running fade
        keeps its timing; a fixture new to the patch cuts."""
        self._rig = rig
        self._prepare()

    def set_book(self, book: SceneBook):
        """Cues play from `book`. The scene playing, edited, shows its new
        version (a running fade fades on to it, with its own timing);
        deleted or renamed, its look holds until the next cue."""
        self._book = book
        self._unmapped.clear()
        if self._scene is None:
            return
        scene = book.scene(self._scene.name)
        if scene is not None:
            self._scene = scene
            self._prepare()

    def _prepare(self):
        self._prepared = prepare_scene(self._rig, self._scene, self._base)
        for level, message in self._prepared.notes:
            if message not in self._logged:
                self._logged.add(message)
                log.log(level, message)
        self._changed = True

    # ── The frame source ────────────────────────────────────────────────

    def frame(self, t: FrameTime) -> dict[int, int] | None:
        """{DMX channel: value} for every usable fixture after a change and
        on every frame of a fade, with the channels the last frame held and
        this one doesn't at 0; None while nothing changes. A fade's first
        frame sets its start time; it lasts its seconds of `t.seconds`, so
        uneven frames don't change its length."""
        fade = self._fade
        if not self._changed and fade is None:
            return None
        p = 1.0
        if fade is not None:
            if fade.t0 is None:
                fade.t0 = t.seconds
            elif t.seconds < fade.t0:              # the clock restarted (DMXOutput.start()): fade again from here
                fade.start, fade.t0 = dict(self._displayed), t.seconds
            p = min(1.0, (t.seconds - fade.t0) / fade.seconds)
        displayed = {name: target if fade is None else blend(self._rig.renderer(name), fade.start.get(name), target, p)
                     for name, target in self._prepared.states.items()}
        values = render_look(self._rig, displayed)
        written = frozenset(values)
        values.update(dict.fromkeys(self._written - written, 0))
        # Only now: a render that raised tries again next frame (the fade's clock goes on)
        self._written, self._displayed, self._changed = written, displayed, False
        if p >= 1:
            self._fade = None
        return values

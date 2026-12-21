# Fixture files: the format reference

How PyLZR describes a laser, and the files you can write or fix by hand. To use the files from the app (patching
lasers, the Attributes and Patterns tabs), see [Fixtures and patterns](../README.md#fixtures-and-patterns) in the
README.

PyLZR knows a laser through two files:

- a **profile**: what every DMX value of every channel does, in the [Open Fixture Library](https://open-fixture-library.org)
  (OFL) format;
- a **binding**: how PyLZR's *attributes* (size, colour, position, …) map onto that profile in one of its DMX modes,
  plus the laser's tagged patterns.

A binding is what the patch calls a **fixture type**. Everything creative in PyLZR (and later scenes, shows and the
sound-reactive modes) speaks only in attributes, so the same content works on any laser that has a binding.

## 1. Where files live

There are two places, and PyLZR reads both:

- **Shipped**: inside PyLZR (`src/pylzr/fixtures/data/`), updated with PyLZR. Today: the Gruolin RGB Fullcolor Beam
  Effect Light profile and its 36-channel binding.
- **Yours**: the `fixtures` folder next to `PyLZR.ini`. That's `%APPDATA%\PyLZR\fixtures` on Windows and
  `~/.config/PyLZR/fixtures` on macOS and Linux. **Open fixtures folder** in Settings → DMX opens it (and creates it).

```
fixtures/
├── patch.json                    which lasers are at which addresses
├── vocabulary.json               your own pattern categories and scales
├── scenes.json                   your scenes, and which cue plays which
├── bindings/
│   └── <maker>/<name>.json       a binding: a fixture type
└── profiles/
    └── <maker>/<name>.json       an OFL profile
```

A file's **key** is its path under `bindings/` or `profiles/` without `.json`. The shipped binding is
`bindings/gruolin/rgb-beam-36ch.json`, so its key (the fixture type the patch uses) is `gruolin/rgb-beam-36ch`.

- A file of yours with the same key as a shipped one is used **instead of** it.
- PyLZR never writes the shipped files. When you tag a pattern, the whole binding is saved to your folder as your
  copy, which from then on overrides the shipped one. A PyLZR update never overwrites your files.
- If PyLZR saves over a file of yours that it couldn't read (say, one with a typo), it first keeps the old one as
  `<name>.unreadable.json`, so your work is never lost.

## 2. Reading rules

The same for every file:

- UTF-8 JSON. A byte-order mark (which some Windows editors add) is fine. A syntax error names its line and column.
- Every file starts with `"version": 1`.
- Reading is strict. A wrong type, a missing key or an unknown key is an error that names its exact place, for example:
  - `mappings[2]: unknown key "limt" (did you mean "limit"?)`
  - `mappings[2].centre: must be a DMX value 0–255, not 300`
- Nothing is fatal. A file that can't be used is listed in Settings → DMX under the fixtures list, with that message,
  and left out. If it was yours and a shipped file has the same key, the shipped one is used instead. Everything else
  keeps working.
- PyLZR saves files atomically (a crash never leaves half a file), with keys in a fixed order and defaults left out, so
  saved files diff cleanly.

## 3. Attributes

An attribute is a control that means the same on every laser. Each has a kind:

| Kind | Values |
|---|---|
| continuous | a number from 0 to 1 |
| bipolar | a number from −1 to 1, 0 is the centre (or "still") |
| option | one of a list of named choices |
| pattern | a pattern request, matched in the laser's pattern library (section 6) |
| event | momentary, `true`: used in scenes (`blackout`, section 9) |

**Layers.** A laser with several pattern outputs (the Gruolin has two) has most attributes once per output, called
layers `a`, `b`, …. Write `size@b` for layer b's size. Plain `size` means `size@a`, so a one-output laser never deals
with layers. A few attributes belong to the whole fixture and have no layer.

The core attributes, which any binding may use:

| Attribute | Kind | Applies to | Meaning | Choices |
|---|---|---|---|---|
| `power` | option | whole fixture | Laser output off or on | off, on |
| `pattern` | pattern | per layer | Which pattern: a category and scales, matched in the fixture's pattern library. Unset: this layer shows no pattern | |
| `size` | continuous | per layer | Pattern size: 0 smallest … 1 largest | |
| `pos_x` | bipolar | per layer | Horizontal position: −1 one side … 0 centre … +1 the other | |
| `pos_y` | bipolar | per layer | Vertical position: −1 down … 0 centre … +1 up | |
| `color` | option | per layer | A fixed colour; "original" is the pattern's own colours | white, red, yellow, green, cyan, blue, magenta, original |
| `color_effect` | option | per layer | A colour-changing effect instead of a fixed colour: jump (switches between colours), fade (blends them), gradient (colours across the pattern) | none, jump, fade, gradient |
| `color_speed` | bipolar | per layer | Speed of the colour effect: + forwards, − backwards, 0 still | |
| `draw_style` | option | per layer | How the pattern is drawn: as lines or as dots | line, dots |
| `scan_speed` | continuous | per layer | Drawing speed: 0 slow … 1 fast | |
| `strobe` | continuous | per layer | Strobe speed: 0 off … 1 fastest | |
| `rot_x` | continuous | per layer | Static rotation around X: 0 … 1 = one full turn | |
| `rot_y` | continuous | per layer | Static rotation around Y: 0 … 1 = one full turn | |
| `rot_z` | continuous | per layer | Static rotation around Z: 0 … 1 = one full turn | |
| `spin_x` | bipolar | per layer | Continuous rotation around X: + clockwise, − anticlockwise, 0 none | |
| `spin_y` | bipolar | per layer | Continuous rotation around Y: + clockwise, − anticlockwise, 0 none | |
| `spin_z` | bipolar | per layer | Continuous rotation around Z: + clockwise, − anticlockwise, 0 none | |
| `move_x` | bipolar | per layer | Continuous horizontal movement: + right, − left, 0 none | |
| `move_y` | bipolar | per layer | Continuous vertical movement: + up, − down, 0 none | |
| `zoom` | continuous | per layer | Static zoom: 1 full size … 0 a dot | |
| `zoom_motion` | continuous | per layer | Speed of the zoom effect: 0 none … 1 fastest | |
| `zoom_style` | option | per layer | Zoom effect: shrinking, growing, or pulsing in and out | shrink, grow, pulse |
| `gradient_speed` | continuous | per layer | Colour gradient speed: 0 off … 1 fastest | |
| `wave_x` | continuous | per layer | Horizontal wave effect speed: 0 off … 1 fastest | |
| `wave_y` | continuous | per layer | Vertical wave effect speed: 0 off … 1 fastest | |
| `blackout` | event | whole fixture | Everything dark at once | |

A binding doesn't have to support every attribute or every choice: the Attributes tab shows only what the laser has.
Core attributes keep the same choices on every laser.

**Extras.** A feature only one laser has is an *extra*, declared in its binding (section 5.3). Its name starts with
`x_` (for example `x_flowing_water`), so it never clashes with a core attribute added later.

Attribute and choice names are lowercase letters, digits and `_`, starting with a letter.

## 4. Profiles

Profiles use the OFL format unchanged, so a laser that's already in the Open Fixture Library needs no profile work.
On open-fixture-library.org, open the fixture and download it in the OFL JSON format. Save it as
`profiles/<maker>/<name>.json` in your fixtures folder. The OFL's own `docs/fixture-format.md` (in its GitHub
repository) describes the format.

What PyLZR reads:

- `availableChannels`: each channel's **capabilities**. A capability is a DMX range (`dmxRange`) and a `type` (such as
  `Zoom`, `BeamPosition` or `ColorPreset`) with type-specific properties. A property is either one value (stepped,
  e.g. `"speed": "fast"`) or a start and an end across the range (proportional, e.g. `"speedStart": "slow"`,
  `"speedEnd": "fast"`).
- `modes`: which channels the laser has, in order, in each DMX mode. A binding names a mode by its `name` or its
  `shortName` (the Gruolin's are `16ch` and `36ch`).

PyLZR calls each capability a **segment** of its channel. Bindings pick segments, never raw ranges, so each DMX range
is written down once, in the profile.

What PyLZR refuses, with a message, rather than misread: 16-bit channels (`fineChannelAliases`), switching channels
(`switchChannels`), and pixel/matrix fixtures (`matrix`, `templateChannels`). A key that isn't in the OFL format at
all is reported as a typo.

## 5. Bindings

A binding is `bindings/<maker>/<name>.json`. The shipped Gruolin binding
([`src/pylzr/fixtures/data/bindings/gruolin/rgb-beam-36ch.json`](../src/pylzr/fixtures/data/bindings/gruolin/rgb-beam-36ch.json))
uses every feature below and is the best worked example.

### 5.1 Top-level keys

| Key | Required | What it is |
|---|---|---|
| `version` | yes | `1` |
| `name` | yes | What the app shows, e.g. `"Gruolin RGB Beam (36ch)"` |
| `comment` | no | Notes for people reading the file |
| `profile` | yes | The profile's key, e.g. `"gruolin/rgb-fullcolor-beam-effect-light"` |
| `mode` | yes | The profile mode's name or short name, e.g. `"36ch"` |
| `layers` | no | Each layer's channel offset from layer a; default `{"a": 0}` |
| `base` | no | Values for channels no mapping drives, by channel name; other unused channels send the profile's default |
| `extras` | no | This laser's own `x_` attributes (5.3) |
| `mappings` | yes | How attributes become DMX values, in priority order (5.4) |
| `patterns` | no | The pattern channels and the tagged pattern library (section 6) |

A complete small binding, for the shipped Gruolin profile, with one pattern output, four attributes and one tagged
pattern:

<!-- example: binding -->
```json
{
  "version": 1,
  "name": "My Gruolin (one output)",
  "comment": "Layer a only: the second pattern output stays at its defaults.",
  "profile": "gruolin/rgb-fullcolor-beam-effect-light",
  "mode": "36ch",
  "base": {"Auto Speed": 0},
  "mappings": [
    {"type": "options", "attribute": "power", "values": {"off": {"On/Off": 0}, "on": {"On/Off": 255}}},
    {"type": "linear", "attribute": "size", "channel": "Pattern Size", "invert": true},
    {"type": "bipolar", "attribute": "pos_x", "channel": "Horizontal Position", "centre": 128, "limit": 0.5},
    {"type": "options", "attribute": "color", "values": {"white": {"Color": 4}, "red": {"Color": 8}, "blue": {"Color": 24}}}
  ],
  "patterns": {
    "channels": ["Pattern Group", "Pattern Selection"],
    "none": {"Pattern Selection": 0},
    "library": [
      {"name": "tunnel 3", "values": {"Pattern Group": 64, "Pattern Selection": 15}, "category": "tunnel", "scales": {"energy": 0.8}}
    ]
  }
}
```

### 5.2 Layers

`"layers": {"a": 0, "b": 17}` says layer b's channels are 17 places after layer a's. Mappings always name layer a's
channels; on layer b each mapping uses the channel 17 further on. Layer names are single lowercase letters.

When the binding is loaded, each layer-b channel must have the same segments as its layer-a channel, which catches a
wrong offset. Pattern channels are the exception (the Gruolin's second output has no dynamic effects): their values
are checked on every layer instead.

`base` values and whole-fixture attributes (such as `power`) are never shifted.

### 5.3 Extras

| Key | Required | What it is |
|---|---|---|
| `name` | yes | `x_` and a name, e.g. `"x_move_style"` |
| `kind` | yes | `continuous`, `bipolar`, `option`, `pattern` or `event` |
| `options` | for `option` | The choices |
| `layered` | no | `false` for a whole-fixture attribute; default `true` |
| `description` | no | Shown as the attribute's tooltip |

```json
{"name": "x_move_style", "kind": "option", "options": ["wrap", "gap"], "description": "How move_x and move_y scroll"}
```

### 5.4 Mappings

Each mapping turns one attribute into DMX values on one or more channels. Every mapping has `type`, and may have a
`comment`. It picks a channel's **segment** with `segment`, any DMX value inside it (`"segment": 64` is the Gruolin
scan-speed channel's 64–127 range). You can leave `segment` out when the channel has only one.

A segment runs from its first DMX value to its last. If the profile gives it a speed, it runs slow → fast instead.
`"invert": true` turns a linear or bipolar mapping the other way.

**Priority.** Mappings are listed in priority order. When several share a channel, the first *active* one gets it.
An unset attribute's mapping is inactive, as is a mapping that "releases" the channel at 0. That's how the Gruolin's
`spin_z` (a speed) hands the Rotation Z channel back to `rot_z` (a fixed angle) at 0. The pattern mapping always
comes first.

Plain DMX numbers appear only where they are the point: an option's values, an off or zero value, a centre, and the
calibration keys.

#### `linear`: a continuous attribute across a gradient segment

| Key | Required | What it is |
|---|---|---|
| `attribute` | yes | A continuous attribute |
| `channel` | yes | The channel name, as in the profile's mode |
| `segment` | if the channel has several | A DMX value inside the segment; it must be a gradient (more than one value, proportional) |
| `invert` | no | Run the segment the other way |
| `min`, `max` | no | The part of the attribute's 0–1 range this laser uses; default 0 and 1 |
| `zero` | no | What an attribute of exactly 0 sends: a DMX value (`"zero": 0` for strobe off), or `"release"` to send nothing and leave the channel to the next mapping |

```json
{"type": "linear", "attribute": "strobe", "channel": "Strobe", "segment": 1, "zero": 0}
```

#### `bipolar`: a bipolar attribute across a gradient segment

| Key | Required | What it is |
|---|---|---|
| `attribute`, `channel`, `segment`, `invert` | as for linear | |
| `centre` | yes | The DMX value for 0; it must be inside the segment. Each half is scaled on its own, so an off-centre centre is exact |
| `limit` | no | How far towards each end to go, 0–1; default 1. `0.5` keeps the Gruolin's beam at least half on-screen |

```json
{"type": "bipolar", "attribute": "pos_x", "channel": "Horizontal Position", "centre": 128, "limit": 0.5}
```

#### `direction`: a bipolar speed over two segments

`+` runs through the `forward` segment and `−` through `reverse`, faster the further from 0.

| Key | Required | What it is |
|---|---|---|
| `attribute`, `channel` | yes | A bipolar attribute (a speed) |
| `forward`, `reverse` | yes | A DMX value inside each segment; two different gradient segments |
| `off` | no | What 0 sends. Without it the mapping is inactive at 0, so the channel goes to the next mapping |
| `deadband` | no | Values this close to 0 count as 0; default 0 |

```json
{"type": "direction", "attribute": "spin_z", "channel": "Rotation Z", "forward": 128, "reverse": 192}
```

#### `options`: an option attribute

Each choice sets DMX values on one or more channels. Choices the mapping leaves out aren't offered for this laser.

```json
{"type": "options", "attribute": "color", "values": {"white": {"Color": 4}, "red": {"Color": 8}}}
```

#### `selected`: an option that picks which inner mapping is used

| Key | Required | What it is |
|---|---|---|
| `selector` | yes | An option attribute (core or extra) |
| `default` | yes | The choice used while the selector is unset |
| `choices` | yes | A mapping (any type) for each choice |

```json
{"type": "selected", "selector": "draw_style", "default": "line", "choices": {
  "line": {"type": "linear", "attribute": "scan_speed", "channel": "Scan Speed", "segment": 64},
  "dots": {"type": "linear", "attribute": "scan_speed", "channel": "Scan Speed", "segment": 128}}}
```

### 5.5 Safety rules

Every value a binding could ever send is checked when it's loaded, on every layer:

- it lies on a segment the profile describes (no gaps);
- it's never on a **Maintenance** segment (such as a reset range);
- it's on a **NoFunction** segment only if it's an off value: a zero, an `off`, a choice called `off` or `none`,
  "no pattern", or a `base` value.

A binding that breaks a rule is refused, with the place and the value, and the laser isn't offered until it's fixed.

## 6. Patterns

The `patterns` block says which channels choose the pattern, and lists the patterns you've tagged. The Patterns tab
writes it for you; you only need this section to edit it by hand.

| Key | What it is |
|---|---|
| `channels` | The pattern channels, by layer a's names: as many as the laser needs (the Gruolin: a group and a number; a simpler laser: one) |
| `none` | The values that show no pattern (the Gruolin: number 0). They can't be tagged |
| `library` | The tagged patterns, in order |

Each library entry:

| Key | Required | What it is |
|---|---|---|
| `name` | yes | 1–32 characters; unique, ignoring case |
| `values` | yes | The pattern channels' DMX values; unique in the library |
| `category` | yes | What the pattern is, e.g. `"tunnel"` (section 7) |
| `scales` | no | Ratings by scale name: level 1–5 stored as 0.2, 0.4, 0.6, 0.8, 1.0 |

```json
{"name": "calm line", "values": {"Pattern Group": 0, "Pattern Selection": 6}, "category": "line", "scales": {"energy": 0.2}}
```

**Matching.** Content asks for a pattern, never a pattern number:

- **by name**: that entry;
- **by category**, with levels on some scales: the entry in that category closest on those scales. A scale an entry
  isn't rated on counts as the middle (level 3). Ties go to the earlier entry, so the library's order matters
  slightly. No entry in the category: no pattern.

An unset or unmatched pattern sends the `none` values.

## 7. `vocabulary.json`

The words for tagging patterns, shared by every laser. PyLZR has starters; this file holds only yours, which are
added after them.

- **Categories** (what a pattern is). Starters: line, tunnel, circle, wave, star, grid, text, abstract, animation.
  Lowercase letters and digits, words separated by a space, `_` or `-`; up to 32 characters.
- **Scales** (how it feels, from a low to a high end). Starters: energy (calm → intense), sharpness (smooth →
  sharp), complexity (simple → complex). A scale has a `name` (lowercase letters, digits and `_`, up to 32
  characters) and `low` and `high` labels (1–24 characters).

A name can't repeat a starter or one of yours. **New category…** in the Patterns tab adds a category here. Scales are
added only by editing this file.

<!-- example: vocabulary -->
```json
{
  "version": 1,
  "categories": ["fan", "line art"],
  "scales": [
    {"name": "speed", "low": "slow", "high": "fast"}
  ]
}
```

## 8. `patch.json`

Which lasers are at which DMX addresses. The fixtures list in Settings → DMX writes it.

| Key | What it is |
|---|---|
| `fixtures` | One entry per laser, each with `name`, `type` and `address` |
| `name` | 1–32 characters; unique, ignoring case |
| `type` | A binding's key, e.g. `"gruolin/rgb-beam-36ch"` |
| `address` | Its first DMX channel, 1–512 |

How many channels a laser takes depends on its type. So these are allowed, kept, and shown under the laser's row in
Settings, rather than refused: a type that isn't available (a binding deleted or broken), running past channel 512,
and overlapping a laser listed before it. A laser with a problem is skipped when sending until it's fixed.

<!-- example: patch -->
```json
{
  "version": 1,
  "fixtures": [
    {"name": "Laser L", "type": "gruolin/rgb-beam-36ch", "address": 1},
    {"name": "Laser R", "type": "gruolin/rgb-beam-36ch", "address": 37}
  ]
}
```

## 9. `scenes.json`

> DMX mode plays these scenes on their cues (README, DMX Output). PyLZR reads the file at start and each time Settings
> (⚙) opens. The tester's Scenes tab writes it (README, "Make scenes"); mapping scenes to cues is by hand until the cue
> grid.

Named looks, written in attributes, and which cue plays which. Sound mode's cues and the keyboard's keys choose the
scene, as they choose a note in MIDI mode.

**Scenes.** Each scene has:

| Key | Required | What it is |
|---|---|---|
| `name` | yes | 1–32 characters; unique, ignoring case |
| `fade` | no | Seconds to fade from the look on the laser to this one, 0–60. Left out: 0, a cut |
| `keep` | no | What happens to what the scene doesn't set: `nothing`, `layers` or `everything` (below). Left out: `nothing` |
| `states` | no | The look: an attribute state for `*` (every fixture) and/or for fixtures by their patch name |

A fixture's own state wins over `*`, key by key; the rest of `*` still applies to it. Names match ignoring case. `*`
always means every fixture, so a fixture named `*` can't be given a state of its own.

**What a scene doesn't set.** A scene goes over the look being shown, and its `keep` says what stays of it:

| `keep` | What the scene doesn't set | For |
|---|---|---|
| `nothing` (left out) | the fixture's default (section 3): the scene is a whole look | sound mode's cues: the same look whatever came before |
| `layers` | a layer the scene doesn't touch keeps what it shows, and so does a whole-fixture setting it doesn't set (`power`); a layer it touches is a whole look on that layer | "change layer b, leave layer a alone" |
| `everything` | every attribute keeps what it shows | changes on top of the look: "all white", "strobe on" |

- A scene **touches** a layer when it sets an attribute on it that the laser has: `color@b` touches layer b. `power` and
  other whole-fixture settings belong to no layer, so a `layers` scene that sets only `power` turns the laser on or
  off and leaves its look as it is.
- With `nothing`, a scene that doesn't say `"power": "on"` is dark on the Gruolin (power's default is off).
- `"blackout": true` is dark whatever `keep` says. After a blackout there's nothing to keep: a `keep` scene then goes
  over the fixtures' defaults.
- `everything` can't put an attribute back to its default: use a whole look, or `layers` and set that layer's
  attributes.
- Tip: use whole looks for sound mode's cues (it jumps between them, and when the music stops it should land
  somewhere known) and `keep` scenes for keys you play on top.

**Fades.** A scene with a `fade` glides from the look on the laser to its own over that many seconds:
- numbers (size, position, speeds, a laser's numeric extras) move in a straight line; options, patterns, `power` and
  the rest switch at the start, so a fade to a scene with another pattern changes the pattern at once and then glides
  its size and position;
- an attribute set on only one side switches at the start too;
- dark cuts: a `blackout` scene is dark at once, and a scene after dark (a blackout, or entering DMX mode) shows at
  once;
- a cue during a fade starts the new scene's fade from where the laser is; a cue for the scene already fading doesn't
  restart it;
- a `keep` scene keeps the target of the fade it arrives in, and fades the kept attributes on from where they are;
- opening Settings during a fade (which reads `scenes.json` again) doesn't jump it: an edited scene fades on to its new
  version, in the time left.

A state's values:
- a number for continuous and bipolar attributes, text for options;
- `true` for an event: `"blackout": true` makes that fixture dark (every channel at 0);
- a pattern request as an object: `{"category": "tunnel", "scales": {"energy": 0.8}}` (the closest tagged pattern in
  that category; `scales` is optional) or `{"entry": "tunnel 3"}` (that tagged pattern). Content never names a raw
  pattern value, so it works on any laser.

Core attributes are checked when the file is read (`"size": 2` is an error). An extra (`x_…`) can be checked only
against a laser's binding, so a key a laser doesn't have, or an extra's value that doesn't fit it, is skipped for
that laser and listed, never an error.

**Cues.** `cues` maps a cue to a scene's name. A cue is written:

| Cue | Written | Example |
|---|---|---|
| Sound mode: LOW and HIGH modes, 0–3 each | `L<low>H<high>` | `L2H0` |
| The same while dual mode is on | `L<low>H<high>D` | `L2H0D` |
| A keyboard key, by slot | `K<slot>` | `K46` (SPACE) |

The quiet cue `L0H0` has no dual form. A dual cue with no scene of its own plays its plain cue's scene, so the 16
plain cues are enough to cover sound mode. A cue with no scene leaves the look as it is.

The keyboard's slots:

| Slots | Keys |
|---|---|
| `K0`–`K11` | `1` `2` `3` `4` `5` `6` `7` `8` `9` `0` `-` `=` |
| `K12`–`K24` | TAB `q` `w` `e` `r` `t` `y` `u` `i` `o` `p` `[` `]` |
| `K25`–`K35` | `a` `s` `d` `f` `g` `h` `j` `k` `l` `;` `'` |
| `K36`–`K45` | `z` `x` `c` `v` `b` `n` `m` `,` `.` `/` |
| `K46`, `K47` | SPACE, ENTER |

**Before you save a file of your own** (or while yours can't be read), PyLZR uses a starter: one scene, "Blackout"
(`"*": {"blackout": true}`), on the quiet cue `L0H0` and on SPACE (`K46`), as SPACE is SoundSwitch's blackout look in
MIDI mode. Your file replaces it entirely, so map those cues yourself if you want them.

<!-- example: scenes -->
```json
{
  "version": 1,
  "scenes": [
    {
      "name": "Red tunnel",
      "fade": 0.5,
      "states": {
        "*": {"power": "on", "pattern": {"category": "tunnel", "scales": {"energy": 0.8}}, "color": "red", "size": 0.6},
        "Laser R": {"color": "blue", "pos_x@b": -0.2}
      }
    },
    {
      "name": "Calm line",
      "states": {"*": {"power": "on", "pattern": {"category": "line"}, "color": "green"}}
    },
    {
      "name": "Blue accent",
      "keep": "layers",
      "states": {"*": {"pattern@b": {"category": "line"}, "color@b": "blue"}}
    },
    {
      "name": "Blackout",
      "states": {"*": {"blackout": true}}
    }
  ],
  "cues": {"L0H0": "Blackout", "L1H0": "Calm line", "L2H0": "Red tunnel", "K20": "Blue accent", "K46": "Blackout"}
}
```

# PyLZR roadmap

The phases, in order, with what each one adds and what it rests on. Design notes for the bigger pieces are in
`docs/design/`; the current step-by-step work plan is `PLAN.md`. Written 13 Nov 2026 from the D2 plan, the audit
(12 Nov 2026, `docs/AUDIT.md`, which tracks every item's decision) and the decisions below. Updated 8 Dec 2026, when
D2 and D2.5 were finished (v0.6.0), and 28 Dec 2026, when D3 was finished (v0.7.0).

## Done

| Phase | Shipped as | What it added |
|---|---|---|
| D0 | v0.3–v0.4 | Sound mode over MIDI (4×4 mode matrix, dual mode), keyboard cues, waveform/spectrum display, saved settings, Windows support, CI on three OSes, the golden pipeline test |
| D1 | v0.5.0 | DMX over Art-Net: packets, universe (base + override layers), UDP sender, `DMXOutput` streaming at 40 Hz with status, Control Mode MIDI/DMX, the channel tester |
| D1.5 | v0.5.0 | Node discovery (ArtPoll/ArtPollReply), "answered" indicator, Find menu |
| D2 (components 0–12) | v0.6.0 | The pure `pylzr/fixtures/` package (attributes, vocabulary, OFL profiles, mappings, patterns, bindings, renderer, patch/Rig, library), the shipped Gruolin profile + binding, Fixtures list in Settings, the tester in tabs, the Attributes tab, the Patterns tab (`docs/design/d2-patterns-tab.md`), the README section and `docs/fixtures.md` |
| D2.5 | v0.6.0 | Fail-safe output (`docs/design/safety-phase.md`): blackout before anything that can block on exit (P2), sent three times (P3), an exception hook with an emergency stop (P1), debounced settings writes (P5), cue logic before display redraws (P7), an audio stall gives a warning and the quiet cue (P4), starting without an input device (P6) |
| GUI restyle, wireframe pass, finishing touches | v0.6.0 | Theme tokens, style roles, reusable widgets, bundled fonts and icons, plot polish |
| D3 prep | v0.7.0 | Cues instead of MIDI note numbers (I2, `docs/design/cue-abstraction.md`), the non-GUI app object (I3 with I10 and P11, `docs/design/app-object.md`), the pull-model frame clock (I4, `docs/design/frame-clock.md`); merged as PR #21 |
| D3 | v0.7.0 | Scenes (`docs/design/d3-scenes.md`): `scenes.json` (named looks in attributes, for every fixture or one, a cue→scene map, the starter book), the scene player (keep modes, fades, the frame source), DMX mode playing scenes from sound mode and the keyboard (an audio stall plays the quiet cue's scene), the tester's Scenes and Cues tabs, Blackout |

### Open checks (hardware, yours)
- **D2.5:** close PyLZR while the Gruolin is lit; pull the node's cable, then plug it back. Note what the CR011R does
  without DMX (holds the last frame, or goes dark) in the README's DMX section.
- **D2 component 11:** tag three patterns in two categories, restart, and see them in the Attributes tab and on the
  laser (`PLAN.md`, Task 9).
- **D3:** two Gruolins and a cue grid of four scenes; fades look right; the tester still overrides; Blackout from the
  Cues tab and from SPACE; map a key in the Cues tab and press it; watch the grid follow sound mode (Tasks 17–20).

## Next

### D4: dynamic sound mode → v0.8.0 — `docs/design/d4-dynamic-sound-mode.md`
First, benchmarks behind `PYLZR_BENCH=1` (audit I8), so the next two are measured. Then the analysis worker thread
(audit I1, with the chunk-queue bound, audit P8, and the audio-stall check moved onto it) and a 1024-sample hop with a
2048-sample window (audit I7). Then per-hop features (band energies, level, onsets) that nudge attributes such as
speed, size or position within a scene, while big changes still switch scenes. `PLAN.md` Tasks 22–28: benchmarks
(22), the worker (23), the hop and features (24), modulations in `scenes.json` (25), playing them (26), their table in
the tester's Scenes tab (27), docs and v0.8.0 (28).

### PyQt6 spike (before D6)
A branch that builds the app on PyQt6: enum namespaces, `exec()`, pyqtgraph on Qt6, the stylesheet and `set_role`
unchanged. Decides whether D6's timeline UI is built on Qt 5 or 6.
Also re-check that `SettingsStore`'s `QSettings` subclass still holds back Qt's automatic write (it ignores the
`UpdateRequest` event Qt 5.15 posts itself; design Q14): the two pinning tests in `tests/test_settings_store.py`,
`test_a_change_waits_for_the_flush_timer` and `test_many_changes_are_written_once_on_flush`, must still pass.

### D6: timecoded shows → v0.9.0 — `docs/design/d6-timecode-shows.md`
Program looks against an audio file (or import them from a DAW) and play them back in sync.

### D5: auto-binding standard OFL lasers — `docs/design/d5-auto-binding.md`
Draft a binding from any OFL profile by capability type, pattern-request fallbacks, and an on-screen coverage
report. Moved after D6: it has no user until a second laser exists. Pull it forward when one is bought.

### D7: machine learning → v1.0 — `docs/design/d7-machine-learning.md`
Train on D6 shows plus D4 features so the live sound-reactive output reacts the way the shows were programmed.

## Folded into other work
Small audit items with no phase of their own (`docs/AUDIT.md` has the details):
- **I6** (one combo fill/select helper in `widgets.py`; status details as `ElidedLabel`s) and **I9** (pyqtgraph's
  `antialias` option set in `style.apply`): done in component 11, part 1 (PLAN Task 8).
- **P11** (stop node discovery's 50 ms drain timer when nothing is listening): done in D3 prep 2 (PLAN Task 13).
  The timer runs only while a search runs or in DMX mode (`NodeDiscovery.set_watching`, set by `App`).
- **P10** (re-read only changed fixture files on reload): with D5, when a second laser (and more bindings) arrives;
  earlier only if the Settings reload becomes noticeable.
- **P13** (code used only by tests): done in component 12 (PLAN Task 10). Component 11 used none of the five items,
  so all were removed.

## Cut
- **The C++ rewrite.** Measured hot paths are 1–180 µs (12 Nov audit); latency comes from the 46 ms chunk, the
  averaging window and GUI-thread coupling, which D4's first two components fix in Python.

## Standing decisions
| Topic | Decision |
|---|---|
| Content speaks only attributes | Scenes, modulations, shows and the model never use channel numbers; a binding turns attributes into DMX |
| Core attribute list | What any laser could do; one laser's extras are `x_…` attributes in its binding |
| Profiles | OFL format, read-only subset; 16-bit and matrix fixtures refused with a clear message |
| Layers | `a`, `b`, … by channel offset; whole-fixture attributes (power, blackout) never shift |
| Safety rules | Every value a mapping can send lies on a described segment; never Maintenance; NoFunction only for off values; testers use the override layer only |
| Data files | Versioned JSON, strict loading with exact places in errors, atomic stable saves, user files never overwritten by updates |
| Folders | Shipped files in the package; yours in `<config>/PyLZR/fixtures/` next to `PyLZR.ini`; `patch.json`, `vocabulary.json`, `scenes.json` there too, and later shows |
| Pattern tags | Category + named scales at 5 levels stored as 0.2–1.0; starter lists plus yours |
| Output while unattended | Any abnormal exit tries to black out first; blackout frames are repeated; audio that stops gives the quiet cue, not a held look; the GUI never sits between audio and cues once D4 lands |
| Toolkit | PyQt5 until the PyQt6 spike decides otherwise, before D6 |
| Working method | One component at a time, a stop for review and a commit message after each; suite ×3 + ruff; golden files regenerated only on purpose |

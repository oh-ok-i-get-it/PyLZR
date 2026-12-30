# PLAN: D4, dynamic sound mode (v0.8.0)

Branch: `hayden/dyanmic-sound-mode`, from `main` at `5c6f8d2` (PR #22: D3, v0.7.0). Same procedure as before: one
task at a time, an in-depth plan first, stop for review, commit message given.

Tasks 1–21 are done and merged:
- Tasks 1–11: D2.5 fail-safe output, D2 components 11 and 12, and the CI fixes (v0.6.0). Their plan is
  `git show f5f4232:PLAN.md`.
- Tasks 12–14: the D3 prep refactors. Their plan is `git show 1542541:PLAN.md`.
- Tasks 15–21: D3, scenes (v0.7.0). Their plan is `git show 5c6f8d2:PLAN.md`.

The in-depth plans are in `docs/plans/`, and the open hardware checks in `ROADMAP.md` ("Open checks").

D4 makes sound mode **dynamic**: small changes in the music nudge attributes inside the scene playing (speed, size,
position, strobe), while big changes still switch scenes through sound mode's cues. First the analysis is measured
(benchmarks), moved off the GUI thread (the worker) and made twice as frequent (the hop); then features drive
per-scene modulations. Design: `docs/design/d4-dynamic-sound-mode.md`. The tasks follow its seven migration steps,
one task each. Each leaves the app working:

| Task | Step | What | Audit | Changes what the app does |
|---|---|---|---|---|
| 22 | 0 | Benchmarks behind `PYLZR_BENCH=1` | I8 | no (tests only) |
| 23 | 1 | The analysis worker thread; the queue bound; the stall check moves | I1, P8 (P4) | **yes**, not visibly: cues stop waiting for the GUI. Hardware check |
| 24 | 2 | A 1024-sample hop with the 2048 window; per-hop `Features` | I7 | yes: analysis every 23 ms; golden regenerated |
| 25 | 3 | `Modulation`, `Modulator` and `scenes.json`'s `modulations` (pure) | | no (a broken file is listed) |
| 26 | 4 | The player applies modulations; `App` feeds it features | | **yes**: hardware check |
| 27 | 5 | The modulation table in the tester's Scenes tab | | yes |
| 28 | 6 | README, v0.8.0 | | docs |

Open questions continue the global numbering: D4's design questions are Q51–Q55 (its Q1–Q5); Q54 (was Q4, the audio
stall) was decided in D2.5. New: Q56 (when a benchmark fails) and Q57 (where the modulation table lives). Each is
built as the most reversible option and marked `# ASSUMPTION(Q<n>)`. The table is in the design note. To decide
before the task that needs it: Q51, Q52 and Q55 before Task 24; Q53 before Task 25; Q57 before Task 27.

Every task ends with:
- `pytest -q` three runs in a row. Counts: 1914 at the start, 1919 planned after Task 22.
- `ruff check .`.
- The golden files changed only on purpose (`tests/golden/pipeline.json` changes in Task 24, on purpose).
- A regression table: break each guard, see its tests fail, restore the file byte for byte.
- From Task 23 on: `PYLZR_BENCH=1 pytest tests/bench -q` before (on the task's base commit) and after, both tables in
  the commit message.

Tags: **[mechanical]** = the change is fully specified here; **[careful]** = judgement calls, read the design first.

---

## Task 22 — Benchmarks behind `PYLZR_BENCH=1` (D4 step 0, audit I8) [careful]

- Design: `docs/design/d4-dynamic-sound-mode.md`, migration step 0.
- In-depth plan: `docs/plans/task-22-benchmarks.md`.
- Question, built as an assumption: Q56 (a bench fails only past a ceiling, a budget; the ratio to the audit's
  baseline is reported).

**Files:**
- New: `tests/benchkit.py` (the harness), `tests/bench/bench_compute.py`, `tests/bench/bench_gui.py`,
  `tests/bench/bench_latency.py`, `tests/test_bench_harness.py`.
- Changed: `tests/conftest.py` (keeps `tests/bench/` out unless `PYLZR_BENCH=1`; prints the table),
  `tests/fakes/pyaudio.py` (`frames_per_buffer`), `pyproject.toml` (`python_files`), README ("Running Tests").

**Change:**
- `benchkit.measure` times a callable (warm-up, then each run on its own: median, p95, max); `record` keeps a row
  and fails it only past its ceiling; the table is printed at the end of the run, ready for a commit message.
- `bench_compute.py`: the audit's rows (`Renderer.render`, `Rig.render`, `DMXUniverse.frame()` + `build_artdmx`, the
  FFT chain, the library reload) plus D3's `ScenePlayer.frame` (fading, and nothing changing) and the engine's
  per-frame analysis.
- `bench_gui.py`: `SettingsStore.set` and `flush`, `_soften`, the spectrum and waveform updates, a repaint.
- `bench_latency.py`: chunk-to-cue latency through a real `AudioEngine`, chunks fed from a thread playing PortAudio,
  with the GUI idle and with it busy (40 ms in every 50).
- Nothing in `src/` changes.

**Acceptance:**
- The normal suite doesn't collect the benches (1914 + 5 harness tests); `pytest tests/bench` without the variable
  skips them with the reason.
- With the variable, every row is printed and none passes its ceiling; the busy latency row is well above the idle
  one (the GUI coupling Task 23 removes).
- Golden files unchanged.

**Verify:** `pytest -q` ×3 (1919); `ruff check .`; the bench run twice (plan §7.3); the regression table (plan §7.5).

---

## Task 23 — The analysis worker thread (D4 step 1, audit I1 with P8) [careful]

- Design: `docs/design/d4-dynamic-sound-mode.md`, migration step 1 and "Calls into the engine from other threads".
- In-depth plan: written when the task starts.
- Q54 is decided (the stall handling came in D2.5 Task 6); this task moves its check onto the worker's thread.

**Change:**
- `analysis/worker.py`: `AnalysisWorker` replaces `FFTWorker`; it owns the gain, the FFT, `AudioAnalyzer` and
  `SoundMode`, and sends cues from its own thread. The engine owns the thread and forwards the worker's signals.
- Settings and the sound-mode switch become queued slots; `App` stops reaching into `engine.sound_mode`.
- `App`'s cue handler posts DMX cues onto the player's (GUI) thread.
- The queue bound (P8): past 2 chunks pending, display emits are dropped and counted ("late" in Performance);
  analysis never is.
- The stall check timer and the quiet cue run on the worker's thread.

**Acceptance:** cues reach MIDI with the GUI thread blocked; the busy latency bench row close to the idle one; golden
file unchanged; every engine, app and safety test passing with only the thread-ownership test's contract changed.

---

## Task 24 — The 1024-sample hop and per-hop features (D4 step 2, audit I7) [careful]

- Design: migration step 2. Questions to decide first: Q51 (hop size), Q52 (feature set), Q55 (`count_rate` units).
- In-depth plan: written when the task starts.

**Change:** `HOP = 1024`; the audio stream delivers hops, the worker keeps a 2048-sample window; `FeatureExtractor`
emits `Features` every hop (`features_ready`); the analyzer counts hops; `DM_TOGGLE_FRAMES` doubles. The pipeline
golden is regenerated on purpose (twice the frames, the same averages within tolerance).

---

## Task 25 — Modulations in the scene file (D4 step 3) [careful]

- Design: migration step 3. Question to decide first: Q53 (per scene or global).
- In-depth plan: written when the task starts.

**Change:** `show/modulation.py` (pure): `Modulation`, `Modulator` (`update` per hop, `apply` per frame, smoothing,
onset decay, clamping). `scenes.json` gains an optional `modulations` list per scene, loaded strictly; files without
it are unchanged byte for byte. Nothing plays them yet.

---

## Task 26 — Playing modulations (D4 step 4) [careful]

- Design: migration step 4.
- In-depth plan: written when the task starts.

**Change:** `ScenePlayer.frame` applies the modulator after the fade's blend and before the render, and renders every
frame while a scene with modulations plays; `App` connects `features_ready` to it. A hand-written modulation
(`scan_speed` from `level`) for the hardware check.

---

## Task 27 — The modulation table (D4 step 5) [careful]

- Design: migration step 5. Question to decide first: Q57 (where the table lives).
- In-depth plan: written when the task starts.

**Change:** a table of the selected scene's modulations (feature, attribute, depth, smoothing), saved through
`App.save_scenes`.

---

## Task 28 — Docs and v0.8.0 (D4 step 6) [mechanical]

- Design: migration step 6.
- In-depth plan: written when the task starts.

**Change:** README (features, usage, the benchmarks), version 0.8.0 in `pyproject.toml`, README and `uv.lock`; the
design note's "As built"; ROADMAP and AUDIT.

---

## After Task 28
- D4 is done: merging the branch is your call.
- Then the PyQt6 spike, before D6 (`ROADMAP.md`).

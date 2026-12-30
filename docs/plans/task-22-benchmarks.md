# Task 22: benchmarks behind `PYLZR_BENCH=1` (D4 step 0, audit I8): implementation plan

Branch `hayden/dyanmic-sound-mode`, from `main` at `5c6f8d2` (PR #22 merged: D3, v0.7.0). Baseline: `pytest -q`
gives **1914 passed**.

- Task text: `PLAN.md`, Task 22.
- Design: `docs/design/d4-dynamic-sound-mode.md`, migration step 0 (updated in this planning step, see section 9).
- Audit: `docs/AUDIT.md` I8, and the measured table in its section 1.

Tasks 23 (the analysis worker thread) and 24 (the 1024-sample hop) change where and how often the analysis runs. This
task makes their effect a number instead of a claim: a small timing harness, three bench files that time the hot paths
and the chunk-to-cue latency, and a table printed at the end of the run, ready to paste into a commit message. The
benches run only with `PYLZR_BENCH=1`; the normal suite doesn't collect them, so its count and its time don't change
apart from five tests of the harness itself.

Nothing in `src/` changes.

The guards:
- the normal suite: 1914 tests unchanged, plus 5;
- the golden files.

---

## 1. What's there today (checked in this planning step)

| What | Where | Today |
|---|---|---|
| Bench files | `git ls-files` | none. The audit's numbers (12 Nov 2026) came from scratchpad scripts that aren't kept |
| The audit's baselines | `docs/AUDIT.md`, section 1, "Measured on this machine" | library reload 7.1 ms; `Renderer.render` (20 attributes, 2 layers) 0.085 ms; `Rig.render` (two Gruolins) 0.18 ms; `DMXUniverse.frame()` + `build_artdmx` 0.001 ms; FFT chain 0.013 ms; `_soften` 0.011 ms; `SettingsStore.set` 2.2 ms (max 4.1), before P5 debounced it |
| Paths added since | D3 | `ScenePlayer.frame` (a cut, a fade), `render_look`; the frame-source budget is 10 ms (`dmx/dmx_output.py`, `_check_budget`) |
| The chunk path | `engine.py:247-252` → `:199-216` → `analysis/fft_worker.py:33-37` → `engine.py:218-236` | PortAudio's thread stamps the stall watch and emits `_chunk_captured`; the GUI thread applies gain and queues the FFT; the FFT thread emits `resultReady`; the GUI thread runs the analyzer and sound mode, which calls `output.send(cue)` |
| Feeding audio in tests | `tests/fakes/pyaudio.py:45-52` | `deliver(data)` calls the active stream's callback on the calling thread, as PortAudio would from its own |
| pytest collection | `pyproject.toml` `[tool.pytest.ini_options]` | `testpaths = ["tests"]`, the default `python_files` (`test_*.py`, `*_test.py`) |
| Opt-in switches | `tests/test_pipeline_golden.py:11` | `PYLZR_UPDATE_GOLDEN=1` regenerates a golden; the README's "Running Tests" documents it (`README.md:412`) |

Two facts tried in this planning step (scratchpad, not kept):
- pytest collects a file named on the command line even when `collect_ignore_glob` matches it. So the bench modules
  also need a module-level skip, or `pytest tests/bench` without the variable would run them.
- The latency harness of section 2.4 works today and separates the two cases: chunk-to-cue **0.51 ms median, 0.83 ms
  p95** with the GUI idle; **16.7 ms median, 41.1 ms p95** with the GUI thread busy 40 ms in every 50 (60 chunks each).
  The first chunk of a run took 13 ms (first-call costs), hence a warm-up.

---

## 2. Changes by file

### 2.1 `tests/benchkit.py` (new): the harness

Plain Python, no Qt, no pytest import at module level (the harness tests import it).

```python
ENABLED = os.environ.get('PYLZR_BENCH') == '1'
SKIP_REASON = 'benchmarks: set PYLZR_BENCH=1 to run them'

@dataclass(frozen=True)
class Timing:
    runs: int
    median: float            # seconds
    p95: float               # nearest-rank 95th percentile
    max: float

def measure(fn: Callable[[], object], *, runs: int = 500, warmup: int = 50,
            clock: Callable[[], float] = time.perf_counter) -> Timing
    """Call fn warmup times untimed, then runs times, each timed on its own."""

def timing_of(samples: Sequence[float]) -> Timing          # for samples taken elsewhere (the latency bench)

@dataclass(frozen=True)
class Row:
    name: str
    timing: Timing
    baseline: float | None = None    # seconds: the audit's figure (12 Nov 2026), None for paths it didn't measure
    ceiling: float | None = None     # seconds: the median must not exceed it; None = report only

ROWS: list[Row] = []

def record(row: Row) -> None
    """Keep the row for the summary table, then fail if its median is above its ceiling. The row is kept even when
    it fails, so the table shows the number that failed."""

def table(rows: Sequence[Row]) -> str
    """A Markdown table: Path | Median | p95 | Max | Baseline | × baseline | Ceiling."""
```

Details:
- `measure` times each call with two `clock()` reads; the clock's own cost (about 0.1 µs) is part of every sample
  and is not subtracted (it's well under the smallest row, about 1 µs).
- Percentile: nearest rank on the sorted samples, `sorted[ceil(0.95 * n) - 1]`; median: `statistics.median`. Exact
  and simple to check by hand in the tests.
- Units in `table`: below 1 ms in µs with one decimal (`85.3 µs`), else ms with two (`2.20 ms`); `—` for a missing
  baseline or ceiling; `× baseline` with one decimal (`1.1×`).
- `record`'s failure message names the row and both numbers: `Rig.render, two Gruolins: median 2.41 ms is above its
  ceiling of 2.00 ms`.

### 2.2 `tests/conftest.py`: keep benches out, print the table

```python
import benchkit                     # with the other test-helper imports

# Benchmarks (tests/bench/, audit I8) run only with PYLZR_BENCH=1
collect_ignore = [] if benchkit.ENABLED else ['bench']

def pytest_terminal_summary(terminalreporter):
    if benchkit.ROWS:
        terminalreporter.write_sep('=', 'benchmarks')
        terminalreporter.write_line(benchkit.machine())        # Python, OS, CPU count, date
        terminalreporter.write_line(benchkit.table(benchkit.ROWS))
```

`benchkit.machine()` is one line, e.g. `Python 3.12.8, Windows 11 (AMD64), 16 CPUs, 2026-12-29`, so two tables can be
compared knowing where each came from. It's printed with `-q` too.

### 2.3 `pyproject.toml`

`python_files = ["test_*.py", "bench_*.py"]` in `[tool.pytest.ini_options]`, with a comment pointing at
`tests/bench/`. Nothing else is named `bench_*.py`.

### 2.4 `tests/bench/` (new folder, three files)

A folder rather than `tests/bench_*.py` side by side with the tests (the design note said that, and is corrected in
this step): `pytest tests/bench` runs them all in any shell, where a glob doesn't expand in PowerShell. Each file
starts with:

```python
pytestmark = pytest.mark.skipif(not benchkit.ENABLED, reason=benchkit.SKIP_REASON)
```

Every benchmark is one test function that measures one path and calls `record`. They reuse the tests' fixtures and
helpers (`qapp`, `tone_chunks`, `player_rigs`, `shipped`); `tests/conftest.py` puts `tests/` on `sys.path` for them.

**`bench_compute.py`**: the pure paths (no event loop).

| Row | How | Baseline | Ceiling |
|---|---|---|---|
| `Renderer.render`, 20 attributes, 2 layers | the shipped Gruolin (`shipped.tagged_gruolin()`), a state of 20 keys over layers `a` and `b` built from its own attributes (numbers at 0.5, choices at their first, a pattern request) | 0.085 ms | 1 ms |
| `Rig.render`, two Gruolins | `player_rigs.TWO`, the `RED` scene's states | 0.18 ms | 2 ms |
| `ScenePlayer.frame`, two Gruolins, fading | `player_rigs.TWO`, `FADE_BOOK`; a 1000 s fade so every call is mid-fade; `t` advances 25 ms a call | — | 2.5 ms (a quarter of the frame-source budget) |
| `ScenePlayer.frame`, nothing changing | the same player after the fade ends (returns None) | — | 0.05 ms |
| `DMXUniverse.frame()` + `build_artdmx` | 512 channels set, override over part of them | 0.001 ms | 0.1 ms |
| FFT chain | `FFTWorker(BandLayout(CHUNK, SAMPLE_RATE)).process(chunk)`, Hann window, no receivers | 0.013 ms | 1 ms |
| Analysis per frame | `AudioEngine._on_spectrum(spectrum)` with sound mode on, `count_rate` 1, cutoffs placed so every call sends a cue to a recording output (no displays connected) | — | 2 ms |
| `FixtureLibrary(None)` reload | runs 20, warm-up 2 | 7.1 ms | 100 ms |

The two engine rows name today's code (`FFTWorker`, `_on_spectrum`). Task 23 moves both into `AnalysisWorker` and
updates these two rows to the worker's equivalents in its own commit; the row names stay, so the tables compare.

**`bench_gui.py`**: the GUI thread's display and settings work (offscreen, `styled_app`).

| Row | How | Baseline | Ceiling |
|---|---|---|---|
| `SettingsStore.set` (queued) | one key, alternating two values | — (2.2 ms before P5) | 0.5 ms |
| `SettingsStore.flush`, one change | `set` then `flush`, untimed `set`; runs 30, warm-up 3 | 2.2 ms (max 4.1) | 50 ms |
| `_soften` | `spectrum_widget._soften` on a real spectrum | 0.011 ms | 1 ms |
| `SpectrumWidget.update_spectrum` | a shown 1200 × 400 widget, `tone_chunks` spectra in turn | — | 10 ms |
| `SpectrumWidget.update_waveform` | the same widget, a 2048-sample chunk | — | 10 ms |
| `SpectrumWidget` repaint | `repaint()` after an update (offscreen raster), runs 100 | — | 20 ms |

**`bench_latency.py`**: chunk-to-cue latency through a real `AudioEngine`.

- A recording output stamps `time.perf_counter()` in `send()`. The engine is started with sound mode on and
  `analyzer.count_rate = 1`. Chunks alternate between a loud and a quiet tone (`tone_chunks(1, (80, 400))`, `(80, 5)`),
  so every chunk gives a cue (LOW 2 and LOW 0 in turn; probed above).
- A feeder thread plays PortAudio: every `frames / SAMPLE_RATE` seconds (46.4 ms today, from the fake stream's
  `frames_per_buffer`, so Task 24's smaller buffer is picked up) it stamps `perf_counter()` and calls
  `fake_pyaudio.deliver(chunk)`. It waits by `perf_counter`, sleeping 0.5 ms at a time.
- The main thread runs the event loop (`processEvents` with a 5 ms wait) until the feeder is done and every cue has
  arrived, or a deadline (run length + 5 s) passes.
- 5 warm-up chunks, then 100 timed. Latency of chunk *i* = its cue's stamp − its delivery stamp. The bench fails if
  the cue count isn't the chunk count (cues are matched by order).
- Two rows, both **report only** (no ceiling):
  - `chunk → cue, GUI idle`;
  - `chunk → cue, GUI busy (40 ms in every 50)`: a 50 ms `QTimer` on the GUI thread whose slot sleeps 40 ms, standing
    in for a Settings reload or a modal opening. The bench checks the timer fired at least 80 times, so the scenario
    can't quietly run idle.

Expected now: idle under 1 ms median; busy around 17 ms median and 40 ms p95. After Task 23 the busy row should be
close to the idle one; that's Task 23's acceptance, not this task's.

### 2.5 `tests/fakes/pyaudio.py`

`_Stream.frames_per_buffer` as a public attribute (renamed from `_frames`; two uses in the file), for the latency
bench. Its own tests and the engine tests don't read it.

### 2.6 `README.md`, "Running Tests"

One paragraph after the golden-file one:

> **Benchmarks** time the hot paths and the delay from an audio chunk to its cue: `PYLZR_BENCH=1 uv run --extra dev
> pytest tests/bench -q` (PowerShell: `$env:PYLZR_BENCH=1; uv run --extra dev pytest tests/bench -q`). They print a
> table at the end, with the audit's figures as baselines; a row fails only if it's far past its budget. The normal
> run skips them.

---

## 3. New and changed names

| Name | Where | Kind |
|---|---|---|
| `benchkit` (`ENABLED`, `SKIP_REASON`, `Timing`, `measure`, `timing_of`, `Row`, `ROWS`, `record`, `table`, `machine`) | `tests/benchkit.py` | new test helper |
| `collect_ignore`, `pytest_terminal_summary` | `tests/conftest.py` | new hooks |
| `tests/bench/bench_compute.py`, `bench_gui.py`, `bench_latency.py` | new | opt-in benches |
| `_Stream.frames_per_buffer` | `tests/fakes/pyaudio.py` | renamed from `_frames` |
| `python_files` | `pyproject.toml` | new setting |

---

## 4. Edge cases

- **Run without the variable, folder named:** `pytest tests/bench` collects the files (named paths bypass
  `collect_ignore`), then skips every test with the reason. Shown as skipped, never run.
- **Run with the variable, whole suite:** `PYLZR_BENCH=1 pytest -q` runs the suite and the benches; the table comes
  last. Allowed, slower (the latency bench takes about 10 s).
- **A ceiling exceeded:** that bench fails with the message of section 2.1; the table still shows its row.
- **A busy machine:** medians resist one-off pauses; p95 and max show them. Ceilings are budgets an order of magnitude
  above today's numbers, so a slow machine reports, not fails (Task 19's three-times-slower machine stays well under).
- **Latency cue count off:** if sound mode drops a cue (a mode that doesn't change), the bench fails naming the counts,
  rather than pairing the wrong stamps.
- **Benches and global state:** they run under the same autouse fixtures (fresh settings folder, fake devices); the
  engine and widgets are shut down or closed at the end of each bench.
- **CI:** no job sets `PYLZR_BENCH`; the CI runners' numbers wouldn't compare from run to run anyway.

---

## 5. Order of work (the suite green after each step)

1. `tests/benchkit.py` and `tests/test_bench_harness.py` tests 1–4 (section 6).
2. `pyproject.toml`, the conftest hooks, test 5.
3. `bench_compute.py`; run with the variable and check the table by eye against the audit's numbers.
4. The fake's `frames_per_buffer`; `bench_latency.py`; check idle against busy (section 7.3).
5. `bench_gui.py`.
6. README paragraph; docs (section 8).

---

## 6. Tests (+5: 1914 → 1919)

### 6.1 `tests/test_bench_harness.py` (new, 5)

1. `test_measure_times_each_run_after_the_warmup`: a fake clock that steps by a scripted list; `measure(fn, runs=5,
   warmup=2, clock=…)` calls `fn` 7 times and gives the exact median, p95 and max of the 5 timed spans; the warm-up
   spans (made large on purpose) are not among them.
2. `test_a_row_past_its_ceiling_fails_and_names_itself`: `record` raises `AssertionError` whose message has the row's
   name and both numbers; a median equal to the ceiling passes; the failing row is still in `ROWS` (the test restores
   `ROWS` afterwards).
3. `test_a_row_without_a_ceiling_only_reports`: any median passes.
4. `test_the_table_reads_like_a_commit_message`: exact text for three rows (µs and ms units, a missing baseline as
   `—`, the ratio).
5. `test_benches_stay_out_of_the_normal_run`: with the variable unset, `conftest.collect_ignore == ['bench']`; and
   each of the three bench modules (imported with `importlib`) carries the skip mark with `SKIP_REASON`. With the
   variable set (monkeypatched, `benchkit` reloaded in the test), `ENABLED` is true.

### 6.2 Must pass unchanged
- All 1914 existing tests, including `tests/test_audio_input.py` and `tests/test_engine.py` (they use the fake stream
  but not the renamed field).
- `tests/test_architecture.py`: nothing in `src/` changes.
- The golden files.

---

## 7. Verification

1. `pytest -q` three runs in a row: 1919 passed, no skips added (the bench folder isn't collected).
2. `ruff check .` clean (the bench files and `benchkit.py` are linted like the tests).
3. `PYLZR_BENCH=1 pytest tests/bench -q`, twice: every row present, no ceiling hit, the two runs' medians within
   about 20 % of each other for the compute rows. The busy latency row's median at least 5 ms above the idle row's
   (it measures the GUI coupling Task 23 removes). The table goes in the commit message and in HANDOFF.
4. `pytest tests/bench -q` without the variable: every bench skipped with the reason.
5. Regression table: break each guard, run its tests, restore the file byte for byte (`git diff --stat` identical
   before and after):

| Break | Caught by |
|---|---|
| `collect_ignore` always `[]` | test 5; the normal run's count grows by the benches |
| The skip mark removed from one bench file | test 5 |
| `measure` times the warm-up calls too | test 1 |
| `record` compares with `<` instead of `<=`, or records only passing rows | test 2 |
| `table` always in ms | test 4 |
| The latency bench's busy timer never started | the bench's own timer-count check (run with the variable) |

---

## 8. Docs (with the build)

- `docs/AUDIT.md` I8: decision "adopted", where "`tests/benchkit.py`, `tests/bench/`; PLAN Task 22", status done with
  the commit hash.
- `docs/design/d4-dynamic-sound-mode.md`: migration step 0 marked built, with the first table's date.
- `HANDOFF.md`, `PLAN.md` (Task 22 DONE, 1919), README (section 2.6).

---

## 9. Decisions and open questions

- **Q56 (new), built as an assumption:** a bench fails only when a row's median passes its ceiling, a budget roughly
  ten times today's figure; the ratio to the audit's baseline is reported, never checked. Ratios to a number measured
  once, on one machine, would fail on any slower one; budgets catch real regressions (a render that went from µs to
  ms). `# ASSUMPTION(Q56)` in `benchkit.record`. Alternatives: fail on a ratio (say 3× baseline), or report only.
- The latency rows have no ceiling: the busy one is the problem Task 23 fixes, and both depend on the OS scheduler.
  Task 23 may add one for the busy row once the worker makes it small.
- No new dependency (`pytest-benchmark` would do much of this, but adds a package and a lock change for ~100 lines
  of helper).
- `tests/bench/` rather than `tests/bench_*.py`: corrected in the design note in this planning step.

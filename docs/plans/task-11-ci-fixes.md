# Task 11: CI fixes for Python 3.11 and fresh Windows checkouts: implementation plan

Branch `hayden/components-pt3` (PR to `main`). Baseline: `pytest -q` gives **1533 passed** locally (at `8acfb1f`),
but CI fails 5 of its 9 `test` jobs, so the PR can't be merged.

- No design note: this changes no behaviour. This plan is the whole spec.
- No audit item opens or closes, so `docs/AUDIT.md` doesn't change.
- Approved 8 Dec 2026. This plan and PLAN.md's Task 11 entry (section 2.5) are committed on their own, before the
  build, as for Tasks 8–10.

---

## 1. What's there (checked in this planning step)

### 1.1 The CI results for `8acfb1f`

From the GitHub API (check runs for the head commit; the job logs need a login, so the causes were reproduced
locally, see 1.2):

| Job | Result | pytest exit | Cause |
|---|---|---|---|
| lint, lock, package | pass | | |
| installer / windows, ubuntu | pass | | |
| installer / macos | still queued (GitHub's macOS capacity notice), not failed | | |
| ubuntu / macos py3.12 locked, ubuntu / macos py3.12 latest | pass | | |
| **ubuntu / macos / windows py3.11 locked** | **fail** | 2 | A |
| **windows py3.12 locked, windows py3.12 latest** | **fail** | 1 | B |

`main` (`c3f8470`) passes every job, and `main` is already merged into the branch (`git log HEAD..origin/main` is
empty). So both causes are on the branch, and there's nothing to merge from `main` first.

The "Node.js 20 is deprecated" annotations on `actions/checkout@v4` and `actions/setup-python@v5` are warnings, not
failures. Out of scope (section 10).

### 1.2 How the causes were reproduced

The way CI runs: a fresh `git clone` of the branch in the scratchpad (not the working copy),
`uv sync --locked --extra dev`, `QT_QPA_PLATFORM=offscreen uv run --no-sync pytest -v`. Python 3.11 came from uv
with `UV_PYTHON_INSTALL_DIR` and `UV_PROJECT_ENVIRONMENT` set inside the scratchpad, so nothing was installed
system-wide.

| Run | Result |
|---|---|
| Working copy, 3.12 | 1533 passed (why CI differs: 1.4) |
| Fresh clone, 3.12 | 1 failed (`test_the_file_is_in_canonical_form`), 1532 passed: **B** |
| Fresh clone, 3.11 | 36 collection errors, pytest exit 2: **A** |
| Fresh clone with both fixes (section 2), 3.12 | 1533 passed |
| Fresh clone with both fixes, 3.11 | 1533 passed |
| Fresh clone with both fixes | `ruff check .` clean, `uv lock --check` passes |

### 1.3 Cause A: a dataclass default that Python 3.11 rejects

`src/pylzr/fixtures/renderer.py:88`, in the frozen dataclass `Render`:

```python
patterns:    Mapping[str, PatternEntry | None] = MappingProxyType({})
```

`dataclasses` refuses a default whose type has no `__hash__`, because it can't tell whether the value is mutable.
`mappingproxy` only gained `__hash__` in Python 3.12, so on 3.11 the class definition raises:

```
ValueError: mutable default <class 'mappingproxy'> for field patterns is not allowed: use default_factory
```

`renderer.py` is imported by `fixtures/__init__.py` (through `library.py` → `patch.py`), so every test module that
imports `pylzr.fixtures` fails at collection: 36 errors, all with this message. The line came in with `60a8738`
(D2 part 6). It went unnoticed locally because `.python-version` is 3.12. Ruff can't catch it either: this is a
runtime check, not syntax (`ruff check --target-version py311` is clean).

Every other `MappingProxyType({})` in `src/` is fine on 3.11: two are function defaults (`renderer.py:206`,
`patch.py:224`) and the rest are built in function bodies or `__post_init__`. Every dataclass field default in `src/`
that isn't a constant or a tuple:

| Where | Default | 3.11 |
|---|---|---|
| `attributes.py:160` `AttrKey.layer` | `DEFAULT_LAYER` (a str) | fine |
| `binding.py:94–95`, `patterns.py:69`, `specs.py:314`, `attribute_tester.py:171–172` | `field(default_factory=…)` | fine |
| **`renderer.py:88` `Render.patterns`** | **`MappingProxyType({})`** | **ValueError** |

### 1.4 Cause B: a fresh Windows checkout gives the Gruolin binding CRLF

`tests/test_gruolin_binding.py:54–56`:

```python
def test_the_file_is_in_canonical_form(binding):
    """Saving it changes nothing, so tagging patterns later gives a clean diff."""
    assert resource('bindings', f'{KEY}.json').read_bytes() == dumps(binding.to_json()).encode('utf-8')
```

`dumps` writes LF. Windows runners check out with `core.autocrlf=true`, so
`src/pylzr/fixtures/data/bindings/gruolin/rgb-beam-36ch.json` arrives with CRLF and the bytes differ at index 1.
The working copy passes only because PyLZR wrote that file with LF and git hasn't rewritten it since
(`git ls-files --eol` shows `i/lf w/lf`). Any fresh clone on this machine fails the same way.

`.gitattributes` already pins `*.sh` to LF for the same kind of reason. It says nothing about JSON.

Other tests that compare bytes, checked:

| Test | Compares | Affected? |
|---|---|---|
| `test_gruolin_binding.py:56` | tracked file vs `dumps` | **yes** |
| `test_main_window_attributes.py:115–120`, `test_library.py:200–203` | a tracked file with itself, before and after | no |
| `test_binding.py:84–88`, `test_jsonio.py:247`, `test_patch.py:36` | files written to `tmp_path` | no |
| `test_gruolin_renders.py:81`, `test_pipeline_golden.py:85` | golden files, through `json.loads` | no |

The tracked JSON files are the two shipped fixture files, `tests/data/ofl/laserworld/el-400rgb-mk2.json` and the two
golden files. All five are LF in the index.

---

## 2. Changes by file

### 2.1 `src/pylzr/fixtures/renderer.py` (fixes A)

- Line 32: `from dataclasses import dataclass, field`.
- Line 88:
  ```python
  patterns:    Mapping[str, PatternEntry | None] = field(default_factory=lambda: MappingProxyType({}))
  ```
  The column alignment stays.

Behaviour is the same on 3.12: a `Render` built without `patterns` still gets an empty read-only mapping, and
`Renderer.render` always passes one (`renderer.py:261`). `field(default=MappingProxyType({}))` would not do: the same
check runs on `field` defaults.

### 2.2 `.gitattributes` (fixes B)

Add, after the `*.sh` rule:

```
# JSON files must keep LF in every checkout too: PyLZR writes them with LF,
# and tests compare the shipped binding byte for byte with what it would save.
*.json text eol=lf
```

All five tracked JSON files are already LF in the index, so this changes no stored content. In the working copy,
`git ls-files --eol '*.json'` is checked before and after. Any file that shows `w/crlf` is checked out again
(`git checkout -- <file>`; the index content is unchanged, so this is safe). Then `git add --renormalize .` must
stage nothing but `.gitattributes`. The golden files' content doesn't change.

### 2.3 `tests/test_portability.py` (new): two guards that fail locally, not only on CI

Both causes went unseen because the local runs (Windows, 3.12, an old working copy) can't hit them. Each guard fails
on any OS and any Python version, in the run you already do before every commit.

```python
"""Things CI catches on another Python or OS, checked here on every one."""
```

| # | Test | Checks |
|---|---|---|
| 1 | `test_dataclass_defaults_are_plain` | AST walk over `src/**/*.py`. In every class decorated with `dataclass` (bare, called, or `dataclasses.dataclass`), each annotated field's default must be a constant, a tuple, a name, or a `field(…)` call. Anything else (a call such as `MappingProxyType({})`) is reported as `path:line Class.field`. The message says to use `field(default_factory=…)`, since 3.11 rejects unhashable defaults. |
| 2 | `test_json_files_keep_lf_in_every_checkout` | `git ls-files -z '*.json'`, then `git check-attr eol -- <files>`: every file reports `eol: lf`. Skipped (with the reason) when `git` isn't on PATH or the tests aren't in a git work tree. That's not the case in CI (actions/checkout) or here. |

About 45 lines, no Qt. Test 1 reuses the `ast` approach of `test_architecture.py` and the same `SRC` path. It stays
a separate file because `test_architecture.py`'s docstring is about the layers. Test 2 uses `subprocess.run(...,
check=True, cwd=<repo root>)`, like `test_fixtures_package_loads_nothing_heavy`. No network, no hardware.

Count: 1533 + 2 = **1535**.

### 2.4 `HANDOFF.md`

- Current state: Task 11 built, not committed, with its results (section 8), and that CI on the PR has to be
  re-checked after you push (I can't see it from here: no `gh`, and the logs need a login).
- Note 7 (line 225): add "except JSON files, which are LF in every checkout (`.gitattributes`): the canonical-form
  test compares the shipped binding byte for byte."

### 2.5 `PLAN.md`

- Title line: unchanged. "Design notes" list: "Task 11 (CI fixes): no design note; the plan is
  `docs/plans/task-11-ci-fixes.md`."
- Counts line: add "1535 after Task 11".
- History: "Task 11 (CI fixes) was added on 8 Dec 2026, after the PR's CI failed on Python 3.11 and Windows."
- New section after Task 10: `## Task 11 — CI fixes: Python 3.11 and fresh Windows checkouts [mechanical]`, with
  Change / Acceptance / Verify in the usual shape (from sections 2, 7 and 8 here).
- "After task 10" becomes "After task 11", same two bullets. Merging needs a green CI run first.

### 2.6 Not changed

`README.md` (it already promises 3.11 or 3.12, and this makes that true again), `ROADMAP.md`, `docs/AUDIT.md`,
`.github/workflows/tests.yml`, `pyproject.toml`, `uv.lock`, `tests/golden/`.

---

## 3. New and changed names

| Name | Where | Status |
|---|---|---|
| `Render.patterns` | `fixtures/renderer.py` | default now via `default_factory`; type and value unchanged |
| `tests/test_portability.py` | new | 2 tests (2.3) |

`fixtures/__init__.py`'s `__all__` doesn't change.

---

## 4. Safety

Nothing here changes what's sent. `Render.patterns` gets the same value as before, and on every real render it's
passed explicitly anyway. The golden files must come out unchanged (`git diff --stat tests/golden` empty): that's the
check that rendering didn't move.

---

## 5. Edge cases

- **Hashing a `Render`.** It's a frozen dataclass, so it gets a `__hash__` that hashes its fields. A `mappingproxy`
  over a `dict` is unhashable on both 3.11 and 3.12 (it hashes the dict underneath), so `hash(render)` raised before
  and still does. Nothing hashes one (the suite passes on 3.11 with the fix). Not changed.
- **Equality.** `MappingProxyType({}) == MappingProxyType({})` is True, so a fresh proxy per instance doesn't change
  `Render` equality.
- **Test 1's rule is stricter than Python.** A hashable call such as `frozenset()` is fine on 3.11 but fails the
  rule. Nothing in `src/` does that today (1.3). If it's ever wanted, use `field(default_factory=frozenset)` or a
  module constant (a name passes).
- **Test 2 outside git** (an unpacked sdist): skipped, not failed. The `package` job builds but doesn't run tests, so
  it isn't affected.
- **Old working copies elsewhere** (another machine with autocrlf) may still have a CRLF binding until it's checked
  out again. `git add --renormalize .` there stages nothing, because the index is LF. Mentioned in HANDOFF.
- **CRLF in source.** `renderer.py` and the new test file keep their folders' working-tree endings (HANDOFF note 7),
  edited with tools that preserve them.

---

## 6. Order of work

1. Save this plan as `docs/plans/task-11-ci-fixes.md` and add Task 11 to `PLAN.md` (2.5). Commit message for the
   plan, then **stop for review**.
2. `tests/test_portability.py` (2.3). Both tests fail: #1 on `renderer.py:88`, #2 on all five JSON files.
3. `renderer.py` (2.1). #1 passes.
4. `.gitattributes` (2.2), the working-copy check and `git add --renormalize .`. #2 passes.
5. `HANDOFF.md` (2.4) and `PLAN.md` (Task 11 → DONE, counts).
6. Verification (section 8), then the commit message, then stop for review.

---

## 7. Acceptance

- Python 3.11 can import `pylzr.fixtures`: the 3.11 run in a fresh clone collects and passes all 1535 tests.
- A fresh clone on Windows passes `test_the_file_is_in_canonical_form`.
- Both guards fail when their fix is undone (regression table, 8.4).
- No behaviour change: golden files unchanged.

---

## 8. Verification

1. `pytest tests/test_portability.py tests/test_gruolin_binding.py tests/test_renderer.py -q`.
2. `pytest -q` three runs in a row: **1535 passed**. `ruff check .` clean. `git diff --stat tests/golden` empty.
3. CI reproduced as in 1.2: a **fresh clone** in the scratchpad with the changes committed there (a throwaway
   commit; nothing is committed in the project):
   - 3.12: `UV_PYTHON=3.12 uv sync --locked --extra dev`, then `uv run --no-sync pytest -v`: 1535 passed.
   - 3.11 (scratch-only Python, as in 1.2): 1535 passed.
   - `git ls-files --eol src/pylzr/fixtures/data/bindings/gruolin/rgb-beam-36ch.json` shows `w/lf` on a fresh
     Windows clone.
   - `uv lock --check` passes.
4. Regression table: break each item, run its test, see it fail, restore byte for byte
   (`scratchpad/regress11.py`, as for Tasks 9 and 10):

   | Break | Must fail |
   |---|---|
   | `renderer.py:88` back to `= MappingProxyType({})` | `test_portability` #1 (on 3.12); the 3.11 run shows 36 collection errors |
   | `.gitattributes` without the `*.json` rule | `test_portability` #2; the fresh-clone 3.12 run fails `test_the_file_is_in_canonical_form` |
   | A `= dict()`-style call default added to a throwaway dataclass in the scratch clone | #1, naming that field |

5. After you push (yours): all 9 `test` jobs, lint, lock, package and the three installer jobs pass on the PR, and
   GitHub shows it can be merged.

---

## 9. Checklist

- [ ] Plan saved to `docs/plans/`; PLAN.md Task 11; plan commit message; stop for review.
- [ ] `tests/test_portability.py` (2 tests), failing first.
- [ ] `renderer.py`: `field(default_factory=…)`.
- [ ] `.gitattributes`: `*.json text eol=lf`; working copy checked; renormalize stages nothing else.
- [ ] HANDOFF (current state, note 7), PLAN (DONE, 1535).
- [ ] Suite ×3 (1535), ruff, goldens unchanged, fresh-clone runs on 3.12 and 3.11, regression table.
- [ ] Commit message (plain text), then stop for review.

---

## 10. Decisions in this plan (mine, to confirm in review)

1. **Keep 3.11, fix the code.** The README promises 3.11 or 3.12 (lines 143, 170, 322), and pip users on 3.11 would
   hit the same import error. Dropping 3.11 from CI and `requires-python` is the alternative; I don't recommend it.
2. **`*.json` repo-wide, not just the fixtures data folder.** PyLZR writes every JSON file with LF, and the golden
   and test data files are LF already. One rule is simpler than a list of folders, and it covers future shipped
   files.
3. **The two guard tests (2.3)** are new scope beyond "make CI green". They're small and make both failures show up
   in the local run. Without them, the next 3.11-only default or JSON line-ending slip is again found only by CI. If
   you'd rather rely on CI, drop section 2.3; the count is then 1533.
4. **No 3.11 run in the "Before finishing" steps of `CLAUDE.md`.** Test 1 covers the case that bit us, and a full
   3.11 run needs a second interpreter. Easy to add later if another 3.11 difference turns up.
5. **The Node.js 20 deprecation warnings** (`actions/checkout@v4`, `actions/setup-python@v5`) are left for a separate
   change. They don't fail anything today, and bumping actions is its own review.

---

## Commit messages (plain text, for after each review)

Plan:
```
Plan Task 11: CI fixes for Python 3.11 and fresh Windows checkouts
```

Build:
```
Fix CI on Python 3.11 and fresh Windows checkouts

- Render.patterns defaults through default_factory: Python 3.11's dataclasses
  reject a MappingProxyType default as mutable (it only became hashable in
  3.12), so pylzr.fixtures couldn't be imported on 3.11
- .gitattributes keeps *.json at LF in every checkout: with autocrlf, Windows
  checked the Gruolin binding out as CRLF, and the canonical-form test
  compares it byte for byte with what PyLZR writes
- New tests/test_portability.py: dataclass defaults are plain, and JSON files
  are LF in every checkout, so both show up in local runs, not only on CI
- HANDOFF note 7 says JSON files are the LF exception; PLAN Task 11 done
  (1535 tests)
```

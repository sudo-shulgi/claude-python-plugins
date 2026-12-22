# pygate — design

For maintainers. What pygate does from a user's point of view is in
[README.md](README.md); this document covers **what must hold** (requirements),
**how it's built** (architecture) and **why** (decisions).

Contents: [Requirements](#1-requirements) · [Architecture](#2-architecture) ·
[Decisions](#3-decisions) · [Known gaps](#4-known-gaps) · [Changing pygate](#5-changing-pygate)

---

## 1. Requirements

Each requirement is a rule with its scenarios (WHEN … THEN …) and the tests
that prove it. Test names refer to files in [`tests/`](tests). A requirement
without a test says so.

### R1 — Where pygate applies

- **WHEN** the repo root's `pyproject.toml` has `[tool.ruff]` or `[tool.ruff.*]`
  **THEN** the gate applies.
  `test_project.py::test_applies_needs_ruff_table`
- **WHEN** there is no `[tool.ruff]` (other languages, black/flake8 repos, only a
  standalone `ruff.toml`, no `pyproject.toml`) **THEN** every hook exits 0 and
  prints nothing.
  `test_gate.py::test_non_python_repo_ignored`,
  `test_gate.py::test_repo_without_ruff_config_ignored`,
  `test_project.py::test_applies_without_pyproject`
- **WHEN** `pyproject.toml` also has `[tool.ty]` or `[tool.ty.*]` **THEN** ty runs
  too; `[tool.ty]` without `[tool.ruff]` runs nothing.
  `test_project.py::test_applies_ty`, `test_gate.py::test_no_ty_without_ty_config`
- **WHEN** the repo has `[tool.pytest*]`, `pytest.ini`, `conftest.py` or `tests/`
  **THEN** tests run; otherwise they don't.
  `test_project.py::test_has_tests`, `test_tests_rewake.py::test_no_tests_no_run`
- **WHEN** the OS is not Linux or macOS **THEN** pygate does nothing (and says
  so once at session start). *No test (needs another OS).*

### R2 — ruff on the whole repo, blocking

- **WHEN** Claude finishes a turn and something changed (R5) **THEN** pygate runs
  `ruff check --fix .` and `ruff format .`, then `ruff check .`.
  `test_gate.py::test_unused_import_removed_at_stop`,
  `test_gate.py::test_formatting_fixed_at_stop`
- **WHEN** ruff still reports problems **THEN** the turn is blocked (exit 2) and
  Claude gets the problems.
  `test_gate.py::test_unfixable_violation_blocks`
- **WHEN** a problem is in a file nobody touched in this session **THEN** it
  blocks too: a pygate repo is a clean repo (D1).
  `test_gate.py::test_whole_repo_old_problems_block`
- **WHEN** pygate's fix or format changed files **THEN** the message names them —
  including files that went back to their committed content — and, when
  blocking, tells Claude to re-read them.
  `test_gate.py::test_block_message_lists_files_pygate_changed`,
  `test_gate.py::test_whole_repo_fixes_untouched_files_and_names_them`,
  `test_gate.py::test_unused_import_removed_at_stop`
- **WHEN** a file is excluded in ruff's config or gitignored **THEN** it is
  neither fixed nor checked.
  `test_gate.py::test_project_exclude_respected`,
  `test_gate.py::test_gitignored_files_are_not_checked`
- **WHEN** Claude adds an import in one edit and its use in the next **THEN** the
  import survives (nothing runs between edits).
  `test_gate.py::test_import_added_before_its_use_survives`

### R3 — ty on the whole project, blocking, after ruff

- **WHEN** ruff is clean and ty applies (R1) **THEN** pygate runs `ty check` with
  **no paths**, so ty's own `[tool.ty.src]` decides the scope.
  `test_gate.py::test_ty_respects_its_src_include`,
  `test_checks.py::test_ty_never_gets_paths`
- **WHEN** ty reports any diagnostic (error or warning) **THEN** the turn is
  blocked.
  `test_gate.py::test_type_error_blocks`
- **WHEN** ruff blocks **THEN** ty doesn't run in that round: one source of
  problems at a time (D4).
  `test_gate.py::test_ty_waits_until_ruff_is_clean`

### R4 — Each check blocks once per turn

- **WHEN** a check (ruff or ty) blocks **THEN** it gets exactly one retry; if its
  problems are still there on the continuation Stop, pygate warns the user and
  lets Claude stop.
  `test_gate.py::test_after_retry_warns_instead_of_blocking`
- **WHEN** ruff used its retry **THEN** ty still gets its own.
  `test_gate.py::test_ruff_round_does_not_use_up_ty_retry`,
  `test_state.py::test_each_check_blocks_once_per_turn`
- **WHEN** the user sends a new message (`stop_hook_active` is false) **THEN**
  retries start fresh.
  `test_gate.py::test_new_turn_blocks_again`, `test_state.py::test_new_turn_starts_fresh`

### R5 — Nothing changed, nothing runs

- **WHEN** neither `.py`/`.pyi`, `pyproject.toml`, `uv.lock`,
  `requirements*.txt` nor the ruff/ty binary changed since the last green gate
  run **THEN** the gate doesn't start.
  `test_gate.py::test_unchanged_repo_is_not_checked_twice`,
  `test_changes.py::test_fingerprint_tracks_lint_config_and_lockfiles`,
  `test_changes.py::test_fingerprint_tracks_tool_binary`
- **WHEN** only `pyproject.toml` changed (e.g. ty's include widened) **THEN** the
  gate runs.
  `test_gate.py::test_pyproject_change_rechecks_types`
- **WHEN** no file at all changed since the last test run **THEN** tests don't
  run; **WHEN** any file changed (fixtures, prompts, configs) **THEN** they do.
  `test_tests_rewake.py::test_question_turn_runs_no_tests`,
  `test_tests_rewake.py::test_non_python_change_reruns_tests`,
  `test_changes.py::test_fingerprint_all_files`
- **WHEN** only tool caches (`__pycache__`, `.pytest_cache`, `.ruff_cache`, …)
  or `.venv` changed **THEN** that is not a change.
  `test_changes.py::test_fingerprint_ignores_tool_caches`
- **WHEN** changes come from commits, untracked files or shell edits **THEN**
  they count like any other edit.
  `test_gate.py::test_file_committed_during_session_is_checked`,
  `test_gate.py::test_untracked_file_is_checked`,
  `test_changes.py::test_fingerprint_tracks_python_changes`
- **WHEN** the repo isn't a git repo **THEN** nothing is skipped.
  `test_changes.py::test_fingerprint_outside_git`

### R6 — Tests in the background, waking Claude

- **WHEN** tests fail **THEN** Claude is woken (asyncRewake, exit 2) with a short
  summary; the turn itself never waits for tests.
  `test_tests_rewake.py::test_failure_wakes_claude_once`
- **WHEN** the same failure comes back **THEN** it doesn't wake Claude again;
  a different failure does; at most 3 wakes in a row without a green run.
  `test_tests_rewake.py::test_new_failure_wakes_again`,
  `test_tests_rewake.py::test_wake_cap`,
  `test_tests_rewake.py::test_green_run_resets_guard`,
  `test_state.py::test_guard_cap_and_reset`
- **WHEN** an older run finishes after a newer one started **THEN** it stays
  silent.
  `test_state.py::test_only_latest_run_reports`
- **WHEN** the gate blocked in this turn **THEN** the test hook stays silent and
  doesn't record the run, so the next Stop tests again; **WHEN** the gate is
  still running **THEN** the test hook waits for its verdict.
  `test_tests_rewake.py::test_quiet_when_gate_blocked_this_turn`,
  `test_tests_rewake.py::test_waits_for_running_gate`,
  `test_tests_rewake.py::test_old_block_from_earlier_turn_is_ignored`
- **WHEN** tests pass or none are collected (exit 5) **THEN** nothing is shown.
  `test_tests_rewake.py::test_passing_and_empty_suites_are_silent`
- **WHEN** the gate runs **THEN** it never runs tests itself.
  `test_gate.py::test_gate_ignores_tests`

### R7 — Session start tells the user once, or stays silent

- **WHEN** everything works and ruff (and ty) are pinned **THEN** silence.
  `test_session_start.py::test_silent_when_everything_is_there`
- **WHEN** ruff or ty come from `PATH` **THEN** one info line about pinning.
  `test_session_start.py::test_unpinned_ruff_noted`,
  `test_session_start.py::test_unpinned_ty_noted_only_with_ty_config`
- **WHEN** a needed tool is missing **THEN** one warning with the fix, telling
  whether ruff still gates.
  `test_session_start.py::test_warns_once_when_ruff_missing`,
  `test_session_start.py::test_warns_about_uv_when_repo_has_lockfile`,
  `test_session_start.py::test_only_pytest_missing_says_ruff_is_on`,
  `test_session_start.py::test_ty_missing_says_ruff_is_on`
- **WHEN** pygate is enabled for this repo (project/local scope) but there's no
  `[tool.ruff]` **THEN** a warning; **WHEN** it's only in user scope **THEN**
  silence.
  `test_session_start.py::test_enabled_for_project_without_ruff_config_warns`,
  `test_session_start.py::test_ty_without_ruff_warns`,
  `test_session_start.py::test_silent_in_non_python_repo`,
  `test_session_start.py::test_silent_without_ruff_config_even_if_tools_missing`

### R8 — The commands report, never change anything

- `/pygate:status` shows on/off and why, ruff/ty/tests with pinning, settings
  scope and whether the current state passed — without running any tool.
  `test_status.py::*`
- `/pygate:doctor` runs ruff (check + format check), ty and the tests in report
  mode only.
  `test_session_start.py::test_doctor_runs`, `test_session_start.py::test_doctor_runs_ty`

---

## 2. Architecture

### Hooks

```mermaid
flowchart TD
    SS[SessionStart] --> S1[session_start.py<br/>tools, pinning, config hints]
    STOP[Claude finishes a turn: Stop] --> G[gate.py · sync]
    STOP --> T[tests_rewake.py · asyncRewake]
    G --> G1{lint fingerprint<br/>= LastChecked?}
    G1 -- yes --> G0[exit 0, nothing runs]
    G1 -- no --> G2[GateStatus = running<br/>ruff fix + format + check]
    G2 -- problems --> GB[GateStatus = blocked<br/>block once, then warn]
    G2 -- clean --> G3[ty check]
    G3 -- problems --> GB
    G3 -- clean --> GP[GateStatus = passed<br/>LastChecked = fingerprint]
    T --> T1{tests fingerprint<br/>= TestsLastRun?}
    T1 -- yes --> T0[exit 0]
    T1 -- no --> T2[pytest]
    T2 --> T3{GateStatus blocked<br/>this turn?}
    T3 -- yes --> T0
    T3 -- no --> T4{failed and<br/>RewakeGuard allows?}
    T4 -- yes --> TW[exit 2: wake Claude]
    T4 -- no --> T0
    GB -. read by .-> T3
```

Both Stop hooks start **in parallel** (`hooks/hooks.json`). The gate is sync:
the turn waits for it, and exit 2 keeps Claude working. The test hook is
`asyncRewake`: the turn ends at once, and exit 2 later wakes Claude.

### Code

Entry scripts in `scripts/` keep their paths (hooks and skills point at them)
and only orchestrate. The logic is in the package `scripts/pygate/`, imported
directly — the script's directory is on `sys.path`, nothing is installed.
Python 3.9+, standard library only.

| Module | Responsibility | Depends on |
|---|---|---|
| `hookio` | stdin JSON, `block` (exit 2), `warn_user` (systemMessage), `truncate` | — |
| `project` | repo root, OS, `[tool.ruff]`/`[tool.ty]`/tests detection, settings scopes | — |
| `tools` | runner (uv → `.venv` → `PATH`), pinning, missing tools, `run` | project |
| `changes` | fingerprints, dirty files, git helpers | project, tools |
| `checks` | `Result`; `Ruff`, `Ty`, `Pytest`: arguments, timeouts, exit codes | hookio, tools, changes |
| `state` | one class per state file, incl. the gate ↔ rewake protocol | — |

`checks` is the only place that knows command lines and exit codes; the gate,
the test hook and the doctor all go through it.

### Exit-code contract

| Exit | Meaning |
|---|---|
| 0 | OK, not applicable, or a message for the user (`systemMessage` JSON on stdout) |
| 2 | block (gate) or wake Claude (test hook); stderr goes to Claude |

Never exit 2 because of a missing tool or an unknown environment — that's
session start's job to report, once.

Tool exit codes, interpreted in `checks.Result`:

| Tool | OK | Problems | Tool itself failed |
|---|---|---|---|
| ruff, ty | 0 | 1 | anything else, incl. -1 (timeout, can't start) |
| pytest | 0, 5 (no tests collected) | anything else | — (reported as is) |

### State files

In `${CLAUDE_PLUGIN_DATA}` (fallback: `$TMPDIR/pygate`), named
`<kind>-<repo hash>[-<session>].json`, written atomically (temp file + rename).
A missing or broken file counts as empty.

| Class | Kind | Key | Written by | Read by | Content |
|---|---|---|---|---|---|
| `LastChecked` | `last-checked` | repo | gate (green run) | gate, status | lint fingerprint |
| `GateStatus` | `gate-status` | repo + session | gate | test hook | `state`, `at` |
| `Retries` | `retries` | repo + session | gate | gate | checks that blocked this turn |
| `TestsLastRun` | `tests-last-run` | repo | test hook | test hook | tests fingerprint |
| `RewakeLatest` | `rewake-latest` | repo + session | test hook | test hook | newest `run_id` |
| `RewakeGuard` | `rewake-guard` | repo + session | test hook | test hook | last signature, wake count |

Per repo, not per session, where the answer doesn't depend on the session:
"did this code already pass?" is the same for every session.

### The gate ↔ test hook protocol (`state.GateStatus`)

The two Stop hooks run in parallel and share no process, so the gate publishes
its verdict in a file:

1. The gate writes `running` when it starts checking, then `blocked` or
   `passed`, each with a timestamp `at`. It writes nothing when it skips (R5).
2. The test hook notes `started` before running pytest. Afterwards it reads the
   status: one with `at >= started - 2 s` belongs to this turn (the 2 s slack:
   the gate may write before the test hook reads the clock).
3. `running` from this turn → poll every 0.2 s, up to 300 s.
4. `blocked` from this turn → stay silent and don't record the run.

Earlier turns can't be mistaken for this one: between two Stops, Claude works,
which takes longer than the slack.

### Fingerprints (`changes`)

A fingerprint is SHA-256 over:

1. `git rev-parse HEAD`
2. `git diff HEAD -- <paths>` (staged and unstaged)
3. names and contents of untracked, not ignored files in `<paths>`, minus tool
   caches and `.venv` (`SKIP_DIRS`)
4. for each listed tool: path, size and mtime of the binary that runs

| | Paths | Tools |
|---|---|---|
| `lint_fingerprint` | `*.py`, `*.pyi`, `pyproject.toml`, `uv.lock`, `requirements*.txt` | ruff, ty |
| `tests_fingerprint` | all files | — |

It compares the **state of the code** with the last run, so it sees every way
code changes without watching what Claude did. `None` (no git, no commit yet)
means "never skip".

### Changed-file report

`Ruff.fix` snapshots the dirty `.py` files (path → content hash) before and
after fixing. Changed = the union of both snapshots where the hash differs — a
file that leaves the dirty set (restored to its committed content) counts too.

---

## 3. Decisions

What we chose, why, and what we rejected. Reopen only with a new argument.

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | **A pygate repo is a clean repo**: ruff and ty check the whole repo | Everything reported is then new; matches CI; one rule for both tools | changed files only (old default): misses type errors in untouched files, and config/upgrade effects |
| D2 | ruff also **fixes and formats** the whole repo | In a clean repo it only touches what's broken; no session-file tracking needed | fix only session files: more code, same result in a clean repo |
| D3 | **ty runs on the whole project, no baseline** | Type errors appear where code is *used*, not where it changed; the repo starts clean | baseline of old errors: state and diffing for a case the policy excludes |
| D4 | **One source at a time**: ruff → ty → tests | Mixed lists of problems confuse the agent; ruff fixes can change ty's result | report ruff and ty together |
| D5 | **ty blocks**, always | Same rule as ruff; a ty repo is at 0 diagnostics | `warn` default / switch |
| D6 | **ty sync inside the gate**, not a separate async hook | ty takes ~0.2 s; sync gives real blocking and no race with ruff's fixes | async rewake hook: weaker blocking, more state |
| D7 | **Retries per check** in a state file | `stop_hook_active` only says "some hook blocked", so ruff would use up ty's retry | the shared `stop_hook_active` downgrade |
| D8 | **Tests: rewake only** | The turn never waits; slow and fast suites behave alike | `sync` mode (removed) |
| D9 | **No switches**: no `[tool.pygate]`, no `PYGATE_*` env vars | Configuration lives where the tools read it; fewer states to support | `PYGATE_DISABLE` (use plugin disable in local scope), `PYGATE_TESTS`, `types = "warn"`, `ruff = "session"` |
| D10 | **Unpinned tools are reported, not refused** | Works on any machine; the user sees the risk | refuse to run from `PATH` |
| D11 | **Project scope recommended, not enforced** | `[tool.ruff]` already limits where pygate acts; enforcing would mean reimplementing Claude Code's settings resolution | turning pygate off when only enabled in user scope |
| D12 | **pygate is a standard, not an adapter** | Same checks everywhere; no per-repo commands to trust or debug | `make check`, project scripts, running `prek`/pre-commit hooks from pygate |
| D13 | Gate at **turn end, not per edit** | Mid-change code is unfinished; per-edit fixes delete imports before their use | PostToolUse format/lint |
| D14 | **Library package + thin entry scripts**, stdlib only | One home per topic; runs on any `python3` ≥ 3.9 without installing | one `pygate_common.py` (until 2026-11), an installable package |

Verified behaviour of Claude Code that the design relies on (2026-10-23,
Claude Code 2.1.309): a sync Stop hook's `systemMessage` is shown to the user;
`asyncRewake` has no loop protection of its own (it rewoke 12 times in a row);
`CLAUDE_PLUGIN_DATA` is per plugin. Re-check these after major Claude Code
upgrades.

---

## 4. Known gaps

- Monorepos with `pyproject.toml` only in subdirectories aren't detected.
- Repos with only `setup.py` / `setup.cfg` / `requirements.txt` aren't detected.
- Packages installed into `.venv` by hand don't change a fingerprint.
- Windows: off (no test).
- `enabled_scopes` reads user/project/local settings only (not managed
  settings or `--settings`); it's used for hints and display, never to decide.
- Not planned now: prek/pre-commit (a separate layer, see D12), a ty baseline
  (D3).

---

## 5. Changing pygate

- Behaviour changes start here: add or change a requirement and its scenarios,
  then the test, then the code. Record a new decision in §3.
- Tests, from the repository root, before every PR:
  `uvx --with ruff --with ty pytest plugins/pygate/tests -q`
  (and once with `--python 3.9`).
- Try it in a real repo without installing:
  `claude --plugin-dir ./plugins/pygate`
- A new check (say, a secrets scan) means: a class in `checks.py`, a place in
  the gate's order (D4), its inputs in a fingerprint, a requirement here.

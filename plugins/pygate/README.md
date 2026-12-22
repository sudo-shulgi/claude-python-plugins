# pygate

Quality gate for Python repos, enforced by Claude Code hooks. It replaces
"Claude, please run ruff and pytest before you finish" in `CLAUDE.md`:

- **ruff blocks.** Claude can't finish a turn while ruff reports problems.
- **ty blocks** (when the repo configures ty), once ruff is clean.
- **Failing tests wake Claude** to fix them, from the background.

pygate is a standard, not an adapter: it always runs its own ruff, ty and
pytest the same way. There are no project-specific check commands (`make check`,
`scripts/check.sh`, …) and no pygate settings. A project configures only
`[tool.ruff]`, `[tool.ty]` and its pytest config.

> **pygate blocks on purpose.** Most hooks never block. pygate is a gate:
> exit code 2 is the feature, not a bug. Please don't "fix" it.

## A pygate repo is a clean repo

pygate checks the **whole repo**, not just the files Claude touched. Before you
enable it, the repo must be clean:

```bash
ruff check --fix . && ruff format .   # then fix what's left by hand
ty check                              # only if pyproject.toml has [tool.ty]
```

From then on, everything pygate reports is new: something Claude just changed,
or a config change or tool upgrade that made old code fail. That's exactly
when you want to know. Pin ruff and ty (see [How tools are run](#how-tools-are-run))
so upgrades happen in a commit you chose, not on a random turn.

## When does it apply?

| pyproject.toml at the repo root has | pygate runs |
|---|---|
| no `[tool.ruff]` | nothing — Go, frontend, black/flake8 repos, repos without `pyproject.toml` |
| `[tool.ruff]` (or `[tool.ruff.*]`) | ruff |
| `[tool.ruff]` + `[tool.ty]` (or `[tool.ty.*]`) | ruff, then ty |

A standalone `ruff.toml` does **not** turn it on, and `[tool.ty]` alone doesn't
either (pygate warns at session start if it's enabled for the repo like that).

Tests run only if the repo has them: `[tool.pytest.ini_options]`, `pytest.ini`,
`conftest.py` or a `tests/` directory. "No tests collected" is not a failure.

## What it does

| When | What | Result |
|---|---|---|
| Session start | checks that ruff / ty / pytest / uv can run, and that ruff/ty are pinned | one message with the fix if something is wrong; silent otherwise |
| Claude finishes a turn | `ruff check --fix .` + `ruff format .`, then `ruff check .` | what ruff can't fix **blocks**. Files pygate changed are listed |
| … once ruff is clean | `ty check` (whole project, as `[tool.ty.src]` defines it) | type problems **block** |
| … in the background | `pytest -q -x` | failing tests **wake Claude** to fix them |

**One source of problems at a time.** ty runs only once ruff is clean, and the
background tests stay quiet in a turn where ruff or ty blocked. Claude fixes
one kind of problem per round instead of juggling three lists.

**Each check blocks once per turn.** If its problems are still there after
Claude's retry, pygate warns you and lets Claude stop. Retries are counted per
check, so a ruff round doesn't use up ty's retry.

**Why only at the end of a turn, not after every edit?** Mid-change code is
unfinished. Claude often adds an import in one edit and the code that uses it
in the next; a per-edit `--fix` would delete the "unused" import in between,
and per-edit warnings would mostly be false alarms.

**Nothing changed, nothing runs.** pygate fingerprints the repo with git (HEAD,
uncommitted changes, untracked files):

- ruff and ty re-run when `.py`/`.pyi` files, `pyproject.toml`, `uv.lock` or
  `requirements*.txt` changed since the last green check, or the ruff/ty binary
  changed (an upgrade);
- tests re-run when **any** file changed since the last test run — fixtures,
  prompts and configs break tests too.

Edits made through shell commands (`sed -i`, heredocs) count, and so do your
own edits in the same repo. Tool caches (`__pycache__`, `.pytest_cache`,
`.ruff_cache`, …) and gitignored files don't. Question-only turns cost nothing.

Loop protection for tests: the same failure wakes Claude only once, and at most
3 times in a row without a green run.

## How tools are run

| Repo has | pygate runs |
|---|---|
| `uv.lock` | `uv run --frozen ruff …` / `ty …` / `pytest …` |
| `.venv/bin/<tool>` (no `uv.lock`) | `.venv/bin/<tool> …` |
| neither | `<tool>` from `PATH` |

A `uv.lock` means "this is a uv project". If that's not true for your repo,
fix the repo.

**Pinned** means the tool is installed in the project's `.venv` from a version
recorded in the repo (`uv add --dev ruff ty`, or a dev requirements file). A
tool from `PATH` (`uv tool install ty`) is unpinned: everyone has a different
version, and an upgrade can block Claude on code it didn't touch. pygate
works with unpinned tools but says so at session start and in `/pygate:status`.

## Turning it off

There's no pygate switch. To turn it off for yourself, disable the plugin in
**local** scope (`.claude/settings.local.json`, not committed):

```json
{ "enabledPlugins": { "pygate@sudo-shulgi": false } }
```

Don't disable it in `.claude/settings.json` — that's committed and turns it
off for the whole team.

## Requirements

| What | When | Notes |
|---|---|---|
| Linux or macOS | always | WSL counts as Linux. On native Windows pygate turns itself off and says so once at session start. |
| `python3` 3.9+ | always | Runs the hook scripts. Standard library only, so nothing to `pip install`. |
| `git` | always | Used to detect what changed. Outside a git repo pygate still works, but checks at every turn end. |
| `ruff` | always | The repo's `pyproject.toml` needs a `[tool.ruff]` table, or pygate does nothing. |
| `ty` | repo has `[tool.ty]` | |
| `pytest` | repo has tests | `[tool.pytest.ini_options]`, `pytest.ini`, `conftest.py` or `tests/`. |
| `uv` | repo has `uv.lock` | Tools are then run with `uv run --frozen`. |

Best practice: install `ruff`, `ty` and `pytest` as pinned dev dependencies of
the project (`uv add --dev ruff ty pytest`), not globally — see
[How tools are run](#how-tools-are-run). `/pygate:status` shows what's
missing.

## Install

Add the marketplace once:

```bash
claude plugin marketplace add sudo-shulgi/claude-plugins
```

Recommended: install per repo, so the gate travels with the repo. From inside the repo:

```bash
claude plugin install pygate@sudo-shulgi --scope project
```

This writes `enabledPlugins` into the repo's `.claude/settings.json` — commit
it. Without `--scope`, the default is `user`: pygate is on in **every** repo on
your machine (it stays silent where it doesn't apply).

Then add one line to the repo's `CLAUDE.md`, e.g. *"pygate is the gate: ruff
and ty block at turn end, failing tests wake you; keep the repo clean."*

## Commands

Only you can run these; Claude won't call them on its own. Both print the
script's report as is, without commentary.

- **`/pygate:status`** — a few lines: on/off and why, how ruff, ty and tests
  run here (pinned or not), settings scope, whether the current state already
  passed. Fast: runs no ruff, no ty, no tests.
- **`/pygate:doctor`** — full diagnosis: tools, versions and pinning,
  detection, settings, ruff's and ty's verdict on the whole repo (check only,
  never changes files) and a real test run with timing. Slower.

## Updates

A new release bumps `version` in `.claude-plugin/plugin.json`.

```bash
claude plugin marketplace update sudo-shulgi
claude plugin update pygate@sudo-shulgi
```

Then `/reload-plugins` or restart. To get updates automatically, enable
auto-update for the `sudo-shulgi` marketplace in `/plugin` → Marketplaces.

## Known gaps

- Monorepos with `pyproject.toml` only in subdirectories are not detected.
- Repos with only `setup.py` / `setup.cfg` / `requirements.txt` are not detected.
- Outside git, pygate can't tell what changed, so it checks at every turn end.
- Packages installed into `.venv` by hand (`pip install foo`) don't change the
  fingerprint; the next code change re-checks.

## Development

Run the plugin from source, from the repository root (no install; `/reload-plugins`
after each change):

```bash
claude --plugin-dir ./plugins/pygate
```

Tests, from the repository root (run before every PR):

```bash
uvx --with ruff --with ty pytest plugins/pygate/tests -q
```

Scripts are Python 3.9+, standard library only (macOS ships an old
`python3`). Requirements, architecture and decisions: [DESIGN.md](DESIGN.md).

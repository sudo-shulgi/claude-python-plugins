from __future__ import annotations

import json
import subprocess
import sys

from conftest import GOOD_CODE, PASSING_TEST, RUFF_CONFIG, SCRIPTS


def status(root, env):
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "status.py")],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_on_with_defaults(make_repo, hook_env):
    root = make_repo(files={"a.py": GOOD_CODE, "tests/test_a.py": PASSING_TEST})
    out = status(root, hook_env)
    assert out.startswith("pygate: ON (repo)")
    assert "ruff:    fix + check whole repo" in out
    assert "UNPINNED (PATH)" in out
    assert "ty:      off — no [tool.ty]" in out
    assert "tests:   background after changes, wakes Claude" in out
    assert len(out.splitlines()) == 6


def test_ty_on(make_repo, hook_env):
    root = make_repo(pyproject=RUFF_CONFIG + "\n[tool.ty]\n")
    assert "ty:      check whole project after ruff, blocks" in status(root, hook_env)


def test_off_reasons(make_repo, hook_env, tmp_path):
    root = make_repo(pyproject="[project]\nname = 'x'\n")
    assert "OFF (repo) — no [tool.ruff]" in status(root, hook_env)


def test_no_pyproject(make_repo, hook_env):
    root = make_repo(pyproject=None)
    assert "no pyproject.toml" in status(root, hook_env)


def test_no_tests(make_repo, hook_env):
    root = make_repo(files={"a.py": GOOD_CODE})
    assert "tests:   none found" in status(root, hook_env)


def test_enabled_scope_from_local_settings(make_repo, hook_env):
    root = make_repo()
    (root / ".claude").mkdir()
    (root / ".claude" / "settings.local.json").write_text(
        json.dumps({"enabledPlugins": {"pygate@sudo-shulgi": True}})
    )
    assert "enabled: local=True" in status(root, hook_env)


def test_changes_checked_or_not(make_repo, hook_env, run_hook):
    root = make_repo(files={"a.py": GOOD_CODE})
    (root / "a.py").write_text(GOOD_CODE + "\n\ndef sub(a, b):\n    return a - b\n")
    assert "changed since last green check" in status(root, hook_env)
    payload = {"cwd": str(root), "session_id": "s1", "stop_hook_active": False}
    assert run_hook("gate.py", payload).returncode == 0
    assert "passed at last turn end, unchanged since" in status(root, hook_env)

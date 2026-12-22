"""Test helpers: build throwaway repos and feed hook scripts fake hook input.

Run from the repository root:  uvx --with ruff --with ty pytest plugins/pygate/tests -q
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

RUFF_CONFIG = '[tool.ruff]\n\n[tool.ruff.lint]\nselect = ["E", "F", "B"]\n'
GOOD_CODE = "def add(a, b):\n    return a + b\n"
PASSING_TEST = "def test_ok():\n    assert True\n"
FAILING_TEST = "def test_broken():\n    assert 1 == 2\n"


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def hook_env(tmp_path, monkeypatch):
    """Environment for hook processes: tools from this test env first, isolated plugin data.

    The plugin data dir is also set in this process, so tests can use the
    pygate.state classes to look at (or prepare) what the hooks see.
    """
    plugin_data = str(tmp_path / "plugin-data")
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", plugin_data)
    env = os.environ.copy()
    env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env.get("PATH", "")
    return env


@pytest.fixture
def make_repo(tmp_path):
    """make_repo(pyproject=..., files={...}) -> committed git repo path."""

    def _make(
        pyproject: str | None = RUFF_CONFIG,
        files: dict | None = None,
        use_git: bool = True,
    ) -> Path:
        root = tmp_path / "repo"
        root.mkdir()
        if pyproject is not None:
            (root / "pyproject.toml").write_text(pyproject)
        for name, text in (files or {}).items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        if use_git:
            git(root, "init", "-q")
            git(root, "add", "-A")
            git(root, "commit", "-q", "--allow-empty", "-m", "init")
        return root

    return _make


@pytest.fixture
def run_hook(hook_env):
    """run_hook("gate.py", {...}, env=None) -> CompletedProcess."""

    def _run(
        script: str, payload: dict, env: dict | None = None
    ) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPTS / script)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=env or hook_env,
            timeout=180,
        )

    return _run

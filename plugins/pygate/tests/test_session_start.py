from __future__ import annotations

import json
import os
import shutil
import sys

import pytest
from conftest import RUFF_CONFIG

TY_CONFIG = RUFF_CONFIG + "\n[tool.ty]\n"


def start_payload(root):
    return {"hook_event_name": "SessionStart", "cwd": str(root), "source": "startup"}


@pytest.fixture
def env_without_tools(hook_env, tmp_path):
    """PATH with git but without ruff, pytest and uv."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    os.symlink(shutil.which("git"), bin_dir / "git")
    return dict(hook_env, PATH=str(bin_dir))


def find_tool(name):
    return shutil.which(name, path=os.path.dirname(sys.executable)) or shutil.which(
        name
    )


def pin(root, *tools):
    """Put the tools into the repo's .venv, as a pinned dev dependency would."""
    bin_dir = root / ".venv" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for tool in tools:
        os.symlink(find_tool(tool), bin_dir / tool)


def enable_for_project(root):
    (root / ".claude").mkdir()
    (root / ".claude" / "settings.json").write_text(
        json.dumps({"enabledPlugins": {"pygate@sudo-shulgi": True}})
    )


def test_silent_when_everything_is_there(make_repo, run_hook):
    root = make_repo()
    pin(root, "ruff")
    result = run_hook("session_start.py", start_payload(root))
    assert result.returncode == 0
    assert result.stdout == ""


def test_unpinned_ruff_noted(make_repo, run_hook):
    root = make_repo()
    message = json.loads(run_hook("session_start.py", start_payload(root)).stdout)[
        "systemMessage"
    ]
    assert "`ruff` not pinned" in message


def test_unpinned_ty_noted_only_with_ty_config(make_repo, run_hook):
    root = make_repo(pyproject=TY_CONFIG)
    pin(root, "ruff")
    message = json.loads(run_hook("session_start.py", start_payload(root)).stdout)[
        "systemMessage"
    ]
    assert "`ty` not pinned" in message
    assert "`ruff`" not in message


def test_warns_once_when_ruff_missing(make_repo, run_hook, env_without_tools):
    root = make_repo()
    result = run_hook("session_start.py", start_payload(root), env=env_without_tools)
    assert result.returncode == 0
    output = json.loads(result.stdout)
    assert "pygate is OFF" in output["systemMessage"]
    assert "ruff" in output["systemMessage"]
    assert output["hookSpecificOutput"]["hookEventName"] == "SessionStart"


def test_warns_about_uv_when_repo_has_lockfile(make_repo, run_hook, env_without_tools):
    root = make_repo(files={"uv.lock": ""})
    output = json.loads(
        run_hook("session_start.py", start_payload(root), env=env_without_tools).stdout
    )
    assert "uv" in output["systemMessage"]


def test_silent_in_non_python_repo(make_repo, run_hook, env_without_tools):
    root = make_repo(pyproject=None)
    assert (
        run_hook("session_start.py", start_payload(root), env=env_without_tools).stdout
        == ""
    )


def test_enabled_for_project_without_ruff_config_warns(make_repo, run_hook):
    root = make_repo(pyproject="[project]\nname = 'x'\n")
    enable_for_project(root)
    message = json.loads(run_hook("session_start.py", start_payload(root)).stdout)[
        "systemMessage"
    ]
    assert "pygate is OFF" in message
    assert "no [tool.ruff]" in message


def test_ty_without_ruff_warns(make_repo, run_hook):
    root = make_repo(pyproject="[tool.ty]\n")
    enable_for_project(root)
    message = json.loads(run_hook("session_start.py", start_payload(root)).stdout)[
        "systemMessage"
    ]
    assert "[tool.ty] but no [tool.ruff]" in message


def test_ty_missing_says_ruff_is_on(make_repo, run_hook, env_without_tools, tmp_path):
    root = make_repo(pyproject=TY_CONFIG)
    os.symlink(find_tool("ruff"), tmp_path / "bin" / "ruff")
    message = json.loads(
        run_hook("session_start.py", start_payload(root), env=env_without_tools).stdout
    )["systemMessage"]
    assert "ruff checks are ON" in message
    assert "`ty` not found" in message


def test_silent_without_ruff_config_even_if_tools_missing(
    make_repo, run_hook, env_without_tools
):
    root = make_repo(pyproject="[project]\nname = 'x'\n")
    assert (
        run_hook("session_start.py", start_payload(root), env=env_without_tools).stdout
        == ""
    )


def test_doctor_runs(make_repo, hook_env):
    import subprocess

    from conftest import SCRIPTS

    root = make_repo(
        pyproject=RUFF_CONFIG,
        files={"tests/test_a.py": "def test_ok():\n    assert True\n"},
    )
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "doctor.py")],
        cwd=root,
        env=hook_env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stderr
    assert "What the gate reports now" in result.stdout
    assert "ruff check  (exit 0)" in result.stdout
    assert "UNPINNED" in result.stdout
    assert "in the background" in result.stdout


def test_doctor_runs_ty(make_repo, hook_env):
    import subprocess

    from conftest import SCRIPTS

    root = make_repo(
        pyproject=TY_CONFIG,
        files={"a.py": 'def f(x: int) -> int:\n    return x\n\n\nf("a")\n'},
    )
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "doctor.py")],
        cwd=root,
        env=hook_env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stderr
    assert "ty check  (exit 1)" in result.stdout
    assert "invalid-argument-type" in result.stdout


def test_only_pytest_missing_says_ruff_is_on(
    make_repo, run_hook, env_without_tools, tmp_path
):
    root = make_repo(files={"tests/test_a.py": "def test_ok():\n    assert True\n"})
    os.symlink(find_tool("ruff"), tmp_path / "bin" / "ruff")
    output = json.loads(
        run_hook("session_start.py", start_payload(root), env=env_without_tools).stdout
    )
    assert "ruff checks are ON" in output["systemMessage"]
    assert "pytest" in output["systemMessage"]

from __future__ import annotations

import json

from conftest import FAILING_TEST, GOOD_CODE, PASSING_TEST, RUFF_CONFIG, git
from pygate.state import GateStatus

TY_CONFIG = RUFF_CONFIG + "\n[tool.ty]\n"
B006_CODE = "def f(x=[]):\n    return x\n"
TYPE_ERROR = 'def f(x: int) -> int:\n    return x\n\n\nf("a")\n'


def stop_payload(root, active=False, session="s1"):
    return {
        "hook_event_name": "Stop",
        "cwd": str(root),
        "session_id": session,
        "stop_hook_active": active,
    }


def system_message(result):
    return json.loads(result.stdout)["systemMessage"]


def gate_status_path(root, session="s1"):
    return GateStatus(root, session).path


# --- ruff -------------------------------------------------------------------


def test_clean_repo_passes_silently(make_repo, run_hook):
    root = make_repo(files={"a.py": GOOD_CODE, "tests/test_a.py": PASSING_TEST})
    result = run_hook("gate.py", stop_payload(root))
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""


def test_import_added_before_its_use_survives(make_repo, run_hook):
    """The critique scenario: nothing touches the file between Claude's edits."""
    root = make_repo(files={"a.py": GOOD_CODE})
    # Edit 1: import only (no hook runs). Edit 2: the code that uses it.
    (root / "a.py").write_text("import os\n\n" + GOOD_CODE)
    (root / "a.py").write_text(
        "import os\n\n" + GOOD_CODE + '\n\ndef home():\n    return os.environ["HOME"]\n'
    )
    result = run_hook("gate.py", stop_payload(root))
    assert result.returncode == 0, result.stderr
    assert "import os" in (root / "a.py").read_text()


def test_unused_import_removed_at_stop(make_repo, run_hook):
    root = make_repo(files={"a.py": GOOD_CODE})
    (root / "a.py").write_text("import os\n\n\n" + GOOD_CODE)
    result = run_hook("gate.py", stop_payload(root))
    assert result.returncode == 0, result.stderr
    assert "import os" not in (root / "a.py").read_text()
    assert "auto-fixed/formatted: a.py" in system_message(result)


def test_formatting_fixed_at_stop(make_repo, run_hook):
    root = make_repo(files={"a.py": GOOD_CODE})
    (root / "a.py").write_text("x  =  1\n")
    result = run_hook("gate.py", stop_payload(root))
    assert result.returncode == 0, result.stderr
    assert (root / "a.py").read_text() == "x = 1\n"


def test_unfixable_violation_blocks(make_repo, run_hook):
    root = make_repo(files={"a.py": GOOD_CODE})
    (root / "a.py").write_text(B006_CODE)
    result = run_hook("gate.py", stop_payload(root))
    assert result.returncode == 2
    assert "B006" in result.stderr


def test_block_message_lists_files_pygate_changed(make_repo, run_hook):
    root = make_repo(files={"a.py": GOOD_CODE})
    (root / "a.py").write_text("import os\n" + B006_CODE)
    result = run_hook("gate.py", stop_payload(root))
    assert result.returncode == 2
    assert "auto-fixed/formatted: a.py" in result.stderr
    assert "Re-read" in result.stderr


def test_untracked_file_is_checked(make_repo, run_hook):
    root = make_repo(files={"a.py": GOOD_CODE})
    (root / "new.py").write_text(B006_CODE)
    assert run_hook("gate.py", stop_payload(root)).returncode == 2


def test_whole_repo_old_problems_block(make_repo, run_hook):
    """A pygate repo is a clean repo: problems in untouched, committed files count too."""
    root = make_repo(files={"legacy.py": B006_CODE, "a.py": GOOD_CODE})
    result = run_hook("gate.py", stop_payload(root))
    assert result.returncode == 2
    assert "legacy.py" in result.stderr


def test_whole_repo_fixes_untouched_files_and_names_them(make_repo, run_hook):
    root = make_repo(files={"legacy.py": "import os\n\n\nx = 1\n", "a.py": GOOD_CODE})
    result = run_hook("gate.py", stop_payload(root))
    assert result.returncode == 0, result.stderr
    assert "import os" not in (root / "legacy.py").read_text()
    assert "auto-fixed/formatted: legacy.py" in system_message(result)


def test_file_committed_during_session_is_checked(make_repo, run_hook):
    root = make_repo(files={"a.py": GOOD_CODE})
    (root / "a.py").write_text(B006_CODE)
    git(root, "commit", "-qam", "claude committed it")
    assert run_hook("gate.py", stop_payload(root)).returncode == 2


def test_deleted_file_is_harmless(make_repo, run_hook):
    root = make_repo(files={"a.py": GOOD_CODE, "b.py": GOOD_CODE})
    (root / "b.py").unlink()
    assert run_hook("gate.py", stop_payload(root)).returncode == 0


def test_project_exclude_respected(make_repo, run_hook):
    config = RUFF_CONFIG.replace(
        "[tool.ruff]\n", '[tool.ruff]\nextend-exclude = ["gen"]\n'
    )
    root = make_repo(pyproject=config, files={"a.py": GOOD_CODE})
    (root / "gen").mkdir()
    (root / "gen" / "a.py").write_text("import os\n" + B006_CODE)
    result = run_hook("gate.py", stop_payload(root))
    assert result.returncode == 0, result.stderr
    assert "import os" in (root / "gen" / "a.py").read_text()


def test_gitignored_files_are_not_checked(make_repo, run_hook):
    root = make_repo(files={"a.py": GOOD_CODE, ".gitignore": "build/\n"})
    (root / "build").mkdir()
    (root / "build" / "gen.py").write_text(B006_CODE)
    assert run_hook("gate.py", stop_payload(root)).returncode == 0


def test_after_retry_warns_instead_of_blocking(make_repo, run_hook):
    root = make_repo(files={"a.py": GOOD_CODE})
    (root / "a.py").write_text(B006_CODE)
    assert run_hook("gate.py", stop_payload(root)).returncode == 2
    result = run_hook("gate.py", stop_payload(root, active=True))
    assert result.returncode == 0
    message = system_message(result)
    assert "ruff still reports problems" in message
    assert "B006" in message


def test_new_turn_blocks_again(make_repo, run_hook):
    """A blocked run is not cached, and a new turn gets a fresh retry."""
    root = make_repo(files={"a.py": GOOD_CODE})
    (root / "a.py").write_text(B006_CODE)
    assert run_hook("gate.py", stop_payload(root)).returncode == 2
    assert run_hook("gate.py", stop_payload(root, active=True)).returncode == 0
    assert run_hook("gate.py", stop_payload(root)).returncode == 2


# --- ty ---------------------------------------------------------------------


def test_type_error_blocks(make_repo, run_hook):
    root = make_repo(pyproject=TY_CONFIG, files={"a.py": GOOD_CODE})
    (root / "a.py").write_text(TYPE_ERROR)
    result = run_hook("gate.py", stop_payload(root))
    assert result.returncode == 2
    assert "ty reports type problems" in result.stderr
    assert "invalid-argument-type" in result.stderr


def test_no_ty_without_ty_config(make_repo, run_hook):
    root = make_repo(files={"a.py": GOOD_CODE})
    (root / "a.py").write_text(TYPE_ERROR)
    assert run_hook("gate.py", stop_payload(root)).returncode == 0


def test_ty_waits_until_ruff_is_clean(make_repo, run_hook):
    """One source of problems at a time: ruff first, ty only once ruff passes."""
    root = make_repo(pyproject=TY_CONFIG, files={"a.py": GOOD_CODE})
    (root / "a.py").write_text(TYPE_ERROR + "\n\n" + B006_CODE)
    result = run_hook("gate.py", stop_payload(root))
    assert result.returncode == 2
    assert "B006" in result.stderr
    assert "ty reports" not in result.stderr


def test_ruff_round_does_not_use_up_ty_retry(make_repo, run_hook):
    root = make_repo(pyproject=TY_CONFIG, files={"a.py": GOOD_CODE})
    (root / "a.py").write_text(TYPE_ERROR + "\n\n" + B006_CODE)
    first = run_hook("gate.py", stop_payload(root))
    assert first.returncode == 2 and "B006" in first.stderr
    # Claude fixes ruff; the continuation Stop finds the type error: still a block.
    (root / "a.py").write_text(TYPE_ERROR)
    second = run_hook("gate.py", stop_payload(root, active=True))
    assert second.returncode == 2, second.stdout
    assert "ty reports type problems" in second.stderr
    # Claude couldn't fix it: ty's own retry is used up, the user is warned.
    third = run_hook("gate.py", stop_payload(root, active=True))
    assert third.returncode == 0
    assert "ty still reports problems" in system_message(third)


def test_ty_respects_its_src_include(make_repo, run_hook):
    config = RUFF_CONFIG + '\n[tool.ty.src]\ninclude = ["pkg"]\n'
    root = make_repo(pyproject=config, files={"pkg/a.py": GOOD_CODE})
    (root / "scripts").mkdir()
    (root / "scripts" / "b.py").write_text(TYPE_ERROR)
    assert run_hook("gate.py", stop_payload(root)).returncode == 0


def test_pyproject_change_rechecks_types(make_repo, run_hook):
    """Widening ty's scope in pyproject.toml alone must trigger a check."""
    config = RUFF_CONFIG + '\n[tool.ty.src]\ninclude = ["pkg"]\n'
    root = make_repo(
        pyproject=config, files={"pkg/a.py": GOOD_CODE, "scripts/b.py": TYPE_ERROR}
    )
    assert run_hook("gate.py", stop_payload(root)).returncode == 0
    (root / "pyproject.toml").write_text(
        config.replace('["pkg"]', '["pkg", "scripts"]')
    )
    assert run_hook("gate.py", stop_payload(root)).returncode == 2


# --- skip, status, scope ----------------------------------------------------


def test_unchanged_repo_is_not_checked_twice(make_repo, run_hook, hook_env):
    root = make_repo(files={"a.py": GOOD_CODE})
    (root / "a.py").write_text(GOOD_CODE + "\n\ndef sub(a, b):\n    return a - b\n")
    status = gate_status_path(root)
    assert run_hook("gate.py", stop_payload(root)).returncode == 0
    assert json.loads(status.read_text())["state"] == "passed"
    # A pure question turn: nothing changed, the gate doesn't even start.
    status.unlink()
    assert run_hook("gate.py", stop_payload(root)).returncode == 0
    assert not status.exists()
    # A real change runs the gate again.
    (root / "a.py").write_text(GOOD_CODE + "\n\ndef mul(a, b):\n    return a * b\n")
    assert run_hook("gate.py", stop_payload(root)).returncode == 0
    assert status.exists()


def test_status_records_block(make_repo, run_hook, hook_env):
    root = make_repo(files={"a.py": GOOD_CODE})
    (root / "a.py").write_text(B006_CODE)
    assert run_hook("gate.py", stop_payload(root)).returncode == 2
    status = gate_status_path(root)
    assert json.loads(status.read_text())["state"] == "blocked"


def test_gate_ignores_tests(make_repo, run_hook):
    """Tests belong to the background hook; the gate never runs them."""
    root = make_repo(files={"a.py": GOOD_CODE, "tests/test_a.py": FAILING_TEST})
    (root / "a.py").write_text(GOOD_CODE + "\n\ndef sub(a, b):\n    return a - b\n")
    result = run_hook("gate.py", stop_payload(root))
    assert result.returncode == 0
    assert result.stdout == ""


def test_non_python_repo_ignored(make_repo, run_hook):
    root = make_repo(pyproject=None, files={"main.go": "package main\n"})
    result = run_hook("gate.py", stop_payload(root))
    assert result.returncode == 0
    assert result.stdout == "" and result.stderr == ""


def test_repo_without_ruff_config_ignored(make_repo, run_hook):
    root = make_repo(
        pyproject="[project]\nname = 'x'\n\n[tool.ty]\n", files={"a.py": GOOD_CODE}
    )
    (root / "a.py").write_text("import os\n" + B006_CODE + TYPE_ERROR)
    result = run_hook("gate.py", stop_payload(root))
    assert result.returncode == 0
    assert result.stdout == "" and result.stderr == ""
    assert "import os" in (root / "a.py").read_text()

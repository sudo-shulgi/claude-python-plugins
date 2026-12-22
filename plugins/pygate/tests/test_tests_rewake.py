from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from conftest import FAILING_TEST, GOOD_CODE, PASSING_TEST, SCRIPTS
from pygate.state import GateStatus, RewakeGuard

OTHER_FAILING_TEST = "def test_other():\n    assert 'a' == 'b'\n"


def stop_payload(root, session="s1"):
    return {
        "hook_event_name": "Stop",
        "cwd": str(root),
        "session_id": session,
        "stop_hook_active": False,
    }


def touch_readme(root, text):
    """A change that doesn't affect the tests, but counts as a change."""
    (root / "README.md").write_text(text)


def write_gate_status(root, state, at=None, session="s1"):
    """Pretend the gate (running in parallel) wrote this status."""
    path = GateStatus(root, session).path
    path.write_text(json.dumps({"state": state, "at": at or time.time()}))
    return path


def test_failure_wakes_claude_once(make_repo, run_hook):
    root = make_repo(files={"a.py": GOOD_CODE, "tests/test_a.py": FAILING_TEST})
    first = run_hook("tests_rewake.py", stop_payload(root))
    assert first.returncode == 2
    assert "test_broken" in first.stderr
    # Claude couldn't fix it: the same failure must not wake Claude again.
    touch_readme(root, "changed\n")
    assert run_hook("tests_rewake.py", stop_payload(root)).returncode == 0


def test_question_turn_runs_no_tests(make_repo, run_hook, hook_env):
    """Nothing changed since the last run: no test run at all (not even a silent one)."""
    root = make_repo(files={"tests/test_a.py": PASSING_TEST})
    assert run_hook("tests_rewake.py", stop_payload(root)).returncode == 0
    latest = Path(hook_env["CLAUDE_PLUGIN_DATA"]).glob("rewake-latest-*")
    for path in latest:
        path.unlink()
    assert run_hook("tests_rewake.py", stop_payload(root)).returncode == 0
    assert not list(Path(hook_env["CLAUDE_PLUGIN_DATA"]).glob("rewake-latest-*"))


def test_non_python_change_reruns_tests(make_repo, run_hook):
    """Fixtures, prompts and configs break tests too: any file change counts."""
    test = (
        "import json, pathlib\n\n\n"
        "def test_data():\n"
        '    assert json.loads(pathlib.Path("data.json").read_text())["ok"]\n'
    )
    root = make_repo(files={"data.json": '{"ok": true}', "tests/test_a.py": test})
    assert run_hook("tests_rewake.py", stop_payload(root)).returncode == 0
    (root / "data.json").write_text('{"ok": false}')
    result = run_hook("tests_rewake.py", stop_payload(root))
    assert result.returncode == 2
    assert "test_data" in result.stderr


def test_new_failure_wakes_again(make_repo, run_hook):
    root = make_repo(files={"tests/test_a.py": FAILING_TEST})
    assert run_hook("tests_rewake.py", stop_payload(root)).returncode == 2
    (root / "tests" / "test_a.py").write_text(OTHER_FAILING_TEST)
    second = run_hook("tests_rewake.py", stop_payload(root))
    assert second.returncode == 2
    assert "test_other" in second.stderr


def test_green_run_resets_guard(make_repo, run_hook):
    root = make_repo(files={"tests/test_a.py": FAILING_TEST})
    assert run_hook("tests_rewake.py", stop_payload(root)).returncode == 2
    (root / "tests" / "test_a.py").write_text(PASSING_TEST)
    assert run_hook("tests_rewake.py", stop_payload(root)).returncode == 0
    (root / "tests" / "test_a.py").write_text(FAILING_TEST)
    assert run_hook("tests_rewake.py", stop_payload(root)).returncode == 2


def test_wake_cap(make_repo, run_hook):
    """Even a failure that changes every time stops waking Claude after MAX_WAKES."""
    MAX_WAKES = RewakeGuard.MAX_WAKES

    root = make_repo(files={"tests/test_0.py": FAILING_TEST})
    codes = []
    for i in range(MAX_WAKES + 2):
        # A new file each round: same-size rewrites within a second reuse stale bytecode.
        for old in (root / "tests").glob("test_*.py"):
            old.unlink()
        (root / "tests" / f"test_{i}.py").write_text(
            f"def test_fail_{i}():\n    assert False\n"
        )
        codes.append(run_hook("tests_rewake.py", stop_payload(root)).returncode)
    assert codes == [2] * MAX_WAKES + [0, 0]


def test_guard_is_per_session(make_repo, run_hook):
    root = make_repo(files={"tests/test_a.py": FAILING_TEST})
    assert run_hook("tests_rewake.py", stop_payload(root, "s1")).returncode == 2
    touch_readme(root, "changed\n")
    assert run_hook("tests_rewake.py", stop_payload(root, "s2")).returncode == 2


def test_passing_and_empty_suites_are_silent(make_repo, run_hook):
    root = make_repo(files={"tests/test_a.py": PASSING_TEST})
    assert run_hook("tests_rewake.py", stop_payload(root)).returncode == 0
    (root / "tests" / "test_a.py").unlink()
    (root / "tests" / "__init__.py").write_text("")
    assert run_hook("tests_rewake.py", stop_payload(root)).returncode == 0


def test_no_tests_no_run(make_repo, run_hook):
    root = make_repo(files={"a.py": GOOD_CODE})
    result = run_hook("tests_rewake.py", stop_payload(root))
    assert result.returncode == 0 and result.stderr == ""


# --- coordination with the gate ---------------------------------------------


def test_quiet_when_gate_blocked_this_turn(make_repo, run_hook, hook_env):
    root = make_repo(files={"tests/test_a.py": FAILING_TEST})
    write_gate_status(root, "blocked")
    assert run_hook("tests_rewake.py", stop_payload(root)).returncode == 0
    # Not remembered as "tested": once the gate passes, the next Stop wakes Claude.
    write_gate_status(root, "passed")
    assert run_hook("tests_rewake.py", stop_payload(root)).returncode == 2


def test_old_block_from_earlier_turn_is_ignored(make_repo, run_hook, hook_env):
    root = make_repo(files={"tests/test_a.py": FAILING_TEST})
    write_gate_status(root, "blocked", at=time.time() - 60)
    assert run_hook("tests_rewake.py", stop_payload(root)).returncode == 2


def test_waits_for_running_gate(make_repo, hook_env):
    """Tests finish first, the gate is still running and then blocks: stay quiet."""
    root = make_repo(files={"tests/test_a.py": FAILING_TEST})
    status = write_gate_status(root, "running")
    proc = subprocess.Popen(
        [sys.executable, str(SCRIPTS / "tests_rewake.py")],
        stdin=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=hook_env,
    )
    proc.stdin.write(json.dumps(stop_payload(root)))
    proc.stdin.close()
    time.sleep(3)  # pytest is done by now; the hook is waiting for the gate
    assert proc.poll() is None
    status.write_text(json.dumps({"state": "blocked", "at": time.time()}))
    assert proc.wait(timeout=30) == 0
    assert proc.stderr.read() == ""

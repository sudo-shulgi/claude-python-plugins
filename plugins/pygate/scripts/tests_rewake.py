"""Stop (asyncRewake): run tests in the background and wake Claude on failure.

Runs only when something changed since the last test run (any file, not only
.py: fixtures, prompts and configs break tests too), so question-only turns
cost nothing.

Stays quiet when the gate (gate.py, running in parallel) blocked in this turn:
one source of problems at a time — Claude fixes ruff/ty first, the next Stop
runs the tests again (state.GateStatus).

Claude Code has no loop protection for asyncRewake (verified 2026-10-23: it
rewoke 12 times in a row), so this script guards itself (state.RewakeGuard,
state.RewakeLatest).
"""

from __future__ import annotations

import os
import sys
import time

from pygate import hookio, project
from pygate.changes import tests_fingerprint
from pygate.checks import Pytest
from pygate.state import GateStatus, RewakeGuard, RewakeLatest, TestsLastRun


def main() -> int:
    data = hookio.read_input()
    if not project.supported_os():
        return 0
    root = project.repo_root(data.get("cwd") or os.getcwd())
    if not project.applies(root) or not project.has_tests(root):
        return 0
    pytest = Pytest.find(root)
    if pytest is None:
        return 0  # SessionStart already told the user

    started = time.time()
    session = hookio.session_id(data)
    last_run = TestsLastRun(root)
    current = tests_fingerprint(root)
    if last_run.matches(current):
        return 0  # nothing changed since the last test run, same result

    latest = RewakeLatest(root, session)
    run_id = latest.start()
    result = pytest.run(root)

    if not latest.is_latest(run_id):
        return 0  # a newer run started meanwhile; it reports instead
    if GateStatus(root, session).blocked_this_turn(started):
        return 0  # Claude is fixing ruff/ty first; the next Stop tests again
    last_run.remember(current)
    guard = RewakeGuard(root, session)
    if result.ok:
        guard.reset()
        return 0
    if not guard.should_wake(Pytest.signature(result.output)):
        return 0
    print(
        "pygate: tests are failing. Fix them:\n" + result.report(from_end=True),
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())

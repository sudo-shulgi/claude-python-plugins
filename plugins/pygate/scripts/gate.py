"""Stop (sync): ruff, then ty, on the whole repo. Blocks on what's left.

Fixing happens here, not after every Edit: mid-change code is unfinished
(an import added before the code that uses it would be "fixed" away).

pygate assumes a clean repo (linted, formatted, ty-clean), so checking the
whole repo reports only what changed since — plus anything a config change or
tool upgrade brought in, which is exactly when you want to know.

One source of problems at a time: ty runs only once ruff is clean. Each check
blocks once per turn; if its problems are still there after Claude's retry,
pygate warns the user and lets Claude stop (state.Retries).

The verdict goes to state.GateStatus, so the background test hook
(tests_rewake.py) stays quiet in a turn where the gate blocked.
"""

from __future__ import annotations

import os
import sys
from typing import NoReturn

from pygate import hookio, project
from pygate.changes import lint_fingerprint
from pygate.checks import Result, Ruff, Ty
from pygate.state import GateStatus, LastChecked, Retries


class Verdict:
    """Blocks or warns for one turn, keeping GateStatus and Retries up to date."""

    def __init__(self, status: GateStatus, retries: Retries) -> None:
        self.status = status
        self.retries = retries
        self.note = ""  # files pygate changed, prepended to every message

    def fail(self, result: Result, for_claude: str) -> NoReturn:
        self.status.set("blocked")
        problems = result.report()
        if self.retries.first_block(result.tool):
            hookio.block(f"{self.note}{for_claude}\n{problems}")
        hookio.warn_user(
            f"{self.note}⚠ pygate: {result.tool} still reports problems after "
            f"Claude's retry:\n{problems}"
        )


def main() -> int:
    data = hookio.read_input()
    if not project.supported_os():
        return 0
    root = project.repo_root(data.get("cwd") or os.getcwd())
    if not project.applies(root):
        return 0
    ruff = Ruff.find(root)
    if ruff is None:
        return 0  # SessionStart already told the user

    last_checked = LastChecked(root)
    if last_checked.matches(lint_fingerprint(root)):
        return 0  # nothing changed since the last green check

    session = hookio.session_id(data)
    status = GateStatus(root, session)
    status.set("running")
    verdict = Verdict(
        status, Retries(root, session, bool(data.get("stop_hook_active")))
    )

    fixed = ruff.fix(root)
    if fixed:
        verdict.note = "pygate auto-fixed/formatted: " + ", ".join(fixed) + "\n"
    result = ruff.check(root)
    if not result.ok:
        verdict.fail(
            result,
            ("Re-read those files before editing them.\n" if fixed else "")
            + "pygate: ruff reports problems it can't fix. Fix them before finishing:",
        )

    ty = Ty.find(root) if project.applies_ty(root) else None
    if ty is not None:
        result = ty.check(root)
        if not result.ok:
            verdict.fail(
                result, "pygate: ty reports type problems. Fix them before finishing:"
            )

    last_checked.remember(lint_fingerprint(root))
    verdict.retries.clear()
    status.set("passed")
    if verdict.note:
        hookio.warn_user(verdict.note.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())

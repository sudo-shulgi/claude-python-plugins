"""SessionStart: tell the user once what keeps the gate from working as intended.

Warns about:
  - pygate enabled for this repo (project/local scope) but no [tool.ruff], so
    the gate is off (also when [tool.ty] is there: ty runs only with ruff);
  - missing tools (ruff, ty when [tool.ty] is set, pytest when there are tests);
  - unpinned tools: ruff/ty taken from PATH instead of the project's .venv, so
    a tool upgrade can block Claude on code it didn't touch.

Silent everywhere else, e.g. in non-Python repos with pygate in user scope.
Other hooks stay quiet about missing tools; the user hears it once, here.
"""

from __future__ import annotations

import os
import platform
import sys
from pathlib import Path

from pygate import hookio, project
from pygate.tools import missing_tools, pinned, runner


def not_applying(root: Path) -> list[str]:
    if not project.enabled_for_repo(root):
        return []
    if project.applies_ty(root):
        return [
            (
                "pyproject.toml has [tool.ty] but no [tool.ruff]. pygate runs ty only "
                "together with ruff. Fix: add [tool.ruff] (the repo must be ruff-clean)."
            )
        ]
    return [
        (
            "pygate is enabled for this repo, but pyproject.toml has no [tool.ruff]. "
            "Fix: add [tool.ruff] (the repo must be ruff-clean), or disable pygate here."
        )
    ]


def unpinned(root: Path) -> list[str]:
    tools = ["ruff"] + (["ty"] if project.applies_ty(root) else [])
    loose = [t for t in tools if runner(root, t) is not None and not pinned(root, t)]
    if not loose:
        return []
    names = " and ".join(f"`{t}`" for t in loose)
    it = "them" if len(loose) > 1 else "it"
    return [
        (
            f"{names} not pinned: taken from PATH, not from the project's .venv. A tool "
            f"upgrade can block Claude on code it didn't touch. Fix: pin {it} as a dev "
            "dependency (uv.lock or a dev requirements file installed into .venv)."
        )
    ]


def main() -> int:
    data = hookio.read_input()
    root = project.repo_root(data.get("cwd") or os.getcwd())
    if not project.applies(root):
        problems = not_applying(root)
        if problems:
            hookio.warn_user(
                "⚠ pygate is OFF in this repo:\n"
                + "\n".join(f"  - {p}" for p in problems)
            )
        return 0
    if not project.supported_os():
        problems = [
            f"unsupported OS ({platform.system()}); pygate supports macOS and Linux."
        ]
    else:
        problems = missing_tools(root)

    if not problems:
        notes = unpinned(root)
        if notes:
            hookio.warn_user("ℹ pygate: " + notes[0])
        return 0

    lines = "\n".join(f"  - {p}" for p in problems)
    if project.supported_os() and runner(root, "ruff") is not None:
        # ruff still gates; ty and/or tests don't run.
        headline = "⚠ pygate: ruff checks are ON, but not everything runs in this repo"
        for_claude = (
            "pygate checks ruff in this repo, but some checks do NOT run because"
        )
    else:
        headline = "⚠ pygate is OFF in this repo"
        for_claude = "pygate (ruff/ty/pytest gate) is OFF in this repo because"
    hookio.warn_user(
        f"{headline}:\n{lines}\nThen restart the session. Details: /pygate:doctor",
        context_for_claude=(
            f"{for_claude}:\n{lines}\nMention this to the user if they ask about "
            "linting, types or tests."
        ),
        event="SessionStart",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

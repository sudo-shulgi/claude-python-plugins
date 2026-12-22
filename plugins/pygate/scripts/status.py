"""/pygate:status: what is active in this repo, in a few lines. Fast: runs no ruff, no tests."""

from __future__ import annotations

import os
import platform
import sys

from pygate import project
from pygate.changes import lint_fingerprint
from pygate.state import LastChecked
from pygate.tools import missing_tools, pinned, runner


def off(root, reason: str) -> int:
    print(f"pygate: OFF ({root.name}) — {reason}")
    return 0


def tool_line(root, tool: str) -> str:
    cmd = runner(root, tool)
    if cmd is None:
        return "OFF — not found"
    where = "pinned (.venv)" if pinned(root, tool) else "UNPINNED (PATH)"
    return f"{' '.join(cmd)} — {where}"


def main() -> int:
    root = project.repo_root(os.getcwd())
    if not project.supported_os():
        return off(root, f"unsupported OS ({platform.system()})")
    if not project.has_pyproject(root):
        return off(root, "no pyproject.toml at repo root")
    if not project.applies(root):
        return off(root, "no [tool.ruff] in pyproject.toml")
    if runner(root, "ruff") is None:
        return off(root, missing_tools(root)[0])

    print(f"pygate: ON ({root.name})")
    print(
        f"  ruff:    fix + check whole repo at turn end, blocks — {tool_line(root, 'ruff')}"
    )
    if project.applies_ty(root):
        print(
            f"  ty:      check whole project after ruff, blocks — {tool_line(root, 'ty')}"
        )
    else:
        print("  ty:      off — no [tool.ty] in pyproject.toml")

    pytest = runner(root, "pytest")
    if not project.has_tests(root):
        tests = "none found"
    elif pytest is None:
        tests = "OFF — pytest not found"
    else:
        tests = (
            f"background after changes, wakes Claude on failure — {' '.join(pytest)}"
        )
    print(f"  tests:   {tests}")

    scopes = project.enabled_scopes(root)
    if scopes:
        # local > project > user: the last listed scope wins
        enabled = ", ".join(f"{scope}={value}" for scope, _, _, value in scopes)
    else:
        enabled = "not in settings (--plugin-dir?)"
    print(f"  enabled: {enabled}")

    current = lint_fingerprint(root)
    if current is None:
        print("  now:     not a git repo — checks run at every turn end")
        return 0
    verdict = (
        "passed at last turn end, unchanged since"
        if LastChecked(root).matches(current)
        else "changed since last green check — checked at next turn end"
    )
    print(f"  now:     {verdict}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

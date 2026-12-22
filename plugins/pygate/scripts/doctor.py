"""/pygate:doctor: full diagnosis of pygate in the current repo. Prints a plain-text report."""

from __future__ import annotations

import os
import platform
import shutil
import sys
import time

from pygate import project
from pygate.checks import Pytest, Ruff, Ty
from pygate.tools import missing_tools, pinned, version

TEST_TIMEOUT = 300  # doctor waits less than the background hook
CHECK_TIMEOUT = 120
OK, BAD, INFO = "✓", "✗", "·"


def indented(text: str) -> str:
    return "    " + text.replace("\n", "\n    ")


def main() -> int:
    root = project.repo_root(os.getcwd())
    print(f"pygate doctor — repo: {root}\n")

    print("Environment")
    print(
        f"  {OK if project.supported_os() else BAD} OS: {platform.system()} (supported: macOS, Linux)"
    )
    print(f"  {INFO} python3: {sys.version.split()[0]}")
    for tool in ("git", "uv"):
        print(f"  {INFO} {tool}: {shutil.which(tool) or 'not found'}")

    print("\nDetection")
    print(f"  {OK if project.has_pyproject(root) else BAD} pyproject.toml at repo root")
    gate_applies = project.applies(root)
    print(f"  {OK if gate_applies else BAD} [tool.ruff] section in pyproject.toml")
    types = project.applies_ty(root)
    print(f"  {OK if types else INFO} [tool.ty] section in pyproject.toml (ty check)")
    tests = project.has_tests(root)
    print(
        f"  {OK if tests else INFO} tests detected (pytest config, pytest.ini, conftest.py or tests/)"
    )
    if not gate_applies:
        print("\n→ The gate does NOT apply here; pygate stays silent in this repo.")
        return 0

    print("\nConfiguration")
    scopes = [
        f"{scope} ({path}): {key} = {value}"
        for scope, path, key, value in project.enabled_scopes(root)
    ]
    for line in scopes or [
        "not found in user/project/local settings (loaded via --plugin-dir?)"
    ]:
        print(f"  {INFO} enabled: {line}")

    print("\nTools")
    problems = missing_tools(root)
    for problem in problems:
        print(f"  {BAD} {problem}")
    ruff = Ruff.find(root)
    ty = Ty.find(root) if types else None
    pytest = Pytest.find(root) if tests else None
    for tool in (ruff, ty):
        if tool:
            is_pinned = pinned(root, tool.NAME)
            where = "pinned in .venv" if is_pinned else "UNPINNED, from PATH"
            print(
                f"  {OK if is_pinned else BAD} {tool.NAME}: {tool} → "
                f"{version(tool.cmd, root)}  ({where})"
            )
    if pytest:
        print(f"  {OK} pytest: {pytest} → {version(pytest.cmd, root)}")
    if problems or ruff is None:
        print("\n→ pygate is OFF in this repo until the problems above are fixed.")
        return 0

    print("\nWhat the gate reports now (whole repo; doctor never fixes)")
    reports = [
        ("ruff check", ruff.check(root, CHECK_TIMEOUT)),
        ("ruff format", ruff.format_check(root, CHECK_TIMEOUT)),
    ]
    if ty:
        reports.append(("ty check", ty.check(root)))
    for label, result in reports:
        print(f"  {OK if result.ok else BAD} {label}  (exit {result.code})")
        if not result.ok:
            print(indented(result.report(max_lines=10)))
    print(
        f"  {INFO} at Stop, pygate first auto-fixes and formats, then blocks on what's left"
        " (ruff first, ty only once ruff is clean)"
    )
    if pytest:
        start = time.monotonic()
        result = pytest.run(root, TEST_TIMEOUT)
        took = time.monotonic() - start
        print(
            f"  {OK if result.ok else BAD} {pytest} -q -x  (exit {result.code}, {took:.1f}s)"
        )
        if not result.ok:
            print(indented(result.report(max_lines=10, from_end=True)))
        print(
            f"  {INFO} test cost: {took:.1f}s per run (in the background; skipped when nothing changed)"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())

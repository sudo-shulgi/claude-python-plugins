"""Change detection with git: fingerprints ("did anything change?") and dirty files.

A fingerprint is a hash of HEAD + uncommitted changes + untracked files, so it
sees every way code changes — Edit/Write, `sed -i`, commits, `git switch` —
without watching what Claude did. Same fingerprint as the last run -> skip.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import Optional

from pygate.project import PYPROJECT
from pygate.tools import run, tool_path

# Files whose changes can change what ruff and ty report.
LINT_INPUTS = ("*.py", "*.pyi", PYPROJECT, "uv.lock", "requirements*.txt")
# Their binaries count too: an upgrade can change the verdict.
LINT_TOOLS = ("ruff", "ty")
# Tool caches and environments: written by the checks and installers themselves,
# never a reason to re-check (and an un-ignored .venv would be slow to hash).
SKIP_DIRS = {
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".ty_cache",
    ".venv",
    "node_modules",
}


def fingerprint(
    root: Path, paths: Sequence[str] = (), tools: Sequence[str] = ()
) -> Optional[str]:
    """Hash of HEAD + uncommitted changes to `paths` (all files if empty) + the `tools` binaries.

    None if git can't tell us (not a repo, no commit yet): then never skip.
    Tool binaries count by path, size and mtime, so a tool upgrade means a re-check.
    """
    spec = ["--", *paths] if paths else []
    head = git(root, "rev-parse", "HEAD")
    diff = git(root, "diff", "HEAD", *spec)
    untracked = git(root, "ls-files", "--others", "--exclude-standard", *spec)
    if head is None or diff is None or untracked is None:
        return None
    digest = hashlib.sha256()
    digest.update(head.encode())
    digest.update(diff.encode())
    for name in sorted(untracked.splitlines()):
        if _skipped(name):
            continue
        digest.update(name.encode())
        try:
            digest.update((root / name).read_bytes())
        except OSError:
            pass
    for tool in tools:
        path = tool_path(root, tool)
        try:
            stat = path.stat() if path else None
        except OSError:
            stat = None
        stamp = (
            f"{tool}:{path}:{stat.st_size}:{stat.st_mtime_ns}" if stat else f"{tool}:-"
        )
        digest.update(stamp.encode())
    return digest.hexdigest()


def lint_fingerprint(root: Path) -> Optional[str]:
    """What ruff and ty depend on: Python files, their config and lockfiles, the tools."""
    return fingerprint(root, LINT_INPUTS, LINT_TOOLS)


def tests_fingerprint(root: Path) -> Optional[str]:
    """What tests depend on: every file (fixtures, prompts and configs break tests too)."""
    return fingerprint(root)


def dirty_python_files(root: Path) -> dict[str, str]:
    """Uncommitted and untracked .py/.pyi files -> content hash. {} outside git."""
    diff = git(root, "diff", "--name-only", "HEAD", "--", "*.py", "*.pyi") or ""
    untracked = (
        git(root, "ls-files", "--others", "--exclude-standard", "--", "*.py", "*.pyi")
        or ""
    )
    files = {}
    for name in set(diff.splitlines()) | set(untracked.splitlines()):
        path = root / name
        if name and not _skipped(name) and path.is_file():
            files[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def changed_between(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """Files whose content differs between two dirty_python_files() snapshots.

    A file can also leave the dirty set: a fix restored its committed content.
    """
    return sorted(
        name for name in set(before) | set(after) if before.get(name) != after.get(name)
    )


def git(root: Path, *args: str) -> Optional[str]:
    code, out = run(["git", *args], root, timeout=30)
    return out if code == 0 else None


def _skipped(name: str) -> bool:
    return name.endswith(".pyc") or not SKIP_DIRS.isdisjoint(name.split("/"))

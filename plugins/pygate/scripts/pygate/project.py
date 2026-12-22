"""What the repo is: its root, the OS, which tools pyproject.toml configures, tests, settings.

pyproject.toml is read with a small regex over table headers, not a TOML
parser: tomllib only exists from Python 3.11.
"""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
from pathlib import Path
from typing import Optional

SUPPORTED_OS = ("Linux", "Darwin")
PYPROJECT = "pyproject.toml"

# A TOML table header: [name] (not an array of tables [[name]]).
_TABLE_RE = re.compile(r"^\s*\[\s*([^\[\]]+?)\s*\]\s*(?:#.*)?$")


def supported_os() -> bool:
    return platform.system() in SUPPORTED_OS


def repo_root(start: str | os.PathLike) -> Path:
    """Git top-level of `start`, or `start` itself outside git."""
    start_path = Path(start)
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=start_path,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return start_path
    top = result.stdout.strip()
    return Path(top) if result.returncode == 0 and top else start_path


def has_pyproject(root: Path) -> bool:
    return (root / PYPROJECT).is_file()


def _pyproject_text(root: Path) -> Optional[str]:
    try:
        return (root / PYPROJECT).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _tables(text: str) -> list[str]:
    return [m.group(1).strip() for m in map(_TABLE_RE.match, text.splitlines()) if m]


def _has_tool_table(root: Path, tool: str) -> bool:
    text = _pyproject_text(root)
    if text is None:
        return False
    name = f"tool.{tool}"
    return any(t == name or t.startswith(name + ".") for t in _tables(text))


def applies(root: Path) -> bool:
    """The gate applies when pyproject.toml configures ruff ([tool.ruff] or [tool.ruff.*])."""
    return _has_tool_table(root, "ruff")


def applies_ty(root: Path) -> bool:
    """ty runs when pyproject.toml configures it ([tool.ty] or [tool.ty.*]); only where applies() too."""
    return _has_tool_table(root, "ty")


def has_tests(root: Path) -> bool:
    text = _pyproject_text(root) or ""
    if any(t in ("tool.pytest", "tool.pytest.ini_options") for t in _tables(text)):
        return True
    return (
        (root / "pytest.ini").is_file()
        or (root / "conftest.py").is_file()
        or (root / "tests").is_dir()
    )


def enabled_scopes(root: Path) -> list[tuple[str, Path, str, object]]:
    """Where pygate appears in enabledPlugins: [(scope, settings file, key, value)].

    For display and hints only — Claude Code decides whether the plugin is on.
    """
    files = {
        "user": Path.home() / ".claude" / "settings.json",
        "project": root / ".claude" / "settings.json",
        "local": root / ".claude" / "settings.local.json",
    }
    found = []
    for scope, path in files.items():
        try:
            plugins = json.loads(path.read_text(encoding="utf-8")).get("enabledPlugins")
        except (OSError, ValueError, AttributeError):
            continue
        for key, value in (plugins or {}).items():
            if key.split("@")[0] == "pygate":
                found.append((scope, path, key, value))
    return found


def enabled_for_repo(root: Path) -> bool:
    """Someone asked for pygate in this repo: enabled in project or local scope."""
    return any(
        scope in ("project", "local") and value is True
        for scope, _, _, value in enabled_scopes(root)
    )

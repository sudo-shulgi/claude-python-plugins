"""Finding and running tools: uv project, then the repo's .venv, then PATH."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from pygate.project import applies_ty, has_tests


def runner(root: Path, tool: str) -> Optional[list[str]]:
    """Command prefix for `tool` in this repo, or None if it can't be found.

    uv.lock -> `uv run --frozen <tool>`; else .venv/bin/<tool>; else <tool> on PATH.
    """
    if (root / "uv.lock").is_file():
        uv = shutil.which("uv")
        return [uv, "run", "--frozen", tool] if uv else None
    venv_tool = root / ".venv" / "bin" / tool
    if venv_tool.is_file() and os.access(venv_tool, os.X_OK):
        return [str(venv_tool)]
    found = shutil.which(tool)
    return [found] if found else None


def tool_path(root: Path, tool: str) -> Optional[Path]:
    """The binary that actually runs: .venv/bin/<tool> first (also what `uv run` uses), then PATH."""
    venv_tool = root / ".venv" / "bin" / tool
    if venv_tool.is_file():
        return venv_tool
    found = shutil.which(tool)
    return Path(found) if found else None


def pinned(root: Path, tool: str) -> bool:
    """Pinned = installed in the project's .venv (from uv.lock or a dev requirements file)."""
    return (root / ".venv" / "bin" / tool).is_file()


def missing_tools(root: Path) -> list[str]:
    """Human-readable problems that keep the gate from running here (empty = fine)."""
    problems = []
    if (root / "uv.lock").is_file() and not shutil.which("uv"):
        return [
            "`uv` not found, but the repo has uv.lock. Fix: install uv (https://docs.astral.sh/uv/)."
        ]
    if runner(root, "ruff") is None:
        problems.append(
            "`ruff` not found. Fix: `uv tool install ruff` (or add ruff to the project's .venv)."
        )
    if applies_ty(root) and runner(root, "ty") is None:
        problems.append(
            "`ty` not found, but pyproject.toml has [tool.ty]. Fix: add ty to the project's .venv (or `uv tool install ty`)."
        )
    if has_tests(root) and runner(root, "pytest") is None:
        problems.append(
            "`pytest` not found. Fix: add pytest to the project's .venv (or `uv tool install pytest`)."
        )
    return problems


def run(
    cmd: list[str], root: Path, timeout: int, env: Optional[dict] = None
) -> tuple[int, str]:
    """Run a command in `root`; returns (exit code, stdout+stderr). Timeout -> (-1, message)."""
    try:
        result = subprocess.run(
            cmd,
            cwd=root,
            capture_output=True,
            text=True,
            timeout=timeout,
            env={**os.environ, **env} if env else None,
        )
    except subprocess.TimeoutExpired:
        return -1, f"timed out after {timeout}s: {' '.join(cmd)}"
    except OSError as exc:
        return -1, f"could not run {' '.join(cmd)}: {exc}"
    return result.returncode, (result.stdout or "") + (result.stderr or "")


def version(cmd: list[str], root: Path) -> str:
    """First line of `<cmd> --version`, or why it didn't work."""
    code, output = run(cmd + ["--version"], root, timeout=60)
    first = output.strip().splitlines()[0] if output.strip() else ""
    return first if code == 0 else f"not working ({first})"

"""The checks pygate runs: how to call ruff, ty and pytest, and what their exit codes mean.

The one place that knows the arguments: the gate, the background tests and
/pygate:doctor all go through these classes.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from pygate.changes import changed_between, dirty_python_files
from pygate.hookio import MAX_OUTPUT_LINES, truncate
from pygate.tools import run, runner


@dataclass(frozen=True)
class Result:
    """Outcome of one tool run.

    ok_codes: success. problem_codes: the tool worked and found problems.
    Anything else means the tool itself failed (crash, bad config, timeout = -1)
    — unless problem_codes is None: then every non-ok code counts as problems.
    """

    tool: str
    code: int
    output: str
    ok_codes: tuple[int, ...] = (0,)
    problem_codes: Optional[tuple[int, ...]] = (1,)

    @property
    def ok(self) -> bool:
        return self.code in self.ok_codes

    @property
    def tool_failed(self) -> bool:
        return (
            not self.ok
            and self.problem_codes is not None
            and self.code not in self.problem_codes
        )

    def report(self, max_lines: int = MAX_OUTPUT_LINES, from_end: bool = False) -> str:
        text = truncate(self.output, max_lines=max_lines, from_end=from_end)
        return f"{self.tool} itself failed:\n{text}" if self.tool_failed else text


class _Tool:
    NAME = ""

    def __init__(self, cmd: list[str]) -> None:
        self.cmd = cmd

    @classmethod
    def find(cls, root: Path):
        """The tool as this repo runs it, or None if it can't be found."""
        cmd = runner(root, cls.NAME)
        return cls(cmd) if cmd else None

    def __str__(self) -> str:
        return " ".join(self.cmd)


class Ruff(_Tool):
    NAME = "ruff"
    TIMEOUT = 60
    CHECK_ARGS = ["check", "--quiet", "--output-format", "concise", "--force-exclude"]
    FORMAT_ARGS = ["format", "--quiet", "--force-exclude"]

    def fix(self, root: Path) -> list[str]:
        """Auto-fix + format the whole repo; returns the files that changed."""
        before = dirty_python_files(root)
        run(self.cmd + self.CHECK_ARGS + ["--fix", "."], root, self.TIMEOUT)
        run(self.cmd + self.FORMAT_ARGS + ["."], root, self.TIMEOUT)
        return changed_between(before, dirty_python_files(root))

    def check(self, root: Path, timeout: int = TIMEOUT) -> Result:
        return Result("ruff", *run(self.cmd + self.CHECK_ARGS + ["."], root, timeout))

    def format_check(self, root: Path, timeout: int = TIMEOUT) -> Result:
        """Report-only formatting check (doctor): never changes files."""
        cmd = self.cmd + self.FORMAT_ARGS[:1] + ["--check"] + self.FORMAT_ARGS[1:]
        return Result("ruff", *run(cmd + ["."], root, timeout))


class Ty(_Tool):
    NAME = "ty"
    TIMEOUT = 300
    # No paths: they would replace the project's [tool.ty.src] include.
    CHECK_ARGS = ["check", "--output-format", "concise"]

    def check(self, root: Path, timeout: int = TIMEOUT) -> Result:
        return Result("ty", *run(self.cmd + self.CHECK_ARGS, root, timeout))


class Pytest(_Tool):
    NAME = "pytest"
    TIMEOUT = 540  # below the hook timeout (600 s), so a timeout is still reported
    NO_TESTS_COLLECTED = 5
    # Short output for messages: first failure only, short traceback, no warnings
    # summary, no captured stdout/logs, 80-column separators.
    ARGS = [
        "-q",
        "-x",
        "--no-header",
        "--tb=short",
        "--disable-warnings",
        "--show-capture=no",
    ]
    ENV = {"COLUMNS": "80"}
    _FAILED_RE = re.compile(r"^(?:FAILED|ERROR) (\S+)", re.MULTILINE)

    def run(self, root: Path, timeout: int = TIMEOUT) -> Result:
        code, output = run(self.cmd + self.ARGS, root, timeout, env=self.ENV)
        return Result(
            "pytest",
            code,
            output,
            ok_codes=(0, self.NO_TESTS_COLLECTED),
            problem_codes=None,
        )

    @classmethod
    def signature(cls, output: str) -> str:
        """Identify a failure by its failing test ids (fallback: hash of the output tail)."""
        ids = sorted(set(cls._FAILED_RE.findall(output)))
        if ids:
            return " ".join(ids)
        tail = "\n".join(output.strip().splitlines()[-5:])
        return "output:" + hashlib.sha256(tail.encode()).hexdigest()[:16]

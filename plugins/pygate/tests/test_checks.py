from __future__ import annotations

import pytest
from pygate.checks import Pytest, Result, Ruff, Ty


@pytest.mark.parametrize(
    "code, ok, tool_failed",
    [(0, True, False), (1, False, False), (2, False, True), (-1, False, True)],
)
def test_result_lint_codes(code, ok, tool_failed):
    result = Result("ruff", code, "a.py:1:1: F401 unused")
    assert result.ok is ok
    assert result.tool_failed is tool_failed


def test_report_says_when_the_tool_itself_failed():
    assert Result("ty", 1, "a.py: error").report() == "a.py: error"
    assert Result("ty", 2, "bad config").report() == "ty itself failed:\nbad config"


def test_report_truncates():
    output = "\n".join(f"line {i}" for i in range(30))
    report = Result("ruff", 1, output).report(max_lines=3)
    assert report.splitlines()[-1] == "... (27 more lines)"


@pytest.mark.parametrize("code, ok", [(0, True), (5, True), (1, False), (2, False)])
def test_pytest_codes(code, ok):
    result = Result(
        "pytest", code, "", ok_codes=(0, Pytest.NO_TESTS_COLLECTED), problem_codes=None
    )
    assert result.ok is ok
    assert not result.tool_failed  # pytest output is reported as is


def test_find_uses_the_repo_runner(tmp_path, monkeypatch):
    import pygate.tools as tools

    monkeypatch.setattr(tools.shutil, "which", lambda tool: f"/usr/bin/{tool}")
    ruff = Ruff.find(tmp_path)
    assert ruff.cmd == ["/usr/bin/ruff"]
    assert str(ruff) == "/usr/bin/ruff"
    monkeypatch.setattr(tools.shutil, "which", lambda tool: None)
    assert Ty.find(tmp_path) is None


def test_ty_never_gets_paths():
    """Paths on the command line would replace the project's [tool.ty.src] include."""
    assert Ty.CHECK_ARGS == ["check", "--output-format", "concise"]


def test_signature_from_pytest_summary():
    output = "F\nFAILED tests/test_a.py::test_x - assert 1 == 2\nERROR tests/test_b.py::test_y\n1 failed"
    assert Pytest.signature(output) == "tests/test_a.py::test_x tests/test_b.py::test_y"
    assert Pytest.signature("collection crashed").startswith("output:")

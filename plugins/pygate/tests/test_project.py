from __future__ import annotations

import pytest
from conftest import RUFF_CONFIG
from pygate import project


@pytest.mark.parametrize(
    "pyproject, expected",
    [
        (RUFF_CONFIG, True),
        ('[tool.ruff.lint]\nselect = ["E"]\n', True),
        ("[project]\nname = 'x'\n", False),
        ("# [tool.ruff]\n[project]\n", False),
        ("[tool.ruffx]\n", False),
        ("[[tool.ruff]]\n", False),
    ],
)
def test_applies_needs_ruff_table(tmp_path, pyproject, expected):
    (tmp_path / "pyproject.toml").write_text(pyproject)
    assert project.applies(tmp_path) is expected


def test_applies_without_pyproject(tmp_path):
    (tmp_path / "ruff.toml").write_text("line-length = 100\n")
    assert project.applies(tmp_path) is False


@pytest.mark.parametrize(
    "setup, expected",
    [
        (lambda root: None, False),
        (lambda root: (root / "tests").mkdir(), True),
        (lambda root: (root / "conftest.py").write_text(""), True),
        (lambda root: (root / "pytest.ini").write_text("[pytest]\n"), True),
        (
            lambda root: (root / "pyproject.toml").write_text(
                "[tool.pytest.ini_options]\n"
            ),
            True,
        ),
    ],
)
def test_has_tests(tmp_path, setup, expected):
    setup(tmp_path)
    assert project.has_tests(tmp_path) is expected


@pytest.mark.parametrize(
    "pyproject, expected",
    [
        (RUFF_CONFIG + "\n[tool.ty]\n", True),
        (RUFF_CONFIG + '\n[tool.ty.src]\ninclude = ["pkg"]\n', True),
        (RUFF_CONFIG, False),
        (RUFF_CONFIG + "\n[tool.tyx]\n", False),
        (RUFF_CONFIG + "\n# [tool.ty]\n", False),
    ],
)
def test_applies_ty(tmp_path, pyproject, expected):
    (tmp_path / "pyproject.toml").write_text(pyproject)
    assert project.applies_ty(tmp_path) is expected

from __future__ import annotations

from pygate import changes


def test_fingerprint_tracks_python_changes(make_repo):
    root = make_repo(files={"a.py": "x = 1\n", "README.md": "hi\n"})
    first = changes.lint_fingerprint(root)
    assert first is not None
    assert changes.lint_fingerprint(root) == first

    (root / "README.md").write_text("changed\n")
    assert changes.lint_fingerprint(root) == first

    (root / "a.py").write_text("x = 2\n")
    edited = changes.lint_fingerprint(root)
    assert edited != first

    (root / "new.py").write_text("y = 1\n")
    assert changes.lint_fingerprint(root) not in (first, edited)


def test_fingerprint_tracks_lint_config_and_lockfiles(make_repo):
    root = make_repo(files={"a.py": "x = 1\n"})
    first = changes.lint_fingerprint(root)
    (root / "requirements-dev.txt").write_text("ty==0.0.96\n")
    second = changes.lint_fingerprint(root)
    assert second != first
    (root / "pyproject.toml").write_text("[tool.ruff]\nline-length = 100\n")
    assert changes.lint_fingerprint(root) not in (first, second)


def test_fingerprint_all_files(make_repo):
    root = make_repo(files={"a.py": "x = 1\n", "data.json": "{}"})
    first = changes.tests_fingerprint(root)
    (root / "data.json").write_text('{"a": 1}')
    assert changes.tests_fingerprint(root) != first


def test_fingerprint_ignores_tool_caches(make_repo):
    root = make_repo(files={"a.py": "x = 1\n"})
    first = changes.tests_fingerprint(root)
    for name in ("__pycache__/a.cpython-313.pyc", ".pytest_cache/v/x", ".ruff_cache/y"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("cache")
    assert changes.tests_fingerprint(root) == first


def test_fingerprint_tracks_tool_binary(make_repo):
    root = make_repo(files={"a.py": "x = 1\n"})
    tool = root / ".venv" / "bin" / "ty"
    tool.parent.mkdir(parents=True)
    tool.write_text("v1")
    first = changes.fingerprint(root, tools=("ty",))
    tool.write_text("v2 longer")  # an upgrade: other size and mtime
    assert changes.fingerprint(root, tools=("ty",)) != first


def test_fingerprint_outside_git(make_repo):
    root = make_repo(use_git=False)
    assert changes.lint_fingerprint(root) is None

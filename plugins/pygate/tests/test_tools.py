from __future__ import annotations

from pygate import tools


def test_pinned_means_in_venv(tmp_path):
    assert tools.pinned(tmp_path, "ruff") is False
    venv_ruff = tmp_path / ".venv" / "bin" / "ruff"
    venv_ruff.parent.mkdir(parents=True)
    venv_ruff.write_text("")
    assert tools.pinned(tmp_path, "ruff") is True


def test_runner_uses_uv_when_lockfile(tmp_path, monkeypatch):
    (tmp_path / "uv.lock").write_text("")
    monkeypatch.setattr(tools.shutil, "which", lambda tool: f"/bin/{tool}")
    assert tools.runner(tmp_path, "ruff") == ["/bin/uv", "run", "--frozen", "ruff"]


def test_runner_uv_lock_without_uv(tmp_path, monkeypatch):
    (tmp_path / "uv.lock").write_text("")
    monkeypatch.setattr(tools.shutil, "which", lambda tool: None)
    assert tools.runner(tmp_path, "ruff") is None
    assert "uv" in tools.missing_tools(tmp_path)[0]


def test_runner_prefers_venv_then_path(tmp_path, monkeypatch):
    monkeypatch.setattr(tools.shutil, "which", lambda tool: f"/usr/bin/{tool}")
    assert tools.runner(tmp_path, "ruff") == ["/usr/bin/ruff"]
    venv_ruff = tmp_path / ".venv" / "bin" / "ruff"
    venv_ruff.parent.mkdir(parents=True)
    venv_ruff.write_text("#!/bin/sh\n")
    venv_ruff.chmod(0o755)
    assert tools.runner(tmp_path, "ruff") == [str(venv_ruff)]

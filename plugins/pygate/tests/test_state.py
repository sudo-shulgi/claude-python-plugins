from __future__ import annotations

import time

import pytest
from pygate import state


@pytest.fixture(autouse=True)
def plugin_data(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(tmp_path / "plugin-data"))


@pytest.fixture
def root(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    return path


def test_paths_are_per_repo_and_session(root, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    assert state.GateStatus(root, "s1").path != state.GateStatus(root, "s2").path
    assert state.GateStatus(root, "s1").path != state.GateStatus(other, "s1").path
    # Per-repo kinds ignore the session.
    assert state.LastChecked(root, "s1").path == state.LastChecked(root, "s2").path


def test_fingerprinted(root):
    last = state.LastChecked(root)
    assert not last.matches("abc")
    last.remember("abc")
    assert last.matches("abc")
    assert not last.matches("def")
    assert not last.matches(None)  # outside git: never skip


def test_broken_state_file_counts_as_empty(root):
    last = state.LastChecked(root)
    last.path.write_text("{not json")
    assert last.load() == {}
    assert not last.matches("abc")


# --- GateStatus: the gate <-> rewake protocol --------------------------------


def test_blocked_this_turn(root):
    started = time.time()
    state.GateStatus(root, "s1").set("blocked")
    assert state.GateStatus(root, "s1").blocked_this_turn(started)


def test_passed_this_turn_is_not_blocked(root):
    started = time.time()
    state.GateStatus(root, "s1").set("passed")
    assert not state.GateStatus(root, "s1").blocked_this_turn(started)


def test_block_from_earlier_turn_is_ignored(root):
    state.GateStatus(root, "s1").set("blocked")
    later = time.time() + state.GateStatus.SLACK + 1
    assert not state.GateStatus(root, "s1").blocked_this_turn(later)


def test_gate_may_write_slightly_before_hook_starts(root):
    state.GateStatus(root, "s1").set("blocked")
    just_after = time.time() + state.GateStatus.SLACK / 2
    assert state.GateStatus(root, "s1").blocked_this_turn(just_after)


def test_no_status_is_not_blocked(root):
    assert not state.GateStatus(root, "s1").blocked_this_turn(time.time())


def test_running_gate_is_waited_for(root, monkeypatch):
    status = state.GateStatus(root, "s1")
    status.set("running")
    sleeps = []

    def fake_sleep(seconds):  # the gate finishes while the hook waits
        sleeps.append(seconds)
        status.set("blocked")

    monkeypatch.setattr(state.time, "sleep", fake_sleep)
    assert status.blocked_this_turn(time.time())
    assert sleeps == [state.GateStatus.POLL]


def test_running_gate_wait_has_a_limit(root, monkeypatch):
    status = state.GateStatus(root, "s1")
    status.set("running")
    monkeypatch.setattr(state.GateStatus, "WAIT", 0.0)
    monkeypatch.setattr(state.time, "sleep", lambda seconds: None)
    assert not status.blocked_this_turn(time.time())


# --- Retries -------------------------------------------------------------------


def test_each_check_blocks_once_per_turn(root):
    retries = state.Retries(root, "s1", continuing=False)
    assert retries.first_block("ruff")
    assert not retries.first_block("ruff")
    assert retries.first_block("ty")  # ruff doesn't use up ty's retry


def test_retries_carry_over_while_continuing(root):
    state.Retries(root, "s1", continuing=False).first_block("ruff")
    assert not state.Retries(root, "s1", continuing=True).first_block("ruff")


def test_new_turn_starts_fresh(root):
    state.Retries(root, "s1", continuing=False).first_block("ruff")
    assert state.Retries(root, "s1", continuing=False).first_block("ruff")


def test_clear(root):
    retries = state.Retries(root, "s1", continuing=False)
    retries.first_block("ruff")
    retries.clear()
    assert not retries.path.exists()
    retries.clear()  # clearing twice is fine


# --- rewake --------------------------------------------------------------------


def test_only_latest_run_reports(root):
    latest = state.RewakeLatest(root, "s1")
    first = latest.start()
    second = latest.start()
    assert not latest.is_latest(first)
    assert latest.is_latest(second)


def test_guard_same_failure_wakes_once(root):
    guard = state.RewakeGuard(root, "s1")
    assert guard.should_wake("tests/test_a.py::test_x")
    assert not guard.should_wake("tests/test_a.py::test_x")
    assert guard.should_wake("tests/test_a.py::test_y")


def test_guard_cap_and_reset(root):
    guard = state.RewakeGuard(root, "s1")
    wakes = [guard.should_wake(f"failure {i}") for i in range(guard.MAX_WAKES + 1)]
    assert wakes == [True] * guard.MAX_WAKES + [False]
    guard.reset()
    assert guard.should_wake("failure again")

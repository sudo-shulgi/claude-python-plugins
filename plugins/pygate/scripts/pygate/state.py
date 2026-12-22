"""pygate's state files, one class per kind.

State lives in ${CLAUDE_PLUGIN_DATA} (a temp dir as fallback), one JSON file
per kind and repo, some also per session. Writes are atomic (temp file + rename).

| class         | key            | written by    | read by              |
|---------------|----------------|---------------|----------------------|
| LastChecked   | repo           | gate          | gate, /pygate:status |
| GateStatus    | repo + session | gate          | tests_rewake         |
| Retries       | repo + session | gate          | gate                 |
| TestsLastRun  | repo           | tests_rewake  | tests_rewake         |
| RewakeLatest  | repo + session | tests_rewake  | tests_rewake         |
| RewakeGuard   | repo + session | tests_rewake  | tests_rewake         |
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
import uuid
from pathlib import Path
from typing import Optional


def _repo_key(root: Path) -> str:
    return hashlib.sha256(str(root.resolve()).encode()).hexdigest()[:12]


def state_path(root: Path, kind: str, session_id: Optional[str] = None) -> Path:
    base = Path(
        os.environ.get("CLAUDE_PLUGIN_DATA") or Path(tempfile.gettempdir()) / "pygate"
    )
    base.mkdir(parents=True, exist_ok=True)
    suffix = f"-{session_id}" if session_id else ""
    return base / f"{kind}-{_repo_key(root)}{suffix}.json"


class _State:
    KIND = ""
    PER_SESSION = False

    def __init__(self, root: Path, session_id: Optional[str] = None) -> None:
        self.path = state_path(
            root, self.KIND, session_id if self.PER_SESSION else None
        )

    def load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def save(self, data: dict) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(self.path)

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)


class _Fingerprinted(_State):
    """Remembers the fingerprint of the last run, to skip when nothing changed."""

    def matches(self, fingerprint: Optional[str]) -> bool:
        return fingerprint is not None and self.load().get("fingerprint") == fingerprint

    def remember(self, fingerprint: Optional[str]) -> None:
        self.save({"fingerprint": fingerprint})


class LastChecked(_Fingerprinted):
    """Lint fingerprint of the last green gate run."""

    KIND = "last-checked"


class TestsLastRun(_Fingerprinted):
    """Tests fingerprint of the last reported test run (green or not)."""

    KIND = "tests-last-run"


class GateStatus(_State):
    """The gate's verdict in this turn, for the background tests running in parallel.

    The gate writes "running", then "blocked" or "passed", each with a time.
    The test hook asks blocked_this_turn(): a status written at or after the
    hook started (minus SLACK, as the gate may write before the hook reads the
    clock) belongs to this turn; while it says "running", the hook waits.
    """

    KIND = "gate-status"
    PER_SESSION = True
    SLACK = 2.0
    WAIT = 300.0  # max seconds to wait for a still-running gate
    POLL = 0.2

    def set(self, state: str) -> None:
        self.save({"state": state, "at": time.time()})

    def blocked_this_turn(self, started: float) -> bool:
        deadline = time.monotonic() + self.WAIT
        while True:
            status = self.load()
            this_turn = float(status.get("at", 0)) >= started - self.SLACK
            if not this_turn or status.get("state") != "running":
                return this_turn and status.get("state") == "blocked"
            if time.monotonic() > deadline:
                return False
            time.sleep(self.POLL)


class Retries(_State):
    """Which checks already blocked in this turn: each blocks once, then only warns.

    `continuing` is the hook input's stop_hook_active: False means a new turn,
    which starts with fresh retries.
    """

    KIND = "retries"
    PER_SESSION = True

    def __init__(self, root: Path, session_id: str, continuing: bool) -> None:
        super().__init__(root, session_id)
        self.blocked = self.load() if continuing else {}

    def first_block(self, check: str) -> bool:
        """True (and recorded) if `check` hasn't blocked yet in this turn."""
        if self.blocked.get(check):
            return False
        self.blocked[check] = 1
        self.save(self.blocked)
        return True


class RewakeLatest(_State):
    """Only the newest test run may report; an older, overlapping run stays silent."""

    KIND = "rewake-latest"
    PER_SESSION = True

    def start(self) -> str:
        run_id = uuid.uuid4().hex
        self.save({"run_id": run_id})
        return run_id

    def is_latest(self, run_id: str) -> bool:
        return self.load().get("run_id") == run_id


class RewakeGuard(_State):
    """Loop protection for asyncRewake, which Claude Code doesn't limit itself.

    The same failure wakes Claude only once; at most MAX_WAKES wakes in a row
    without a green run.
    """

    KIND = "rewake-guard"
    PER_SESSION = True
    MAX_WAKES = 3

    def should_wake(self, signature: str) -> bool:
        """True (and recorded) if this failure may wake Claude."""
        state = self.load()
        wakes = int(state.get("wakes", 0))
        if signature == state.get("signature") or wakes >= self.MAX_WAKES:
            return False
        self.save({"signature": signature, "wakes": wakes + 1})
        return True

    def reset(self) -> None:
        self.save({})

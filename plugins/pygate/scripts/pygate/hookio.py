"""Hook input and output: JSON on stdin, exit codes, messages for Claude and the user."""

from __future__ import annotations

import json
import sys
from typing import NoReturn, Optional

MAX_OUTPUT_LINES = 20


def read_input() -> dict:
    """Hook input arrives as JSON on stdin. Bad or empty input -> {}."""
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def session_id(data: dict) -> str:
    return data.get("session_id") or "nosession"


def block(message: str) -> NoReturn:
    """Exit 2: Claude Code shows stderr to Claude and makes it continue."""
    print(message, file=sys.stderr)
    sys.exit(2)


def warn_user(
    message: str, context_for_claude: Optional[str] = None, event: Optional[str] = None
) -> NoReturn:
    """Exit 0 with a systemMessage shown to the user (and optional context for Claude)."""
    payload: dict = {"systemMessage": message}
    if context_for_claude and event:
        payload["hookSpecificOutput"] = {
            "hookEventName": event,
            "additionalContext": context_for_claude,
        }
    print(json.dumps(payload))
    sys.exit(0)


def truncate(
    text: str, max_lines: int = MAX_OUTPUT_LINES, from_end: bool = False
) -> str:
    """Keep the first (or, for pytest summaries, the last) max_lines non-empty lines."""
    lines = [line for line in text.strip().splitlines() if line.strip()]
    if len(lines) <= max_lines:
        return "\n".join(lines)
    note = f"... ({len(lines) - max_lines} more lines)"
    if from_end:
        return "\n".join([note] + lines[-max_lines:])
    return "\n".join(lines[:max_lines] + [note])

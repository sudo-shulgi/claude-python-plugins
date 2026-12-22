---
name: status
description: Show in a few lines what pygate does in this repo (on/off, ruff, ty, tests, pinning, settings scope).
disable-model-invocation: true
---

!`CLAUDE_PLUGIN_DATA="${CLAUDE_PLUGIN_DATA}" python3 "${CLAUDE_PLUGIN_ROOT}/scripts/status.py" || true`

Show the report above to the user exactly as it is, in a code block. Add nothing before or after it.

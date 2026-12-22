---
name: doctor
description: Full pygate diagnosis in this repo — tools, detection, settings, and a real run of ruff, ty and the test suite with timing. Slower than /pygate:status.
disable-model-invocation: true
---

!`CLAUDE_PLUGIN_DATA="${CLAUDE_PLUGIN_DATA}" python3 "${CLAUDE_PLUGIN_ROOT}/scripts/doctor.py" || true`

Show the report above to the user exactly as it is, in a code block. Add nothing before or after it.

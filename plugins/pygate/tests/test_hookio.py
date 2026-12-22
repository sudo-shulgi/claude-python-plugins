from __future__ import annotations

from pygate import hookio


def test_truncate():
    text = "\n".join(f"line {i}" for i in range(30))
    head = hookio.truncate(text, max_lines=3)
    assert head.splitlines() == ["line 0", "line 1", "line 2", "... (27 more lines)"]
    tail = hookio.truncate(text, max_lines=3, from_end=True)
    assert tail.splitlines() == ["... (27 more lines)", "line 27", "line 28", "line 29"]

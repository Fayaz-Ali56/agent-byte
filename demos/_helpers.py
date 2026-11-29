"""Shared helpers for the demo scripts (evidence-log generation)."""
from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent_byte.notebook import CaseNotebook  # noqa: E402


def last_tool_result(messages: list[dict], tool_marker: str) -> dict:
    """Parse the most recent tool-result message for a given tool name."""
    for m in reversed(messages):
        if m["role"] == "tool" and f'"{tool_marker}"' in m["content"][:200] or (
            m["role"] == "tool" and tool_marker in m["content"]
        ):
            try:
                return json.loads(m["content"])
            except json.JSONDecodeError:
                continue
    return {}


def run_and_log(log_path: Path, title: str, body) -> str:
    """Run body(), teeing all output into evidence_logs/<log_path>."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    with open(log_path, "w", encoding="utf-8") as fh, contextlib.redirect_stdout(buf):
        print("=" * 72)
        print(title)
        print("=" * 72)
        body()
    fh_content = buf.getvalue()
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(fh_content)
    return fh_content


def fresh_notebook(tmp: str = "/tmp/byte_nb.json") -> CaseNotebook:
    p = Path(tmp)
    if p.exists():
        p.unlink()
    return CaseNotebook(p)

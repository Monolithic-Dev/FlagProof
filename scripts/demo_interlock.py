"""Offline Interlock demonstration script without Claude Code (X3).

Pipes three recorded PreToolUse hook payloads (unsafe MCP write -> deny with
witness, safe MCP write -> ask with receipt, read-only tool -> pass) through
`flagproof.interlock.hook.run_hook_stdin` and prints human-readable decisions.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from flagproof.interlock.hook import run_hook_stdin

REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def main() -> int:
    cases = [
        (
            "1. Unsafe MCP write (raise beta_pro split to 100% -> VIOLATED -> DENY with witness)",
            {
                "tool_name": "mcp__flagsmith__set_condition_value",
                "tool_input": {
                    "segment": "beta_pro",
                    "operator": "PERCENTAGE_SPLIT",
                    "value": "100",
                },
            },
        ),
        (
            "2. Safe MCP write (pin eu_legacy_retired -> PROVED -> ASK human with receipt)",
            {
                "tool_name": "mcp__flagsmith__set_segment_override",
                "tool_input": {
                    "feature": "new_pricing",
                    "segment": "eu_legacy_retired",
                    "enabled": True,
                    "value": "control",
                },
            },
        ),
        (
            "3. Read-only MCP tool (list environments -> no mutation -> PASS)",
            {
                "tool_name": "mcp__flagsmith__list_environments",
                "tool_input": {},
            },
        ),
    ]

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for idx, (label, payload) in enumerate(cases):
            code, out, err = run_hook_stdin(
                json.dumps(payload),
                document=DEMO_DOC,
                invariants_path=DEMO_INV,
                pending_path=tmp / f"pending_{idx}.jsonl",
                audit_path=tmp / f"audit_{idx}.jsonl",
            )
            print(f"\n=== {label} ===")
            print(f"exit_code={code}")
            if out.strip():
                print(out.strip())
            if err.strip():
                print(f"stderr: {err.strip()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

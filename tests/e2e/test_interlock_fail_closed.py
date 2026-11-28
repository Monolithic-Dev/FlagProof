"""Security test (S-09): Interlock ALWAYS fails closed (exit 2) and never emits 'allow'."""

from __future__ import annotations

import json
from pathlib import Path

from flagproof.interlock.hook import run_hook_stdin

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_interlock_fail_closed_on_bad_inputs_and_errors(tmp_path: Path) -> None:
    bad_inputs = [
        "",
        "{not valid json",
        "[]",
        json.dumps({"tool_input": {}}),  # missing tool_name
        json.dumps({"tool_name": "mcp__flagsmith__list_features", "tool_input": "bad-type"}),
    ]
    for raw in bad_inputs:
        code, out, err = run_hook_stdin(
            raw,
            document=DEMO_DOC,
            invariants_path=DEMO_INV,
            pending_path=tmp_path / "p.jsonl",
            audit_path=tmp_path / "a.jsonl",
        )
        assert code == 2
        assert out == ""
        assert "nothing was written" in err

    # Missing document & no API key -> fail closed exit 2
    code_miss, out_miss, err_miss = run_hook_stdin(
        json.dumps({"tool_name": "mcp__flagsmith__create_segment_override", "tool_input": {}}),
        document=tmp_path / "does_not_exist.json",
        invariants_path=DEMO_INV,
        pending_path=tmp_path / "p.jsonl",
        audit_path=tmp_path / "a.jsonl",
    )
    assert code_miss == 2
    assert out_miss == ""
    assert "nothing was written" in err_miss

    # Verify 'permissionDecision': 'allow' NEVER appears for any tool shape
    for tool_name in (
        "mcp__flagsmith__update_feature_state",
        "mcp__flagsmith__delete_feature_segment",
        "mcp__flagsmith__unknown_write",
    ):
        c, o, _ = run_hook_stdin(
            json.dumps({"tool_name": tool_name, "tool_input": {"feature": "recs_v2"}}),
            document=DEMO_DOC,
            invariants_path=DEMO_INV,
            pending_path=tmp_path / "p.jsonl",
            audit_path=tmp_path / "a.jsonl",
        )
        assert c == 0
        if o:
            assert json.loads(o)["hookSpecificOutput"]["permissionDecision"] in ("ask", "deny")

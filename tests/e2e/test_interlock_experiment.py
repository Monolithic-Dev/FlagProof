"""E2E tests for create_experiment through Interlock (U1 + U3)."""

from __future__ import annotations

import json
from pathlib import Path

from flagproof.interlock.hook import run_hook_stdin

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_interlock_create_experiment_cases_a_b_c(tmp_path: Path) -> None:
    pending = tmp_path / "p.jsonl"
    audit = tmp_path / "a.jsonl"

    def _call(tool_input: dict) -> dict:
        code, out, err = run_hook_stdin(
            json.dumps(
                {"tool_name": "mcp__flagsmith__create_experiment", "tool_input": tool_input}
            ),
            document=DEMO_DOC,
            invariants_path=DEMO_INV,
            pending_path=pending,
            audit_path=audit,
        )
        assert code == 0 and not err
        return json.loads(out)["hookSpecificOutput"]

    # Case A: BLOCKED (urgency -> I-003) -> deny with witness
    out_a = _call(
        {
            "experiment": "checkout-cta-q4",
            "feature": "checkout_cta",
            "arms": {"default": 34, "upgrade": 33, "urgency": 33},
            "audience": {"all": True},
        }
    )
    assert out_a["permissionDecision"] == "deny"
    assert "I-003" in out_a["permissionDecisionReason"]

    # Case B: CAUTION (free_tier pinned) -> ask with cohort note
    out_b = _call(
        {
            "experiment": "checkout-cta-q4",
            "feature": "checkout_cta",
            "arms": {"default": 50, "upgrade": 50},
            "audience": {"all": True},
        }
    )
    assert out_b["permissionDecision"] == "ask"
    assert "CAUTION" in out_b["permissionDecisionReason"]
    assert "free_tier" in out_b["permissionDecisionReason"]

    # Case C: CLEAN (excluding free_tier) -> ask with CLEAN summary
    out_c = _call(
        {
            "experiment": "checkout-cta-q4",
            "feature": "checkout_cta",
            "arms": {"default": 50, "upgrade": 50},
            "audience": {"not_segment": "free_tier"},
        }
    )
    assert out_c["permissionDecision"] == "ask"
    assert "CLEAN" in out_c["permissionDecisionReason"]

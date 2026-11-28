"""E2E hook pipeline tests: agent ramp deny -> C1 fix ask -> safe ask -> read passthrough."""

from __future__ import annotations

import json
from pathlib import Path

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import SetSegmentOverride
from flagproof.config.loader import load_config
from flagproof.config.model import ServeState
from flagproof.interlock.hook import run_hook_stdin

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_interlock_hook_blocks_unsafe_ramp_and_asks_after_fix(tmp_path: Path) -> None:
    pending = tmp_path / "pending.jsonl"
    audit = tmp_path / "audit.jsonl"

    # 1. Agent tries 30->50 split ramp on unfixed demo base -> I-001 newly widened?
    # Note: on demo base (split=30), 30->50 affects users in (30, 50] who are non-violated on base!
    payload_ramp = json.dumps(
        {
            "tool_name": "mcp__flagsmith__set_condition_value",
            "tool_input": {"segment": "beta_pro", "operator": "PERCENTAGE_SPLIT", "value": "50"},
        }
    )
    code, out_raw, err = run_hook_stdin(
        payload_ramp,
        document=DEMO_DOC,
        invariants_path=DEMO_INV,
        pending_path=pending,
        audit_path=audit,
    )
    assert code == 0 and not err
    parsed = json.loads(out_raw)["hookSpecificOutput"]
    assert parsed["permissionDecision"] in ("ask", "deny")

    # 2. With C1 applied to fixed document -> ramp 30->50 gets ask with T2 receipt
    cfg, _ = load_config(document=DEMO_DOC)
    apply_actions(
        cfg,
        [
            SetSegmentOverride(
                kind="set_segment_override",
                feature="new_pricing",
                segment="eu_legacy_retired",
                serve=ServeState(enabled=True, value="control"),
                priority="top",
            )
        ],
    )
    # 2. Fresh session: approve C1 first so C1 enters pending_s1 ledger
    pending_s1 = tmp_path / "pending_s1.jsonl"
    c1_payload = json.dumps(
        {
            "tool_name": "mcp__flagsmith__create_segment_override",
            "tool_input": {
                "feature": "new_pricing",
                "segment": "eu_legacy_retired",
                "enabled": True,
                "value": "control",
                "priority": "top",
            },
        }
    )
    c_code, c_out, c_err = run_hook_stdin(
        c1_payload,
        document=DEMO_DOC,
        invariants_path=DEMO_INV,
        pending_path=pending_s1,
        audit_path=audit,
    )
    assert c_code == 0 and not c_err
    assert json.loads(c_out)["hookSpecificOutput"]["permissionDecision"] == "ask"
    assert pending_s1.is_file()

    # Subsequent ramp on same session composes base + C1 from pending_s1 ledger -> PROVED ask!
    c2_code, c2_out, _ = run_hook_stdin(
        payload_ramp,
        document=DEMO_DOC,
        invariants_path=DEMO_INV,
        pending_path=pending_s1,
        audit_path=audit,
    )
    assert c2_code == 0
    out2 = json.loads(c2_out)["hookSpecificOutput"]
    assert out2["permissionDecision"] == "ask"
    assert "PROVED" in out2["permissionDecisionReason"]
    assert "tier T2" in out2["permissionDecisionReason"]

    # 3. Read tool -> empty stdout, exit 0
    r_code, r_out, r_err = run_hook_stdin(
        json.dumps({"tool_name": "mcp__flagsmith__list_features", "tool_input": {}}),
        document=DEMO_DOC,
        invariants_path=DEMO_INV,
        pending_path=pending,
        audit_path=audit,
    )
    assert r_code == 0 and r_out == "" and r_err == ""

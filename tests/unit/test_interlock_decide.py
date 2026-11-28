"""Unit tests for Interlock decision engine, reason truncation, and never-allow guarantee."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import Change, SetConditionValue, SetSegmentOverride
from flagproof.checks.diff import diff_change
from flagproof.config.loader import load_config
from flagproof.config.model import ServeState
from flagproof.interlock.adapters.flagsmith_mcp import UnmappedWrite
from flagproof.interlock.decide import (
    MAX_REASON_CHARS,
    decide_for_diff,
    evaluate_translated_call,
)
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_decide_deny_on_violated_and_ask_on_proved_never_allow() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, cfg)

    # Pre-rollout base -> ramp to 50% violates I-001 -> deny with witness (<= 1200 chars)
    pre_base = apply_actions(
        cfg,
        [
            SetConditionValue(
                kind="set_condition_value",
                segment="beta_pro",
                operator="PERCENTAGE_SPLIT",
                value="-1",
            )
        ],
    )
    d_bad = diff_change(
        pre_base,
        inv,
        Change(
            environment="demo",
            actions=[
                SetConditionValue(
                    kind="set_condition_value",
                    segment="beta_pro",
                    operator="PERCENTAGE_SPLIT",
                    value="50",
                )
            ],
        ),
        alternatives=True,
    )
    out_deny = decide_for_diff(d_bad)
    assert out_deny.decision == "deny"
    assert "allow" not in out_deny.reason.lower().split()
    assert len(out_deny.reason) <= MAX_REASON_CHARS
    assert "I-001 VIOLATED" in out_deny.reason
    assert out_deny.to_hook_json()["hookSpecificOutput"]["permissionDecision"] == "deny"  # type: ignore[index]

    # S1 + ramp 30 -> 50 -> PROVED ask (NEVER allow) with receipt & tier
    s1 = apply_actions(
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
    d_ok = diff_change(
        s1,
        inv,
        Change(
            environment="demo",
            actions=[
                SetConditionValue(
                    kind="set_condition_value",
                    segment="beta_pro",
                    operator="PERCENTAGE_SPLIT",
                    value="50",
                )
            ],
        ),
    )
    out_ask = decide_for_diff(d_ok)
    assert out_ask.decision == "ask"
    assert "tier T2" in out_ask.reason
    assert "receipt " in out_ask.reason
    assert len(out_ask.reason) <= MAX_REASON_CHARS
    hook_payload = out_ask.to_hook_json()
    assert hook_payload is not None
    assert hook_payload["hookSpecificOutput"]["permissionDecision"] == "ask"

    # Unmapped write -> ask by default
    unm_out = evaluate_translated_call(UnmappedWrite("mystery_tool", "unknown"), cfg, inv)
    assert unm_out.decision == "ask"
    assert "UNVERIFIED WRITE" in unm_out.reason

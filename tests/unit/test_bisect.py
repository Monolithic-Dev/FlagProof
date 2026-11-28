"""Unit tests for binary-search snapshot bisect (U8 / FR-34)."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import SetConditionValue, SetOverridePriority
from flagproof.checks.culprit import bisect_snapshots
from flagproof.config.loader import load_config
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_bisect_nine_snapshots_finds_culprit_in_three_checks() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, cfg)

    # Build 9 snapshots (0..8): 0..4 good for I-002; index 5 introduces bulk_discount culprit
    snaps = []
    cur = cfg
    for idx in range(9):
        if idx in (1, 2, 3, 4):
            # Benign recs_v2/beta_pro split changes not violating I-002
            cur = apply_actions(
                cur,
                [
                    SetConditionValue(
                        kind="set_condition_value",
                        segment="beta_pro",
                        operator="PERCENTAGE_SPLIT",
                        value=str(30 + idx),
                    )
                ],
            )
        elif idx == 5:
            cur = apply_actions(
                cur,
                [
                    SetOverridePriority(
                        kind="set_override_priority",
                        feature="bulk_discount",
                        segment="new_signups",
                        priority=1,
                    )
                ],
            )
        elif idx > 5:
            cur = apply_actions(
                cur,
                [
                    SetConditionValue(
                        kind="set_condition_value",
                        segment="beta_pro",
                        operator="PERCENTAGE_SPLIT",
                        value=str(30 + idx),
                    )
                ],
            )
        snaps.append((f"snap-{idx:02d}.json", cur))

    res = bisect_snapshots(snaps, inv, "I-002")
    assert res.first_bad_index == 5
    assert res.good_index == 4
    assert res.solver_checks <= 3
    assert "new_signups" in res.culprit_summary

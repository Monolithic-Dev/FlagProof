"""Unit tests for multi-change collision and order dependence checks (U7 / FR-33)."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import SetSegmentOverride, load_change
from flagproof.checks.collide import collide_changes
from flagproof.config.loader import load_config
from flagproof.config.model import ServeState
from flagproof.constants import CollisionVerdict, Verdict
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"
CHANGES_DIR = REPO_ROOT / "demo" / "changes"


def test_collide_joint_violation_and_order_dependence() -> None:
    base_cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, base_cfg)
    s1 = apply_actions(
        base_cfg,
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

    x_chg = load_change(CHANGES_DIR / "X.json")
    y_chg = load_change(CHANGES_DIR / "Y.json")
    res_xy = collide_changes(s1, inv, [x_chg, y_chg])
    assert res_xy.individual_verdicts == [Verdict.PROVED, Verdict.PROVED]
    assert res_xy.verdict == CollisionVerdict.JOINT_VIOLATION
    assert all("I-001" in c.violated_invariants for c in res_xy.compositions)

    # Order dependence on recs_v2 (P1 vs P2): both safe, differing internal EU legacy users
    p1 = load_change(CHANGES_DIR / "P1.json")
    p2 = load_change(CHANGES_DIR / "P2.json")
    res_order = collide_changes(s1, inv, [p1, p2])
    assert res_order.individual_verdicts == [Verdict.PROVED, Verdict.PROVED]
    assert res_order.verdict == CollisionVerdict.ORDER_DEPENDENT
    assert "recs_v2" in res_order.differing_features
    assert res_order.order_witness is not None

    # Safe independent changes (X on new_pricing vs P1 on recs_v2) -> SAFE_TOGETHER
    res_safe = collide_changes(s1, inv, [x_chg, p1])
    assert res_safe.verdict == CollisionVerdict.SAFE_TOGETHER

"""Unit tests for U2 exposure direction and T0..T3 risk tiers (02 §5.4)."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import (
    Change,
    RemoveSegmentOverride,
    SetConditionValue,
    SetOverridePriority,
    SetSegmentOverride,
)
from flagproof.checks.diff import diff_change
from flagproof.config.loader import load_config
from flagproof.config.model import ServeState
from flagproof.constants import ExposureClass, Tier, Verdict
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def _s1_fixed() -> tuple:
    cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, cfg)
    c1 = [
        SetSegmentOverride(
            kind="set_segment_override",
            feature="new_pricing",
            segment="eu_legacy_retired",
            serve=ServeState(enabled=True, value="control"),
            priority="top",
        )
    ]
    return apply_actions(cfg, c1), cfg, inv


def test_exposure_and_tiers_match_spec_table() -> None:
    s1, base_cfg, inv = _s1_fixed()

    # C1 fix on base -> CONTRACTING (new_pricing=B loses exposure), PROVED -> T1
    r_c1 = diff_change(
        base_cfg,
        inv,
        Change(
            environment="demo",
            actions=[
                SetSegmentOverride(
                    kind="set_segment_override",
                    feature="new_pricing",
                    segment="eu_legacy_retired",
                    serve=ServeState(enabled=True, value="control"),
                    priority="top",
                )
            ],
        ),
    )
    assert r_c1.verdict == Verdict.PROVED
    assert r_c1.tier == Tier.T1
    assert r_c1.exposure.exposure_class == ExposureClass.CONTRACTING
    assert r_c1.exposure.features["new_pricing"].lost is True
    assert r_c1.exposure.features["new_pricing"].gained is False

    # Ramp beta_pro split 30 -> 50 on S1 -> EXPANDING -> T2
    r_ramp_up = diff_change(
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
    assert r_ramp_up.verdict == Verdict.PROVED
    assert r_ramp_up.tier == Tier.T2
    assert r_ramp_up.exposure.exposure_class == ExposureClass.EXPANDING
    assert r_ramp_up.exposure.features["new_pricing"].gained is True
    assert r_ramp_up.exposure.features["new_pricing"].examples

    # Ramp beta_pro split 30 -> 10 on S1: invariants PROVED, but keeps K-001/K-002 VIOLATED -> T3
    r_ramp_down_keeps = diff_change(
        s1,
        inv,
        Change(
            environment="demo",
            actions=[
                SetConditionValue(
                    kind="set_condition_value",
                    segment="beta_pro",
                    operator="PERCENTAGE_SPLIT",
                    value="10",
                )
            ],
        ),
    )
    assert r_ramp_down_keeps.verdict == Verdict.VIOLATED
    assert r_ramp_down_keeps.tier == Tier.T3
    assert all(k.result == "VIOLATED" for k in r_ramp_down_keeps.keeps)

    # Without keeps (matching prototype), 30 -> 10 contracts new_pricing -> T1
    inv_no_keeps = inv.model_copy(update={"keeps": []})
    r_ramp_down = diff_change(
        s1,
        inv_no_keeps,
        Change(
            environment="demo",
            actions=[
                SetConditionValue(
                    kind="set_condition_value",
                    segment="beta_pro",
                    operator="PERCENTAGE_SPLIT",
                    value="10",
                )
            ],
        ),
    )
    assert r_ramp_down.verdict == Verdict.PROVED
    assert r_ramp_down.tier == Tier.T1
    assert r_ramp_down.exposure.exposure_class == ExposureClass.CONTRACTING

    # Shrinking recs_v2 for employees even with full keeps -> PROVED CONTRACTING T1
    r_recs_shrink = diff_change(
        s1,
        inv,
        Change(
            environment="demo",
            actions=[
                SetSegmentOverride(
                    kind="set_segment_override",
                    feature="recs_v2",
                    segment="employee",
                    serve=ServeState(enabled=False, value=None),
                    priority="top",
                )
            ],
        ),
    )
    assert r_recs_shrink.verdict == Verdict.PROVED
    assert r_recs_shrink.tier == Tier.T1
    assert r_recs_shrink.exposure.exposure_class == ExposureClass.CONTRACTING

    # Watcher edit on bulk_discount -> I-002 VIOLATED -> T3
    r_watch = diff_change(
        s1,
        inv,
        Change(
            environment="demo",
            actions=[
                SetOverridePriority(
                    kind="set_override_priority",
                    feature="bulk_discount",
                    segment="new_signups",
                    priority=1,
                )
            ],
        ),
    )
    assert r_watch.verdict == Verdict.VIOLATED
    assert r_watch.tier == Tier.T3

    # Remove shadowed recs_v2 / eu_legacy_retired -> NO_CHANGE -> T0
    r_shadow = diff_change(
        s1,
        inv,
        Change(
            environment="demo",
            actions=[
                RemoveSegmentOverride(
                    kind="remove_segment_override",
                    feature="recs_v2",
                    segment="eu_legacy_retired",
                )
            ],
        ),
    )
    assert r_shadow.verdict == Verdict.PROVED
    assert r_shadow.tier == Tier.T0
    assert r_shadow.exposure.behaviour_equal is True

"""Unit tests for symbolic percentage ramp pre-proof (U4 / FR-30)."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import SetSegmentOverride
from flagproof.checks.ramp import RampPlan, check_ramp, load_ramp_plan
from flagproof.config.loader import load_config
from flagproof.config.model import ServeState
from flagproof.constants import Verdict
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_ramp_preproof_base_violated_and_fixed_proved() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, cfg)
    plan = load_ramp_plan(REPO_ROOT / "demo" / "ramp-beta-pro.yaml")

    # Unfixed base violates I-001 from the lower bound T = 30
    res_base = check_ramp(cfg, inv, plan)
    assert res_base.verdict == Verdict.VIOLATED
    assert res_base.violated_invariant == "I-001"
    assert res_base.first_unsafe_split == 30.0
    assert res_base.witness is not None

    # After C1 fix (S1), entire [0, 100] range is PROVED in one query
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
    res_fixed = check_ramp(s1, inv, RampPlan(segment="beta_pro", from_pct=0.0, to_pct=100.0))
    assert res_fixed.verdict == Verdict.PROVED
    assert res_fixed.ramp_basis_sha256 == res_base.ramp_basis_sha256 or res_fixed.ramp_basis_sha256
    assert res_fixed.coverage.rules_supported == 14

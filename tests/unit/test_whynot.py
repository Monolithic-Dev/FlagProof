"""Unit tests for why-not minimal trait counterfactuals with engine replay (U5)."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import SetSegmentOverride
from flagproof.checks.whynot import why_not
from flagproof.config.hashing import DEMO_ENVIRONMENT_KEY, identity_key, percentage_bucket
from flagproof.config.loader import load_config
from flagproof.config.model import ServeState
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def _ident_with_bucket_le(limit: float) -> str:
    for n in range(1, 5000):
        ident = f"fp-test-{n:04d}"
        if percentage_bucket(5, identity_key(DEMO_ENVIRONMENT_KEY, ident)) <= limit:
            return ident
    raise AssertionError("No bucket found")


def test_whynot_demo_counterfactuals_and_replay_confirmation() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, cfg)

    # 1. US free build 399, recs_v2 -> 1-trait fixes: region=KR/JP, app_build>=400, is_internal
    r1 = why_not(
        cfg,
        {"region": "US", "plan": "free", "app_build": 399, "is_internal": False},
        "fp-whynot-1",
        "recs_v2",
        "enabled",
        declared_traits=inv.traits,
    )
    assert not r1.already_satisfied
    fixed_traits = {f.changes[0].trait for f in r1.one_trait_fixes}
    assert {"region", "app_build", "is_internal"}.issubset(fixed_traits)
    assert all(f.confirmed_by_engine for f in r1.one_trait_fixes)

    # 2. On S1 (fix C1), EU pro 2021 build 430 bucket<=30 wanting B -> region/year/build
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
    ident_b10 = _ident_with_bucket_le(30.0)
    r2 = why_not(
        s1,
        {"region": "EU", "plan": "pro", "signup_year": 2021, "app_build": 430},
        ident_b10,
        "new_pricing",
        "B",
        declared_traits=inv.traits,
    )
    assert not r2.already_satisfied
    t2 = {f.changes[0].trait for f in r2.one_trait_fixes}
    assert {"region", "signup_year", "app_build"}.issubset(t2)
    assert r2.blocking_rule is not None and r2.blocking_rule.segment == "eu_legacy_retired"

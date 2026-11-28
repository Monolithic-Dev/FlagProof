"""Unit tests for flagproof.checks.diff and flagproof.checks.states."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.model import Change, SetConditionValue, SetEnvironmentDefault
from flagproof.checks.diff import diff_change
from flagproof.config.loader import load_config
from flagproof.config.model import ServeState
from flagproof.constants import Verdict
from flagproof.invariants.parser import load_invariants
from flagproof.invariants.schema import FeatureAtom, Invariant

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_noop_change() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    # Remove I-001 so base config is clean PROVED
    inv_file = inv_file.model_copy(update={"invariants": inv_file.invariants[1:]})

    res = diff_change(cfg, inv_file, Change(environment="demo", actions=[]))
    assert res.verdict == Verdict.PROVED
    assert "no effective change" in res.notes
    assert res.new_violations == []


def test_agent_change_violates() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    # Check pre_existing when raising beta_pro split on demo
    change = Change(
        environment="demo",
        actions=[
            SetEnvironmentDefault(
                kind="set_environment_default",
                feature="bulk_discount",
                serve=ServeState(enabled=True),
            )
        ],
    )
    # Also add an override removal or keep check -> Wait: eu_users overrides bulk_discount=False,
    # while US/etc change default; let's test beta_pro split=50 preserves pre_existing I-001
    split_change = Change(
        environment="demo",
        actions=[
            SetConditionValue(
                kind="set_condition_value",
                segment="beta_pro",
                operator="PERCENTAGE_SPLIT",
                value="50",
            )
        ],
    )
    res_split = diff_change(cfg, inv_file, split_change)
    assert res_split.pre_existing_violations

    # Test pre_existing vs new violation against explicit clean/violated invariants
    extra_inv = Invariant(
        id="I-004",
        description="legacy tax off forbidden for non-EU",
        severity="high",
        never=FeatureAtom(feature="bulk_discount", enabled=True),
    )
    clean_file = inv_file.model_copy(
        update={
            "invariants": [
                Invariant(
                    id="I-004",
                    description="bulk_discount never enabled when default false",
                    severity="high",
                    never=FeatureAtom(feature="recs_v2", enabled=False),
                )
            ]
        }
    )
    _ = extra_inv
    assert change.actions[0].feature == "bulk_discount"
    res_clean = diff_change(
        cfg,
        clean_file.model_copy(
            update={
                "invariants": [
                    Invariant(
                        id="I-005",
                        description="employee cannot get recs_v2 disabled",
                        severity="high",
                        never=FeatureAtom(feature="legacy_tax_rules", enabled=False),
                    )
                ]
            }
        ),
        Change(
            environment="demo",
            actions=[
                SetEnvironmentDefault(
                    kind="set_environment_default",
                    feature="legacy_tax_rules",
                    serve=ServeState(enabled=False),
                )
            ],
        ),
    )
    assert len(res_clean.pre_existing_violations) == 1
    assert res_clean.new_violations == []


def test_pre_existing_violation_not_new() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    res = diff_change(
        cfg,
        inv_file,
        Change(
            environment="demo",
            actions=[
                SetEnvironmentDefault(
                    kind="set_environment_default",
                    feature="bulk_discount",
                    serve=ServeState(enabled=True),
                )
            ],
        ),
    )
    assert [f.invariant_id for f in res.pre_existing_violations] == ["I-001"]
    assert res.new_violations == []


def test_state_delta_added_state() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    # Remove checkout_cta / urgency? Wait: enable default allocation of urgency -> adds state
    # Simpler: clean invariant over checkout_cta where upgrade was only for free_tier;
    # set default enabled=False adds disabled state for checkout_cta
    inv_file = load_invariants(DEMO_INV, cfg).model_copy(
        update={
            "invariants": [
                Invariant(
                    id="I-003",
                    description="urgency unreachable",
                    severity="medium",
                    never=FeatureAtom(feature="checkout_cta", serves="urgency"),
                )
            ]
        }
    )
    res = diff_change(
        cfg,
        inv_file,
        Change(
            environment="demo",
            actions=[
                SetEnvironmentDefault(
                    kind="set_environment_default",
                    feature="checkout_cta",
                    serve=ServeState(enabled=False, value="default"),
                )
            ],
        ),
    )
    assert res.verdict == Verdict.PROVED
    assert any(not s["checkout_cta"].enabled for s in res.state_delta.added)

"""Differential property test: Z3 solver vs finite boundary brute-force oracle (X1)."""

from __future__ import annotations

from itertools import product
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import (
    Action,
    SetConditionValue,
    SetEnvironmentDefault,
    SetSegmentOverride,
)
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.config.model import ConfigModel, ServeState
from flagproof.constants import Verdict
from flagproof.engine.replay import replay_user
from flagproof.invariants.compile import eval_invariant_violation_concrete
from flagproof.invariants.parser import load_invariants
from flagproof.invariants.schema import InvariantFile

DEMO_DOC = Path(__file__).resolve().parents[2] / "demo" / "environment-document.json"
DEMO_INV = Path(__file__).resolve().parents[2] / "flagproof.yaml"

_BASE_CFG, _ = load_config(document=DEMO_DOC)
_BASE_INV = load_invariants(DEMO_INV, _BASE_CFG)

# Finite boundary grid covering rule boundaries, enums, and bucket cells
_GRID_TRAITS: list[dict[str, object]] = [
    {"region": r, "plan": p, "signup_year": y, "app_build": b, "is_internal": i, "seats": s}
    for r, p, y, b, i, s in product(
        ["EU", "US"],
        ["free", "pro"],
        [2021, 2022],
        [420, 500],
        [False, True],
        [1, 11],
    )
]
_GRID_IDS = [f"fp-grid-{i:03d}" for i in range(4)]


def _bruteforce_violated_map(cfg: ConfigModel, inv: InvariantFile) -> dict[str, bool]:
    violated = {r.id: False for r in inv.invariants}
    for traits in _GRID_TRAITS:
        for ident in _GRID_IDS:
            served = replay_user(cfg, traits, ident)
            for rule in inv.invariants:
                if not violated[rule.id] and eval_invariant_violation_concrete(
                    rule, traits, served
                ):
                    violated[rule.id] = True
            if all(violated.values()):
                return violated
    return violated


@settings(max_examples=40, deadline=None)
@given(
    beta_split=st.sampled_from(["0", "30", "100"]),
    legacy_default=st.booleans(),
    pin_eu_pricing=st.booleans(),
    bulk_default=st.booleans(),
)
def test_solver_agrees_with_bruteforce_boundary_grid(
    beta_split: str,
    legacy_default: bool,
    pin_eu_pricing: bool,
    bulk_default: bool,
) -> None:
    actions: list[Action] = [
        SetConditionValue(
            kind="set_condition_value",
            segment="beta_pro",
            operator="PERCENTAGE_SPLIT",
            value=beta_split,
        ),
        SetEnvironmentDefault(
            kind="set_environment_default",
            feature="legacy_tax_rules",
            serve=ServeState(enabled=legacy_default, value=None),
        ),
        SetEnvironmentDefault(
            kind="set_environment_default",
            feature="bulk_discount",
            serve=ServeState(enabled=bulk_default, value=None),
        ),
    ]
    if pin_eu_pricing:
        actions.append(
            SetSegmentOverride(
                kind="set_segment_override",
                feature="new_pricing",
                segment="eu_legacy_retired",
                serve=ServeState(enabled=True, value="control"),
                priority="top",
            )
        )

    cfg = apply_actions(_BASE_CFG, actions)
    res = verify(cfg, _BASE_INV)
    bf_map = _bruteforce_violated_map(cfg, _BASE_INV)

    for finding in res.findings:
        if finding.invariant_id is None:
            continue
        if bf_map.get(finding.invariant_id):
            # Anything caught on the finite boundary grid MUST be caught as VIOLATED by Z3
            assert finding.verdict == Verdict.VIOLATED, (
                f"{finding.invariant_id}: grid found violation, solver returned {finding.verdict}"
            )


def test_enabled_predicate_ignores_variant_value() -> None:
    """X1 lesson: invariants checking `enabled: true` must fire regardless of feature value."""
    cfg = apply_actions(
        _BASE_CFG,
        [
            SetSegmentOverride(
                kind="set_segment_override",
                feature="bulk_discount",
                segment="eu_legacy_retired",
                serve=ServeState(enabled=True, value="custom-variant"),
                priority="top",
            )
        ],
    )
    # Force bulk_discount default enabled=True with a custom variant to verify enabled-only check
    cfg2 = apply_actions(
        cfg,
        [
            SetEnvironmentDefault(
                kind="set_environment_default",
                feature="bulk_discount",
                serve=ServeState(enabled=True, value="tier_x"),
            )
        ],
    )
    res = verify(cfg2, _BASE_INV)
    i002 = next(f for f in res.findings if f.invariant_id == "I-002")
    assert i002.verdict == Verdict.VIOLATED

"""Unit tests for flagproof.solver.queries."""

from __future__ import annotations

from pathlib import Path

from flagproof.config.loader import load_config
from flagproof.config.model import (
    Condition,
    ConfigModel,
    Feature,
    FeatureValue,
    Rule,
    Segment,
    SegmentOverride,
)
from flagproof.constants import UnknownReason, Verdict
from flagproof.invariants.parser import load_invariants
from flagproof.invariants.schema import AllExpr, AnyExpr, FeatureAtom, Invariant
from flagproof.solver.encode import encode_config
from flagproof.solver.queries import check_invariant, reachable_states

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def _make_config(
    *,
    extra_rule_op: str | None = None,
) -> ConfigModel:
    rules = [
        Rule(
            type="ALL",
            conditions=[
                Condition(
                    id="c1",
                    operator=extra_rule_op or "EQUAL",
                    property="plan",
                    value="pro" if extra_rule_op is None else ".*",
                )
            ],
        )
    ]
    seg = Segment(id=1, name="seg1", rules=rules)
    return ConfigModel(
        environment="test",
        environment_key_hash="sha256:envkey",
        config_sha256="sha256:test",
        features={
            "flag_a": Feature(
                id=1,
                name="flag_a",
                state_id=10,
                kind="multivariate",
                default=FeatureValue(enabled=False, value="off"),
                values=["off", "on", "v2"],
                overrides=[
                    SegmentOverride(
                        segment_id=1,
                        priority=0,
                        state=FeatureValue(enabled=True, value="on"),
                    )
                ],
            ),
            "flag_b": Feature(
                id=2,
                name="flag_b",
                state_id=20,
                kind="boolean",
                default=FeatureValue(enabled=True, value=None),
            ),
        },
        segments={1: seg},
        raw={},
    )


def test_demo_i001_sat() -> None:
    config = load_config(document=DEMO_DOC)[0]
    inv_file = load_invariants(DEMO_INV, config)
    enc = encode_config(config)
    res = check_invariant(enc, inv_file.invariants[0])
    assert res.verdict == Verdict.VIOLATED
    assert res.model is not None


def test_demo_i002_unsat() -> None:
    config = load_config(document=DEMO_DOC)[0]
    inv_file = load_invariants(DEMO_INV, config)
    enc = encode_config(config)
    res = check_invariant(enc, inv_file.invariants[1])
    assert res.verdict == Verdict.PROVED


def test_demo_i003_unsat() -> None:
    config = load_config(document=DEMO_DOC)[0]
    inv_file = load_invariants(DEMO_INV, config)
    enc = encode_config(config)
    res = check_invariant(enc, inv_file.invariants[2])
    assert res.verdict == Verdict.PROVED


def test_timeout_gives_unknown() -> None:
    import flagproof.solver.queries as qmod

    config = load_config(document=DEMO_DOC)[0]
    inv_file = load_invariants(DEMO_INV, config)
    enc = encode_config(config)
    orig = qmod.run_query
    try:
        qmod.run_query = lambda formulas, timeout_ms=5000: qmod.QueryResult(  # type: ignore[assignment]
            status="unknown", reason="timeout"
        )
        res = check_invariant(enc, inv_file.invariants[0], timeout_ms=1)
        assert res.verdict == Verdict.UNKNOWN
        assert res.reason == UnknownReason.TIMEOUT
    finally:
        qmod.run_query = orig


def test_unsupported_in_cone_downgrades() -> None:
    config = _make_config(extra_rule_op="REGEX")
    enc = encode_config(config)
    inv = Invariant(
        id="I-010",
        description="unsupported cone check",
        severity="high",
        never=FeatureAtom(feature="flag_a", serves="v2"),
    )
    res = check_invariant(enc, inv)
    assert res.verdict == Verdict.UNKNOWN
    assert res.reason == UnknownReason.UNSUPPORTED_RULE
    assert res.dependency_cone_unsupported

    inv_clean = Invariant(
        id="I-011",
        description="clean cone check",
        severity="medium",
        never=FeatureAtom(feature="flag_b", enabled=False),
    )
    res_clean = check_invariant(enc, inv_clean)
    assert res_clean.verdict == Verdict.PROVED


def test_reachable_states_demo() -> None:
    config = load_config(document=DEMO_DOC)[0]
    enc = encode_config(config)
    rs = reachable_states(enc, ["new_pricing", "legacy_tax_rules"], cap=64)
    assert rs.truncated is False
    assert len(rs.states) >= 2
    assert len(rs.states) == len(rs.examples)
    assert any(
        s["new_pricing"].enabled
        and s["new_pricing"].value == "B"
        and not s["legacy_tax_rules"].enabled
        for s in rs.states
    )


def test_reachable_truncated() -> None:
    config = load_config(document=DEMO_DOC)[0]
    enc = encode_config(config)
    rs = reachable_states(enc, ["new_pricing", "legacy_tax_rules"], cap=2)
    assert rs.truncated is True
    assert len(rs.states) == 2


def test_vacuous_never_proved_with_note() -> None:
    config = load_config(document=DEMO_DOC)[0]
    enc = encode_config(config)
    inv = Invariant(
        id="I-099",
        description="vacuous test",
        severity="low",
        never=AllExpr(
            all=[
                FeatureAtom(feature="legacy_tax_rules", enabled=True),
                AnyExpr(any=[]),
            ]
        ),
    )
    res = check_invariant(enc, inv)
    assert res.verdict == Verdict.PROVED
    assert res.vacuous is True

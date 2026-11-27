"""Unit tests for flagproof.solver.witness."""

from __future__ import annotations

from pathlib import Path

from flagproof.config.hashing import DEMO_ENVIRONMENT_KEY, identity_key, percentage_bucket
from flagproof.config.loader import load_config
from flagproof.config.model import (
    Condition,
    ConfigModel,
    Feature,
    FeatureValue,
    Rule,
    Segment,
    SegmentOverride,
    ServeState,
)
from flagproof.invariants.compile import (
    compile_invariant_violation,
    eval_invariant_violation_concrete,
)
from flagproof.invariants.parser import load_invariants
from flagproof.invariants.schema import FeatureAtom, Invariant
from flagproof.solver.encode import encode_config
from flagproof.solver.queries import check_invariant
from flagproof.solver.witness import build_witness

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def _simple_config(seg_name: str, rules: list[Rule]) -> ConfigModel:
    return ConfigModel(
        environment="test",
        environment_key_hash="sha256:envkey",
        config_sha256="sha256:test",
        features={
            "flag_a": Feature(
                id=1,
                name="flag_a",
                state_id=10,
                kind="boolean",
                default=FeatureValue(enabled=False, value=None),
                overrides=[
                    SegmentOverride(
                        segment_id=1,
                        priority=0,
                        state=FeatureValue(enabled=True, value=None),
                    )
                ],
            )
        },
        segments={1: Segment(id=1, name=seg_name, rules=rules)},
        raw={"api_key": DEMO_ENVIRONMENT_KEY},
    )


def test_demo_witness_shape() -> None:
    config = load_config(document=DEMO_DOC)[0]
    inv_file = load_invariants(DEMO_INV, config)
    enc = encode_config(config)
    res = check_invariant(enc, inv_file.invariants[0])
    assert res.model is not None

    witness = build_witness(enc, res.model, ["new_pricing", "legacy_tax_rules"])
    assert witness.identifier is not None
    assert witness.identifier.startswith("fp-witness-")
    assert witness.traits.get("region") == "EU"
    assert witness.traits.get("plan") == "pro"
    assert witness.traits.get("signup_year") == 2021
    assert isinstance(witness.traits.get("app_build"), int)
    assert witness.traits["app_build"] >= 400
    assert witness.buckets


def test_identifier_search_deterministic() -> None:
    config = load_config(document=DEMO_DOC)[0]
    inv_file = load_invariants(DEMO_INV, config)
    enc = encode_config(config)
    res = check_invariant(enc, inv_file.invariants[0])
    assert res.model is not None

    w1 = build_witness(enc, res.model, ["new_pricing", "legacy_tax_rules"])
    w2 = build_witness(enc, res.model, ["new_pricing", "legacy_tax_rules"])
    assert w1.model_dump() == w2.model_dump()


def test_unrealised_bucket() -> None:
    config = _simple_config(
        "tiny_split",
        [
            Rule(
                type="ALL",
                conditions=[
                    Condition(id="c1", operator="PERCENTAGE_SPLIT", property=None, value="0.0001")
                ],
            )
        ],
    )
    enc = encode_config(config)
    inv = Invariant(
        id="I-001",
        description="unrealised bucket",
        severity="low",
        never=FeatureAtom(feature="flag_a", enabled=True),
    )
    res = check_invariant(enc, inv)
    assert res.model is not None

    w = build_witness(enc, res.model, ["flag_a"], max_attempts=3)
    assert w.identifier is None
    assert w.buckets

    inv_file = load_invariants(DEMO_INV, load_config(document=DEMO_DOC)[0])
    assert compile_invariant_violation(enc, inv) is not None
    assert len(inv_file.invariants) == 3
    ik = identity_key(DEMO_ENVIRONMENT_KEY, "fp-witness-000001")
    b = percentage_bucket("1", ik)
    assert 0.0 <= b < 100.0
    assert eval_invariant_violation_concrete(inv, {}, {"flag_a": ServeState(enabled=True)}) is True


def test_unconstrained_traits_defaults() -> None:
    config = _simple_config(
        "defaults_seg",
        [
            Rule(
                type="ALL",
                conditions=[
                    Condition(id="c1", operator="IS_SET", property="notes", value=""),
                    Condition(id="c2", operator="GREATER_THAN", property="score", value="-5.0"),
                    Condition(id="c3", operator="IS_SET", property="flag_trait", value=""),
                ],
            )
        ],
    )
    enc = encode_config(config)
    inv = Invariant(
        id="I-001",
        description="defaults test",
        severity="low",
        never=FeatureAtom(feature="flag_a", enabled=True),
    )
    res = check_invariant(enc, inv)
    assert res.model is not None
    w = build_witness(enc, res.model, ["flag_a"])
    assert set(w.traits.keys()) == {"flag_trait", "notes", "score"}


def test_other_string_literal() -> None:
    config = _simple_config(
        "non_pro",
        [
            Rule(
                type="ALL",
                conditions=[Condition(id="c1", operator="NOT_EQUAL", property="plan", value="pro")],
            )
        ],
    )
    enc = encode_config(config)
    inv = Invariant(
        id="I-001",
        description="other string literal",
        severity="low",
        never=FeatureAtom(feature="flag_a", enabled=True),
    )
    res = check_invariant(enc, inv)
    assert res.model is not None
    w = build_witness(enc, res.model, ["flag_a"])
    assert w.traits.get("plan") == "other-value"

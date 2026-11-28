"""Unit tests for Z3 encoding of every supported operator, nesting, and coverage."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import z3

from flagproof.config.hashing import identity_key, percentage_bucket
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
from flagproof.engine.replay import replay_user
from flagproof.solver.domains import Domains, TraitSpec
from flagproof.solver.encode import encode_config, evaluate_concrete

DEMO_DIR = Path(__file__).resolve().parents[2] / "demo"


def _single_rule_config(
    conds: list[Condition],
    *,
    rule_type: str = "ALL",
    rules: list[Rule] | None = None,
    declared: dict[str, TraitSpec] | None = None,
) -> tuple[ConfigModel, dict[str, TraitSpec] | None]:
    cfg = ConfigModel(
        environment="test",
        environment_key_hash="sha256:env",
        config_sha256="sha256:cfg",
        features={
            "f": Feature(
                id=1,
                name="f",
                kind="boolean",
                default=FeatureValue(enabled=False),
                state_id=10,
                overrides=[
                    SegmentOverride(segment_id=1, priority=1, state=FeatureValue(enabled=True))
                ],
            )
        },
        segments={
            1: Segment(
                id=1,
                name="seg",
                rules=[Rule(type=rule_type, conditions=conds, rules=rules or [])],  # type: ignore[arg-type]
            )
        },
    )
    return cfg, declared


def _eval(
    cfg: ConfigModel,
    traits: dict[str, Any],
    *,
    buckets: dict[int | str, float] | None = None,
    declared: dict[str, TraitSpec] | None = None,
) -> ServeState:
    domains = Domains.from_config(cfg, declared=declared)
    enc = encode_config(cfg, domains=domains)
    return evaluate_concrete(enc, traits, buckets or {})["f"]


def test_equal() -> None:
    cfg, _ = _single_rule_config(
        [Condition(id="1.0.0", operator="EQUAL", property="plan", value="pro")]
    )
    assert _eval(cfg, {"plan": "pro"}).enabled is True
    assert _eval(cfg, {"plan": "free"}).enabled is False
    assert _eval(cfg, {}).enabled is False


def test_not_equal_unset_false() -> None:
    cfg, _ = _single_rule_config(
        [Condition(id="1.0.0", operator="NOT_EQUAL", property="plan", value="pro")]
    )
    assert _eval(cfg, {"plan": "free"}).enabled is True
    assert _eval(cfg, {"plan": "pro"}).enabled is False
    assert _eval(cfg, {}).enabled is False


def test_gt() -> None:
    cfg, _ = _single_rule_config(
        [Condition(id="1.0.0", operator="GREATER_THAN", property="n", value="10")]
    )
    assert _eval(cfg, {"n": 11}).enabled is True
    assert _eval(cfg, {"n": 10}).enabled is False


def test_gte() -> None:
    cfg, _ = _single_rule_config(
        [Condition(id="1.0.0", operator="GREATER_THAN_INCLUSIVE", property="n", value="10")]
    )
    assert _eval(cfg, {"n": 10}).enabled is True
    assert _eval(cfg, {"n": 9}).enabled is False


def test_lt() -> None:
    cfg, _ = _single_rule_config(
        [Condition(id="1.0.0", operator="LESS_THAN", property="n", value="10")]
    )
    assert _eval(cfg, {"n": 9}).enabled is True
    assert _eval(cfg, {"n": 10}).enabled is False


def test_lte() -> None:
    cfg, _ = _single_rule_config(
        [Condition(id="1.0.0", operator="LESS_THAN_INCLUSIVE", property="n", value="10")]
    )
    assert _eval(cfg, {"n": 10}).enabled is True
    assert _eval(cfg, {"n": 11}).enabled is False


def test_in_list_trims() -> None:
    cfg, _ = _single_rule_config(
        [Condition(id="1.0.0", operator="IN", property="plan", value="free,trial")]
    )
    assert _eval(cfg, {"plan": "free"}).enabled is True
    assert _eval(cfg, {"plan": "trial"}).enabled is True
    assert _eval(cfg, {"plan": "pro"}).enabled is False


def test_is_set() -> None:
    cfg, _ = _single_rule_config(
        [Condition(id="1.0.0", operator="IS_SET", property="email", value="")]
    )
    assert _eval(cfg, {"email": "a@b.c"}).enabled is True
    assert _eval(cfg, {}).enabled is False


def test_is_not_set() -> None:
    cfg, _ = _single_rule_config(
        [Condition(id="1.0.0", operator="IS_NOT_SET", property="email", value="")]
    )
    assert _eval(cfg, {}).enabled is True
    assert _eval(cfg, {"email": "a@b.c"}).enabled is False


def test_modulo_int() -> None:
    cfg, _ = _single_rule_config(
        [Condition(id="1.0.0", operator="MODULO", property="uid", value="3|1")]
    )
    assert _eval(cfg, {"uid": 4}).enabled is True
    assert _eval(cfg, {"uid": 5}).enabled is False
    assert _eval(cfg, {"uid": -2}).enabled is True


def test_percentage_split_boundary() -> None:
    cfg, _ = _single_rule_config(
        [Condition(id="1.0.0", operator="PERCENTAGE_SPLIT", property=None, value="30")]
    )
    assert _eval(cfg, {}, buckets={1: 30.0}).enabled is True
    assert _eval(cfg, {}, buckets={1: 30.0001}).enabled is False
    assert _eval(cfg, {}, buckets={1: 0.0}).enabled is True


def test_all_any_none_nesting() -> None:
    nested = Rule(
        type="ANY",
        conditions=[
            Condition(id="1.0.0.0", operator="EQUAL", property="region", value="KR"),
            Condition(id="1.0.0.1", operator="EQUAL", property="region", value="JP"),
        ],
        rules=[
            Rule(
                type="NONE",
                conditions=[
                    Condition(id="1.0.0.1.0", operator="EQUAL", property="plan", value="banned")
                ],
            )
        ],
    )
    cfg, _ = _single_rule_config(
        [Condition(id="1.0.0", operator="IS_SET", property="region", value="")],
        rule_type="ALL",
        rules=[nested],
    )
    assert _eval(cfg, {"region": "KR", "plan": "pro"}).enabled is True
    assert _eval(cfg, {"region": "KR", "plan": "banned"}).enabled is False
    assert _eval(cfg, {"region": "US", "plan": "pro"}).enabled is False


def test_empty_nodes() -> None:
    for rtype in ("ALL", "ANY", "NONE"):
        cfg, _ = _single_rule_config([], rule_type=rtype)
        assert _eval(cfg, {}).enabled is True


def test_uncoercible_is_false() -> None:
    specs = {"n": TraitSpec(name="n", type="int")}
    cfg, dec = _single_rule_config(
        [Condition(id="1.0.0", operator="EQUAL", property="n", value="not-int")],
        declared=specs,
    )
    domains = Domains.from_config(cfg, declared=dec)
    enc = encode_config(cfg, domains=domains)
    assert enc.coverage().rules_supported == 1
    assert enc.coverage().unsupported == []
    assert _eval(cfg, {"n": 5}, declared=dec).enabled is False


def test_override_priority_first_match() -> None:
    cfg = ConfigModel(
        environment="test",
        environment_key_hash="sha256:env",
        config_sha256="sha256:cfg",
        features={
            "f": Feature(
                id=1,
                name="f",
                kind="string",
                values=["def", "p1", "p2"],
                default=FeatureValue(enabled=True, value="def"),
                state_id=10,
                overrides=[
                    SegmentOverride(
                        segment_id=1, priority=1, state=FeatureValue(enabled=True, value="p1")
                    ),
                    SegmentOverride(
                        segment_id=2, priority=2, state=FeatureValue(enabled=True, value="p2")
                    ),
                ],
            )
        },
        segments={
            1: Segment(
                id=1,
                name="s1",
                rules=[
                    Rule(
                        type="ALL",
                        conditions=[
                            Condition(id="1.0.0", operator="EQUAL", property="a", value="1")
                        ],
                    )
                ],
            ),
            2: Segment(
                id=2,
                name="s2",
                rules=[
                    Rule(
                        type="ALL",
                        conditions=[
                            Condition(id="2.0.0", operator="EQUAL", property="b", value="1")
                        ],
                    )
                ],
            ),
        },
    )
    declared = {
        "a": TraitSpec(name="a", type="string"),
        "b": TraitSpec(name="b", type="string"),
    }
    assert _eval(cfg, {"a": "1", "b": "1"}, declared=declared).value == "p1"
    assert _eval(cfg, {"a": "0", "b": "1"}, declared=declared).value == "p2"
    assert _eval(cfg, {"a": "0", "b": "0"}, declared=declared).value == "def"


def test_multivariate_default_allocation() -> None:
    cfg = ConfigModel(
        environment="test",
        environment_key_hash="sha256:env",
        config_sha256="sha256:cfg",
        features={
            "f": Feature(
                id=1,
                name="f",
                kind="multivariate",
                values=["control", "A", "B"],
                default=FeatureValue(
                    enabled=True, value="control", allocations={"A": 25.0, "B": 25.0}
                ),
                state_id=99,
            )
        },
        segments={},
    )
    assert _eval(cfg, {}, buckets={99: 0.0}).value == "A"
    assert _eval(cfg, {}, buckets={99: 24.9}).value == "A"
    assert _eval(cfg, {}, buckets={99: 25.0}).value == "B"
    assert _eval(cfg, {}, buckets={99: 50.0}).value == "control"


def test_segment_term_memoised() -> None:
    cfg, _ = _single_rule_config(
        [Condition(id="1.0.0", operator="EQUAL", property="plan", value="pro")]
    )
    enc = encode_config(cfg)
    assert enc.segment_match(1) is enc.segment_match(1)


def test_shared_segment_shares_bucket() -> None:
    cfg = ConfigModel(
        environment="test",
        environment_key_hash="sha256:env",
        config_sha256="sha256:cfg",
        features={
            "f1": Feature(
                id=1,
                name="f1",
                kind="boolean",
                default=FeatureValue(enabled=False),
                state_id=10,
                overrides=[
                    SegmentOverride(segment_id=5, priority=1, state=FeatureValue(enabled=True))
                ],
            ),
            "f2": Feature(
                id=2,
                name="f2",
                kind="boolean",
                default=FeatureValue(enabled=False),
                state_id=20,
                overrides=[
                    SegmentOverride(segment_id=5, priority=1, state=FeatureValue(enabled=True))
                ],
            ),
        },
        segments={
            5: Segment(
                id=5,
                name="split50",
                rules=[
                    Rule(
                        type="ALL",
                        conditions=[Condition(id="5.0.0", operator="PERCENTAGE_SPLIT", value="50")],
                    )
                ],
            )
        },
    )
    enc = encode_config(cfg)
    assert list(enc.domains.buckets.keys()) == [5]
    # f1 and f2 must never disagree on the same user
    s = z3.Solver()
    s.add(enc.domains.bucket_constraints())
    s.add(enc.served("f1").enabled != enc.served("f2").enabled)
    assert s.check() == z3.unsat


def test_two_splits_two_buckets() -> None:
    cfg = ConfigModel(
        environment="test",
        environment_key_hash="sha256:env",
        config_sha256="sha256:cfg",
        features={
            "f1": Feature(
                id=1,
                name="f1",
                kind="boolean",
                default=FeatureValue(enabled=False),
                state_id=10,
                overrides=[
                    SegmentOverride(segment_id=1, priority=1, state=FeatureValue(enabled=True))
                ],
            ),
            "f2": Feature(
                id=2,
                name="f2",
                kind="boolean",
                default=FeatureValue(enabled=False),
                state_id=20,
                overrides=[
                    SegmentOverride(segment_id=2, priority=1, state=FeatureValue(enabled=True))
                ],
            ),
        },
        segments={
            1: Segment(
                id=1,
                name="s1",
                rules=[
                    Rule(
                        type="ALL",
                        conditions=[Condition(id="1.0.0", operator="PERCENTAGE_SPLIT", value="30")],
                    )
                ],
            ),
            2: Segment(
                id=2,
                name="s2",
                rules=[
                    Rule(
                        type="ALL",
                        conditions=[Condition(id="2.0.0", operator="PERCENTAGE_SPLIT", value="30")],
                    )
                ],
            ),
        },
    )
    enc = encode_config(cfg)
    assert set(enc.domains.buckets.keys()) == {1, 2}
    s = z3.Solver()
    s.add(enc.domains.bucket_constraints())
    s.add(enc.served("f1").enabled, z3.Not(enc.served("f2").enabled))
    assert s.check() == z3.sat


def test_unsupported_becomes_free_bool_and_is_counted() -> None:
    cfg, _ = _single_rule_config(
        [Condition(id="1.0.0", operator="REGEX", property="email", value=r"^a.*@x\.com$")]
    )
    enc = encode_config(cfg)
    cov = enc.coverage()
    assert cov.rules_total == 1
    assert cov.rules_supported == 0
    assert len(cov.unsupported) == 1
    assert cov.unsupported[0].operator == "REGEX"
    assert "1.0.0" in enc.unsupported_bools
    assert enc.cone_unsupported(["f"]) == ["1.0.0"]


def test_contains_is_exact_for_closed_string_domains() -> None:
    cfg, _ = _single_rule_config(
        [Condition(id="1.0.0", operator="CONTAINS", property="plan", value="pro")]
    )
    declared = {"plan": TraitSpec(name="plan", type="string", allowed_values=["pro", "enterprise"])}
    enc = encode_config(cfg, domains=Domains.from_config(cfg, declared=declared))
    assert enc.coverage().unsupported == []
    assert enc.coverage().rules_supported == 1


def test_contains_open_domain_is_unknown() -> None:
    cfg, _ = _single_rule_config(
        [Condition(id="1.0.0", operator="CONTAINS", property="plan", value="pro")]
    )
    enc = encode_config(cfg)
    assert enc.coverage().unsupported[0].reason == "closed_string_domain_required"


def test_semver_comparison_is_exact_for_closed_domains() -> None:
    cfg, _ = _single_rule_config(
        [
            Condition(
                id="1.0.0",
                operator="GREATER_THAN",
                property="app_version",
                value="2.0.0:semver",
            )
        ]
    )
    declared = {
        "app_version": TraitSpec(
            name="app_version", type="string", allowed_values=["1.9.0", "2.0.0", "2.1.0"]
        )
    }
    domains = Domains.from_config(cfg, declared=declared)
    enc = encode_config(cfg, domains=domains)
    assert enc.coverage().unsupported == []
    assert enc.coverage().rules_supported == 1


def test_semver_open_or_invalid_domain_is_unknown() -> None:
    cfg, _ = _single_rule_config(
        [
            Condition(
                id="1.0.0",
                operator="GREATER_THAN",
                property="app_version",
                value="2.0.0:semver",
            )
        ]
    )
    enc = encode_config(cfg)
    assert enc.coverage().unsupported[0].reason == "closed_semver_domain_required"


def test_coverage_counts_demo_14_of_14() -> None:
    cfg, _ = load_config(document=DEMO_DIR / "environment-document.json")
    enc = encode_config(cfg)
    cov = enc.coverage()
    assert cov.rules_total == 14
    assert cov.rules_supported == 14
    assert cov.unsupported == []


def test_prerequisite_gates_feature_and_served_value() -> None:
    from flagproof.config.model import Feature, FeatureValue, Prerequisite

    cfg, _ = _single_rule_config([])
    cfg.features["dependency"] = Feature(
        id=2,
        name="dependency",
        kind="string",
        values=["ready", "blocked"],
        default=FeatureValue(enabled=True, value="blocked"),
        state_id=2,
    )
    cfg.features["f"].prerequisites = [
        Prerequisite(feature="dependency", must_be_enabled=True, must_serve="ready")
    ]
    enc = encode_config(cfg)
    solver = z3.Solver()
    solver.add(enc.served("f").enabled)
    assert solver.check() == z3.unsat
    cfg.features["dependency"].default.value = "ready"
    enc = encode_config(cfg)
    solver = z3.Solver()
    solver.add(enc.served("f").enabled)
    assert solver.check() == z3.sat


def test_cyclic_prerequisite_is_rejected() -> None:
    from flagproof.config.model import Prerequisite
    from flagproof.errors import UsageError

    cfg, _ = _single_rule_config([])
    cfg.features["f"].prerequisites = [Prerequisite(feature="f")]
    with pytest.raises(UsageError, match="Cyclic feature prerequisite"):
        encode_config(cfg).served("f")


def test_demo_200_random_users_agree_with_replay() -> None:
    cfg, _ = load_config(document=DEMO_DIR / "environment-document.json")
    roster = json.loads((DEMO_DIR / "roster.json").read_text(encoding="utf-8"))[:200]
    enc = encode_config(cfg)
    env_key = cfg.raw["api_key"]
    for idx, traits in enumerate(roster):
        ident = f"fp-roster-{idx:04d}"
        ik = identity_key(env_key, ident)
        buckets = {k: percentage_bucket(k, ik) for k in enc.domains.buckets if isinstance(k, int)}
        assert evaluate_concrete(enc, traits, buckets) == replay_user(cfg, traits, ident)

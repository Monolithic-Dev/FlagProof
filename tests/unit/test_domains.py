"""Unit tests for trait domain inference, coercion, and string enum sorts."""

from __future__ import annotations

import pytest

from flagproof.config.model import (
    Condition,
    ConfigModel,
    Feature,
    FeatureValue,
    Rule,
    Segment,
)
from flagproof.errors import UsageError
from flagproof.solver.domains import Domains, TraitSpec, coerce_constant, infer_trait_specs


def _cfg_with_conditions(*conds: Condition) -> ConfigModel:
    return ConfigModel(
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
            )
        },
        segments={
            1: Segment(
                id=1,
                name="seg",
                rules=[Rule(type="ALL", conditions=list(conds))],
            )
        },
    )


def test_infer_int() -> None:
    cfg = _cfg_with_conditions(
        Condition(id="1.0.0", operator="GREATER_THAN", property="seats", value="50"),
        Condition(id="1.0.1", operator="MODULO", property="seats", value="3|1"),
    )
    specs = infer_trait_specs(cfg)
    assert specs["seats"].type == "int"


def test_infer_float() -> None:
    cfg = _cfg_with_conditions(
        Condition(id="1.0.0", operator="GREATER_THAN", property="score", value="3.5"),
        Condition(id="1.0.1", operator="EQUAL", property="score", value="4"),
    )
    specs = infer_trait_specs(cfg)
    assert specs["score"].type == "float"


def test_infer_bool() -> None:
    cfg = _cfg_with_conditions(
        Condition(id="1.0.0", operator="EQUAL", property="is_internal", value="true")
    )
    specs = infer_trait_specs(cfg)
    assert specs["is_internal"].type == "bool"


def test_conflicting_types_raise_usage_error() -> None:
    cfg = _cfg_with_conditions(
        Condition(id="1.0.0", operator="EQUAL", property="plan", value="42"),
        Condition(id="1.0.1", operator="EQUAL", property="plan", value="pro"),
    )
    with pytest.raises(UsageError) as exc_info:
        infer_trait_specs(cfg)
    msg = str(exc_info.value)
    assert "1.0.0" in msg
    assert "1.0.1" in msg
    assert "plan" in msg


def test_string_enum_has_other() -> None:
    cfg = _cfg_with_conditions(
        Condition(id="1.0.0", operator="EQUAL", property="region", value="EU")
    )
    domains = Domains.from_config(cfg)
    eu = domains.string_const("region", "EU")
    other = domains.string_const("region", "UNSEEN")
    assert str(eu) != str(other)
    assert domains.string_sorts["region"].to_literal[str(other)] == "__other__"


def test_coerce_failure_returns_none() -> None:
    assert coerce_constant(TraitSpec(name="x", type="int"), "not-an-int") is None
    assert coerce_constant(TraitSpec(name="x", type="int"), "3.14") is None
    assert coerce_constant(TraitSpec(name="x", type="float"), "nan") is None
    assert coerce_constant(TraitSpec(name="x", type="bool"), "maybe") is None
    assert coerce_constant(TraitSpec(name="x", type="bool"), "TRUE") is True
    assert coerce_constant(TraitSpec(name="x", type="int"), "42") == 42

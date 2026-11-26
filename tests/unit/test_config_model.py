"""Unit tests for ConfigModel Pydantic schemas and lookup helpers."""

import json

import pytest
from pydantic import ValidationError

from flagproof.config.model import (
    Condition,
    ConfigModel,
    Feature,
    FeatureValue,
    Rule,
    Segment,
    SegmentOverride,
)
from flagproof.errors import UsageError


def _make_config() -> ConfigModel:
    seg1 = Segment(
        id=1,
        name="beta_pro",
        rules=[
            Rule(
                type="ALL",
                conditions=[
                    Condition(id="1.0.0", operator="EQUAL", property="plan", value="pro")
                ],
                rules=[
                    Rule(
                        type="NONE",
                        conditions=[
                            Condition(
                                id="1.0.0.0",
                                operator="EQUAL",
                                property="region",
                                value="AQ",
                            )
                        ],
                    )
                ],
            )
        ],
    )
    feat = Feature(
        id=10,
        name="new_pricing",
        kind="multivariate",
        values=["control", "B"],
        default=FeatureValue(enabled=True, value="control", allocations={"B": 0.0}),
        state_id=100,
        overrides=[
            SegmentOverride(
                segment_id=1,
                priority=1,
                state=FeatureValue(enabled=True, value="B"),
            )
        ],
    )
    return ConfigModel(
        environment="demo",
        environment_key_hash="sha256:envkey",
        config_sha256="sha256:doc",
        features={"new_pricing": feat},
        segments={1: seg1},
        raw={"secret_raw_marker": "should_not_serialize"},
    )


def test_recursive_rules_parse() -> None:
    cfg = _make_config()
    seg = cfg.segment_by_name("beta_pro")
    assert seg.rules[0].type == "ALL"
    assert seg.rules[0].rules[0].type == "NONE"
    assert seg.rules[0].rules[0].conditions[0].property == "region"


def test_duplicate_segment_name_raises() -> None:
    cfg = _make_config()
    cfg.segments[2] = Segment(id=2, name="beta_pro", rules=[])
    with pytest.raises(UsageError, match="Duplicate segment"):
        cfg.segment_by_name("beta_pro")
    with pytest.raises(UsageError, match="Unknown segment"):
        cfg.segment_by_name("nonexistent")


def test_unknown_feature_raises() -> None:
    cfg = _make_config()
    assert cfg.feature_by_name("new_pricing").id == 10
    with pytest.raises(UsageError, match="Unknown feature"):
        cfg.feature_by_name("missing_feature")


def test_raw_excluded_from_dump() -> None:
    cfg = _make_config()
    dumped = json.loads(cfg.model_dump_json())
    assert "raw" not in dumped
    assert "secret_raw_marker" not in cfg.model_dump_json()


def test_validators_reject_bad_allocations_and_operator() -> None:
    with pytest.raises(ValidationError):
        Condition(id="1.0.0", operator="equal", property="plan", value="pro")
    with pytest.raises(ValidationError):
        FeatureValue(enabled=True, allocations={"A": 60.0, "B": 50.0})
    with pytest.raises(ValidationError):
        SegmentOverride(
            segment_id=1,
            priority=True,  # type: ignore[arg-type]
            state=FeatureValue(enabled=True),
        )

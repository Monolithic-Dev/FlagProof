"""Unit tests for flagproof.actions.model and apply_memory."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from flagproof.actions.apply_memory import (
    affected_features_for_segment,
    apply_actions,
    inverse,
)
from flagproof.actions.model import (
    AddSegmentCondition,
    RemoveSegmentOverride,
    SetConditionValue,
    SetEnvironmentDefault,
    SetOverridePriority,
    SetSegmentOverride,
    load_change,
)
from flagproof.config.loader import load_config
from flagproof.config.model import ConfigModel, ServeState
from flagproof.engine.replay import replay_user
from flagproof.errors import UsageError
from flagproof.solver.encode import encode_config, evaluate_concrete

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"


def _normalise_cfg(cfg: ConfigModel) -> dict[str, object]:
    data = cfg.model_dump(mode="json", exclude={"config_sha256"})
    for feat in data["features"].values():  # type: ignore[attr-defined]
        ovs = sorted(
            feat["overrides"],
            key=lambda o: (o["priority"], o["segment_id"]),
        )
        for ov in ovs:
            ov.pop("state_id", None)
        feat["overrides"] = ovs
    return data


def test_set_override_top_renumbers() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    new_cfg = apply_actions(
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
    ovs = new_cfg.features["new_pricing"].overrides
    assert [o.segment_id for o in ovs] == [6, 5]
    assert [o.priority for o in ovs] == [1, 2]
    assert ovs[0].state.value == "control"


def test_set_override_replaces_existing() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    before_count = len(cfg.features["new_pricing"].overrides)
    new_cfg = apply_actions(
        cfg,
        [
            SetSegmentOverride(
                kind="set_segment_override",
                feature="new_pricing",
                segment="beta_pro",
                serve=ServeState(enabled=False, value="control"),
                priority="top",
            )
        ],
    )
    ovs = new_cfg.features["new_pricing"].overrides
    assert len(ovs) == before_count
    assert ovs[0].state.enabled is False


def test_remove_override() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    new_cfg = apply_actions(
        cfg,
        [
            RemoveSegmentOverride(
                kind="remove_segment_override",
                feature="new_pricing",
                segment="beta_pro",
            )
        ],
    )
    assert new_cfg.features["new_pricing"].overrides == []

    with pytest.raises(UsageError):
        apply_actions(
            new_cfg,
            [
                RemoveSegmentOverride(
                    kind="remove_segment_override",
                    feature="new_pricing",
                    segment="beta_pro",
                )
            ],
        )


def test_reorder_only() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    orig_ids = [o.segment_id for o in cfg.features["bulk_discount"].overrides]
    assert orig_ids == [11, 7, 12]
    new_cfg = apply_actions(
        cfg,
        [
            SetOverridePriority(
                kind="set_override_priority",
                feature="bulk_discount",
                segment="new_signups",
                priority="top",
            )
        ],
    )
    assert [o.segment_id for o in new_cfg.features["bulk_discount"].overrides] == [12, 11, 7]


def test_set_default() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    new_cfg = apply_actions(
        cfg,
        [
            SetEnvironmentDefault(
                kind="set_environment_default",
                feature="legacy_tax_rules",
                serve=ServeState(enabled=False, value=None),
            )
        ],
    )
    assert new_cfg.features["legacy_tax_rules"].default.enabled is False


def test_add_condition_and_affected_features() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    affected = affected_features_for_segment(cfg, "eu_legacy_retired")
    assert affected == ["legacy_tax_rules", "recs_v2"]

    new_cfg = apply_actions(
        cfg,
        [
            AddSegmentCondition(
                kind="add_segment_condition",
                segment="beta_pro",
                operator="NOT_EQUAL",
                property="region",
                value="EU",
            )
        ],
    )
    seg = new_cfg.segment_by_name("beta_pro")
    assert any(
        c.operator == "NOT_EQUAL" and c.property == "region" for c in seg.rules[0].conditions
    )


def test_set_condition_value_split() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    new_cfg = apply_actions(
        cfg,
        [
            SetConditionValue(
                kind="set_condition_value",
                segment="beta_pro",
                operator="PERCENTAGE_SPLIT",
                value="50",
            )
        ],
    )
    seg = new_cfg.segment_by_name("beta_pro")
    split_cond = next(c for c in seg.rules[0].conditions if c.operator == "PERCENTAGE_SPLIT")
    assert split_cond.value == "50"


def test_unknown_names_error_with_path(tmp_path: Path) -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    p = tmp_path / "bad_change.json"
    p.write_text(
        json.dumps(
            {
                "environment": "demo",
                "actions": [
                    {
                        "kind": "remove_segment_override",
                        "feature": "new_pricing",
                        "segment": "no_such_seg",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    change = load_change(p)
    with pytest.raises(UsageError) as exc_info:
        apply_actions(cfg, change.actions)
    assert exc_info.value.path == "actions[0].segment"

    # Also check AddPrerequisite rejection when FR-25 is off
    p2 = tmp_path / "prereq.json"
    p2.write_text(
        json.dumps(
            {
                "environment": "demo",
                "actions": [
                    {
                        "kind": "add_prerequisite",
                        "feature": "new_pricing",
                        "requires": "legacy_tax_rules",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(UsageError) as exc2:
        load_change(p2)
    assert exc2.value.path == "actions[0].kind"


def test_inverse_roundtrip_all_kinds() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    action_sets = [
        [
            SetEnvironmentDefault(
                kind="set_environment_default",
                feature="legacy_tax_rules",
                serve=ServeState(enabled=False),
            )
        ],
        [
            SetSegmentOverride(
                kind="set_segment_override",
                feature="new_pricing",
                segment="eu_legacy_retired",
                serve=ServeState(enabled=True, value="control"),
                priority="top",
            )
        ],
        [
            RemoveSegmentOverride(
                kind="remove_segment_override",
                feature="bulk_discount",
                segment="eu_users",
            )
        ],
        [
            SetOverridePriority(
                kind="set_override_priority",
                feature="bulk_discount",
                segment="new_signups",
                priority="top",
            )
        ],
        [
            SetConditionValue(
                kind="set_condition_value",
                segment="beta_pro",
                operator="PERCENTAGE_SPLIT",
                value="75",
            )
        ],
    ]
    for actions in action_sets:
        post = apply_actions(cfg, actions)
        rb = inverse(actions, cfg)
        restored = apply_actions(post, rb)
        assert _normalise_cfg(restored) == _normalise_cfg(cfg)


def test_apply_is_pure() -> None:
    cfg, orig_sha = load_config(document=DEMO_DOC)
    snap = _normalise_cfg(cfg)
    new_cfg = apply_actions(
        cfg,
        [
            SetEnvironmentDefault(
                kind="set_environment_default",
                feature="bulk_discount",
                serve=ServeState(enabled=True),
            )
        ],
    )
    assert cfg.config_sha256 == orig_sha
    assert _normalise_cfg(cfg) == snap
    assert new_cfg.config_sha256 != orig_sha


def test_raw_patch_matches_model() -> None:
    from flagproof.config.hashing import DEMO_ENVIRONMENT_KEY, identity_key, percentage_bucket

    cfg, _ = load_config(document=DEMO_DOC)
    actions = [
        SetEnvironmentDefault(
            kind="set_environment_default",
            feature="bulk_discount",
            serve=ServeState(enabled=True),
        ),
        SetSegmentOverride(
            kind="set_segment_override",
            feature="new_pricing",
            segment="eu_legacy_retired",
            serve=ServeState(enabled=True, value="control"),
            priority="top",
        ),
        RemoveSegmentOverride(
            kind="remove_segment_override",
            feature="recs_v2",
            segment="employee",
        ),
        SetOverridePriority(
            kind="set_override_priority",
            feature="bulk_discount",
            segment="new_signups",
            priority="top",
        ),
        SetConditionValue(
            kind="set_condition_value",
            segment="beta_pro",
            operator="PERCENTAGE_SPLIT",
            value="55",
        ),
        AddSegmentCondition(
            kind="add_segment_condition",
            segment="eu_users",
            operator="NOT_EQUAL",
            property="plan",
            value="trial",
        ),
    ]
    mutated = apply_actions(cfg, actions)
    enc = encode_config(mutated)
    rng = random.Random(123)

    for i in range(200):
        traits: dict[str, object] = {}
        if rng.random() < 0.85:
            traits["region"] = rng.choice(["EU", "US", "KR", "JP"])
        if rng.random() < 0.85:
            traits["plan"] = rng.choice(["free", "pro", "trial", "enterprise"])
        if rng.random() < 0.85:
            traits["signup_year"] = rng.choice([2019, 2021, 2022, 2025])
        if rng.random() < 0.85:
            traits["app_build"] = rng.choice([300, 405, 430])
        if rng.random() < 0.5:
            traits["is_internal"] = rng.choice([True, False])
        if rng.random() < 0.5:
            traits["seats"] = rng.choice([10, 60])

        ident = f"patch-check-{i}"
        ik = identity_key(DEMO_ENVIRONMENT_KEY, ident)
        buckets = {k: percentage_bucket(k, ik) for k in enc.domains.buckets}
        expected = replay_user(mutated, traits, ident)
        got = evaluate_concrete(enc, traits, buckets)
        assert got == expected

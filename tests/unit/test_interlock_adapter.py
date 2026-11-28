"""Unit tests for Flagsmith MCP adapter translations (02 §3.4)."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.model import (
    RemoveSegmentOverride,
    SetConditionValue,
    SetEnvironmentDefault,
    SetSegmentOverride,
)
from flagproof.config.loader import load_config
from flagproof.interlock.adapters.flagsmith_mcp import (
    BashWriteBlocked,
    MappedChangeCall,
    MappedExperimentCall,
    ReadOnlyCall,
    UnmappedWrite,
    translate_tool_call,
)

DEMO_DOC = Path(__file__).resolve().parents[2] / "demo" / "environment-document.json"


def test_adapter_maps_known_tools_and_flags_unknowns() -> None:
    cfg, _ = load_config(document=DEMO_DOC)

    assert isinstance(translate_tool_call("mcp__flagsmith__list_features", {}, cfg), ReadOnlyCall)
    assert isinstance(translate_tool_call("mcp__flagsmith__flagproof_ask", {}, cfg), ReadOnlyCall)

    c1 = translate_tool_call(
        "mcp__flagsmith__create_segment_override",
        {
            "feature": "new_pricing",
            "segment": "eu_legacy_retired",
            "enabled": True,
            "value": "control",
        },
        cfg,
    )
    assert isinstance(c1, MappedChangeCall)
    assert isinstance(c1.change.actions[0], SetSegmentOverride)

    c2 = translate_tool_call(
        "mcp__flagsmith__update_environment_feature_state",
        {"feature": "legacy_tax_rules", "enabled": False},
        cfg,
    )
    assert isinstance(c2, MappedChangeCall)
    assert isinstance(c2.change.actions[0], SetEnvironmentDefault)

    c3 = translate_tool_call(
        "mcp__flagsmith__delete_feature_segment",
        {"feature": "recs_v2", "segment": "eu_legacy_retired"},
        cfg,
    )
    assert isinstance(c3, MappedChangeCall)
    assert isinstance(c3.change.actions[0], RemoveSegmentOverride)

    c4 = translate_tool_call(
        "mcp__flagsmith__set_condition_value",
        {"segment": "beta_pro", "operator": "PERCENTAGE_SPLIT", "value": "50"},
        cfg,
    )
    assert isinstance(c4, MappedChangeCall)
    assert isinstance(c4.change.actions[0], SetConditionValue)

    exp = translate_tool_call(
        "mcp__flagsmith__create_experiment",
        {"experiment": "exp1", "feature": "checkout_cta", "arms": {"default": 50, "upgrade": 50}},
        cfg,
    )
    assert isinstance(exp, MappedExperimentCall)

    unm = translate_tool_call(
        "mcp__flagsmith__create_segment_override",
        {"feature": "missing_feat", "segment": "beta_pro"},
        cfg,
    )
    assert isinstance(unm, UnmappedWrite)

    unm2 = translate_tool_call("mcp__flagsmith__update_webhook_secret", {}, cfg)
    assert isinstance(unm2, UnmappedWrite)

    bash_blk = translate_tool_call(
        "Bash",
        {
            "command": "curl -X PATCH https://api.flagsmith.com/api/v1/environments/1/featurestates/2/"
        },
        cfg,
    )
    assert isinstance(bash_blk, BashWriteBlocked)

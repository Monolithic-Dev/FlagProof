"""Unit tests for flagproof.agents.guard (aliasing, truncation, restoration)."""

from __future__ import annotations

from pathlib import Path

import pytest

from flagproof.actions.model import SetSegmentOverride
from flagproof.agents.guard import AliasMap, build_summary, restore_names
from flagproof.agents.llm import LLMInvalidOutput
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.config.model import FeatureValue, IdentityOverride, ServeState
from flagproof.errors import UsageError
from flagproof.invariants.parser import load_invariants
from flagproof.invariants.schema import FeatureAtom, Invariant

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_names_aliased_in_summary() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    summary, amap = build_summary(cfg, inv_file)

    assert all(f["alias"].startswith("feature_") for f in summary["features"])
    assert all(s["alias"].startswith("segment_") for s in summary["segments"])
    assert all(k.startswith("trait_") for k in summary["traits"])
    assert amap.real("feature_1") in cfg.features


def test_descriptions_and_identifiers_dropped() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    cfg.features["new_pricing"].identity_overrides.append(
        IdentityOverride(
            identifier_hash="abc123",
            state=FeatureValue(enabled=False, value="control"),
        )
    )
    inv_file = load_invariants(DEMO_INV, cfg)
    finding = verify(cfg, inv_file).findings[0]
    summary, _ = build_summary(cfg, inv_file, finding)
    dumped = str(summary)
    assert "Never serve new_pricing=B" not in dumped
    assert "fp-witness-" not in dumped
    assert "abc123" not in dumped
    assert "new_pricing" not in dumped
    assert "beta_pro" not in dumped


def test_alias_roundtrip() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    summary, amap = build_summary(cfg, inv_file)
    _ = summary

    act = SetSegmentOverride(
        kind="set_segment_override",
        feature=amap.alias("feature", "new_pricing"),
        segment=amap.alias("segment", "eu_legacy_retired"),
        serve=ServeState(enabled=True, value="control"),
        priority="top",
    )
    restored = restore_names(act, amap)
    assert restored.feature == "new_pricing"
    assert restored.segment == "eu_legacy_retired"

    inv = Invariant(
        id="I-900",
        description="test",
        severity="high",
        never=FeatureAtom(feature=amap.alias("feature", "checkout_cta"), serves="urgency"),
    )
    r_inv = restore_names(inv, amap)
    assert r_inv.never.feature == "checkout_cta"


def test_unknown_alias_raises() -> None:
    amap = AliasMap()
    amap.register("feature", "new_pricing")
    amap.register("segment", "beta_pro")
    bad = SetSegmentOverride(
        kind="set_segment_override",
        feature="feature_99",
        segment="segment_1",
        serve=ServeState(enabled=True, value="control"),
    )
    with pytest.raises(LLMInvalidOutput, match="unknown alias"):
        restore_names(bad, amap)


def test_summary_truncates_to_cone() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    finding = verify(cfg, inv_file).findings[0]
    summary, _ = build_summary(cfg, inv_file, finding, max_tokens=50)
    assert summary.get("truncated") is True
    assert len(summary["features"]) < len(cfg.features)


def test_rule_text_limit_500() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    with pytest.raises(UsageError, match="500"):
        build_summary(cfg, inv_file, rule_text="x" * 501)
    summary, _ = build_summary(cfg, inv_file, rule_text="never\x00 show\x07 beta")
    assert "\x00" not in summary["rule_text"]
    assert "\x07" not in summary["rule_text"]

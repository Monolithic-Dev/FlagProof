"""Unit tests for structural diff round-trip and culprit attribution (U8 / FR-34)."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import SetOverridePriority, SetSegmentOverride
from flagproof.checks.culprit import behavioural_diff
from flagproof.config.loader import load_config
from flagproof.config.model import ServeState
from flagproof.config.structdiff import diff_configs
from flagproof.constants import EditRole
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
AFTER_DOC = REPO_ROOT / "demo" / "environment-document.after-dashboard-edit.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_structdiff_roundtrip_and_culprit_on_dashboard_edit() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    after_cfg, _ = load_config(document=AFTER_DOC)
    inv = load_invariants(DEMO_INV, cfg)

    # Apply a priority move and verify structdiff recovers it
    moved = apply_actions(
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
    edits = diff_configs(cfg, moved)
    assert any(e.kind == "set_segment_override" and e.segment == "eu_legacy_retired" for e in edits)

    # Structural & behavioural culprit on watcher dashboard edit
    rep = behavioural_diff(cfg, after_cfg, inv)
    assert [c.feature for c in rep.changed_features] == ["bulk_discount"]
    assert any(v.invariant_id == "I-002" for v in rep.new_violations)
    assert "new_signups" in rep.culprit_summary
    assert any(a.role == EditRole.CULPRIT for a in rep.attributions)
    _ = SetOverridePriority

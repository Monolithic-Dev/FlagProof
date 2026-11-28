"""Unit tests for Reachable-State Atlas & overlap depth (U6 / FR-32)."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import SetSegmentOverride
from flagproof.checks.atlas import atlas_delta_summary, build_atlas
from flagproof.config.loader import load_config
from flagproof.config.model import ServeState
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_demo_atlas_matches_prototype_numbers_and_fix_delta() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, cfg)

    rep = build_atlas(cfg, inv)
    assert rep.theoretical_combinations == 32
    assert rep.reachable_count == 16
    assert rep.depth_histogram == {0: 1, 1: 4, 2: 5, 3: 3, 4: 3}

    violating = [s for s in rep.states if s.violated_invariants]
    assert len(violating) == 1
    assert violating[0].violated_invariants == ["I-001"]
    assert violating[0].overlap_depth == 4
    assert violating[0].witness is not None

    # After fix C1 -> 15 reachable states, 0 violating, removed 1 added 0
    s1 = apply_actions(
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
    rep_after = build_atlas(s1, inv)
    assert rep_after.reachable_count == 15
    assert [s for s in rep_after.states if s.violated_invariants] == []

    delta = atlas_delta_summary(cfg, s1, inv)
    assert delta.removed_count == 1
    assert delta.added_count == 0
    assert delta.removed_violating_states == 1

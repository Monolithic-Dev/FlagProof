"""Unit tests for offline SVG proof badge renderer (U10)."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import SetSegmentOverride
from flagproof.bundle.badge import render_badge_svg
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.config.model import ServeState
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_badge_svg_states() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, cfg)

    svg_viol = render_badge_svg(verify(cfg, inv))
    assert "<svg" in svg_viol
    assert "1 violated | 14/14 rules" in svg_viol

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
    svg_ok = render_badge_svg(verify(s1, inv))
    assert "3/3 proved | 14/14 rules" in svg_ok

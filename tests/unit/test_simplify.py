"""Unit tests for provable no-op Simplify override janitor (U9 / FR-35)."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.apply_memory import apply_actions
from flagproof.checks.simplify import find_simplifications
from flagproof.config.loader import load_config
from flagproof.constants import Tier
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_simplify_finds_only_provably_shadowed_override(tmp_path: Path) -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, cfg)

    rep = find_simplifications(cfg, inv, plan_out_dir=tmp_path / "plans")
    assert rep.overrides_tested == 10
    assert len(rep.removable) == 1
    item = rep.removable[0]
    assert item.feature == "recs_v2"
    assert item.segment == "eu_legacy_retired"
    assert item.tier == Tier.T0
    assert item.plan_path is not None and Path(item.plan_path).is_file()
    _ = apply_actions

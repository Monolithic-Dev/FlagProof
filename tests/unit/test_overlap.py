"""Unit tests for segment overlap, disjointness, and subset relations (U5)."""

from __future__ import annotations

from pathlib import Path

from flagproof.checks.overlap import all_segment_relations
from flagproof.config.loader import load_config
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_demo_segment_subsets_and_disjoint_pairs() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, cfg)
    rels = all_segment_relations(cfg, declared_traits=inv.traits)
    assert len(rels) == 36  # 9 choose 2 pairs

    disjoint = {(r.segment_a, r.segment_b) for r in rels if r.relation == "disjoint"}
    assert len(disjoint) == 6
    expected_disjoint = {
        ("beta_pro", "free_tier"),
        ("beta_pro", "high_value"),
        ("eu_legacy_retired", "kr_beta"),
        ("eu_legacy_retired", "new_signups"),
        ("eu_users", "kr_beta"),
        ("free_tier", "high_value"),
    }
    assert disjoint == expected_disjoint

    subsets = set()
    for r in rels:
        if r.relation == "a_subset_b":
            subsets.add((r.segment_a, r.segment_b))
        elif r.relation == "b_subset_a":
            subsets.add((r.segment_b, r.segment_a))
    assert ("eu_legacy_retired", "eu_users") in subsets
    assert ("eu_legacy_retired", "mobile_modern") in subsets

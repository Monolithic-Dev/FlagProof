"""Unit tests for flagproof.checks.lint."""

from __future__ import annotations

from pathlib import Path

from flagproof.checks.lint import run_lint
from flagproof.config.loader import load_config

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"


def test_demo_one_shadowed_one_unreachable_zero_impossible() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    findings, cov, notes = run_lint(cfg)

    assert cov.rules_total == 14
    assert cov.rules_supported == 14
    assert notes == []

    shadowed = [f for f in findings if f.lint == "shadowed_override"]
    unreachable = [f for f in findings if f.lint == "unreachable_variant"]
    impossible = [f for f in findings if f.lint == "impossible_segment"]

    assert len(shadowed) == 1
    assert shadowed[0].feature == "recs_v2"
    assert shadowed[0].segment == "eu_legacy_retired"
    assert "mobile_modern" in shadowed[0].detail

    assert len(unreachable) == 1
    assert unreachable[0].feature == "checkout_cta"
    assert unreachable[0].variant == "urgency"

    assert impossible == []

"""Unit tests for HTML witness report renderer (flagproof.report.card)."""

from __future__ import annotations

import re
from pathlib import Path

from flagproof.checks.fixprove import generate_fixes
from flagproof.checks.lint import run_lint
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.engine.replay import explain_decided_by
from flagproof.invariants.parser import load_invariants
from flagproof.report.card import render_report

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_zero_findings_has_summary_no_card() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    clean_inv = inv_file.model_copy(update={"invariants": inv_file.invariants[1:]})
    doc = verify(cfg, clean_inv)
    html = render_report(doc)
    assert "0 violated" in html
    assert "2 proved" in html
    assert '<article class="card' not in html


def test_html_escapes_trait_values() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    doc = verify(cfg, inv_file)
    f1 = doc.findings[0]
    assert f1.witness is not None
    f1.witness.traits["region"] = '<script>alert("xss")</script>'
    html = render_report(doc)
    assert "<script>alert" not in html
    assert "&lt;script&gt;alert" in html


def test_no_external_urls_in_html() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    doc = verify(cfg, inv_file)
    lint_findings, _, _ = run_lint(cfg)
    fixes = {doc.findings[0].id: generate_fixes(cfg, inv_file, doc.findings[0])}
    decided = {doc.findings[0].id: explain_decided_by(cfg, doc.findings[0].witness)}  # type: ignore[arg-type]
    html = render_report(doc, lint=lint_findings, fixes=fixes, roster_note=True, decided_by=decided)
    assert not re.search(r"https?://", html)


def test_details_present_for_fixes() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    doc = verify(cfg, inv_file)
    fixes = {doc.findings[0].id: generate_fixes(cfg, inv_file, doc.findings[0])}
    html = render_report(doc, fixes=fixes)
    assert "<details>" in html
    assert "ACCEPTED" in html
    assert "REJECTED" in html


def test_roster_line_only_when_given() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    doc = verify(cfg, inv_file, roster=[{"region": "US", "plan": "free"}] * 5)
    html_no = render_report(doc, roster_note=False)
    html_yes = render_report(doc, roster_note=True)
    assert "Why a sample check misses it" not in html_no
    assert "Why a sample check misses it" in html_yes
    assert "0 of 5" in html_yes


def test_weighted_roster_share_is_reported() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    roster = [
        {"traits": {"region": "EU", "plan": "pro"}, "weight": 3},
        {"traits": {"region": "US", "plan": "free"}, "weight": 1},
    ]
    doc = verify(cfg, inv_file, roster=roster)
    finding = next(f for f in doc.findings if f.invariant_id == "I-001")
    assert finding.witness is not None
    assert finding.witness.roster_matches == (0, 2)
    assert finding.witness.roster_weighted_share == 0.0


def test_ai_label_present_when_explanation() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    doc = verify(cfg, inv_file)
    assert "AI-written explanation" not in render_report(doc)
    doc.findings[0].explanation = "EU legacy users qualify for B while tax is off."
    html = render_report(doc)
    assert "AI-written explanation (not verified)" in html
    assert "EU legacy users qualify for B" in html

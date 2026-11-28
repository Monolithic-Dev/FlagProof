"""Tests for flagproof.agents.explainer (template fallback, report label, unknown alias)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from flagproof.agents.explainer import explain_finding
from flagproof.agents.guard import build_summary
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.invariants.parser import load_invariants
from flagproof.report.card import render_report

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_template_sentence_without_llm(monkeypatch: object) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)  # type: ignore[attr-defined]
    monkeypatch.delenv("FLAGPROOF_LLM_REPLAY", raising=False)  # type: ignore[attr-defined]
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    finding = verify(cfg, inv_file).findings[0]

    txt = explain_finding(cfg, inv_file, finding, use_llm=True)
    assert "new_pricing" in txt
    assert "legacy_tax_rules" in txt
    assert "I-001 forbids" in txt


def test_llm_text_labelled_in_report(monkeypatch: object) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    doc = verify(cfg, inv_file)
    finding = doc.findings[0]
    _, amap = build_summary(cfg, inv_file, finding)

    class _Client:
        def __init__(self) -> None:
            self.messages = self

        def create(self, **kwargs: Any) -> Any:
            f_np = amap.alias("feature", "new_pricing")
            s_bp = amap.alias("segment", "beta_pro")
            return SimpleNamespace(
                content=[
                    SimpleNamespace(
                        type="tool_use",
                        name="submit",
                        input={"explanation": f"Segment {s_bp} enabled {f_np}."},
                    )
                ],
                usage=SimpleNamespace(input_tokens=5, output_tokens=5),
            )

    finding.explanation = explain_finding(
        cfg, inv_file, finding, use_llm=True, client_factory=lambda: _Client()
    )
    assert "beta_pro" in finding.explanation
    assert "new_pricing" in finding.explanation
    html = render_report(doc)
    assert "AI-written explanation (not verified)" in html
    assert "Segment beta_pro enabled new_pricing." in html


def test_unknown_alias_in_text_falls_back(monkeypatch: object) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    finding = verify(cfg, inv_file).findings[0]

    class _BadAliasClient:
        def __init__(self) -> None:
            self.messages = self

        def create(self, **kwargs: Any) -> Any:
            return SimpleNamespace(
                content=[
                    SimpleNamespace(
                        type="tool_use",
                        name="submit",
                        input={"explanation": "Segment segment_999 triggered this."},
                    )
                ],
                usage=SimpleNamespace(input_tokens=5, output_tokens=5),
            )

    txt = explain_finding(
        cfg, inv_file, finding, use_llm=True, client_factory=lambda: _BadAliasClient()
    )
    # Unknown alias fell back to verified template sentence
    assert "segment_999" not in txt
    assert "I-001 forbids" in txt

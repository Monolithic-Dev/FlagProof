"""Golden tests for terminal text outputs (verify, fix, lint)."""

from __future__ import annotations

from pathlib import Path

from flagproof.checks.fixprove import generate_fixes
from flagproof.checks.lint import run_lint
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.invariants.parser import load_invariants
from flagproof.report.text import render_fix_text, render_lint_text, render_text
from tests.e2e.golden import assert_golden

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_text_goldens() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    doc = verify(cfg, inv_file)

    assert_golden("verify.txt", render_text(doc, color=False, ascii_icons=True))

    fixes = generate_fixes(cfg, inv_file, doc.findings[0])
    assert_golden(
        "fix.txt",
        render_fix_text(fixes, [("fixes/P-0001.yaml", "C1")], ascii_icons=True),
    )

    lint_findings, cov, _ = run_lint(cfg)
    assert_golden("lint.txt", render_lint_text(lint_findings, cov, ascii_icons=True))

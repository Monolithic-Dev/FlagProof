"""Unit tests for terminal text fallback and NO_COLOR handling."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from flagproof.checks.verify import verify
from flagproof.cli import app
from flagproof.config.loader import load_config
from flagproof.invariants.parser import load_invariants
from flagproof.report.text import render_diff_text, render_fix_text, render_text

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_ascii_icons_fallback() -> None:
    from flagproof.actions.model import Change
    from flagproof.checks.diff import diff_change
    from flagproof.checks.fixprove import generate_fixes

    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    doc = verify(cfg, inv_file)
    txt = render_text(doc, ascii_icons=True)
    assert "[X] VIOLATED" in txt
    assert "[OK] PROVED" in txt

    fixes = generate_fixes(cfg, inv_file, doc.findings[0])
    ftxt = render_fix_text(fixes, [("fixes/P-0001.yaml", "C1")], ascii_icons=True)
    assert "[OK] ACCEPTED" in ftxt
    assert "[X] REJECTED" in ftxt

    dres = diff_change(cfg, inv_file, Change(environment="demo", actions=[]))
    dtxt = render_diff_text(dres, ascii_icons=True)
    assert "[OK]" in dtxt


def test_no_color_env(tmp_path: Path, monkeypatch: object) -> None:
    monkeypatch.setenv("NO_COLOR", "1")  # type: ignore[attr-defined]
    runner = CliRunner()
    res = runner.invoke(
        app,
        [
            "verify",
            "--document",
            str(DEMO_DOC),
            "--invariants",
            str(DEMO_INV),
            "--out",
            str(tmp_path / "out"),
        ],
    )
    assert res.exit_code == 1
    assert "\x1b[" not in res.output

"""Accessibility smoke check for out/report.html using Playwright if installed."""

from __future__ import annotations

from pathlib import Path

import pytest

from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.invariants.parser import load_invariants
from flagproof.report.card import render_report

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_report_accessibility_smoke(tmp_path: Path) -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("Playwright not installed; skipping headless-browser report a11y smoke test")
        return

    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    doc = verify(cfg, inv_file)
    report_path = tmp_path / "report.html"
    report_path.write_text(render_report(doc), encoding="utf-8")

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(report_path.as_uri())
        assert page.locator("h1").count() == 1
        assert page.locator("header, main, footer").count() >= 3
        for idx in range(page.locator("table").count()):
            assert page.locator("table").nth(idx).locator("th").count() >= 1
        assert errors == []
        browser.close()

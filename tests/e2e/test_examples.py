"""Tests for extra credibility examples: X3 Interlock, X4 UNKNOWN, X5 bug-class examples."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from flagproof.checks.lint import run_lint
from flagproof.cli import app
from flagproof.config.loader import load_config
from flagproof.constants import EXIT_UNKNOWN, EXIT_VIOLATED

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLES_DIR = REPO_ROOT / "examples"


def test_unsupported_operator_demo_returns_unknown() -> None:
    """X4: demo/unsupported-operator.json must downgrade affected invariant to UNKNOWN (exit 2)."""
    runner = CliRunner()
    res = runner.invoke(
        app,
        [
            "verify",
            "--document",
            str(REPO_ROOT / "demo" / "unsupported-operator.json"),
            "--invariants",
            str(REPO_ROOT / "flagproof.yaml"),
            "--no-llm",
        ],
    )
    assert res.exit_code == EXIT_UNKNOWN
    assert "UNKNOWN" in res.output
    assert "13 of 14" in res.output or "13/14" in res.output


def test_three_example_environments_detect_expected_bugs() -> None:
    """X5: Three small environments catch shadowed override, priority bug, and split overlap."""
    runner = CliRunner()

    # 1. Shadowed override: lint detects shadowed override AND verify detects violation
    ex1_doc = EXAMPLES_DIR / "01-shadowed-override" / "env.json"
    ex1_inv = EXAMPLES_DIR / "01-shadowed-override" / "flagproof.yaml"
    cfg1, _ = load_config(document=ex1_doc)
    lint1, _, _ = run_lint(cfg1)
    assert any(f.lint == "shadowed_override" for f in lint1)
    r1 = runner.invoke(
        app, ["verify", "--document", str(ex1_doc), "--invariants", str(ex1_inv), "--no-llm"]
    )
    assert r1.exit_code == EXIT_VIOLATED
    assert "VIOLATED" in r1.output

    # 2. Priority-order bug
    ex2_doc = EXAMPLES_DIR / "02-priority-order-bug" / "env.json"
    ex2_inv = EXAMPLES_DIR / "02-priority-order-bug" / "flagproof.yaml"
    r2 = runner.invoke(
        app, ["verify", "--document", str(ex2_doc), "--invariants", str(ex2_inv), "--no-llm"]
    )
    assert r2.exit_code == EXIT_VIOLATED
    assert "VIOLATED" in r2.output

    # 3. Percentage-split overlap
    ex3_doc = EXAMPLES_DIR / "03-percentage-split-overlap" / "env.json"
    ex3_inv = EXAMPLES_DIR / "03-percentage-split-overlap" / "flagproof.yaml"
    r3 = runner.invoke(
        app, ["verify", "--document", str(ex3_doc), "--invariants", str(ex3_inv), "--no-llm"]
    )
    assert r3.exit_code == EXIT_VIOLATED
    assert "VIOLATED" in r3.output


def test_demo_interlock_script_runs_cleanly() -> None:
    """X3: scripts/demo_interlock.py demonstrates deny, ask, and read pass without Claude Code."""
    import scripts.demo_interlock as di

    assert di.main() == 0

"""Golden tests for JSON findings, HTML report, diff JSON, and PR comment."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import SetConditionValue, load_change
from flagproof.checks.diff import diff_change
from flagproof.checks.fixprove import generate_fixes, prove_candidate
from flagproof.checks.lint import run_lint
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.constants import Verdict
from flagproof.engine.replay import explain_decided_by
from flagproof.invariants.parser import load_invariants
from flagproof.report.card import render_report
from flagproof.report.pr_comment import render_pr_comment
from tests.e2e.golden import assert_golden, normalise_findings_json

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"
AGENT_CHG = REPO_ROOT / "demo" / "agent_rollout_change.json"


def test_verify_findings_and_report_golden() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    doc = verify(cfg, inv_file, roster=[{"region": "US", "plan": "free"}] * 10)
    assert_golden(
        "verify.findings.json",
        normalise_findings_json(doc.model_dump_json(by_alias=True, indent=2)),
        normalise_ts=False,
    )

    f1 = doc.findings[0]
    fixes = {f1.id: generate_fixes(cfg, inv_file, f1)}
    decided = {f1.id: explain_decided_by(cfg, f1.witness)}  # type: ignore[arg-type]
    lint_findings, _, _ = run_lint(cfg)
    html = render_report(
        doc,
        lint=lint_findings,
        fixes=fixes,
        roster_note=True,
        decided_by=decided,
    )
    assert_golden("report.html", html)

    c1 = fixes[f1.id].accepted[0]
    plan_res = prove_candidate(cfg, inv_file, f1, c1.actions, candidate_id="P-0001")
    comment = render_pr_comment(doc, plan_results=[("P-0001", plan_res)])
    assert_golden("pr_comment.md", comment)


def test_diff_agent_golden() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    pre_rollout = apply_actions(
        cfg,
        [
            SetConditionValue(
                kind="set_condition_value",
                segment="beta_pro",
                operator="PERCENTAGE_SPLIT",
                value="-1",
            )
        ],
    )
    chg = load_change(AGENT_CHG)
    dres = diff_change(pre_rollout, inv_file, chg, alternatives=False)
    assert dres.verdict == Verdict.VIOLATED
    assert_golden(
        "diff_agent.json",
        normalise_findings_json(dres.model_dump_json(by_alias=True, indent=2)),
        normalise_ts=False,
    )

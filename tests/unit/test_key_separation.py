"""Security tests (S-01): read-only commands and MCP tools never read/leak ADMIN_KEY."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from flagproof.actions.model import Change
from flagproof.cli import app
from flagproof.mcp.tools import (
    flagproof_ask,
    flagproof_collide,
    flagproof_explain_user,
    flagproof_list_invariants,
    flagproof_preflight_experiment,
    flagproof_ramp_check,
    flagproof_suggest_fix,
    flagproof_verify_change,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"
AGENT_CHG = REPO_ROOT / "demo" / "agent_rollout_change.json"


def test_read_commands_never_touch_admin_key(tmp_path: Path, monkeypatch: object) -> None:
    canary = "ser.CANARY-ADMIN"
    monkeypatch.setenv("FLAGSMITH_ADMIN_KEY", canary)  # type: ignore[attr-defined]
    monkeypatch.setenv("FLAGPROOF_DOCUMENT", str(DEMO_DOC))  # type: ignore[attr-defined]
    monkeypatch.setenv("FLAGPROOF_INVARIANTS", str(DEMO_INV))  # type: ignore[attr-defined]

    runner = CliRunner()
    out_dir = tmp_path / "out"
    fixes_dir = tmp_path / "fixes"

    cli_calls = [
        [
            "verify",
            "--document",
            str(DEMO_DOC),
            "--invariants",
            str(DEMO_INV),
            "--out",
            str(out_dir),
        ],
        ["lint", "--document", str(DEMO_DOC), "--out", str(out_dir)],
        [
            "diff",
            "--change",
            str(AGENT_CHG),
            "--document",
            str(DEMO_DOC),
            "--invariants",
            str(DEMO_INV),
            "--out",
            str(out_dir),
        ],
        ["explain", "--document", str(DEMO_DOC), "--traits", '{"region":"EU","plan":"pro"}'],
        [
            "fix",
            "--finding",
            "F-0001",
            "--document",
            str(DEMO_DOC),
            "--invariants",
            str(DEMO_INV),
            "--fixes-dir",
            str(fixes_dir),
        ],
        ["report", "--findings", str(out_dir / "findings.json"), "--out", str(out_dir)],
    ]
    for args in cli_calls:
        res = runner.invoke(app, args)
        assert canary not in res.output

    plan_file = fixes_dir / "P-0001.yaml"
    if plan_file.is_file():
        res_p = runner.invoke(
            app,
            [
                "prove",
                "--plan",
                str(plan_file),
                "--document",
                str(DEMO_DOC),
                "--invariants",
                str(DEMO_INV),
            ],
        )
        assert canary not in res_p.output

    # Verify MCP tools and Interlock also never expose canary
    chg = json.loads(AGENT_CHG.read_text(encoding="utf-8"))
    for payload in (
        flagproof_list_invariants(include_status=True),
        flagproof_verify_change(Change.model_validate(chg).model_dump()),
        flagproof_explain_user({"region": "EU", "plan": "pro"}),
        flagproof_suggest_fix(finding_id="F-0001"),
        flagproof_ask(question="Can an EU free user ever get bulk_discount?"),
        flagproof_ramp_check(segment="beta_pro", from_pct=30.0, to_pct=100.0),
        flagproof_preflight_experiment(
            {"experiment": "e1", "feature": "checkout_cta", "arms": {"default": 50, "upgrade": 50}}
        ),
        flagproof_collide([chg, chg]),
    ):
        assert canary not in json.dumps(payload)

    from flagproof.interlock.hook import run_hook_stdin

    _, i_out, i_err = run_hook_stdin(
        json.dumps(
            {
                "tool_name": "mcp__flagsmith__set_condition_value",
                "tool_input": {
                    "segment": "beta_pro",
                    "operator": "PERCENTAGE_SPLIT",
                    "value": "50",
                },
            }
        ),
        document=DEMO_DOC,
        invariants_path=DEMO_INV,
        pending_path=tmp_path / "p.jsonl",
        audit_path=tmp_path / "a.jsonl",
    )
    assert canary not in i_out and canary not in i_err

    for fname in ("findings.json", "report.html", "lint.json", "diff.json"):
        fp = out_dir / fname
        if fp.is_file():
            assert canary not in fp.read_text(encoding="utf-8")

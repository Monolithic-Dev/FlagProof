"""Security test (S-08): server keys, admin keys, and real identifiers never leak."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from flagproof.apply.applier import apply_plan
from flagproof.checks.fixprove import generate_fixes, write_plan
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.invariants.parser import load_invariants
from flagproof.mcp.tools import (
    flagproof_explain_user,
    flagproof_list_invariants,
    flagproof_suggest_fix,
    flagproof_verify_change,
)
from flagproof.report.card import render_report
from flagproof.report.pr_comment import render_pr_comment
from flagproof.report.text import render_text
from flagproof.watch.state import WatchState
from flagproof.watch.watcher import AlertEvent, watch_step
from tests.e2e.mock_flagsmith import MockFlagsmithTransport

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"
AGENT_CHG = REPO_ROOT / "demo" / "agent_rollout_change.json"


def test_no_secret_or_real_identifier_leakage(tmp_path: Path, monkeypatch: object) -> None:
    srv_canary = "ser.CANARY-SERVER"
    adm_canary = "CANARY-ADMIN"
    id_canary = "canary-identifier@example.com"

    raw = json.loads(DEMO_DOC.read_text(encoding="utf-8"))
    raw["api_key"] = srv_canary
    raw["identity_overrides"] = [
        {
            "identifier": id_canary,
            "feature_state": {
                "feature": {"id": 1, "name": "new_pricing", "type": "MULTIVARIATE"},
                "enabled": True,
                "feature_state_value": "A",
            },
        }
    ]
    patched_doc = tmp_path / "env.json"
    patched_doc.write_text(json.dumps(raw), encoding="utf-8")

    monkeypatch.setenv("FLAGSMITH_SERVER_KEY", srv_canary)  # type: ignore[attr-defined]
    monkeypatch.setenv("FLAGSMITH_ADMIN_KEY", adm_canary)  # type: ignore[attr-defined]
    monkeypatch.setenv("FLAGPROOF_DOCUMENT", str(patched_doc))  # type: ignore[attr-defined]
    monkeypatch.setenv("FLAGPROOF_INVARIANTS", str(DEMO_INV))  # type: ignore[attr-defined]

    cfg, _ = load_config(document=patched_doc)
    inv_file = load_invariants(DEMO_INV, cfg)
    findings_doc = verify(cfg, inv_file)

    audit_path = tmp_path / ".flagproof" / "audit.jsonl"
    alerts: list[AlertEvent] = []
    watch_step(
        document_loader=lambda: load_config(document=patched_doc),
        invariants_path=DEMO_INV,
        state=WatchState(),
        state_path=tmp_path / "watch_state.json",
        alert=alerts.append,
        snapshots_dir=tmp_path / "snaps",
        audit_path=audit_path,
    )

    f1 = findings_doc.findings[0]
    cand = generate_fixes(cfg, inv_file, f1).accepted[0]
    fixes_dir = tmp_path / "fixes"
    plan_path = write_plan(cand, f1, out_dir=fixes_dir, environment="demo")

    mock = MockFlagsmithTransport(copy.deepcopy(raw))
    apply_plan(
        plan_path,
        invariants_path=DEMO_INV,
        api_url="https://mock.flagsmith",
        server_key=srv_canary,
        admin_key=adm_canary,
        env={"GITHUB_ACTIONS": "true", "GITHUB_REF": "refs/heads/main"},
        transport=mock,
        rollback_dir=tmp_path / ".flagproof",
        audit_path=audit_path,
        sleep_fn=lambda _: None,
        fixes_root=fixes_dir,
    )

    chg = json.loads(AGENT_CHG.read_text(encoding="utf-8"))
    surfaces = [
        render_text(findings_doc),
        render_pr_comment(findings_doc),
        render_report(findings_doc),
        findings_doc.model_dump_json(),
        audit_path.read_text(encoding="utf-8"),
        (tmp_path / "watch_state.json").read_text(encoding="utf-8"),
        "\n".join(a.message for a in alerts),
        json.dumps(flagproof_list_invariants(include_status=True)),
        json.dumps(flagproof_verify_change(chg)),
        json.dumps(flagproof_explain_user({"region": "EU", "plan": "pro"})),
        json.dumps(flagproof_suggest_fix(finding_id="F-0001")),
    ]

    for text in surfaces:
        assert srv_canary not in text
        assert adm_canary not in text
        assert id_canary not in text

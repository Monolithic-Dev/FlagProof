"""E2E test for stale fix plan rejected by applier before any write (E-40)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from flagproof.apply.applier import apply_plan
from flagproof.checks.fixprove import generate_fixes, write_plan
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.errors import VerificationError
from flagproof.invariants.parser import load_invariants
from tests.e2e.mock_flagsmith import MockFlagsmithTransport

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_stale_live_document_rejects_with_zero_writes(tmp_path: Path) -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    f1 = verify(cfg, inv_file).findings[0]
    c1 = generate_fixes(cfg, inv_file, f1).accepted[0]

    fixes_dir = tmp_path / "fixes"
    plan_path = write_plan(c1, f1, out_dir=fixes_dir, environment="demo")

    # Mutate live mock document so environment default of legacy_tax_rules is OFF
    # AND override differs so C1 alone no longer resolves all I-001 paths (US users violate too)
    live_raw = json.loads(DEMO_DOC.read_text(encoding="utf-8"))
    for fs in live_raw["feature_states"]:
        if fs["feature"]["name"] == "legacy_tax_rules":
            fs["enabled"] = False
    mock = MockFlagsmithTransport(live_raw)

    with pytest.raises(VerificationError) as exc_info:
        apply_plan(
            plan_path,
            invariants_path=DEMO_INV,
            api_url="https://mock.flagsmith",
            server_key="ser.demo",
            admin_key="adm.demo",
            env={"GITHUB_ACTIONS": "true", "GITHUB_REF": "refs/heads/main"},
            transport=mock,
            rollback_dir=tmp_path / ".flagproof",
            audit_path=tmp_path / ".flagproof" / "audit.jsonl",
            sleep_fn=lambda _: None,
            fixes_root=fixes_dir,
        )
    assert exc_info.value.exit_code == 1
    assert mock.write_calls == []

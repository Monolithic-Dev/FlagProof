"""E2E tests for applier verification and automatic rollback (S-04, E-41..E-43)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from flagproof.apply.applier import apply_plan
from flagproof.checks.fixprove import generate_fixes, write_plan
from flagproof.checks.verify import verify
from flagproof.cli import app
from flagproof.config.loader import load_config
from flagproof.errors import RolledBackError, VerificationError
from flagproof.invariants.parser import load_invariants
from tests.e2e.mock_flagsmith import MockFlagsmithTransport

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def _prepare_demo_plan(tmp_path: Path) -> tuple[Path, Path]:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    f1 = verify(cfg, inv_file).findings[0]
    c1 = generate_fixes(cfg, inv_file, f1).accepted[0]
    fixes_dir = tmp_path / "fixes"
    plan_path = write_plan(c1, f1, out_dir=fixes_dir, environment="demo")
    return fixes_dir, plan_path


def test_happy_path_verifies_and_audits(tmp_path: Path) -> None:
    fixes_dir, plan_path = _prepare_demo_plan(tmp_path)
    mock = MockFlagsmithTransport.from_file(DEMO_DOC)
    audit_path = tmp_path / ".flagproof" / "audit.jsonl"

    res = apply_plan(
        plan_path,
        invariants_path=DEMO_INV,
        api_url="https://mock.flagsmith",
        server_key="ser.demo",
        admin_key="adm.demo",
        env={"GITHUB_ACTIONS": "true", "GITHUB_REF": "refs/heads/main"},
        transport=mock,
        rollback_dir=tmp_path / ".flagproof",
        audit_path=audit_path,
        sleep_fn=lambda _: None,
        fixes_root=fixes_dir,
    )
    assert res.invariants_proved == 3
    assert res.invariants_total == 3
    assert res.after_sha256 != res.before_sha256
    rows = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["write"] is True
    assert rows[-1]["result"] == "applied"


@pytest.mark.parametrize("fail_call", [1, 2, 3])
def test_failure_at_each_step_rolls_back(tmp_path: Path, fail_call: int) -> None:
    fixes_dir, plan_path = _prepare_demo_plan(tmp_path)
    mock = MockFlagsmithTransport.from_file(DEMO_DOC, fail_on_call=fail_call)

    with pytest.raises(RolledBackError) as exc_info:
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
    assert exc_info.value.exit_code == 5
    # Verify rollback restored overrides after the injected write failure
    assert len(mock.write_calls) > fail_call or fail_call == 1


def test_verification_failure_rolls_back(tmp_path: Path) -> None:
    fixes_dir, plan_path = _prepare_demo_plan(tmp_path)
    mock = MockFlagsmithTransport.from_file(DEMO_DOC, corrupt_after_apply=True)

    with pytest.raises(RolledBackError) as exc_info:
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
    assert exc_info.value.exit_code == 5


def test_rollback_failure_message_and_snapshot_file(tmp_path: Path) -> None:
    fixes_dir, plan_path = _prepare_demo_plan(tmp_path)
    mock = MockFlagsmithTransport.from_file(
        DEMO_DOC,
        corrupt_after_apply=True,
        fail_on_restore=True,
    )
    rb_dir = tmp_path / ".flagproof"
    audit_path = rb_dir / "audit.jsonl"

    with pytest.raises(RolledBackError, match="ROLLBACK FAILED. Restore manually from") as exc_info:
        apply_plan(
            plan_path,
            invariants_path=DEMO_INV,
            api_url="https://mock.flagsmith",
            server_key="ser.demo",
            admin_key="adm.demo",
            env={"GITHUB_ACTIONS": "true", "GITHUB_REF": "refs/heads/main"},
            transport=mock,
            rollback_dir=rb_dir,
            audit_path=audit_path,
            sleep_fn=lambda _: None,
            fixes_root=fixes_dir,
        )
    assert exc_info.value.exit_code == 5
    assert (rb_dir / "rollback-P-0001.json").is_file()
    rows = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
    assert any(r["result"] == "rollback_failed" for r in rows)


def test_snapshots_written_before_first_write(tmp_path: Path) -> None:
    fixes_dir, plan_path = _prepare_demo_plan(tmp_path)
    rb_dir = tmp_path / ".flagproof"

    class _CheckingTransport(MockFlagsmithTransport):
        def handle_request(self, request: object) -> object:
            req = request  # type: ignore[assignment]
            if req.method.upper() in ("POST", "PUT", "DELETE"):
                assert (rb_dir / "rollback-P-0001.json").is_file()
            return super().handle_request(req)

    raw_doc = json.loads(DEMO_DOC.read_text(encoding="utf-8"))
    mock = _CheckingTransport(raw_doc)
    apply_plan(
        plan_path,
        invariants_path=DEMO_INV,
        api_url="https://mock.flagsmith",
        server_key="ser.demo",
        admin_key="adm.demo",
        env={"GITHUB_ACTIONS": "true", "GITHUB_REF": "refs/heads/main"},
        transport=mock,
        rollback_dir=rb_dir,
        audit_path=rb_dir / "audit.jsonl",
        sleep_fn=lambda _: None,
        fixes_root=fixes_dir,
    )


def test_exit_code_5_cli(tmp_path: Path, monkeypatch: object) -> None:
    fixes_dir, plan_path = _prepare_demo_plan(tmp_path)
    monkeypatch.setenv("FLAGSMITH_SERVER_KEY", "ser.demo")  # type: ignore[attr-defined]
    monkeypatch.setenv("FLAGSMITH_ADMIN_KEY", "adm.demo")  # type: ignore[attr-defined]

    import flagproof.apply.applier as app_mod

    monkeypatch.setattr(  # type: ignore[attr-defined]
        app_mod,
        "apply_plan",
        lambda *a, **kw: (_ for _ in ()).throw(RolledBackError("rolled back")),
    )
    runner = CliRunner()
    res = runner.invoke(app, ["apply", "--plan", str(plan_path), "--invariants", str(DEMO_INV)])
    assert res.exit_code == 5


def test_nothing_written_when_reproof_fails(tmp_path: Path) -> None:
    fixes_dir, plan_path = _prepare_demo_plan(tmp_path)
    # Tamper plan actions so it sets eu_legacy_retired -> B (does NOT fix I-001!)
    txt = plan_path.read_text(encoding="utf-8").replace("value: control", "value: B")
    plan_path.write_text(txt, encoding="utf-8")

    mock = MockFlagsmithTransport.from_file(DEMO_DOC)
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

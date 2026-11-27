"""Unit tests for flagproof.engine.replay.confirm_violation."""

from __future__ import annotations

import json
from pathlib import Path

from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.config.model import ServeState, Witness
from flagproof.constants import Verdict
from flagproof.engine.replay import confirm_violation
from flagproof.invariants.parser import load_invariants
from flagproof.invariants.schema import FeatureAtom, Invariant
from flagproof.solver.encode import encode_config
from flagproof.solver.queries import check_invariant
from flagproof.solver.witness import build_witness

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_confirm_true_for_demo_witness() -> None:
    config = load_config(document=DEMO_DOC)[0]
    inv_file = load_invariants(DEMO_INV, config)
    enc = encode_config(config)
    inv = inv_file.invariants[0]
    res = check_invariant(enc, inv)
    assert res.model is not None
    witness = build_witness(enc, res.model, ["new_pricing", "legacy_tax_rules"])

    confirm = confirm_violation(config, inv, witness)
    assert confirm.confirmed is True
    assert confirm.served["new_pricing"] == ServeState(enabled=True, value="B")
    assert confirm.served["legacy_tax_rules"].enabled is False


def test_mismatch_written_to_parity_bugs(tmp_path: Path) -> None:
    config = load_config(document=DEMO_DOC)[0]
    # Ask for a violation that does NOT hold for this witness in the real engine
    inv = Invariant(
        id="I-099",
        description="mismatch test",
        severity="high",
        never=FeatureAtom(feature="legacy_tax_rules", enabled=True),
    )
    # Give a witness that puts user in eu_legacy_retired -> legacy_tax_rules is disabled!
    fake_witness = Witness(
        traits={"region": "EU", "plan": "pro", "signup_year": 2021, "app_build": 430},
        identifier="fp-witness-000001",
    )
    bugs_path = tmp_path / "parity_bugs.jsonl"
    confirm = confirm_violation(
        config,
        inv,
        fake_witness,
        solver_served={"legacy_tax_rules": ServeState(enabled=True)},
        parity_bugs_path=bugs_path,
    )
    assert confirm.confirmed is False
    assert bugs_path.is_file()
    records = [json.loads(line) for line in bugs_path.read_text(encoding="utf-8").splitlines()]
    assert len(records) == 1
    assert records[0]["invariant_id"] == "I-099"
    assert records[0]["witness"]["identifier"] == "fp-witness-000001"


def test_mismatch_not_counted_as_violation(tmp_path: Path, monkeypatch: object) -> None:
    config = load_config(document=DEMO_DOC)[0]
    inv_file = load_invariants(DEMO_INV, config)

    # Monkeypatch confirm_violation in flagproof.checks.verify to simulate E-23 unconfirmed mismatch
    import flagproof.checks.verify as vmod

    fake_res = type("FakeConfirm", (), {"confirmed": False, "served": {}})()
    monkeypatch.setattr(vmod, "confirm_violation", lambda *a, **kw: fake_res)  # type: ignore[attr-defined]

    doc = vmod.verify(
        config,
        inv_file,
        parity_bugs_path=tmp_path / "parity_bugs.jsonl",
    )
    assert doc.summary.violated == 0
    assert doc.findings[0].verdict == Verdict.UNKNOWN
    assert doc.findings[0].reason == "model_mismatch"
    assert verify is vmod.verify

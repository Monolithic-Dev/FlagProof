"""Unit tests for canonical proof receipts and storage (U2 / FR-28)."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.model import Change, SetConditionValue
from flagproof.checks.diff import diff_change
from flagproof.config.loader import load_config
from flagproof.errors import UsageError
from flagproof.invariants.parser import load_invariants
from flagproof.receipt import load_receipt, save_receipt, verify_receipt_id

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_receipt_hash_stability_and_load_roundtrip(tmp_path: Path) -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, cfg)
    chg = Change(
        environment="demo",
        actions=[
            SetConditionValue(
                kind="set_condition_value",
                segment="beta_pro",
                operator="PERCENTAGE_SPLIT",
                value="50",
            )
        ],
    )
    diff_res = diff_change(cfg, inv, chg)
    assert diff_res.receipt is not None
    rec = diff_res.receipt
    assert verify_receipt_id(rec)
    assert rec.receipt_id == diff_res.receipt_id

    saved = save_receipt(rec, receipts_dir=tmp_path / "receipts")
    assert saved.is_file()
    loaded = load_receipt(rec.receipt_id[:14], receipts_dir=tmp_path / "receipts")
    assert loaded == rec

    # Mutating a field breaks canonical ID check (tamper detection)
    tampered = rec.model_copy(update={"base_config_sha256": "sha256:other"})
    assert not verify_receipt_id(tampered)

    import pytest

    with pytest.raises(UsageError):
        load_receipt("sha256:doesnotexist", receipts_dir=tmp_path / "receipts")

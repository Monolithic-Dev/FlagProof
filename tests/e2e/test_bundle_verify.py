"""E2E tests for proof bundle write, offline verify, and tamper detection (U10 / FR-36)."""

from __future__ import annotations

from pathlib import Path

import pytest

from flagproof.bundle.writer import verify_bundle, write_bundle
from flagproof.config.loader import load_config
from flagproof.errors import VerificationError
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_bundle_write_verify_and_detects_tampering(tmp_path: Path) -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, cfg)

    out_dir = tmp_path / "bundle"
    att, _, rows = write_bundle(cfg, inv, out_dir=out_dir, invariants_path=DEMO_INV)
    assert len(rows) == 3
    assert (out_dir / "attestation.json").is_file()
    assert (out_dir / "recheck.json").is_file()
    assert (out_dir / "flagproof.sarif").is_file()
    assert (out_dir / "badge.svg").is_file()
    assert att.signed is False

    res = verify_bundle(out_dir)
    assert res["queries_verified"] == 3

    # Tamper a query SMT2 file -> verify_bundle raises VerificationError
    smt_file = out_dir / "queries" / "I-001.smt2"
    smt_file.write_text(smt_file.read_text(encoding="utf-8") + "; tampered\n", encoding="utf-8")
    with pytest.raises(VerificationError):
        verify_bundle(out_dir)

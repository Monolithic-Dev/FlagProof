"""Unit tests for SARIF 2.1.0 output and stable fingerprints (U10)."""

from __future__ import annotations

from pathlib import Path

from flagproof.bundle.sarif import build_sarif
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_sarif_fields_and_stable_fingerprints() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, cfg)
    doc = verify(cfg, inv)

    s1 = build_sarif(doc, invariants_path=DEMO_INV, receipt_id="sha256:test")
    s2 = build_sarif(doc, invariants_path=DEMO_INV, receipt_id="sha256:test")

    assert s1["version"] == "2.1.0"
    results = s1["runs"][0]["results"]
    assert len(results) == 1
    r0 = results[0]
    assert r0["ruleId"] == "I-001"
    assert r0["level"] == "error"
    assert r0["locations"][0]["physicalLocation"]["region"]["startLine"] > 1
    assert (
        r0["partialFingerprints"]["flagproof/v1"]
        == s2["runs"][0]["results"][0]["partialFingerprints"]["flagproof/v1"]
    )

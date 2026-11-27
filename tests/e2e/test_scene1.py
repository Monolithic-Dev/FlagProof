"""Gate G2 end-to-end test: Scene 1 verification over demo environment document."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from flagproof.checks.verify import FindingsDoc
from flagproof.constants import EXIT_VIOLATED, FindingStatus, Verdict

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"
DEMO_ROSTER = REPO_ROOT / "demo" / "roster.json"


def test_scene1_demo_verify_gate_g2(tmp_path: Path) -> None:
    out_dir = tmp_path / "out"
    cmd = [
        sys.executable,
        "-m",
        "flagproof",
        "verify",
        "--document",
        str(DEMO_DOC),
        "--invariants",
        str(DEMO_INV),
        "--out",
        str(out_dir),
        "--roster",
        str(DEMO_ROSTER),
        "--no-color",
    ]
    start = time.perf_counter()
    proc = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, check=False)
    elapsed = time.perf_counter() - start

    assert proc.returncode == EXIT_VIOLATED, proc.stderr
    assert elapsed < 5.0

    findings_path = out_dir / "findings.json"
    assert findings_path.is_file()
    doc = FindingsDoc.model_validate_json(findings_path.read_text(encoding="utf-8"))

    assert doc.environment == "demo"
    assert doc.coverage.rules_total == 14
    assert doc.coverage.rules_supported == 14
    assert doc.coverage.unsupported == []
    assert doc.summary.violated == 1
    assert doc.summary.proved == 2
    assert doc.summary.unknown == 0

    by_id = {f.invariant_id: f for f in doc.findings}
    f1 = by_id["I-001"]
    assert f1.verdict == Verdict.VIOLATED
    assert f1.status == FindingStatus.CONFIRMED
    assert f1.witness is not None
    assert f1.witness.identifier is not None
    assert f1.witness.identifier.startswith("fp-witness-")
    assert f1.witness.traits["region"] == "EU"
    assert f1.witness.traits["plan"] == "pro"
    assert f1.witness.traits["signup_year"] == 2021
    assert isinstance(f1.witness.traits["app_build"], int)
    assert f1.witness.traits["app_build"] >= 400
    assert f1.witness.roster_matches == (0, 2000)

    assert by_id["I-002"].verdict == Verdict.PROVED
    assert by_id["I-003"].verdict == Verdict.PROVED

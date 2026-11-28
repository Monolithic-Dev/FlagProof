"""E2E test for NFR-04: unsupported rules downgrade PROVED claims to UNKNOWN (exit 2)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from typer.testing import CliRunner

from flagproof.cli import app

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"


def test_unsupported_operator_downgrades_proved_to_unknown(tmp_path: Path) -> None:
    raw = copy.deepcopy(json.loads(DEMO_DOC.read_text(encoding="utf-8")))
    # Inject a REGEX condition onto the segment overriding checkout_cta
    target_seg = next(
        seg
        for seg in raw["project"]["segments"]
        if any(fs["feature"]["name"] == "checkout_cta" for fs in seg.get("feature_states") or [])
    )
    target_seg["rules"][0]["conditions"].append(
        {"property_": "email", "operator": "REGEX", "value": ".*@example\\.com$"}
    )
    doc_path = tmp_path / "doc-with-regex.json"
    doc_path.write_text(json.dumps(raw), encoding="utf-8")

    # Without REGEX this invariant (checkout_cta != urgency) is PROVED; with REGEX -> UNKNOWN
    inv_path = tmp_path / "flagproof.yaml"
    inv_path.write_text(
        "\n".join(
            [
                "version: 1",
                "environment: demo",
                "invariants:",
                "  - id: I-003",
                "    description: checkout_cta must never serve urgency",
                "    severity: high",
                "    never:",
                "      feature: checkout_cta",
                "      serves: urgency",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    out_dir = tmp_path / "out"
    res = CliRunner().invoke(
        app,
        [
            "verify",
            "--document",
            str(doc_path),
            "--invariants",
            str(inv_path),
            "--out",
            str(out_dir),
            "--no-llm",
        ],
    )
    assert res.exit_code == 2
    payload = json.loads((out_dir / "findings.json").read_text(encoding="utf-8"))
    f0 = payload["findings"][0]
    assert f0["verdict"] == "UNKNOWN"
    assert f0["reason"] == "unsupported_rule"
    cov = payload["coverage"]
    assert cov["rules_supported"] < cov["rules_total"]
    assert len(cov["unsupported"]) >= 1
    assert any("REGEX" in item["reason"] for item in cov["unsupported"])

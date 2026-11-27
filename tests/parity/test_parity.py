"""Parity tests comparing Z3 encoder against Flagsmith engine-test-data."""

from __future__ import annotations

import json
from pathlib import Path

from flagproof.engine.parity import DEFAULT_ENGINE_TEST_DATA, run_parity


def test_all_supported_cases_agree() -> None:
    report = run_parity(DEFAULT_ENGINE_TEST_DATA)
    assert report.disagree == []
    assert report.agree == 102


def test_totals_add_up() -> None:
    report = run_parity(DEFAULT_ENGINE_TEST_DATA)
    assert (
        report.agree + len(report.disagree) + len(report.skipped_unsupported) == report.total_cases
    )
    assert report.total_cases == 102


def test_unsupported_cases_listed_with_reason(tmp_path: Path) -> None:
    cases_dir = tmp_path / "test_cases"
    cases_dir.mkdir(parents=True)

    base_case = {
        "context": {
            "environment": {"key": "envkey", "name": "test"},
            "identity": {"identifier": "u1", "key": "envkey_u1", "traits": {"email": "a@b.com"}},
            "features": {"f": {"key": "1", "name": "f", "enabled": False, "value": None}},
            "segments": {
                "1": {
                    "key": "1",
                    "name": "regex_seg",
                    "overrides": [{"name": "f", "key": "1", "enabled": True, "value": None}],
                    "rules": [
                        {
                            "type": "ALL",
                            "conditions": [
                                {"operator": "REGEX", "property": "email", "value": "^a"}
                            ],
                            "rules": [],
                        }
                    ],
                }
            },
        }
    }
    (cases_dir / "regex_case.json").write_text(json.dumps(base_case), encoding="utf-8")

    # Add a supported case alongside it
    sup_case = json.loads(json.dumps(base_case))
    sup_case["context"]["segments"]["1"]["rules"][0]["conditions"][0] = {
        "operator": "EQUAL",
        "property": "email",
        "value": "a@b.com",
    }
    (cases_dir / "equal_case.json").write_text(json.dumps(sup_case), encoding="utf-8")

    report = run_parity(tmp_path)
    assert report.total_cases == 2
    assert report.agree == 1
    assert report.disagree == []
    assert len(report.skipped_unsupported) == 1
    case_name, reasons = report.skipped_unsupported[0]
    assert case_name == "regex_case.json"
    assert any("REGEX" in r for r in reasons)

"""E2E tests for offline flagproof ask CLI answers across demo questions (U5)."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from flagproof.cli import app

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_ask_cli_demo_questions_offline() -> None:
    runner = CliRunner()
    questions = [
        ("Can an EU free user ever get bulk_discount?", "PROVED"),
        ("Which segments contain other segments?", "PROVED"),
        ("Which segments can never overlap?", "PROVED"),
        ("Why doesn't a US free user on build 399 get recs_v2?", "PROVED"),
        ("Who gets new_pricing B?", "PROVED"),
        ("What is dead config?", "PROVED"),
    ]
    for q_text, want_verdict in questions:
        res = runner.invoke(
            app,
            [
                "ask",
                q_text,
                "--document",
                str(DEMO_DOC),
                "--invariants",
                str(DEMO_INV),
                "--no-llm",
                "--format",
                "json",
            ],
        )
        assert res.exit_code == 0, res.output
        payload = json.loads(res.output)
        assert payload["verdict"] == want_verdict
        assert payload["coverage"]["rules_supported"] == 14

    # Out-of-scope question refuses cleanly with exit 3
    res_bad = runner.invoke(
        app,
        [
            "ask",
            "What is the weather in Tokyo?",
            "--document",
            str(DEMO_DOC),
            "--invariants",
            str(DEMO_INV),
            "--no-llm",
        ],
    )
    assert res_bad.exit_code == 3

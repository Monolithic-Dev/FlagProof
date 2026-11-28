"""Unit tests for CLI input/usage errors mapped to exit code 3."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from flagproof.cli import app

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"

runner = CliRunner()


def test_unwritable_out_exit_3(tmp_path: Path) -> None:
    blocker = tmp_path / "file_not_dir"
    blocker.write_text("x", encoding="utf-8")
    for sub in (
        [
            "verify",
            "--document",
            str(DEMO_DOC),
            "--invariants",
            str(DEMO_INV),
            "--out",
            str(blocker),
        ],
        ["lint", "--document", str(DEMO_DOC), "--out", str(blocker)],
    ):
        res = runner.invoke(app, sub)
        assert res.exit_code == 3


def test_bad_traits_json_exit_3() -> None:
    res = runner.invoke(
        app,
        ["explain", "--document", str(DEMO_DOC), "--traits", "{not-json"],
    )
    assert res.exit_code == 3

    res2 = runner.invoke(
        app,
        ["explain", "--document", str(DEMO_DOC), "--traits", "[1, 2, 3]"],
    )
    assert res2.exit_code == 3


def test_unknown_finding_exit_3(tmp_path: Path) -> None:
    res = runner.invoke(
        app,
        [
            "fix",
            "--finding",
            "F-9999",
            "--document",
            str(DEMO_DOC),
            "--invariants",
            str(DEMO_INV),
            "--fixes-dir",
            str(tmp_path),
        ],
    )
    assert res.exit_code == 3

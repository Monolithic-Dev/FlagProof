"""End-to-end CLI exit code tests for flagproof verify (codes 0, 1, 2, 3, 4)."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from flagproof.cli import app
from flagproof.errors import FetchError

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"

runner = CliRunner()


def test_verify_exit_codes(tmp_path: Path, monkeypatch: object) -> None:
    # Exit 0: clean invariants (only I-002 and I-003)
    clean_inv = tmp_path / "clean.yaml"
    clean_inv.write_text(
        """version: 1
environment: demo
traits:
  region: { type: string }
  plan: { type: string }
  signup_year: { type: int }
  app_build: { type: int }
invariants:
  - id: I-002
    description: Free users never get tier B pricing.
    severity: high
    never:
      all:
        - { feature: new_pricing, serves: B }
        - { user: { plan: { equals: "free" } } }
""",
        encoding="utf-8",
    )
    res0 = runner.invoke(
        app,
        [
            "verify",
            "--document",
            str(DEMO_DOC),
            "--invariants",
            str(clean_inv),
            "--out",
            str(tmp_path / "out0"),
            "--no-color",
        ],
    )
    assert res0.exit_code == 0, res0.output

    # Exit 1: violated (demo I-001)
    res1 = runner.invoke(
        app,
        [
            "verify",
            "--document",
            str(DEMO_DOC),
            "--invariants",
            str(DEMO_INV),
            "--out",
            str(tmp_path / "out1"),
            "--no-color",
        ],
    )
    assert res1.exit_code == 1, res1.output

    # Exit 2: UNKNOWN caused by unsupported REGEX rule in dependency cone
    doc_data = json.loads(DEMO_DOC.read_text(encoding="utf-8"))
    # Attach a REGEX condition to segment(s) overriding new_pricing so cone is unsupported
    for seg in doc_data["project"]["segments"]:
        if any(
            fs.get("feature", {}).get("name") == "new_pricing"
            for fs in seg.get("feature_states", [])
        ):
            seg["rules"][0]["conditions"].append(
                {"property_": "email", "operator": "REGEX", "value": ".*@example\\.com"}
            )
    regex_doc = tmp_path / "regex_doc.json"
    regex_doc.write_text(json.dumps(doc_data), encoding="utf-8")
    regex_inv = tmp_path / "regex_inv.yaml"
    regex_inv.write_text(
        """version: 1
environment: demo
traits:
  plan: { type: string }
invariants:
  - id: I-002
    description: Free tier cannot get pricing B
    severity: high
    never:
      all:
        - { feature: new_pricing, serves: B }
        - { user: { plan: { equals: "free" } } }
""",
        encoding="utf-8",
    )
    res2 = runner.invoke(
        app,
        [
            "verify",
            "--document",
            str(regex_doc),
            "--invariants",
            str(regex_inv),
            "--out",
            str(tmp_path / "out2"),
            "--no-color",
        ],
    )
    assert res2.exit_code == 2, res2.output

    # Exit 3a: bad YAML syntax / schema error
    bad_inv = tmp_path / "bad.yaml"
    bad_inv.write_text("version: 1\nenvironment: [unclosed", encoding="utf-8")
    res3a = runner.invoke(
        app,
        ["verify", "--document", str(DEMO_DOC), "--invariants", str(bad_inv)],
    )
    assert res3a.exit_code == 3

    # Exit 3b: missing server key when --document not provided
    monkeypatch.delenv("FLAGSMITH_SERVER_KEY", raising=False)  # type: ignore[attr-defined]
    res3b = runner.invoke(app, ["verify", "--invariants", str(clean_inv)])
    assert res3b.exit_code == 3

    # Exit 3c: client key instead of server key
    monkeypatch.setenv("FLAGSMITH_SERVER_KEY", "cli.not_allowed")  # type: ignore[attr-defined]
    res3c = runner.invoke(app, ["verify", "--invariants", str(clean_inv)])
    assert res3c.exit_code == 3

    # Exit 3d: unwritable --out path (file instead of directory)
    blocking_file = tmp_path / "not_a_dir"
    blocking_file.write_text("x", encoding="utf-8")
    res3d = runner.invoke(
        app,
        [
            "verify",
            "--document",
            str(DEMO_DOC),
            "--invariants",
            str(clean_inv),
            "--out",
            str(blocking_file),
        ],
    )
    assert res3d.exit_code == 3

    # Exit 4: FetchError when Flagsmith API unreachable / fails
    import flagproof.cli as cli_mod

    monkeypatch.setattr(  # type: ignore[attr-defined]
        cli_mod,
        "load_config",
        lambda **kwargs: (_ for _ in ()).throw(FetchError("Flagsmith API returned HTTP 500")),
    )
    res4 = runner.invoke(app, ["verify", "--invariants", str(clean_inv)])
    assert res4.exit_code == 4

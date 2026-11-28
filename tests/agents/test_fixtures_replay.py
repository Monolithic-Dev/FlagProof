"""Schema-adherence & replay tests over tests/agents/fixtures/*.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from flagproof.agents.fixer import FixerOutput, fix
from flagproof.agents.guard import AliasMap, build_summary
from flagproof.agents.llm import LLMInvalidOutput, call_structured, compute_request_hash
from flagproof.agents.policy_writer import PolicyWriterOutput, propose
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _load_pw_prompt() -> str:
    return (
        REPO_ROOT / "src" / "flagproof" / "agents" / "prompts" / "policy_writer.system.md"
    ).read_text(encoding="utf-8")


def _load_fixer_prompt() -> str:
    return (REPO_ROOT / "src" / "flagproof" / "agents" / "prompts" / "fixer.system.md").read_text(
        encoding="utf-8"
    )


def test_replay_valid_fixtures(tmp_path: Path, monkeypatch: object) -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)

    # Record-and-replay roundtrip for Policy Writer
    pw_summary, _ = build_summary(cfg, inv_file, rule_text="Never serve B to free users")
    pw_hash = compute_request_hash(_load_pw_prompt(), pw_summary, "PolicyWriterOutput", "submit")
    pw_fixture = FIXTURES_DIR / f"pw_valid_{pw_hash}.json"
    assert pw_fixture.is_file()

    monkeypatch.setenv("FLAGPROOF_LLM_REPLAY", str(FIXTURES_DIR))  # type: ignore[attr-defined]
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)  # type: ignore[attr-defined]

    prop = propose(
        "Never serve B to free users",
        cfg,
        inv_file,
        proposals_dir=tmp_path / "proposals",
    )
    assert prop.status == "ok"
    assert prop.draft_path is not None

    # Replay Fixer fixture
    finding = verify(cfg, inv_file).findings[0]
    res = fix(cfg, inv_file, finding, max_rounds=1, use_llm=True)
    assert len(res.accepted) >= 1


@pytest.mark.parametrize(
    "fixture_name",
    [
        "pw_invalid_missing_field.json",
        "pw_invalid_extra_field.json",
        "pw_invalid_wrong_enum.json",
        "fixer_invalid_set_condition_value.json",
    ],
)
def test_invalid_fixtures_fail_validation(
    fixture_name: str,
    tmp_path: Path,
    monkeypatch: object,
) -> None:
    fp = FIXTURES_DIR / fixture_name
    payload: dict[str, Any] = json.loads(fp.read_text(encoding="utf-8"))
    target_dir = tmp_path / "replay"
    target_dir.mkdir()
    req_hash = compute_request_hash("sys", {"x": 1}, payload["schema"], "submit")
    # Put matching request_hash in temp replay dir
    (target_dir / f"{req_hash}.json").write_text(
        json.dumps({"request_hash": req_hash, "response": payload["response"]}),
        encoding="utf-8",
    )
    monkeypatch.setenv("FLAGPROOF_LLM_REPLAY", str(target_dir))  # type: ignore[attr-defined]
    schema = PolicyWriterOutput if payload["schema"] == "PolicyWriterOutput" else FixerOutput
    with pytest.raises(LLMInvalidOutput):
        call_structured("sys", {"x": 1}, schema)
    _ = AliasMap

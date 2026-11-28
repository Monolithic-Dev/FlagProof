"""Tests for flagproof.agents.fixer (templates fallback, re-proof, feedback loop, schema)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from flagproof.agents.fixer import fix
from flagproof.agents.guard import build_summary
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.constants import CandidateStatus
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_templates_only_without_key(monkeypatch: object) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)  # type: ignore[attr-defined]
    monkeypatch.delenv("FLAGPROOF_LLM_REPLAY", raising=False)  # type: ignore[attr-defined]
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    finding = verify(cfg, inv_file).findings[0]

    res = fix(cfg, inv_file, finding, use_llm=True)
    assert len(res.accepted) == 1
    assert res.rejected


def test_llm_candidate_proved_before_shown(monkeypatch: object) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    finding = verify(cfg, inv_file).findings[0]
    _, amap = build_summary(cfg, inv_file, finding)

    # LLM proposes overriding legacy_tax_rules -> enabled=True for beta_pro (safe + keeps preserved)
    payload = {
        "candidates": [
            {
                "actions": [
                    {
                        "kind": "set_segment_override",
                        "feature": amap.alias("feature", "legacy_tax_rules"),
                        "segment": amap.alias("segment", "beta_pro"),
                        "serve": {"enabled": True, "value": None},
                        "priority": "top",
                    }
                ],
                "rationale": "Keep legacy tax rules enabled for beta_pro cohort.",
            }
        ]
    }

    class _Client:
        def __init__(self) -> None:
            self.messages = self

        def create(self, **kwargs: Any) -> Any:
            return SimpleNamespace(
                content=[SimpleNamespace(type="tool_use", name="submit", input=payload)],
                usage=SimpleNamespace(input_tokens=10, output_tokens=10),
            )

    res = fix(cfg, inv_file, finding, max_rounds=1, use_llm=True, client_factory=lambda: _Client())
    assert len(res.accepted) >= 2
    ai_cands = [c for c in res.accepted if (c.rationale or "").startswith("AI-written:")]
    assert ai_cands
    assert ai_cands[0].proof is not None


def test_llm_candidate_rejected_by_k002_listed(monkeypatch: object) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    finding = verify(cfg, inv_file).findings[0]
    _, amap = build_summary(cfg, inv_file, finding)

    # LLM proposes removing beta_pro override from new_pricing -> breaks K-001/K-002!
    payload = {
        "candidates": [
            {
                "actions": [
                    {
                        "kind": "remove_segment_override",
                        "feature": amap.alias("feature", "new_pricing"),
                        "segment": amap.alias("segment", "beta_pro"),
                    }
                ],
                "rationale": "Remove rollout override.",
            }
        ]
    }

    class _Client:
        def __init__(self) -> None:
            self.messages = self

        def create(self, **kwargs: Any) -> Any:
            return SimpleNamespace(
                content=[SimpleNamespace(type="tool_use", name="submit", input=payload)],
                usage=SimpleNamespace(input_tokens=10, output_tokens=10),
            )

    res = fix(cfg, inv_file, finding, max_rounds=1, use_llm=True, client_factory=lambda: _Client())
    assert any(
        r.status == CandidateStatus.REJECTED
        and (r.rationale or "").startswith("AI-written:")
        and r.rejected_by is not None
        for r in res.rejected
    )


def test_invalid_json_falls_back(monkeypatch: object) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    finding = verify(cfg, inv_file).findings[0]

    class _BrokenClient:
        def __init__(self) -> None:
            self.messages = self

        def create(self, **kwargs: Any) -> Any:
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text="Here is some prose instead of JSON.")],
                usage=SimpleNamespace(input_tokens=5, output_tokens=5),
            )

    res = fix(cfg, inv_file, finding, use_llm=True, client_factory=lambda: _BrokenClient())
    assert len(res.accepted) == 1  # Template C1 still returned cleanly


def test_unknown_alias_candidate_dropped(monkeypatch: object) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    finding = verify(cfg, inv_file).findings[0]

    payload = {
        "candidates": [
            {
                "actions": [
                    {
                        "kind": "remove_segment_override",
                        "feature": "feature_999",
                        "segment": "segment_1",
                    }
                ],
                "rationale": "bogus",
            }
        ]
    }

    class _Client:
        def __init__(self) -> None:
            self.messages = self

        def create(self, **kwargs: Any) -> Any:
            return SimpleNamespace(
                content=[SimpleNamespace(type="tool_use", name="submit", input=payload)],
                usage=SimpleNamespace(input_tokens=5, output_tokens=5),
            )

    res = fix(cfg, inv_file, finding, max_rounds=1, use_llm=True, client_factory=lambda: _Client())
    assert not any("bogus" in (c.rationale or "") for c in (*res.accepted, *res.rejected))


def test_feedback_includes_rejected_witness_and_stops_after_max_rounds(
    monkeypatch: object,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    finding = verify(cfg, inv_file).findings[0]

    requests: list[dict[str, Any]] = []

    class _EmptyClient:
        def __init__(self) -> None:
            self.messages = self

        def create(self, **kwargs: Any) -> Any:
            requests.append(json.loads(kwargs["messages"][0]["content"]))
            return SimpleNamespace(
                content=[SimpleNamespace(type="tool_use", name="submit", input={"candidates": []})],
                usage=SimpleNamespace(input_tokens=5, output_tokens=2),
            )

    fix(cfg, inv_file, finding, max_rounds=2, use_llm=True, client_factory=lambda: _EmptyClient())
    assert len(requests) == 2
    rej_list = requests[0]["data"]["rejected"]
    assert rej_list
    assert "witness_traits" in rej_list[0]


def test_set_condition_value_not_accepted_from_llm(monkeypatch: object) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    finding = verify(cfg, inv_file).findings[0]
    _, amap = build_summary(cfg, inv_file, finding)

    bad_payload = {
        "candidates": [
            {
                "actions": [
                    {
                        "kind": "set_condition_value",
                        "segment": amap.alias("segment", "beta_pro"),
                        "operator": "PERCENTAGE_SPLIT",
                        "value": "0",
                    }
                ],
                "rationale": "Lower percentage split.",
            }
        ]
    }

    class _RejectClient:
        def __init__(self) -> None:
            self.messages = self
            self.calls = 0

        def create(self, **kwargs: Any) -> Any:
            self.calls += 1
            return SimpleNamespace(
                content=[SimpleNamespace(type="tool_use", name="submit", input=bad_payload)],
                usage=SimpleNamespace(input_tokens=5, output_tokens=5),
            )

    client = _RejectClient()
    res = fix(cfg, inv_file, finding, max_rounds=2, use_llm=True, client_factory=lambda: client)
    # Schema rejected set_condition_value (retried once -> LLMInvalidOutput -> stopped cleanly)
    assert client.calls == 2
    assert len(res.accepted) == 1

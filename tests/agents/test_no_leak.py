"""Security test S-06: LLM request bodies never contain secrets, IDs, or raw docs."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from flagproof.agents.explainer import explain_finding
from flagproof.agents.fixer import fix
from flagproof.agents.policy_writer import propose
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.config.model import FeatureValue, IdentityOverride
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


class _CapturingClient:
    def __init__(self, captured: list[str], response_payload: dict[str, Any]) -> None:
        self.captured = captured
        self.payload = response_payload
        self.messages = self

    def create(self, **kwargs: Any) -> Any:
        self.captured.append(json.dumps(kwargs, sort_keys=True))
        return SimpleNamespace(
            content=[SimpleNamespace(type="tool_use", name="submit", input=self.payload)],
            usage=SimpleNamespace(input_tokens=10, output_tokens=5),
        )


def test_no_leak_across_all_three_agents(tmp_path: Path, monkeypatch: object) -> None:
    canary_key = "ser.CANARY_SECRET_KEY_123"
    canary_seg = "CANARY_SEGMENT_TOKEN"
    canary_ident = "canary-real-person@example.com"
    canary_raw = "RAW_DOC_SENTINEL_999"

    monkeypatch.setenv("FLAGSMITH_SERVER_KEY", canary_key)  # type: ignore[attr-defined]
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")  # type: ignore[attr-defined]

    cfg, _ = load_config(document=DEMO_DOC)
    cfg.segments[5].name = canary_seg
    cfg.features["new_pricing"].identity_overrides.append(
        IdentityOverride(identifier_hash="hash_canary", state=FeatureValue(enabled=False))
    )
    cfg.raw["canary_marker"] = canary_raw
    cfg.raw["identity_overrides"] = [{"identifier": canary_ident, "identity_features": []}]

    inv_file = load_invariants(DEMO_INV, cfg)
    finding = verify(cfg, inv_file).findings[0]
    captured: list[str] = []

    # 1. Policy Writer
    propose(
        "Never serve B to EU free users",
        cfg,
        inv_file,
        proposals_dir=tmp_path / "proposals",
        client_factory=lambda: _CapturingClient(
            captured,
            {"status": "cannot_express", "invariant": None, "reason": "test"},
        ),
    )

    # 2. Fixer
    fix(
        cfg,
        inv_file,
        finding,
        max_rounds=1,
        use_llm=True,
        client_factory=lambda: _CapturingClient(captured, {"candidates": []}),
    )

    # 3. Explainer
    explain_finding(
        cfg,
        inv_file,
        finding,
        use_llm=True,
        client_factory=lambda: _CapturingClient(
            captured,
            {"explanation": "segment_1 matched feature_1."},
        ),
    )

    assert len(captured) >= 3
    all_bodies = "\n".join(captured)
    for forbidden in (canary_key, canary_seg, canary_ident, canary_raw, "fp-witness-"):
        assert forbidden not in all_bodies

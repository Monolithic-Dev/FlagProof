"""Unit and equivalence tests for flagproof.agents.policy_writer."""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

from flagproof.agents.guard import AliasMap, build_summary
from flagproof.agents.llm import LLMInvalidOutput
from flagproof.agents.policy_writer import propose
from flagproof.config.loader import load_config
from flagproof.constants import Verdict
from flagproof.invariants.compile import compile_invariant_violation
from flagproof.invariants.parser import load_invariants
from flagproof.invariants.schema import Invariant
from flagproof.solver.domains import Domains
from flagproof.solver.encode import encode_config

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"
RULES_YAML = REPO_ROOT / "tests" / "agents" / "rules.yaml"


def _mock_client(payload: dict[str, Any]) -> Any:
    class _C:
        def __init__(self) -> None:
            self.messages = self

        def create(self, **kwargs: Any) -> Any:
            return SimpleNamespace(
                content=[SimpleNamespace(type="tool_use", name="submit", input=payload)],
                usage=SimpleNamespace(input_tokens=15, output_tokens=10),
            )

    return _C()


def test_draft_written_to_proposals_only(tmp_path: Path, monkeypatch: object) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    _, amap = build_summary(cfg, inv_file)
    pdir = tmp_path / "proposals"

    payload = {
        "status": "ok",
        "invariant": {
            "id": "I-900",
            "description": "No beta_pro B pricing with legacy tax off.",
            "severity": "critical",
            "never": {
                "all": [
                    {"feature": amap.alias("feature", "new_pricing"), "serves": "B"},
                    {"feature": amap.alias("feature", "legacy_tax_rules"), "enabled": False},
                ]
            },
        },
    }
    prop = propose(
        "Never show B when legacy tax is off",
        cfg,
        inv_file,
        proposals_dir=pdir,
        client_factory=lambda: _mock_client(payload),
    )
    assert prop.status == "ok"
    assert prop.draft_path is not None
    assert prop.draft_path.parent == pdir
    data = yaml.safe_load(prop.draft_path.read_text(encoding="utf-8"))
    assert data["status"] == "DRAFT"
    assert data["proposed_by"] == "policy-writer"


def test_flagproof_yaml_untouched(tmp_path: Path, monkeypatch: object) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    pw_src = (REPO_ROOT / "src" / "flagproof" / "agents" / "policy_writer.py").read_text(
        encoding="utf-8"
    )
    assert "flagproof.yaml" not in pw_src

    before_sha = hashlib.sha256(DEMO_INV.read_bytes()).hexdigest()
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    _, amap = build_summary(cfg, inv_file)
    payload = {
        "status": "ok",
        "invariant": {
            "id": "I-900",
            "description": "Free tier cannot get B.",
            "severity": "high",
            "never": {
                "all": [
                    {"feature": amap.alias("feature", "new_pricing"), "serves": "B"},
                    {"user": {amap.alias("trait", "plan"): {"equals": "free"}}},
                ]
            },
        },
    }
    propose(
        "Free users never get B",
        cfg,
        inv_file,
        proposals_dir=tmp_path / "proposals",
        client_factory=lambda: _mock_client(payload),
    )
    after_sha = hashlib.sha256(DEMO_INV.read_bytes()).hexdigest()
    assert before_sha == after_sha


def test_cannot_express_writes_nothing(tmp_path: Path, monkeypatch: object) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    pdir = tmp_path / "proposals"
    prop = propose(
        "Users whose favorite color is blue must wait",
        cfg,
        inv_file,
        proposals_dir=pdir,
        client_factory=lambda: _mock_client(
            {"status": "cannot_express", "invariant": None, "reason": "No color trait"}
        ),
    )
    assert prop.status == "cannot_express"
    assert prop.draft_path is None
    assert not pdir.exists()


def test_invalid_draft_rejected(tmp_path: Path, monkeypatch: object) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    _, amap = build_summary(cfg, inv_file)
    # Invalid: using serves on boolean feature legacy_tax_rules
    payload = {
        "status": "ok",
        "invariant": {
            "id": "I-900",
            "description": "Invalid boolean serves",
            "severity": "high",
            "never": {"feature": amap.alias("feature", "legacy_tax_rules"), "serves": "B"},
        },
    }
    with pytest.raises(LLMInvalidOutput, match="boolean feature"):
        propose(
            "Invalid boolean",
            cfg,
            inv_file,
            proposals_dir=tmp_path / "proposals",
            client_factory=lambda: _mock_client(payload),
        )


def test_dry_check_verdict_attached(tmp_path: Path, monkeypatch: object) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    _, amap = build_summary(cfg, inv_file)
    # Violated rule -> dry_check_verdict VIOLATED + witness
    payload = {
        "status": "ok",
        "invariant": {
            "id": "I-900",
            "description": "No B pricing with tax off",
            "severity": "critical",
            "never": {
                "all": [
                    {"feature": amap.alias("feature", "new_pricing"), "serves": "B"},
                    {"feature": amap.alias("feature", "legacy_tax_rules"), "enabled": False},
                ]
            },
        },
    }
    prop = propose(
        "No B when tax off",
        cfg,
        inv_file,
        proposals_dir=tmp_path / "proposals",
        client_factory=lambda: _mock_client(payload),
    )
    assert prop.dry_check_verdict == Verdict.VIOLATED
    assert prop.dry_check_witness is not None


def test_slug_collision_suffix(tmp_path: Path, monkeypatch: object) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    _, amap = build_summary(cfg, inv_file)
    pdir = tmp_path / "proposals"
    payload = {
        "status": "ok",
        "invariant": {
            "id": "I-900",
            "description": "Checkout CTA urgency check",
            "severity": "medium",
            "never": {"feature": amap.alias("feature", "checkout_cta"), "serves": "urgency"},
        },
    }
    p1 = propose(
        "Never serve urgency",
        cfg,
        inv_file,
        proposals_dir=pdir,
        client_factory=lambda: _mock_client(payload),
    )
    p2 = propose(
        "Never serve urgency",
        cfg,
        inv_file,
        proposals_dir=pdir,
        client_factory=lambda: _mock_client(payload),
    )
    assert p1.draft_path is not None and p2.draft_path is not None
    assert p1.draft_path.name == "never-serve-urgency.yaml"
    assert p2.draft_path.name == "never-serve-urgency-2.yaml"


def _alias_dict(node: Any, amap: AliasMap) -> Any:
    if isinstance(node, list):
        return [_alias_dict(x, amap) for x in node]
    if isinstance(node, dict):
        out: dict[str, Any] = {}
        for k, v in node.items():
            if k == "feature" and isinstance(v, str):
                out[k] = amap.alias("feature", v)
            elif k == "user" and isinstance(v, dict):
                out[k] = {amap.alias("trait", tk): tv for tk, tv in v.items()}
            else:
                out[k] = _alias_dict(v, amap)
        return out
    return node


def test_equivalence_with_expected_for_recorded_rules(tmp_path: Path, monkeypatch: object) -> None:
    import z3

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    _, amap = build_summary(cfg, inv_file)
    rules_doc = yaml.safe_load(RULES_YAML.read_text(encoding="utf-8"))

    domains = Domains.from_config(cfg, declared=inv_file.traits)
    enc = encode_config(cfg, domains=domains)

    passed = 0
    for row in rules_doc["rules"]:
        expected = Invariant.model_validate(row["expected"])
        aliased = _alias_dict(
            expected.model_dump(mode="json", by_alias=True, exclude_none=True), amap
        )
        payload = {"status": "ok", "invariant": aliased}
        prop = propose(
            row["text"],
            cfg,
            inv_file,
            proposals_dir=tmp_path / "proposals",
            client_factory=lambda p=payload: _mock_client(p),
        )
        assert prop.invariant is not None
        s = z3.Solver()
        s.add(enc.domains.bucket_constraints())
        s.add(
            compile_invariant_violation(enc, prop.invariant)
            != compile_invariant_violation(enc, expected)
        )
        if s.check() == z3.unsat:
            passed += 1
    assert passed == len(rules_doc["rules"]) == 10

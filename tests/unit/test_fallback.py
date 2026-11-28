"""Tests for the no-Z3 finite fallback evaluator."""

from pathlib import Path

from flagproof.config.loader import load_config
from flagproof.constants import Verdict
from flagproof.invariants.parser import load_invariants
from flagproof.solver.fallback import run_fallback

ROOT = Path(__file__).resolve().parents[2]


def test_fallback_proves_a_finite_non_percentage_fragment() -> None:
    config, _ = load_config(document=ROOT / "demo" / "environment-document.json")
    inv = load_invariants(ROOT / "flagproof.yaml", config)
    for segment in config.segments.values():
        for rule in segment.rules:
            rule.conditions = [
                condition
                for condition in rule.conditions
                if condition.operator != "PERCENTAGE_SPLIT"
            ]
    findings = run_fallback(config, inv)
    assert findings[0].invariant_id == "I-001"
    assert findings[0].verdict == Verdict.VIOLATED
    assert findings[0].traits is not None


def test_fallback_refuses_percentage_split_proofs() -> None:
    config, _ = load_config(document=ROOT / "demo" / "environment-document.json")
    inv = load_invariants(ROOT / "flagproof.yaml", config)
    result = run_fallback(config, inv)[0]
    assert result.verdict == Verdict.UNKNOWN
    assert result.reason == "unsupported_operator:PERCENTAGE_SPLIT"

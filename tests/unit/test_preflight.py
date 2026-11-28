"""Unit tests for Experiment Pre-flight E1..E4 (U3 / FR-29)."""

from __future__ import annotations

from pathlib import Path

import pytest

from flagproof.checks.preflight import (
    ExperimentSpec,
    load_experiment_spec,
    preflight_experiment,
)
from flagproof.config.loader import load_config
from flagproof.constants import PreflightVerdict
from flagproof.errors import UsageError
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_preflight_cases_a_b_c_match_spec() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, cfg)

    # Case A: urgency 33% on all users -> BLOCKED (I-003) + free_tier pinned
    spec_a = load_experiment_spec(REPO_ROOT / "demo" / "experiment-checkout-cta.yaml")
    res_a = preflight_experiment(cfg, inv, spec_a)
    assert res_a.verdict == PreflightVerdict.BLOCKED
    urg_arm = next(a for a in res_a.arms if a.variant == "urgency")
    assert urg_arm.invariants == "VIOLATED"
    assert "I-003" in urg_arm.violated
    assert any(p.segment == "free_tier" for p in res_a.pinned)

    # Case B: default 50 / upgrade 50 on all users -> CAUTION (I-003 PROVED, free_tier pinned)
    spec_b = ExperimentSpec(
        experiment="checkout-cta-q4",
        feature="checkout_cta",
        arms={"default": 50, "upgrade": 50},
        audience={"all": True},
    )
    res_b = preflight_experiment(cfg, inv, spec_b)
    assert res_b.verdict == PreflightVerdict.CAUTION
    assert [p.segment for p in res_b.pinned] == ["free_tier"]

    # Case C: default 50 / upgrade 50 excluding free_tier -> CLEAN
    spec_c = load_experiment_spec(REPO_ROOT / "demo" / "experiment-checkout-cta.fixed.yaml")
    res_c = preflight_experiment(cfg, inv, spec_c)
    assert res_c.verdict == PreflightVerdict.CLEAN
    assert res_c.pinned == []
    assert all(a.reachable and a.invariants == "PROVED" for a in res_c.arms)


def test_preflight_rejects_bad_arm_sum(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text(
        "experiment: bad\nfeature: checkout_cta\narms:\n  default: 60\n  upgrade: 10\n",
        encoding="utf-8",
    )
    with pytest.raises(UsageError):
        load_experiment_spec(bad)

"""Unit tests verifying second-solver (cvc5) agrees with Z3 on all demo SMT2 queries (U10)."""

from __future__ import annotations

from pathlib import Path

import pytest

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import SetOverridePriority, SetSegmentOverride
from flagproof.bundle.recheck import cvc5_available, recheck_smt2
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.config.model import ServeState
from flagproof.invariants.compile import compile_invariant_violation
from flagproof.invariants.parser import load_invariants
from flagproof.solver.domains import Domains
from flagproof.solver.encode import encode_config
from flagproof.solver.export import query_to_smt2

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
AFTER_DOC = REPO_ROOT / "demo" / "environment-document.after-dashboard-edit.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


@pytest.mark.skipif(not cvc5_available(), reason="cvc5 extra not installed")
def test_cvc5_agrees_with_z3_on_five_demo_queries() -> None:
    base_cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, base_cfg)
    s1 = apply_actions(
        base_cfg,
        [
            SetSegmentOverride(
                kind="set_segment_override",
                feature="new_pricing",
                segment="eu_legacy_retired",
                serve=ServeState(enabled=True, value="control"),
                priority="top",
            )
        ],
    )
    after_cfg, _ = load_config(document=AFTER_DOC)

    cases = [
        (base_cfg, "I-001", "sat"),
        (base_cfg, "I-002", "unsat"),
        (base_cfg, "I-003", "unsat"),
        (s1, "I-001", "unsat"),
        (after_cfg, "I-002", "sat"),
    ]
    by_id = {i.id: i for i in inv.invariants}
    for cfg, inv_id, expected in cases:
        _ = verify(cfg, inv)
        domains = Domains.from_config(cfg, declared=inv.traits)
        enc = encode_config(cfg, domains=domains)
        viol = compile_invariant_violation(enc, by_id[inv_id])
        smt2 = query_to_smt2([*domains.bucket_constraints(), viol])
        assert recheck_smt2(smt2) == expected
    _ = SetOverridePriority

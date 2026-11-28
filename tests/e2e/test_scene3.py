"""End-to-end test for Scene 3: fix candidates on F-0001 and plan re-proof."""

from __future__ import annotations

from pathlib import Path

from flagproof.checks.fixprove import (
    generate_fixes,
    load_plan,
    prove_plan,
    write_plan,
)
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.constants import CandidateStatus
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_scene3_fix_and_reprove(tmp_path: Path) -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    doc = verify(cfg, inv_file)
    f1 = next(f for f in doc.findings if f.id == "F-0001")

    fix_res = generate_fixes(cfg, inv_file, f1)
    assert len(fix_res.accepted) == 1
    c1 = fix_res.accepted[0]
    assert c1.actions[0].kind == "set_segment_override"
    assert c1.actions[0].feature == "new_pricing"  # type: ignore[union-attr]
    assert c1.actions[0].segment == "eu_legacy_retired"  # type: ignore[union-attr]

    assert len(fix_res.rejected) >= 1
    c3 = next(r for r in fix_res.rejected if r.rejected_by and r.rejected_by.keep == "K-002")
    assert c3.actions[0].kind == "add_segment_condition"
    assert c3.rejected_by is not None
    assert c3.rejected_by.witness is not None

    plan_path = write_plan(c1, f1, out_dir=tmp_path)
    assert plan_path.name == "P-0001.yaml"
    plan = load_plan(plan_path)
    reproved = prove_plan(plan, cfg, inv_file)
    assert reproved.status == CandidateStatus.ACCEPTED

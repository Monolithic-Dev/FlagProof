"""Unit tests for flagproof.checks.fixprove."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.model import (
    AddSegmentCondition,
    SetEnvironmentDefault,
    SetSegmentOverride,
)
from flagproof.checks.fixprove import (
    CandidateResult,
    generate_fixes,
    load_plan,
    prove_candidate,
    prove_plan,
    write_plan,
)
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.config.model import ServeState
from flagproof.constants import CandidateStatus
from flagproof.invariants.parser import load_invariants
from flagproof.invariants.schema import FeatureAtom, Invariant

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_c1_accepted_with_proof() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    f1 = verify(cfg, inv_file).findings[0]
    res = prove_candidate(
        cfg,
        inv_file,
        f1,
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
    assert res.status == CandidateStatus.ACCEPTED
    assert res.proof is not None
    assert res.proof.invariants_checked == ["I-001", "I-002", "I-003"]
    assert res.proof.keeps_checked == ["K-001", "K-002"]
    assert res.rollback


def test_c3_rejected_by_k002() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    f1 = verify(cfg, inv_file).findings[0]
    res = prove_candidate(
        cfg,
        inv_file,
        f1,
        [
            AddSegmentCondition(
                kind="add_segment_condition",
                segment="beta_pro",
                operator="NOT_EQUAL",
                property="region",
                value="EU",
            )
        ],
    )
    assert res.status == CandidateStatus.REJECTED
    assert res.rejected_by is not None
    assert res.rejected_by.keep == "K-002"
    assert res.rejected_by.witness is not None


def test_candidate_breaking_other_invariant_rejected() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    f1 = verify(cfg, inv_file).findings[0]
    # Add another action breaking I-003 (default serve urgency)
    res = prove_candidate(
        cfg,
        inv_file,
        f1,
        [
            SetSegmentOverride(
                kind="set_segment_override",
                feature="new_pricing",
                segment="eu_legacy_retired",
                serve=ServeState(enabled=True, value="control"),
                priority="top",
            ),
            SetEnvironmentDefault(
                kind="set_environment_default",
                feature="checkout_cta",
                serve=ServeState(enabled=True, value="urgency"),
            ),
        ],
    )
    assert res.status == CandidateStatus.REJECTED
    assert res.rejected_by is not None
    assert res.rejected_by.invariant_id == "I-003"


def test_ranking_prefers_fewer_actions() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    f1 = verify(cfg, inv_file).findings[0]
    extra = [
        [
            SetSegmentOverride(
                kind="set_segment_override",
                feature="new_pricing",
                segment="eu_legacy_retired",
                serve=ServeState(enabled=True, value="control"),
                priority="top",
            ),
            SetEnvironmentDefault(
                kind="set_environment_default",
                feature="bulk_discount",
                serve=ServeState(enabled=False),
            ),
        ]
    ]
    fix_res = generate_fixes(cfg, inv_file, f1, extra_candidates=extra)
    assert len(fix_res.accepted) >= 2
    assert len(fix_res.accepted[0].actions) <= len(fix_res.accepted[1].actions)


def test_rejected_listed() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    f1 = verify(cfg, inv_file).findings[0]
    fix_res = generate_fixes(cfg, inv_file, f1)
    assert fix_res.accepted
    assert any(r.rejected_by and r.rejected_by.keep == "K-002" for r in fix_res.rejected)


def test_plan_roundtrip_and_reprove(tmp_path: Path) -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    f1 = verify(cfg, inv_file).findings[0]
    fix_res = generate_fixes(cfg, inv_file, f1)
    best: CandidateResult = fix_res.accepted[0]

    p1 = write_plan(best, f1, out_dir=tmp_path)
    assert p1.name == "P-0001.yaml"
    loaded = load_plan(p1)
    assert loaded.plan_id == "P-0001"

    reproved = prove_plan(loaded, cfg, inv_file)
    assert reproved.status == CandidateStatus.ACCEPTED


def test_no_candidates_returns_empty() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    # Single-feature invariant on boolean default True -> template_candidates returns []
    inv_file = load_invariants(DEMO_INV, cfg).model_copy(
        update={
            "invariants": [
                Invariant(
                    id="I-010",
                    description="single feature default violated",
                    severity="high",
                    never=FeatureAtom(feature="legacy_tax_rules", enabled=True),
                )
            ],
            "keeps": [],
        }
    )
    f1 = verify(cfg, inv_file).findings[0]
    fix_res = generate_fixes(cfg, inv_file, f1)
    assert fix_res.accepted == []
    assert fix_res.rejected == []

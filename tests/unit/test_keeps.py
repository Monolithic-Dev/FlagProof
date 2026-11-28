"""Unit tests for flagproof.solver.queries.preserve_check and keep_absolute."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import AddSegmentCondition, SetSegmentOverride
from flagproof.checks.fixprove import prove_candidate
from flagproof.config.loader import load_config
from flagproof.config.model import ServeState
from flagproof.constants import CandidateStatus
from flagproof.invariants.parser import load_invariants
from flagproof.invariants.schema import AllExpr, FeatureAtom, Invariant, Keep, UserAtom
from flagproof.solver.domains import Domains
from flagproof.solver.encode import encode_config
from flagproof.solver.queries import keep_absolute, preserve_check

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_k001_preserved_by_c1() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    c1_cfg = apply_actions(
        cfg,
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
    domains = Domains.from_config(cfg, declared=inv_file.traits)
    old_enc = encode_config(cfg, domains=domains)
    new_enc = encode_config(c1_cfg, domains=domains)
    k1 = preserve_check(old_enc, new_enc, inv_file.keeps[0])
    assert k1.result == "PRESERVED"


def test_k002_violated_by_c3() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    c3_cfg = apply_actions(
        cfg,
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
    domains = Domains.from_config(cfg, declared=inv_file.traits)
    old_enc = encode_config(cfg, domains=domains)
    new_enc = encode_config(c3_cfg, domains=domains)
    k2 = preserve_check(old_enc, new_enc, inv_file.keeps[1])
    assert k2.result == "VIOLATED"
    assert k2.witness is not None
    assert k2.witness.traits.get("region") == "EU"
    assert k2.witness.traits.get("plan") == "pro"
    assert int(k2.witness.traits["signup_year"]) >= 2022


def test_empty_population_note() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    domains = Domains.from_config(cfg)
    enc = encode_config(cfg, domains=domains)
    impossible_keep = Keep(
        id="K-099",
        description="impossible population",
        mode="preserve",
        population=AllExpr(
            all=[
                UserAtom(user={"region": {"equals": "EU"}}),
                UserAtom(user={"region": {"equals": "US"}}),
            ]
        ),
        expect=FeatureAtom(feature="new_pricing", serves="B"),
    )
    res = preserve_check(enc, enc, impossible_keep)
    assert res.result == "PRESERVED"
    assert res.note == "matches no user"
    abs_res = keep_absolute(enc, impossible_keep)
    assert abs_res.result == "PRESERVED"
    assert abs_res.note == "matches no user"


def test_unknown_keep_rejects_candidate(monkeypatch: object) -> None:
    import flagproof.checks.fixprove as fp_mod
    from flagproof.checks.verify import verify
    from flagproof.solver.queries import KeepResult

    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    base_doc = verify(cfg, inv_file)
    f1 = base_doc.findings[0]

    monkeypatch.setattr(  # type: ignore[attr-defined]
        fp_mod,
        "preserve_check",
        lambda *a, **kw: KeepResult(keep_id="K-001", result="UNKNOWN", reason="keep_unknown"),
    )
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
    assert res.status == CandidateStatus.REJECTED
    assert res.rejected_by is not None
    assert res.rejected_by.reason == "keep_unknown"


def test_shared_user_variables() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    c1_cfg = apply_actions(
        cfg,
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
    domains = Domains.from_config(cfg, declared=inv_file.traits)
    old_enc = encode_config(cfg, domains=domains)
    new_enc = encode_config(c1_cfg, domains=domains)
    assert old_enc.domains is new_enc.domains
    assert isinstance(inv_file.invariants[0], Invariant)

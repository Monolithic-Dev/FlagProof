"""Behavioural exposure and risk-tier analysis between base and candidate configs (FR-28)."""

from __future__ import annotations

from typing import Any, cast

import z3
from pydantic import BaseModel, Field

from flagproof.config.model import Witness
from flagproof.constants import SOLVER_TIMEOUT_MS, ExposureClass, Tier, Verdict
from flagproof.invariants.schema import InvariantFile, RiskEntry
from flagproof.solver.encode import Encoding
from flagproof.solver.queries import run_query
from flagproof.solver.witness import build_witness


class FeatureExposure(BaseModel):
    """Per-feature exposure shift relative to the base configuration."""

    risky: str
    gained: bool = False
    lost: bool = False
    unknown: bool = False
    examples: list[dict[str, Any]] = Field(default_factory=list)


class ExposureReport(BaseModel):
    """Aggregate exposure direction and human-attention Tier for a change."""

    exposure_class: ExposureClass = Field(default=ExposureClass.NO_CHANGE, alias="class")
    behaviour_equal: bool = True
    unknown: bool = False
    tier: Tier = Tier.T0
    features: dict[str, FeatureExposure] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)

    model_config = {"populate_by_name": True}


def _risky_predicate(enc: Encoding, fname: str, entry: RiskEntry) -> z3.BoolRef:
    term = enc.served(fname)
    spec = entry.risky
    if spec == "enabled":
        return term.enabled
    if spec == "disabled":
        return cast(z3.BoolRef, z3.Not(term.enabled))
    raw_val = spec.split(":", 1)[1]
    val_const = term.value_const(raw_val)
    if val_const is None:
        return cast(z3.BoolRef, z3.BoolVal(False))
    return cast(z3.BoolRef, z3.And(term.enabled, term.value == val_const))


def _feature_diff_formula(old_enc: Encoding, new_enc: Encoding, fname: str) -> z3.BoolRef:
    old_t = old_enc.served(fname)
    new_t = new_enc.served(fname)
    en_diff = cast(z3.BoolRef, old_t.enabled != new_t.enabled)
    # Map matching python values across old/new EnumSorts
    clauses: list[z3.BoolRef] = [en_diff]
    for key, old_c in old_t.by_key.items():
        new_c = new_t.by_key.get(key)
        if new_c is not None:
            clauses.append(
                cast(z3.BoolRef, z3.And(old_t.value == old_c, z3.Not(new_t.value == new_c)))
            )
        else:
            clauses.append(cast(z3.BoolRef, old_t.value == old_c))
    return cast(z3.BoolRef, z3.Or(*clauses)) if len(clauses) > 1 else clauses[0]


def _extract_example_traits(
    enc: Encoding,
    other_enc: Encoding,
    model: z3.ModelRef,
    fname: str,
) -> dict[str, Any]:
    w: Witness = build_witness(enc, model, [fname], extra_thresholds=other_enc.bucket_thresholds)
    out: dict[str, Any] = dict(w.traits)
    if w.buckets:
        first_b = next(iter(w.buckets.values()))
        out["bucket"] = round(first_b.value, 2)
    return out


def compute_exposure(
    old_enc: Encoding,
    new_enc: Encoding,
    inv_file: InvariantFile,
    *,
    diff_verdict: Verdict,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> ExposureReport:
    """Compute behaviour_equal, gained/lost exposure per feature, and Tier T0..T3."""
    shared_features = sorted(set(old_enc.config.features) & set(new_enc.config.features))
    buckets = [*old_enc.domains.bucket_constraints(), *new_enc.domains.bucket_constraints()]

    diff_terms = [_feature_diff_formula(old_enc, new_enc, f) for f in shared_features]
    any_diff = False
    any_unknown = False
    notes: list[str] = []

    if diff_terms:
        beq_qr = run_query(
            [*buckets, cast(z3.BoolRef, z3.Or(*diff_terms))],
            timeout_ms=timeout_ms,
        )
        if beq_qr.status == "sat":
            any_diff = True
        elif beq_qr.status == "unknown":
            any_diff = True
            any_unknown = True
            notes.append(f"behaviour_equal timed out ({beq_qr.reason})")

    feat_reports: dict[str, FeatureExposure] = {}
    any_gained = False
    any_lost = False

    if any_diff:
        for fname in shared_features:
            entry = inv_file.risk.get(fname)
            if entry is not None:
                old_r = _risky_predicate(old_enc, fname, entry)
                new_r = _risky_predicate(new_enc, fname, entry)
                gained_f = cast(z3.BoolRef, z3.And(new_r, z3.Not(old_r)))
                lost_f = cast(z3.BoolRef, z3.And(old_r, z3.Not(new_r)))
                risky_label = entry.risky
                f_diff = None
            else:
                f_diff = _feature_diff_formula(old_enc, new_enc, fname)
                gained_f = f_diff
                lost_f = cast(z3.BoolRef, z3.BoolVal(False))
                risky_label = "unclassified_change"

            g_qr = run_query([*buckets, gained_f], timeout_ms=timeout_ms)
            l_qr = run_query([*buckets, lost_f], timeout_ms=timeout_ms)

            gained = g_qr.status == "sat"
            lost = l_qr.status == "sat"
            unknown = g_qr.status == "unknown" or l_qr.status == "unknown"
            if unknown:
                any_unknown = True

            examples: list[dict[str, Any]] = []
            if g_qr.status == "sat" and g_qr.model is not None:
                examples.append(_extract_example_traits(new_enc, old_enc, g_qr.model, fname))
            elif l_qr.status == "sat" and l_qr.model is not None:
                examples.append(_extract_example_traits(old_enc, new_enc, l_qr.model, fname))

            if gained:
                any_gained = True
            if lost:
                any_lost = True
            if gained or lost or unknown:
                feat_reports[fname] = FeatureExposure(
                    risky=risky_label,
                    gained=gained,
                    lost=lost,
                    unknown=unknown,
                    examples=examples,
                )

    if not any_diff and not any_unknown:
        exp_class = ExposureClass.NO_CHANGE
    elif any_gained and any_lost:
        exp_class = ExposureClass.MIXED
    elif any_gained:
        exp_class = ExposureClass.EXPANDING
    elif any_lost:
        exp_class = ExposureClass.CONTRACTING
    elif any_unknown:
        exp_class = ExposureClass.EXPANDING
    else:
        exp_class = ExposureClass.NO_CHANGE

    if diff_verdict != Verdict.PROVED:
        tier = Tier.T3
    elif exp_class == ExposureClass.NO_CHANGE:
        tier = Tier.T0
    elif any_gained or any_unknown or exp_class == ExposureClass.MIXED:
        tier = Tier.T2
    else:
        tier = Tier.T1

    return ExposureReport.model_validate(
        {
            "class": exp_class,
            "behaviour_equal": not any_diff and not any_unknown,
            "unknown": any_unknown,
            "tier": tier,
            "features": feat_reports,
            "notes": notes,
        }
    )

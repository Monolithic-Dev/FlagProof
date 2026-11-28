"""Z3 solver queries for invariant proving and reachable state enumeration."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import z3

from flagproof.config.model import ServeState, Witness
from flagproof.constants import MAX_REACHABLE_STATES, SOLVER_TIMEOUT_MS, UnknownReason, Verdict
from flagproof.invariants.compile import (
    compile_expr,
    compile_invariant_violation,
    eval_concrete,
    expr_features,
    invariant_features,
)
from flagproof.invariants.schema import Invariant, Keep, has_atoms
from flagproof.solver.encode import Encoding


@dataclass
class QueryResult:
    """Raw outcome of a single bounded Z3 solver check."""

    status: Literal["sat", "unsat", "unknown"]
    model: z3.ModelRef | None = None
    reason: str | None = None


@dataclass
class InvariantResult:
    """Verification outcome for a single invariant prior to engine replay."""

    verdict: Verdict
    reason: UnknownReason | None = None
    model: z3.ModelRef | None = None
    dependency_cone_unsupported: list[str] = field(default_factory=list)
    vacuous: bool = False


@dataclass
class ReachableStates:
    """Enumerated reachable (enabled, value) feature-state combinations."""

    states: list[dict[str, ServeState]]
    truncated: bool
    examples: list[z3.ModelRef] = field(default_factory=list, repr=False)


@dataclass
class KeepResult:
    """Verification outcome for a single Keep rule."""

    keep_id: str
    result: Literal["PRESERVED", "VIOLATED", "UNKNOWN"]
    witness: Witness | None = None
    reason: str | None = None
    note: str | None = None


@dataclass
class ShadowedOverride:
    """Segment override that can never apply because higher-priority overrides shadow it."""

    feature: str
    segment: str
    shadowed_by_segment: str
    shadowed_by_priority: int


def run_query(
    formulas: list[z3.BoolRef],
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> QueryResult:
    """Run a deterministic, timeout-bounded Z3 query in an isolated context."""
    try:
        ctx = z3.Context()
        solver = z3.Solver(ctx=ctx)
        solver.set("random_seed", 0)
        solver.set("timeout", timeout_ms)
        for formula in formulas:
            solver.add(formula.translate(ctx))
        res = solver.check()
        if res == z3.sat:
            return QueryResult(status="sat", model=solver.model())
        if res == z3.unsat:
            return QueryResult(status="unsat")
        return QueryResult(status="unknown", reason=UnknownReason.TIMEOUT.value)
    except z3.Z3Exception as exc:
        return QueryResult(status="unknown", reason=f"{UnknownReason.SOLVER_ERROR.value}: {exc}")


def _inv_has_atoms(inv: Invariant) -> bool:
    if inv.never is not None:
        return has_atoms(inv.never)
    assert inv.implies is not None
    return has_atoms(inv.implies.if_) and has_atoms(inv.implies.then)


def check_invariant(
    enc: Encoding,
    inv: Invariant,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> InvariantResult:
    """Check whether an invariant holds for every user under enc."""
    violation = compile_invariant_violation(enc, inv)
    features = invariant_features(inv)
    cone_unsupported = enc.cone_unsupported(features)

    # Check trivial/constant contradiction or tautology before calling solver
    simplified = z3.simplify(violation)
    is_const_false = z3.is_false(simplified)
    vacuous = is_const_false or not _inv_has_atoms(inv)

    constraints = [*enc.domains.bucket_constraints(), violation]
    qr = run_query(constraints, timeout_ms=timeout_ms)

    if qr.status == "unsat":
        if cone_unsupported:
            return InvariantResult(
                verdict=Verdict.UNKNOWN,
                reason=UnknownReason.UNSUPPORTED_RULE,
                dependency_cone_unsupported=cone_unsupported,
                vacuous=vacuous,
            )
        return InvariantResult(verdict=Verdict.PROVED, vacuous=vacuous)

    if qr.status == "sat":
        return InvariantResult(
            verdict=Verdict.VIOLATED,
            model=qr.model,
            dependency_cone_unsupported=cone_unsupported,
            vacuous=vacuous,
        )

    reason = (
        UnknownReason.SOLVER_ERROR
        if (qr.reason or "").startswith(UnknownReason.SOLVER_ERROR.value)
        else UnknownReason.TIMEOUT
    )
    return InvariantResult(
        verdict=Verdict.UNKNOWN,
        reason=reason,
        dependency_cone_unsupported=cone_unsupported,
    )


def reachable_states(
    enc: Encoding,
    features: list[str],
    cap: int = MAX_REACHABLE_STATES,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> ReachableStates:
    """Enumerate distinct reachable (enabled, value) tuples for features up to cap."""
    valid_features = [f for f in features if f in enc.config.features]
    if not valid_features:
        return ReachableStates(states=[], truncated=False, examples=[])

    terms = {f: enc.served(f) for f in valid_features}
    solver = z3.Solver()
    solver.set("timeout", timeout_ms)
    for bc in enc.domains.bucket_constraints():
        solver.add(bc)

    states: list[dict[str, ServeState]] = []
    examples: list[z3.ModelRef] = []
    truncated = False

    while True:
        try:
            res = solver.check()
        except z3.Z3Exception:
            break
        if res != z3.sat:
            break
        model = solver.model()
        if len(states) >= cap:
            truncated = True
            break

        state_map: dict[str, ServeState] = {}
        block_terms: list[z3.BoolRef] = []
        for fname in valid_features:
            term = terms[fname]
            en_eval = model.eval(term.enabled, model_completion=True)
            val_eval = model.eval(term.value, model_completion=True)
            en_bool = z3.is_true(en_eval)
            py_val = term.to_python[str(val_eval)]
            state_map[fname] = ServeState(enabled=en_bool, value=py_val)
            block_terms.append(term.enabled == z3.BoolVal(en_bool))
            block_terms.append(term.value == val_eval)

        states.append(state_map)
        examples.append(model)
        solver.add(z3.Not(z3.And(*block_terms)))

    return ReachableStates(states=states, truncated=truncated, examples=examples)


def _check_empty_population(
    enc: Encoding,
    keep: Keep,
    timeout_ms: int,
) -> tuple[z3.BoolRef, bool, str | None]:
    """Return (pop_z3, is_empty, error_reason)."""
    pop = compile_expr(enc, keep.population)
    qr = run_query([*enc.domains.bucket_constraints(), pop], timeout_ms=timeout_ms)
    if qr.status == "unsat":
        return pop, True, None
    if qr.status == "unknown":
        return pop, False, qr.reason or UnknownReason.TIMEOUT.value
    return pop, False, None


def preserve_check(
    old_enc: Encoding,
    new_enc: Encoding,
    keep: Keep,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> KeepResult:
    """Check preserve-mode Keep over shared Domains between old_enc and new_enc."""
    from flagproof.engine.replay import replay_user
    from flagproof.solver.witness import build_witness

    if old_enc.domains is not new_enc.domains:
        raise ValueError("preserve_check requires old_enc and new_enc to share Domains")

    pop, is_empty, pop_err = _check_empty_population(old_enc, keep, timeout_ms)
    if pop_err is not None:
        return KeepResult(keep_id=keep.id, result="UNKNOWN", reason="keep_unknown")
    if is_empty:
        return KeepResult(
            keep_id=keep.id,
            result="PRESERVED",
            note="matches no user",
        )

    cone = old_enc.cone_unsupported(expr_features(keep.expect)) + new_enc.cone_unsupported(
        expr_features(keep.expect)
    )
    expect_old = compile_expr(old_enc, keep.expect)
    expect_new = compile_expr(new_enc, keep.expect)
    violation = z3.And(pop, expect_old, z3.Not(expect_new))
    qr = run_query([*old_enc.domains.bucket_constraints(), violation], timeout_ms=timeout_ms)

    if qr.status == "unsat":
        if cone:
            return KeepResult(keep_id=keep.id, result="UNKNOWN", reason="keep_unknown")
        return KeepResult(keep_id=keep.id, result="PRESERVED")

    if qr.status != "sat" or qr.model is None:
        return KeepResult(keep_id=keep.id, result="UNKNOWN", reason="keep_unknown")

    feats = expr_features(keep.expect)
    witness = build_witness(
        new_enc,
        qr.model,
        feats,
        extra_thresholds=old_enc.bucket_thresholds,
    )
    if witness.identifier is None:
        return KeepResult(
            keep_id=keep.id,
            result="UNKNOWN",
            witness=witness,
            reason="unrealised_bucket",
        )

    old_served = replay_user(old_enc.config, witness.traits, witness.identifier)
    new_served = replay_user(new_enc.config, witness.traits, witness.identifier)
    ok_old = eval_concrete(keep.expect, witness.traits, old_served, old_enc.domains.trait_specs)
    ok_new = eval_concrete(keep.expect, witness.traits, new_served, new_enc.domains.trait_specs)
    if not (ok_old and not ok_new):
        return KeepResult(
            keep_id=keep.id,
            result="UNKNOWN",
            witness=witness,
            reason=UnknownReason.MODEL_MISMATCH.value,
        )

    witness.served = {f: new_served[f] for f in feats if f in new_served}
    return KeepResult(keep_id=keep.id, result="VIOLATED", witness=witness)


def keep_absolute(
    enc: Encoding,
    keep: Keep,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> KeepResult:
    """Check absolute-mode Keep against a single config encoding."""
    from flagproof.engine.replay import replay_user
    from flagproof.solver.witness import build_witness

    pop, is_empty, pop_err = _check_empty_population(enc, keep, timeout_ms)
    if pop_err is not None:
        return KeepResult(keep_id=keep.id, result="UNKNOWN", reason="keep_unknown")
    if is_empty:
        return KeepResult(keep_id=keep.id, result="PRESERVED", note="matches no user")

    feats = expr_features(keep.expect)
    cone = enc.cone_unsupported(feats)
    expect_new = compile_expr(enc, keep.expect)
    qr = run_query(
        [*enc.domains.bucket_constraints(), z3.And(pop, z3.Not(expect_new))],
        timeout_ms=timeout_ms,
    )
    if qr.status == "unsat":
        if cone:
            return KeepResult(keep_id=keep.id, result="UNKNOWN", reason="keep_unknown")
        return KeepResult(keep_id=keep.id, result="PRESERVED")
    if qr.status != "sat" or qr.model is None:
        return KeepResult(keep_id=keep.id, result="UNKNOWN", reason="keep_unknown")

    witness = build_witness(enc, qr.model, feats)
    if witness.identifier is None:
        return KeepResult(
            keep_id=keep.id,
            result="UNKNOWN",
            witness=witness,
            reason="unrealised_bucket",
        )
    served = replay_user(enc.config, witness.traits, witness.identifier)
    if eval_concrete(keep.expect, witness.traits, served, enc.domains.trait_specs):
        return KeepResult(
            keep_id=keep.id,
            result="UNKNOWN",
            witness=witness,
            reason=UnknownReason.MODEL_MISMATCH.value,
        )
    witness.served = {f: served[f] for f in feats if f in served}
    return KeepResult(keep_id=keep.id, result="VIOLATED", witness=witness)


def shadowed_overrides(
    enc: Encoding,
    feature_name: str,
    *,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> tuple[list[ShadowedOverride], list[str]]:
    """Detect segment overrides on feature_name that can never be the winning override."""
    feat = enc.config.features[feature_name]
    out: list[ShadowedOverride] = []
    notes: list[str] = []
    buckets = enc.domains.bucket_constraints()

    for idx, ov in enumerate(feat.overrides):
        if idx == 0:
            continue
        seg = enc.config.segments[ov.segment_id]
        seg_term = enc.segment_match(ov.segment_id)
        if enc.cone_unsupported([feature_name]):
            notes.append(
                f"skipped shadowed override check for {feature_name}/{seg.name}: unsupported rules"
            )
            continue
        prev_terms = [z3.Not(enc.segment_match(prev.segment_id)) for prev in feat.overrides[:idx]]
        qr = run_query([*buckets, seg_term, *prev_terms], timeout_ms=timeout_ms)
        if qr.status == "unknown":
            notes.append(f"timeout checking override {feature_name}/{seg.name}")
            continue
        if qr.status == "unsat":
            # Identify the lowest-index earlier segment whose match implies shadowing
            shadower = feat.overrides[0]
            shadower_ord = 1
            for j, prev in enumerate(feat.overrides[:idx]):
                single = run_query(
                    [*buckets, seg_term, z3.Not(enc.segment_match(prev.segment_id))],
                    timeout_ms=timeout_ms,
                )
                if single.status == "unsat":
                    shadower = prev
                    shadower_ord = j + 1
                    break
            out.append(
                ShadowedOverride(
                    feature=feature_name,
                    segment=seg.name,
                    shadowed_by_segment=enc.config.segments[shadower.segment_id].name,
                    shadowed_by_priority=shadower_ord,
                )
            )
    return out, notes


def unreachable_variants(
    enc: Encoding,
    feature_name: str,
    *,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> tuple[list[str], list[str]]:
    """Return declared variants on feature_name that can never be served enabled."""
    feat = enc.config.features[feature_name]
    if feat.kind != "multivariate":
        return [], []

    variants: list[str] = []
    if feat.default.value is not None:
        variants.append(str(feat.default.value))
    for v in feat.values:
        if v not in variants:
            variants.append(v)

    if enc.cone_unsupported([feature_name]):
        return [], [f"skipped unreachable variant check for {feature_name}: unsupported rules"]

    term = enc.served(feature_name)
    buckets = enc.domains.bucket_constraints()
    unreachable: list[str] = []
    notes: list[str] = []
    for var in variants:
        vconst = term.value_const(var)
        if vconst is None:
            unreachable.append(var)
            continue
        qr = run_query(
            [*buckets, z3.And(term.enabled, term.value == vconst)],
            timeout_ms=timeout_ms,
        )
        if qr.status == "unknown":
            notes.append(f"timeout checking variant {feature_name}/{var}")
        elif qr.status == "unsat":
            unreachable.append(var)
    return unreachable, notes


def impossible_segments(
    enc: Encoding,
    *,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> tuple[list[int], list[str]]:
    """Return sorted segment IDs whose rules can match no possible user."""
    impossible: list[int] = []
    notes: list[str] = []
    buckets = enc.domains.bucket_constraints()

    for seg_id in sorted(enc.config.segments):
        if enc._segment_unsupported.get(seg_id):
            seg_name = enc.config.segments[seg_id].name
            notes.append(f"skipped impossible segment check for {seg_name}: unsupported rules")
            continue
        qr = run_query([*buckets, enc.segment_match(seg_id)], timeout_ms=timeout_ms)
        if qr.status == "unknown":
            seg_name = enc.config.segments[seg_id].name
            notes.append(f"timeout checking segment {seg_name}")
        elif qr.status == "unsat":
            impossible.append(seg_id)
    return impossible, notes

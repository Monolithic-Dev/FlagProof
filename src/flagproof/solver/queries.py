"""Z3 solver queries for invariant proving and reachable state enumeration."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import z3

from flagproof.config.model import ServeState
from flagproof.constants import MAX_REACHABLE_STATES, SOLVER_TIMEOUT_MS, UnknownReason, Verdict
from flagproof.invariants.compile import compile_invariant_violation, invariant_features
from flagproof.invariants.schema import Invariant, has_atoms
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

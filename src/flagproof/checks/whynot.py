"""Minimal trait-change counterfactual ('why-not') queries with replay confirmation (U5 / FR-31)."""

from __future__ import annotations

from typing import Any, cast

import z3
from pydantic import BaseModel, Field

from flagproof.config.hashing import DEMO_ENVIRONMENT_KEY, identity_key, percentage_bucket
from flagproof.config.model import ConfigModel, Coverage, ServeState
from flagproof.constants import SOLVER_TIMEOUT_MS
from flagproof.engine.replay import DecidedByEntry, explain_decided_by, replay_user
from flagproof.errors import UsageError
from flagproof.invariants.compile import compile_expr
from flagproof.invariants.schema import AllExpr, FeatureAtom
from flagproof.solver.domains import Domains, TraitSpec, coerce_constant
from flagproof.solver.encode import Encoding, encode_config
from flagproof.solver.queries import run_query
from flagproof.solver.witness import _extract_traits


class TraitFlip(BaseModel):
    trait: str
    from_value: Any
    to_value: Any


class WhyNotFix(BaseModel):
    changes: list[TraitFlip] = Field(default_factory=list)
    new_traits: dict[str, Any] = Field(default_factory=dict)
    confirmed_by_engine: bool = True


class WhyNotResult(BaseModel):
    schema_id: str = Field(default="flagproof.whynot/1", alias="schema")
    feature: str
    wanted_state: str
    actual_state: ServeState
    already_satisfied: bool = False
    blocking_rule: DecidedByEntry | None = None
    one_trait_fixes: list[WhyNotFix] = Field(default_factory=list)
    best_multi_fix: WhyNotFix | None = None
    coverage: Coverage

    model_config = {"populate_by_name": True}


def _wanted_formula(enc: Encoding, feature: str, wanted_state: str) -> z3.BoolRef:
    low = wanted_state.strip().lower()
    if low in ("on", "enabled", "true"):
        atom = FeatureAtom(feature=feature, enabled=True)
        return compile_expr(enc, atom)
    if low in ("off", "disabled", "false"):
        atom = FeatureAtom(feature=feature, enabled=False)
        return compile_expr(enc, atom)
    return compile_expr(
        enc,
        AllExpr(
            all=[
                FeatureAtom(feature=feature, enabled=True),
                FeatureAtom(feature=feature, serves=wanted_state),
            ]
        ),
    )


def _matches_wanted(st: ServeState, wanted_state: str) -> bool:
    low = wanted_state.strip().lower()
    if low in ("on", "enabled", "true"):
        return st.enabled is True
    if low in ("off", "disabled", "false"):
        return st.enabled is False
    return st.enabled is True and str(st.value) == wanted_state


def _trait_equals_z3(enc: Encoding, name: str, raw_val: Any) -> z3.BoolRef | None:
    if name not in enc.domains.val:
        return None
    spec = enc.domains.trait_specs[name]
    isset_v = enc.domains.isset[name]
    val_v = enc.domains.val[name]
    if raw_val is None:
        return cast(z3.BoolRef, z3.Not(isset_v))
    if spec.type == "bool" and isinstance(raw_val, bool):
        return cast(z3.BoolRef, z3.And(isset_v, val_v == z3.BoolVal(raw_val)))
    if spec.type == "int" and isinstance(raw_val, int) and not isinstance(raw_val, bool):
        return cast(z3.BoolRef, z3.And(isset_v, val_v == z3.IntVal(raw_val)))
    if spec.type == "float" and isinstance(raw_val, (int, float)) and not isinstance(raw_val, bool):
        return cast(z3.BoolRef, z3.And(isset_v, val_v == z3.RealVal(repr(float(raw_val)))))
    if spec.type == "string":
        c = coerce_constant(spec, str(raw_val))
        if c is None:
            return None
        return cast(z3.BoolRef, z3.And(isset_v, val_v == enc.domains.string_const(name, str(c))))
    return None


def why_not(
    config: ConfigModel,
    traits: dict[str, Any],
    identifier: str,
    feature: str,
    wanted_state: str,
    *,
    declared_traits: dict[str, TraitSpec] | None = None,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> WhyNotResult:
    """Compute blocking rule, all minimal 1-trait changes, and best multi-trait fix."""
    if feature not in config.features:
        raise UsageError(f"Unknown feature {feature!r}", path="feature")

    actual = replay_user(config, traits, identifier)[feature]
    decided = explain_decided_by(config, traits, identifier).get(feature)

    domains = Domains.from_config(config, declared=declared_traits)
    enc = encode_config(config, domains=domains)
    cov = enc.coverage()

    if _matches_wanted(actual, wanted_state):
        return WhyNotResult(
            feature=feature,
            wanted_state=wanted_state,
            actual_state=actual,
            already_satisfied=True,
            blocking_rule=decided,
            coverage=cov,
        )

    raw_api_key: Any = config.raw.get("api_key") if config.raw else None
    env_key = str(raw_api_key) if raw_api_key else DEMO_ENVIRONMENT_KEY
    ik = identity_key(env_key, identifier)

    # Fix all bucket variables to the concrete identifier's buckets
    fixed_buckets: list[z3.BoolRef] = []
    for k, b_var in enc.domains.buckets.items():
        b_val = percentage_bucket(k, ik)
        fixed_buckets.append(cast(z3.BoolRef, b_var == z3.RealVal(repr(b_val))))

    wanted_f = _wanted_formula(enc, feature, wanted_state)
    all_traits = sorted(enc.domains.val)

    # Hold each candidate trait free one by one
    one_trait_fixes: list[WhyNotFix] = []
    for t_target in all_traits:
        other_fixed: list[z3.BoolRef] = []
        for t_other in all_traits:
            if t_other == t_target:
                continue
            eq = _trait_equals_z3(enc, t_other, traits.get(t_other))
            if eq is not None:
                other_fixed.append(eq)
        cur_eq = _trait_equals_z3(enc, t_target, traits.get(t_target))
        diff_cur = [cast(z3.BoolRef, z3.Not(cur_eq))] if cur_eq is not None else []
        qr = run_query(
            [*fixed_buckets, *other_fixed, *diff_cur, wanted_f],
            timeout_ms=timeout_ms,
        )
        if qr.status == "sat" and qr.model is not None:
            new_tr = _extract_traits(enc, qr.model)
            # Keep original unconstrained user traits intact when non-target
            merged_traits = dict(traits)
            merged_traits[t_target] = new_tr.get(t_target)
            replay_res = replay_user(config, merged_traits, identifier)[feature]
            if _matches_wanted(replay_res, wanted_state):
                one_trait_fixes.append(
                    WhyNotFix(
                        changes=[
                            TraitFlip(
                                trait=t_target,
                                from_value=traits.get(t_target),
                                to_value=merged_traits.get(t_target),
                            )
                        ],
                        new_traits=merged_traits,
                        confirmed_by_engine=True,
                    )
                )

    # Multi-trait minimal distance search via Z3 Optimize
    best_multi: WhyNotFix | None = None
    if not one_trait_fixes:
        opt = z3.Optimize()
        opt.set("timeout", timeout_ms)
        for c in [*fixed_buckets, wanted_f]:
            opt.add(c)
        penalties: list[z3.ArithRef] = []
        for t_name in all_traits:
            eq = _trait_equals_z3(enc, t_name, traits.get(t_name))
            if eq is not None:
                penalties.append(z3.If(eq, 0, 1))
        if penalties:
            opt.minimize(z3.Sum(penalties))
        if opt.check() == z3.sat:
            cand_tr = _extract_traits(enc, opt.model())
            merged = dict(traits)
            changes: list[TraitFlip] = []
            for t_name in all_traits:
                if cand_tr.get(t_name) != traits.get(t_name) and t_name in cand_tr:
                    changes.append(
                        TraitFlip(
                            trait=t_name,
                            from_value=traits.get(t_name),
                            to_value=cand_tr[t_name],
                        )
                    )
                    merged[t_name] = cand_tr[t_name]
            replay_m = replay_user(config, merged, identifier)[feature]
            if _matches_wanted(replay_m, wanted_state) and changes:
                best_multi = WhyNotFix(
                    changes=changes,
                    new_traits=merged,
                    confirmed_by_engine=True,
                )
    else:
        best_multi = one_trait_fixes[0]

    return WhyNotResult(
        feature=feature,
        wanted_state=wanted_state,
        actual_state=actual,
        already_satisfied=False,
        blocking_rule=decided,
        one_trait_fixes=one_trait_fixes,
        best_multi_fix=best_multi,
        coverage=cov,
    )

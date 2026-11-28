"""Concrete witness extraction and deterministic identifier search."""

from __future__ import annotations

from typing import Any

import z3

from flagproof.config.hashing import DEMO_ENVIRONMENT_KEY, identity_key, percentage_bucket
from flagproof.config.model import BucketNote, Witness
from flagproof.constants import WITNESS_SEARCH_MAX_ATTEMPTS
from flagproof.solver.encode import Encoding


def _eval_in_model(model: z3.ModelRef, expr: z3.ExprRef) -> z3.ExprRef:
    target = expr if expr.ctx == model.ctx else expr.translate(model.ctx)
    return model.eval(target, model_completion=True)


def _eval_rat_float(expr: z3.ExprRef) -> float:
    if isinstance(expr, z3.RatNumRef):
        return float(expr.as_fraction())
    if isinstance(expr, z3.IntNumRef):
        return float(expr.as_long())
    try:
        return float(str(expr))
    except ValueError:
        return 0.0


def _find_cell(
    x: float,
    thresholds: set[float],
    mode: str,
) -> tuple[float, float]:
    cuts = sorted(thresholds | {0.0, 100.0})
    if mode == "mv":
        for i in range(len(cuts) - 1):
            lo, hi = cuts[i], cuts[i + 1]
            if lo <= x < hi:
                return (lo, hi)
        return (cuts[-2], cuts[-1])
    # PERCENTAGE_SPLIT uses <= semantics: [0, 0] if 0 in thresholds, then (0, t1], (t1, t2]...
    if 0.0 in thresholds and x <= 0.0:
        return (0.0, 0.0)
    zero_split = 0.0 in thresholds
    for i in range(len(cuts) - 1):
        lo, hi = cuts[i], cuts[i + 1]
        in_cell = (0.0 <= x <= hi) if (lo == 0.0 and not zero_split) else (lo < x <= hi)
        if in_cell:
            return (lo, hi)
    return (cuts[-2], cuts[-1])


def _cell_contains(
    val: float,
    cell: tuple[float, float],
    mode: str,
    thresholds: set[float],
) -> bool:
    lo, hi = cell
    if mode == "mv":
        return lo <= val < hi
    if lo == hi:
        return val == lo
    if lo == 0.0 and 0.0 not in thresholds:
        return 0.0 <= val <= hi
    return lo < val <= hi


def _extract_traits(enc: Encoding, model: z3.ModelRef) -> dict[str, str | int | float | bool]:
    traits: dict[str, str | int | float | bool] = {}
    for name in sorted(enc.domains.val):
        if name.startswith("__"):
            continue
        isset_eval = _eval_in_model(model, enc.domains.isset[name])
        if not z3.is_true(isset_eval):
            continue
        spec = enc.domains.trait_specs[name]
        val_eval = _eval_in_model(model, enc.domains.val[name])
        if spec.type == "bool":
            traits[name] = z3.is_true(val_eval)
        elif spec.type == "int":
            traits[name] = val_eval.as_long() if isinstance(val_eval, z3.IntNumRef) else 0
        elif spec.type == "float":
            traits[name] = _eval_rat_float(val_eval)
        else:
            sort_info = enc.domains.string_sorts[name]
            lit = sort_info.to_literal.get(str(val_eval), "__other__")
            traits[name] = "other-value" if lit == "__other__" else lit
    return traits


def _rule_description(enc: Encoding, key: int | str, cell: tuple[float, float]) -> str:
    lo, hi = cell
    if isinstance(key, int) and key in enc.config.segments:
        seg = enc.config.segments[key]
        if lo == 0.0:
            return f"{seg.name}: split <= {hi:g}"
        return f"{seg.name}: {lo:g} < split <= {hi:g}"
    return f"bucket {key}: [{lo:g}, {hi:g}]"


def _relevant_bucket_keys(enc: Encoding, features: list[str]) -> list[int | str]:
    seg_ids: set[int] = set()
    state_ids: set[int | str] = set()
    target_features = [f for f in features if f in enc.config.features]
    if not target_features:
        return sorted(enc.domains.buckets, key=str)

    for fname in target_features:
        feat = enc.config.features[fname]
        state_ids.add(feat.state_id)
        for ov in feat.overrides:
            seg_ids.add(ov.segment_id)
            if ov.state_id is not None:
                state_ids.add(ov.state_id)

    relevant: list[int | str] = []
    for k in sorted(enc.domains.buckets, key=str):
        if k in seg_ids or k in state_ids:
            relevant.append(k)
    return relevant


def build_witness(
    enc: Encoding,
    model: z3.ModelRef,
    features: list[str],
    *,
    max_attempts: int = WITNESS_SEARCH_MAX_ATTEMPTS,
    extra_thresholds: dict[int | str, set[float]] | None = None,
) -> Witness:
    """Build a deterministic concrete Witness user from a Z3 satisfying model."""
    traits = _extract_traits(enc, model)
    relevant_keys = _relevant_bucket_keys(enc, features)
    if extra_thresholds:
        for k in sorted(extra_thresholds, key=str):
            if k in enc.domains.buckets and k not in relevant_keys:
                relevant_keys.append(k)

    merged_thresholds: dict[int | str, set[float]] = {
        k: set(v) for k, v in enc.bucket_thresholds.items()
    }
    if extra_thresholds:
        for k, vals in extra_thresholds.items():
            merged_thresholds.setdefault(k, set()).update(vals)

    cells: dict[int | str, tuple[float, float]] = {}
    modes: dict[int | str, str] = {}
    for k in relevant_keys:
        b_var = enc.domains.buckets[k]
        x_val = _eval_rat_float(_eval_in_model(model, b_var))
        mode = enc.bucket_modes.get(k, "split")
        thresholds = merged_thresholds.get(k, set())
        cells[k] = _find_cell(x_val, thresholds, mode)
        modes[k] = mode

    if not relevant_keys:
        return Witness(traits=traits, identifier="fp-witness-000001", buckets={}, served={})

    raw_api_key: Any = enc.config.raw.get("api_key") if enc.config.raw else None
    env_key = str(raw_api_key) if raw_api_key else DEMO_ENVIRONMENT_KEY

    for n in range(1, max_attempts + 1):
        ident = f"fp-witness-{n:06d}"
        ik = identity_key(env_key, ident)
        candidate_vals: dict[int | str, float] = {}
        ok = True
        for k in relevant_keys:
            bval = percentage_bucket(k, ik)
            thresholds = merged_thresholds.get(k, set())
            if not _cell_contains(bval, cells[k], modes[k], thresholds):
                ok = False
                break
            candidate_vals[k] = bval
        if ok:
            notes = {
                str(k): BucketNote(
                    value=candidate_vals[k],
                    cell=cells[k],
                    rule=_rule_description(enc, k, cells[k]),
                )
                for k in relevant_keys
            }
            return Witness(traits=traits, identifier=ident, buckets=notes, served={})

    unmatched_notes = {
        str(k): BucketNote(
            value=_eval_rat_float(_eval_in_model(model, enc.domains.buckets[k])),
            cell=cells[k],
            rule=_rule_description(enc, k, cells[k]),
        )
        for k in relevant_keys
    }
    return Witness(traits=traits, identifier=None, buckets=unmatched_notes, served={})

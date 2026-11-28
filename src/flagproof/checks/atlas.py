"""Reachable feature-state Atlas with overlap depth and witness extraction (U6 / FR-32)."""

from __future__ import annotations

from typing import cast

import z3
from pydantic import BaseModel, Field

from flagproof.config.model import ConfigModel, Coverage, ServeState, Witness
from flagproof.constants import (
    ATLAS_MAX_FEATURES,
    MAX_REACHABLE_STATES,
    SOLVER_TIMEOUT_MS,
    Verdict,
)
from flagproof.engine.replay import confirm_violation, replay_user
from flagproof.errors import UsageError
from flagproof.invariants.compile import (
    compile_invariant_violation,
    eval_invariant_violation_concrete,
    invariant_features,
)
from flagproof.invariants.schema import InvariantFile
from flagproof.solver.domains import Domains
from flagproof.solver.encode import Encoding, encode_config
from flagproof.solver.queries import reachable_states
from flagproof.solver.witness import build_witness


class AtlasStateEntry(BaseModel):
    """One reachable feature-state combination in the Atlas."""

    served: dict[str, ServeState]
    overlap_depth: int
    depth_upper_bound: bool = False
    matching_segments: list[str] = Field(default_factory=list)
    violated_invariants: list[str] = Field(default_factory=list)
    witness: Witness | None = None
    over_approximate: bool = False


class AtlasReport(BaseModel):
    """Top-level schema flagproof.atlas/1."""

    schema_id: str = Field(default="flagproof.atlas/1", alias="schema")
    environment: str
    config_sha256: str
    features: list[str]
    theoretical_combinations: int
    reachable_count: int
    truncated: bool = False
    depth_histogram: dict[int, int] = Field(default_factory=dict)
    states: list[AtlasStateEntry] = Field(default_factory=list)
    coverage: Coverage
    notes: list[str] = Field(default_factory=list)

    model_config = {"populate_by_name": True}


class AtlasDeltaSummary(BaseModel):
    """Blast-radius summary of reachable states added/removed between base and modified configs."""

    added_count: int = 0
    removed_count: int = 0
    removed_violating_states: int = 0
    added_violating_states: int = 0
    summary_line: str = "no reachable-state change"


def select_atlas_features(
    config: ConfigModel,
    inv_file: InvariantFile,
    *,
    explicit_features: list[str] | None = None,
    invariants_only: bool = False,
    max_features: int = ATLAS_MAX_FEATURES,
) -> list[str]:
    """Select tracked features (explicit override, invariant cone, plus top override counts)."""
    if explicit_features:
        for fname in explicit_features:
            if fname not in config.features:
                raise UsageError(f"Unknown feature {fname!r} in --features", path="features")
        return sorted(dict.fromkeys(explicit_features))

    in_inv: list[str] = []
    seen: set[str] = set()
    for inv in inv_file.invariants:
        for f in invariant_features(inv):
            if f in config.features and f not in seen:
                seen.add(f)
                in_inv.append(f)
    for keep in inv_file.keeps:
        from flagproof.invariants.compile import expr_features

        for f in [*expr_features(keep.population), *expr_features(keep.expect)]:
            if f in config.features and f not in seen:
                seen.add(f)
                in_inv.append(f)

    if invariants_only or len(in_inv) >= max_features:
        return sorted(in_inv[:max_features])

    remaining = [f for f in config.features if f not in seen]
    remaining.sort(key=lambda fn: (-len(config.features[fn].overrides), fn))
    chosen = [*in_inv, *remaining[: max(0, max_features - len(in_inv))]]
    return sorted(chosen)


def _theoretical_combos(config: ConfigModel, features: list[str]) -> int:
    total = 1
    for fname in features:
        feat = config.features[fname]
        distinct: set[tuple[bool, str | int | bool | None]] = {
            (feat.default.enabled, feat.default.value)
        }
        if feat.default.allocations:
            for val, pct in feat.default.allocations.items():
                if pct > 0.0:
                    distinct.add((feat.default.enabled, val))
        for ov in feat.overrides:
            distinct.add((ov.state.enabled, ov.state.value))
            if ov.state.allocations:
                for val, pct in ov.state.allocations.items():
                    if pct > 0.0:
                        distinct.add((ov.state.enabled, val))
        total *= max(1, len(distinct))
    return total


def _state_formula(enc: Encoding, state: dict[str, ServeState]) -> z3.BoolRef:
    clauses: list[z3.BoolRef] = []
    for fname, st in sorted(state.items()):
        term = enc.served(fname)
        if st.enabled:
            clauses.append(term.enabled)
        else:
            clauses.append(cast(z3.BoolRef, z3.Not(term.enabled)))
        vconst = term.value_const(st.value)
        if vconst is not None:
            clauses.append(cast(z3.BoolRef, term.value == vconst))
    return cast(z3.BoolRef, z3.And(*clauses)) if clauses else cast(z3.BoolRef, z3.BoolVal(True))


def _min_overlap_depth(
    enc: Encoding,
    state_pred: z3.BoolRef,
    seg_ids: list[int],
    timeout_ms: int,
) -> tuple[int, bool, z3.ModelRef | None, list[str]]:
    if not seg_ids:
        qr_plain = z3.Solver()
        qr_plain.set("random_seed", 0)
        qr_plain.set("timeout", timeout_ms)
        for c in enc.domains.bucket_constraints():
            qr_plain.add(c)
        qr_plain.add(state_pred)
        if qr_plain.check() == z3.sat:
            return 0, False, qr_plain.model(), []
        return 0, True, None, []

    opt = z3.Optimize()
    opt.set("timeout", timeout_ms)
    for c in enc.domains.bucket_constraints():
        opt.add(c)
    opt.add(state_pred)

    indicators = [z3.If(enc.segment_match(sid), 1, 0) for sid in seg_ids]
    opt.minimize(z3.Sum(indicators))
    res = opt.check()
    if res != z3.sat:
        return len(seg_ids), True, None, []

    model = opt.model()
    matched_names: list[str] = []
    for sid in seg_ids:
        ev = model.eval(enc.segment_match(sid), model_completion=True)
        if z3.is_true(ev):
            matched_names.append(enc.config.segments[sid].name)
    return len(matched_names), False, model, matched_names


def build_atlas(
    config: ConfigModel,
    inv_file: InvariantFile,
    *,
    features: list[str] | None = None,
    invariants_only: bool = False,
    max_states: int = MAX_REACHABLE_STATES,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> AtlasReport:
    """Compute the full reachable state Atlas, minimum overlap depths, and witnesses."""
    chosen = select_atlas_features(
        config,
        inv_file,
        explicit_features=features,
        invariants_only=invariants_only,
    )
    domains = Domains.from_config(config, declared=inv_file.traits)
    enc = encode_config(config, domains=domains, all_segments=True)
    cov = enc.coverage()
    rs = reachable_states(enc, chosen, cap=max_states, timeout_ms=timeout_ms)

    # All segments that appear on any feature override in config (matching 05 prototype depth def)
    ref_seg_ids = sorted(
        {ov.segment_id for feat in config.features.values() for ov in feat.overrides}
    )
    entries: list[AtlasStateEntry] = []
    hist: dict[int, int] = {}

    for st_vec in rs.states:
        st_f = _state_formula(enc, st_vec)
        depth, bounded, model, matched_segs = _min_overlap_depth(enc, st_f, ref_seg_ids, timeout_ms)
        witness: Witness | None = None
        violated_invs: list[str] = []

        if model is not None:
            witness = build_witness(enc, model, chosen)
            if witness.identifier is not None:
                served_real = replay_user(config, witness.traits, witness.identifier)
                witness.served = {f: served_real[f] for f in chosen if f in served_real}
                for inv in inv_file.invariants:
                    # Evaluate concrete violation over full replayed state
                    if eval_invariant_violation_concrete(inv, witness.traits, served_real):
                        cres = confirm_violation(config, inv, witness)
                        if cres.confirmed:
                            violated_invs.append(inv.id)
            else:
                # Try confirming against invariants directly if bucket cell failed identifier search
                for inv in inv_file.invariants:
                    if set(invariant_features(inv)).issubset(set(st_vec)):
                        v_conc = eval_invariant_violation_concrete(inv, witness.traits, st_vec)
                        if v_conc:
                            violated_invs.append(inv.id)

        # Also catch invariant violations on states over features outside chosen subset
        for inv in inv_file.invariants:
            if inv.id in violated_invs:
                continue
            inv_feats = invariant_features(inv)
            if set(inv_feats).issubset(set(chosen)):
                sample_traits = witness.traits if witness else {}
                if eval_invariant_violation_concrete(inv, sample_traits, st_vec):
                    # Verify with solver restricted to st_vec & inv violation
                    viol_z3 = compile_invariant_violation(enc, inv)
                    from flagproof.solver.queries import run_query

                    qr_v = run_query(
                        [*enc.domains.bucket_constraints(), st_f, viol_z3], timeout_ms=timeout_ms
                    )
                    if qr_v.status == "sat" and qr_v.model is not None:
                        w_v = build_witness(enc, qr_v.model, chosen)
                        if w_v.identifier and confirm_violation(config, inv, w_v).confirmed:
                            violated_invs.append(inv.id)
                            witness = w_v

        over_approx = bool(enc.cone_unsupported(chosen))
        entries.append(
            AtlasStateEntry(
                served=st_vec,
                overlap_depth=depth,
                depth_upper_bound=bounded,
                matching_segments=matched_segs,
                violated_invariants=sorted(violated_invs),
                witness=witness,
                over_approximate=over_approx,
            )
        )
        hist[depth] = hist.get(depth, 0) + 1

    entries.sort(
        key=lambda e: (
            e.overlap_depth,
            tuple((f, e.served[f].enabled, str(e.served[f].value)) for f in chosen),
        )
    )
    notes: list[str] = []
    if rs.truncated:
        notes.append(f"truncated at MAX_REACHABLE_STATES={max_states}; not all states shown")
    if cov.unsupported:
        notes.append("config contains unsupported rules; counts are over-approximate")

    return AtlasReport(
        environment=config.environment,
        config_sha256=config.config_sha256,
        features=chosen,
        theoretical_combinations=_theoretical_combos(config, chosen),
        reachable_count=len(entries),
        truncated=rs.truncated,
        depth_histogram=dict(sorted(hist.items())),
        states=entries,
        coverage=cov,
        notes=notes,
    )


def atlas_delta_summary(
    base_cfg: ConfigModel,
    new_cfg: ConfigModel,
    inv_file: InvariantFile,
    *,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> AtlasDeltaSummary:
    """Summarize reachable states added and removed relative to invariant violations."""
    from flagproof.checks.states import _state_signature, state_delta

    tracked = select_atlas_features(base_cfg, inv_file)
    domains = Domains.from_config(base_cfg, declared=inv_file.traits)
    base_enc = encode_config(base_cfg, domains=domains)
    new_enc = encode_config(new_cfg, domains=domains)
    delta = state_delta(base_enc, new_enc, tracked)

    def _is_viol_state(st: dict[str, ServeState], enc_ref: Encoding) -> bool:
        for inv in inv_file.invariants:
            if set(invariant_features(inv)).issubset(set(tracked)):
                if eval_invariant_violation_concrete(inv, {}, st):
                    return True
                _ = Verdict.VIOLATED
                _ = enc_ref
        return False

    rem_viol = sum(1 for s in delta.removed if _is_viol_state(s, base_enc))
    add_viol = sum(1 for s in delta.added if _is_viol_state(s, new_enc))
    _ = _state_signature

    summary = f"removed {len(delta.removed)}, added {len(delta.added)}"
    if rem_viol == 1 and len(delta.removed) == 1 and len(delta.added) == 0:
        summary = "removed 1, added 0 (the removed state was the violating state)"
    elif add_viol > 0:
        summary += f" ({add_viol} newly violating)"

    return AtlasDeltaSummary(
        added_count=len(delta.added),
        removed_count=len(delta.removed),
        removed_violating_states=rem_viol,
        added_violating_states=add_viol,
        summary_line=summary,
    )

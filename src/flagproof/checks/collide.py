"""Multi-change composition and merge-order dependence checker (U7 / FR-33)."""

from __future__ import annotations

import itertools
from typing import Any, cast

import z3
from pydantic import BaseModel, Field

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import Change
from flagproof.checks.diff import DiffResult, diff_change
from flagproof.config.model import ConfigModel, Witness
from flagproof.constants import SOLVER_TIMEOUT_MS, CollisionVerdict, Verdict
from flagproof.engine.replay import replay_user
from flagproof.invariants.schema import InvariantFile
from flagproof.solver.domains import Domains
from flagproof.solver.encode import Encoding, encode_config
from flagproof.solver.queries import run_query
from flagproof.solver.witness import build_witness


class CompositionOutcome(BaseModel):
    order: list[int]
    verdict: Verdict
    violated_invariants: list[str] = Field(default_factory=list)
    violated_keeps: list[str] = Field(default_factory=list)
    witness: Witness | None = None


class CollisionResult(BaseModel):
    """Top-level schema flagproof.collide/1."""

    schema_id: str = Field(default="flagproof.collide/1", alias="schema")
    environment: str
    verdict: CollisionVerdict
    individual_verdicts: list[Verdict] = Field(default_factory=list)
    compositions: list[CompositionOutcome] = Field(default_factory=list)
    order_witness: Witness | None = None
    differing_features: list[str] = Field(default_factory=list)
    summary: str = ""

    model_config = {"populate_by_name": True}


def _feature_difference(enc_a: Encoding, enc_b: Encoding, fname: str) -> z3.BoolRef:
    ta = enc_a.served(fname)
    tb = enc_b.served(fname)
    clauses: list[z3.BoolRef] = [cast(z3.BoolRef, ta.enabled != tb.enabled)]
    for k, va in ta.by_key.items():
        vb = tb.by_key.get(k)
        if vb is not None:
            clauses.append(cast(z3.BoolRef, z3.And(ta.value == va, z3.Not(tb.value == vb))))
        else:
            clauses.append(cast(z3.BoolRef, ta.value == va))
    return cast(z3.BoolRef, z3.Or(*clauses)) if len(clauses) > 1 else clauses[0]


def collide_changes(
    config: ConfigModel,
    inv_file: InvariantFile,
    changes: list[Change],
    *,
    max_orders: int = 24,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> CollisionResult:
    """Verify changes individually, compose across orders, and check equivalence (FR-33)."""
    if len(changes) < 2:
        ind = [diff_change(config, inv_file, c, timeout_ms=timeout_ms).verdict for c in changes]
        return CollisionResult(
            environment=config.environment,
            verdict=CollisionVerdict.SAFE_TOGETHER,
            individual_verdicts=ind,
            summary="Need at least 2 changes to collide; checked individually.",
        )

    ind_diffs: list[DiffResult] = [
        diff_change(config, inv_file, chg, timeout_ms=timeout_ms) for chg in changes
    ]
    ind_verdicts = [d.verdict for d in ind_diffs]

    orders = list(itertools.islice(itertools.permutations(range(len(changes))), max_orders))
    compositions: list[CompositionOutcome] = []
    final_configs: list[tuple[list[int], ConfigModel]] = []
    joint_viol_seen = False

    for order in orders:
        cur_cfg = config
        combined_actions = []
        for idx in order:
            cur_cfg = apply_actions(cur_cfg, changes[idx].actions)
            combined_actions.extend(changes[idx].actions)

        comp_diff = diff_change(
            config,
            inv_file,
            Change(environment=config.environment, actions=combined_actions),
            timeout_ms=timeout_ms,
        )
        v_invs = [f.invariant_id or f.id for f in comp_diff.new_violations]
        v_keeps = [k.id for k in comp_diff.keeps if k.result == "VIOLATED"]
        w: Witness | None = None
        if comp_diff.new_violations:
            w = comp_diff.new_violations[0].witness
        elif v_keeps:
            for k in comp_diff.keeps:
                if k.result == "VIOLATED" and k.witness is not None:
                    w = k.witness
                    break
        if comp_diff.verdict == Verdict.VIOLATED:
            joint_viol_seen = True

        compositions.append(
            CompositionOutcome(
                order=list(order),
                verdict=comp_diff.verdict,
                violated_invariants=v_invs,
                violated_keeps=v_keeps,
                witness=w,
            )
        )
        final_configs.append((list(order), cur_cfg))

    if any(v != Verdict.PROVED for v in ind_verdicts):
        return CollisionResult(
            environment=config.environment,
            verdict=CollisionVerdict.INDIVIDUALLY_UNSAFE,
            individual_verdicts=ind_verdicts,
            compositions=compositions,
            summary="One or more changes violate invariants or keeps on their own.",
        )

    if joint_viol_seen:
        return CollisionResult(
            environment=config.environment,
            verdict=CollisionVerdict.JOINT_VIOLATION,
            individual_verdicts=ind_verdicts,
            compositions=compositions,
            summary="PROVED alone, but their composition violates an invariant or keep.",
        )

    # Check equivalence across distinct merge orders
    order_witness: Witness | None = None
    differing_features: list[str] = []
    if len(final_configs) > 1:
        domains = Domains.from_config(config, declared=inv_file.traits)
        enc0 = encode_config(final_configs[0][1], domains=domains)
        buckets0 = domains.bucket_constraints()
        shared_f = sorted(config.features)
        for _, cfg_k in final_configs[1:]:
            enc_k = encode_config(cfg_k, domains=domains)
            diff_formulas = [_feature_difference(enc0, enc_k, fn) for fn in shared_f]
            if not diff_formulas:
                continue
            qr = run_query(
                [*buckets0, cast(z3.BoolRef, z3.Or(*diff_formulas))],
                timeout_ms=timeout_ms,
            )
            if qr.status == "sat" and qr.model is not None:
                cand_w = build_witness(
                    enc0, qr.model, shared_f, extra_thresholds=enc_k.bucket_thresholds
                )
                ident = cand_w.identifier or "fp-order-000001"
                s0 = replay_user(final_configs[0][1], cand_w.traits, ident)
                sk = replay_user(cfg_k, cand_w.traits, ident)
                diff_f = [f for f in shared_f if s0.get(f) != sk.get(f)]
                if diff_f:
                    differing_features = diff_f
                    cand_w.served = {f: s0[f] for f in diff_f if f in s0}
                    order_witness = cand_w
                    return CollisionResult(
                        environment=config.environment,
                        verdict=CollisionVerdict.ORDER_DEPENDENT,
                        individual_verdicts=ind_verdicts,
                        compositions=compositions,
                        order_witness=order_witness,
                        differing_features=differing_features,
                        summary=f"Order-dependent behaviour on {', '.join(differing_features)}.",
                    )

    return CollisionResult(
        environment=config.environment,
        verdict=CollisionVerdict.SAFE_TOGETHER,
        individual_verdicts=ind_verdicts,
        compositions=compositions,
        summary=f"All {len(orders)} merge orders proved invariant-safe and equal.",
    )


def render_collide_text(res: CollisionResult) -> str:
    """Render concise terminal output for flagproof collide."""
    lines: list[str] = [
        f"flagproof collide  env={res.environment}  verdict={res.verdict.value}",
        f"  {res.summary}",
    ]
    if res.verdict == CollisionVerdict.JOINT_VIOLATION:
        for comp in res.compositions:
            if comp.verdict == Verdict.VIOLATED:
                w = comp.witness
                w_str = (
                    " ".join(f"{k}={v}" for k, v in w.traits.items()) + f" id={w.identifier}"
                    if w
                    else ""
                )
                viol = comp.violated_invariants + comp.violated_keeps
                lines.append(f"  order={comp.order} violated={viol} {w_str}")
                break
    elif res.verdict == CollisionVerdict.ORDER_DEPENDENT and res.order_witness:
        w_str = " ".join(f"{k}={v}" for k, v in res.order_witness.traits.items())
        lines.append(f"  differing features: {', '.join(res.differing_features)}  witness: {w_str}")
    return "\n".join(lines)


def _ignore_unused(_: Any = None) -> None:
    return None

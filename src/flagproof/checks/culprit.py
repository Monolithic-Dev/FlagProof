"""Behavioural diff, single-edit culprit attribution, and snapshot bisect (U8 / FR-34)."""

from __future__ import annotations

from typing import Any, cast

import z3
from pydantic import BaseModel, Field

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import Action
from flagproof.checks.verify import Finding, verify
from flagproof.config.model import ConfigModel, Witness
from flagproof.config.structdiff import diff_configs
from flagproof.constants import SOLVER_TIMEOUT_MS, EditRole, Verdict
from flagproof.engine.replay import replay_user
from flagproof.invariants.schema import InvariantFile
from flagproof.solver.domains import Domains
from flagproof.solver.encode import Encoding, encode_config
from flagproof.solver.queries import run_query
from flagproof.solver.witness import build_witness


class BehaviouralFeatureDelta(BaseModel):
    feature: str
    examples: list[dict[str, Any]] = Field(default_factory=list)


class EditAttribution(BaseModel):
    action: Action
    role: EditRole
    reproduces_violation: bool = False
    newly_violated_invariants: list[str] = Field(default_factory=list)
    affects_features: list[str] = Field(default_factory=list)


class BetweenDiffReport(BaseModel):
    """Result of flagproof diff --between OLD NEW."""

    schema_id: str = Field(default="flagproof.between/1", alias="schema")
    environment: str
    old_sha256: str
    new_sha256: str
    structural_edits: list[Action] = Field(default_factory=list)
    changed_features: list[BehaviouralFeatureDelta] = Field(default_factory=list)
    new_violations: list[Finding] = Field(default_factory=list)
    attributions: list[EditAttribution] = Field(default_factory=list)
    culprit_summary: str = ""

    model_config = {"populate_by_name": True}


class BisectResult(BaseModel):
    """Result of flagproof bisect --invariant I-NNN."""

    invariant_id: str
    good_index: int
    first_bad_index: int
    good_label: str
    first_bad_label: str
    solver_checks: int
    culprit_edits: list[Action] = Field(default_factory=list)
    culprit_summary: str = ""
    witness: Witness | None = None


def _feat_diff_formula(enc_a: Encoding, enc_b: Encoding, fname: str) -> z3.BoolRef:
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


def format_action_summary(action: Action) -> str:
    """Short human description of an atomic structural edit."""
    data = action.model_dump()
    kind = data.get("kind", "")
    if kind == "set_override_priority":
        return f"override {data['feature']}/{data['segment']} moved to priority {data['priority']}"
    if kind == "set_segment_override":
        srv = data.get("serve") or {}
        val = srv.get("value") if srv.get("value") is not None else srv.get("enabled")
        return f"override {data['feature']}/{data['segment']} set to {val}"
    if kind == "remove_segment_override":
        return f"override {data['feature']}/{data['segment']} removed"
    if kind == "set_environment_default":
        srv = data.get("serve") or {}
        val = srv.get("value") if srv.get("value") is not None else srv.get("enabled")
        return f"default {data['feature']} changed to {val}"
    if kind == "set_condition_value":
        return f"condition {data['segment']} {data['operator']} set to {data['value']}"
    if kind == "add_segment_condition":
        return f"condition added to {data['segment']}: {data['operator']} {data['value']}"
    return str(kind)


def behavioural_diff(
    old_cfg: ConfigModel,
    new_cfg: ConfigModel,
    inv_file: InvariantFile,
    *,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> BetweenDiffReport:
    """Compute structural edits, per-feature behavioural deltas, and single-edit culprits."""
    edits = diff_configs(old_cfg, new_cfg)
    domains = Domains.from_config(old_cfg, declared=inv_file.traits)
    enc_old = encode_config(old_cfg, domains=domains)
    enc_new = encode_config(new_cfg, domains=domains)
    buckets = [*domains.bucket_constraints(), *enc_new.domains.bucket_constraints()]

    changed_features: list[BehaviouralFeatureDelta] = []
    for fname in sorted(set(old_cfg.features) & set(new_cfg.features)):
        qr = run_query(
            [*buckets, _feat_diff_formula(enc_old, enc_new, fname)], timeout_ms=timeout_ms
        )
        if qr.status == "sat" and qr.model is not None:
            w = build_witness(
                enc_old, qr.model, [fname], extra_thresholds=enc_new.bucket_thresholds
            )
            ident = w.identifier or "fp-diff-000001"
            s_old = replay_user(old_cfg, w.traits, ident).get(fname)
            s_new = replay_user(new_cfg, w.traits, ident).get(fname)
            if s_old != s_new:
                changed_features.append(
                    BehaviouralFeatureDelta(
                        feature=fname,
                        examples=[
                            {
                                "traits": w.traits,
                                "before": s_old.model_dump() if s_old else None,
                                "after": s_new.model_dump() if s_new else None,
                            }
                        ],
                    )
                )

    base_doc = verify(old_cfg, inv_file, timeout_ms=timeout_ms)
    new_doc = verify(new_cfg, inv_file, timeout_ms=timeout_ms)
    base_viols = {
        f.invariant_id
        for f in base_doc.findings
        if f.verdict == Verdict.VIOLATED and f.invariant_id
    }
    new_viols = [
        f
        for f in new_doc.findings
        if f.verdict == Verdict.VIOLATED and f.invariant_id and f.invariant_id not in base_viols
    ]
    target_new_ids = {f.invariant_id for f in new_viols if f.invariant_id}

    attributions: list[EditAttribution] = []
    culprit_lines: list[str] = []
    changed_fnames = {cf.feature for cf in changed_features}

    for act in edits:
        try:
            solo_cfg = apply_actions(old_cfg, [act])
        except Exception:  # noqa: BLE001
            attributions.append(EditAttribution(action=act, role=EditRole.CONTRIBUTOR))
            continue

        solo_doc = verify(solo_cfg, inv_file, timeout_ms=timeout_ms)
        solo_new = [
            f.invariant_id
            for f in solo_doc.findings
            if f.verdict == Verdict.VIOLATED and f.invariant_id and f.invariant_id not in base_viols
        ]
        reproduces = bool(target_new_ids and target_new_ids.issubset(set(solo_new)))
        # Check which changed features this edit alters
        act_data = act.model_dump()
        aff = [act_data["feature"]] if act_data.get("feature") in changed_fnames else []
        role = EditRole.CULPRIT if reproduces else EditRole.CONTRIBUTOR
        if reproduces:
            culprit_lines.append(format_action_summary(act))
        attributions.append(
            EditAttribution(
                action=act,
                role=role,
                reproduces_violation=reproduces,
                newly_violated_invariants=solo_new,
                affects_features=aff,
            )
        )

    summary = (
        f"culprit: {culprit_lines[0]}"
        if culprit_lines
        else (
            f"{len(edits)} edit(s) across {len(changed_features)} feature(s)"
            if edits
            else "no behavioural change"
        )
    )

    return BetweenDiffReport(
        environment=new_cfg.environment,
        old_sha256=old_cfg.config_sha256,
        new_sha256=new_cfg.config_sha256,
        structural_edits=edits,
        changed_features=changed_features,
        new_violations=new_viols,
        attributions=attributions,
        culprit_summary=summary,
    )


def bisect_snapshots(
    snapshots: list[tuple[str, ConfigModel]],
    inv_file: InvariantFile,
    invariant_id: str,
    *,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> BisectResult:
    """Binary-search chronologically ordered (label, ConfigModel) snapshots for first violation."""
    if len(snapshots) < 2:
        from flagproof.errors import UsageError

        raise UsageError("Need at least 2 snapshots to run bisect.", path="snapshots")

    target_inv_only = inv_file.model_copy(
        update={"invariants": [i for i in inv_file.invariants if i.id == invariant_id]}
    )
    if not target_inv_only.invariants:
        from flagproof.errors import UsageError

        raise UsageError(f"Unknown invariant id {invariant_id!r}", path="invariant")

    lo = 0
    hi = len(snapshots) - 1
    checks = 0
    bad_witness: Witness | None = None

    while lo + 1 < hi:
        mid = (lo + hi) // 2
        doc = verify(snapshots[mid][1], target_inv_only, timeout_ms=timeout_ms)
        checks += 1
        f0 = doc.findings[0]
        if f0.verdict == Verdict.VIOLATED:
            hi = mid
            bad_witness = f0.witness
        else:
            lo = mid

    if bad_witness is None:
        doc_hi = verify(snapshots[hi][1], target_inv_only, timeout_ms=timeout_ms)
        if doc_hi.findings:
            bad_witness = doc_hi.findings[0].witness

    good_label, good_cfg = snapshots[lo]
    bad_label, bad_cfg = snapshots[hi]
    bdiff = behavioural_diff(good_cfg, bad_cfg, target_inv_only, timeout_ms=timeout_ms)

    return BisectResult(
        invariant_id=invariant_id,
        good_index=lo,
        first_bad_index=hi,
        good_label=good_label,
        first_bad_label=bad_label,
        solver_checks=checks,
        culprit_edits=bdiff.structural_edits,
        culprit_summary=bdiff.culprit_summary,
        witness=bad_witness,
    )

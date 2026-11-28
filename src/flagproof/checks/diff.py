"""Change diff verification (actions + invariants + keeps + state delta)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import Change
from flagproof.checks.exposure import ExposureReport, compute_exposure
from flagproof.checks.fixprove import FixResult, generate_fixes
from flagproof.checks.states import StateDelta, state_delta
from flagproof.checks.verify import Finding, verify
from flagproof.config.model import ConfigModel, Coverage, Witness
from flagproof.constants import SOLVER_TIMEOUT_MS, Tier, Verdict
from flagproof.errors import UsageError
from flagproof.invariants.compile import invariant_features
from flagproof.invariants.schema import InvariantFile
from flagproof.receipt import (
    Receipt,
    ReceiptInvariant,
    ReceiptKeep,
    build_receipt,
    canonical_hash_obj,
    save_receipt,
)
from flagproof.solver.domains import Domains
from flagproof.solver.encode import encode_config
from flagproof.solver.queries import keep_absolute, preserve_check


class KeepOutcome(BaseModel):
    """Per-keep preservation verdict inside a DiffResult."""

    id: str
    result: Literal["PRESERVED", "VIOLATED", "UNKNOWN"]
    witness: Witness | None = None
    note: str | None = None


class DiffResult(BaseModel):
    """Top-level schema for flagproof diff output (flagproof.diff/1)."""

    schema_id: str = Field(default="flagproof.diff/1", alias="schema")
    environment: str
    base_config_sha256: str
    new_config_sha256: str
    verdict: Verdict
    new_violations: list[Finding] = Field(default_factory=list)
    pre_existing_violations: list[Finding] = Field(default_factory=list)
    unknowns: list[Finding] = Field(default_factory=list)
    still_proved: list[str] = Field(default_factory=list)
    keeps: list[KeepOutcome] = Field(default_factory=list)
    state_delta: StateDelta = Field(default_factory=StateDelta)
    tier: Tier = Tier.T0
    exposure: ExposureReport = Field(default_factory=ExposureReport)
    receipt_id: str = ""
    receipt: Receipt | None = Field(default=None, exclude=True)
    alternatives: list[FixResult] = Field(default_factory=list)
    coverage: Coverage
    notes: list[str] = Field(default_factory=list)

    model_config = {"populate_by_name": True}


def diff_change(
    config: ConfigModel,
    inv_file: InvariantFile,
    change: Change,
    *,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
    alternatives: bool = False,
    save_receipt_to: bool = False,
) -> DiffResult:
    """Apply change actions in memory and verify invariants, keeps, and state delta."""
    if change.environment != config.environment:
        raise UsageError(
            f"Change environment {change.environment!r} "
            f"does not match loaded environment {config.environment!r}",
            path="environment",
        )

    new_config = apply_actions(config, change.actions)
    base_doc = verify(config, inv_file, timeout_ms=timeout_ms)
    new_doc = verify(new_config, inv_file, timeout_ms=timeout_ms)

    base_by_inv = {f.invariant_id: f for f in base_doc.findings if f.invariant_id}
    new_violations: list[Finding] = []
    pre_existing: list[Finding] = []
    unknowns: list[Finding] = []
    still_proved: list[str] = []

    for f in new_doc.findings:
        inv_id = f.invariant_id
        if f.verdict == Verdict.VIOLATED:
            prev = base_by_inv.get(inv_id) if inv_id else None
            if prev is not None and prev.verdict == Verdict.VIOLATED:
                pre_existing.append(f)
            else:
                new_violations.append(f)
        elif f.verdict == Verdict.UNKNOWN:
            unknowns.append(f)
        elif f.verdict == Verdict.PROVED and inv_id:
            still_proved.append(inv_id)

    domains = Domains.from_config(config, declared=inv_file.traits)
    old_enc = encode_config(config, domains=domains)
    new_enc = encode_config(new_config, domains=domains)

    keep_outcomes: list[KeepOutcome] = []
    for keep in inv_file.keeps:
        kres = (
            preserve_check(old_enc, new_enc, keep, timeout_ms=timeout_ms)
            if keep.mode == "preserve"
            else keep_absolute(new_enc, keep, timeout_ms=timeout_ms)
        )
        keep_outcomes.append(
            KeepOutcome(
                id=kres.keep_id,
                result=kres.result,
                witness=kres.witness,
                note=kres.note,
            )
        )

    tracked = sorted({f for inv in inv_file.invariants for f in invariant_features(inv)})
    delta = state_delta(old_enc, new_enc, tracked)

    notes: list[str] = []
    is_noop = new_config.config_sha256 == config.config_sha256 and not change.actions
    if not is_noop and not delta.added and not delta.removed:
        # Verify whether served semantics changed across all features or if actions were a no-op
        noop_model = new_config.model_copy(update={"config_sha256": config.config_sha256})
        if noop_model.model_dump() == config.model_dump():
            is_noop = True

    any_keep_violated = any(k.result == "VIOLATED" for k in keep_outcomes)
    any_keep_unknown = any(k.result == "UNKNOWN" for k in keep_outcomes)

    if new_violations or any_keep_violated:
        verdict = Verdict.VIOLATED
    elif unknowns or any_keep_unknown:
        verdict = Verdict.UNKNOWN
    else:
        verdict = Verdict.PROVED

    if is_noop:
        notes.append("no effective change")

    exp = compute_exposure(old_enc, new_enc, inv_file, diff_verdict=verdict, timeout_ms=timeout_ms)
    inv_rows = [
        ReceiptInvariant(id=f.invariant_id or f.id, result=f.verdict.value)
        for f in new_doc.findings
    ]
    keep_rows = [ReceiptKeep(id=k.id, result=k.result) for k in keep_outcomes]
    rec = build_receipt(
        environment=config.environment,
        base_config_sha256=config.config_sha256,
        change_sha256=canonical_hash_obj(change.model_dump(mode="json")),
        invariants_sha256=canonical_hash_obj(inv_file.model_dump(mode="json")),
        verdict=verdict,
        tier=exp.tier,
        exposure=exp,
        invariants=inv_rows,
        keeps=keep_rows,
        coverage=new_doc.coverage,
    )
    if save_receipt_to:
        save_receipt(rec)

    alts: list[FixResult] = []
    if alternatives:
        for viol in [*new_violations, *pre_existing]:
            alts.append(generate_fixes(new_config, inv_file, viol, timeout_ms=timeout_ms))

    return DiffResult(
        environment=config.environment,
        base_config_sha256=config.config_sha256,
        new_config_sha256=new_config.config_sha256,
        verdict=verdict,
        new_violations=new_violations,
        pre_existing_violations=pre_existing,
        unknowns=unknowns,
        still_proved=still_proved,
        keeps=keep_outcomes,
        state_delta=delta,
        tier=exp.tier,
        exposure=exp,
        receipt_id=rec.receipt_id,
        receipt=rec,
        alternatives=alts,
        coverage=new_doc.coverage,
        notes=notes,
    )

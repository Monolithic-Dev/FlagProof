"""Proved fix candidates, keep checks, ranking, and plan YAML serialization."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from flagproof.actions.apply_memory import (
    affected_features_for_segment,
    apply_actions,
    inverse,
)
from flagproof.actions.model import (
    Action,
    AddSegmentCondition,
    SetConditionValue,
)
from flagproof.actions.templates import template_candidates
from flagproof.checks.states import state_delta
from flagproof.checks.verify import Finding, verify
from flagproof.config.model import ConfigModel, Witness
from flagproof.constants import (
    MAX_FIX_CANDIDATES,
    SOLVER_TIMEOUT_MS,
    CandidateStatus,
    Verdict,
)
from flagproof.errors import UsageError
from flagproof.invariants.compile import invariant_features
from flagproof.invariants.schema import InvariantFile
from flagproof.solver.domains import Domains
from flagproof.solver.encode import encode_config
from flagproof.solver.queries import KeepResult, keep_absolute, preserve_check

DEFAULT_FIXES_DIR = Path("fixes")


class PlanCoverage(BaseModel):
    """Coverage summary embedded inside a fix plan YAML."""

    rules_total: int
    rules_supported: int


class ProofBlock(BaseModel):
    """Proof summary recorded inside a fix plan YAML (advisory; re-proved on load)."""

    invariants_checked: list[str]
    result: Verdict
    keeps_checked: list[str] = Field(default_factory=list)
    coverage: PlanCoverage
    config_sha256: str


class Plan(BaseModel):
    """Schema for fixes/P-xxxx.yaml."""

    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    plan_id: str
    environment: str
    for_findings: list[str]
    created_by: str = "template"
    status: Literal["PROPOSED", "APPLIED", "ROLLED_BACK"] = "PROPOSED"
    actions: list[Action]
    proof: ProofBlock
    rollback: list[Action] = Field(default_factory=list)


class RejectedReason(BaseModel):
    """Structured explanation why a fix candidate was rejected."""

    reason: str
    invariant_id: str | None = None
    keep: str | None = None
    witness: Witness | None = None


class CandidateResult(BaseModel):
    """Proving outcome for one candidate action sequence."""

    candidate_id: str = ""
    status: CandidateStatus
    actions: list[Action]
    rollback: list[Action] = Field(default_factory=list)
    proof: ProofBlock | None = None
    keeps: list[dict[str, object]] = Field(default_factory=list)
    rejected_by: RejectedReason | None = None
    delta_size: int = 0
    affected_features: list[str] = Field(default_factory=list)
    rationale: str | None = None


class FixResult(BaseModel):
    """Accepted (ranked/capped) and all rejected fix candidates for a Finding."""

    finding_id: str
    accepted: list[CandidateResult] = Field(default_factory=list)
    rejected: list[CandidateResult] = Field(default_factory=list)


def _action_affected_features(config: ConfigModel, actions: list[Action]) -> list[str]:
    affected: set[str] = set()
    for act in actions:
        if isinstance(act, (AddSegmentCondition, SetConditionValue)):
            try:
                affected.update(affected_features_for_segment(config, act.segment))
            except UsageError:
                pass
    return sorted(affected)


def prove_candidate(
    config: ConfigModel,
    inv_file: InvariantFile,
    finding: Finding,
    actions: list[Action],
    *,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
    base_proved_ids: set[str] | None = None,
    candidate_id: str = "",
    rationale: str | None = None,
) -> CandidateResult:
    """Apply actions in memory and prove all invariants and all keeps."""
    budget_s = (4 * timeout_ms) / 1000.0
    deadline = time.monotonic() + budget_s

    try:
        new_config = apply_actions(config, actions)
    except UsageError as exc:
        return CandidateResult(
            candidate_id=candidate_id,
            status=CandidateStatus.REJECTED,
            actions=actions,
            rejected_by=RejectedReason(reason=f"invalid_action: {exc}"),
            rationale=rationale,
        )

    if base_proved_ids is None:
        base_doc = verify(config, inv_file, timeout_ms=timeout_ms)
        base_proved = {
            f.invariant_id
            for f in base_doc.findings
            if f.verdict == Verdict.PROVED and f.invariant_id is not None
        }
    else:
        base_proved = base_proved_ids

    if time.monotonic() > deadline:
        return CandidateResult(
            candidate_id=candidate_id,
            status=CandidateStatus.REJECTED,
            actions=actions,
            rejected_by=RejectedReason(reason="timeout"),
            rationale=rationale,
        )

    new_doc = verify(new_config, inv_file, timeout_ms=timeout_ms)
    by_inv = {f.invariant_id: f for f in new_doc.findings if f.invariant_id is not None}

    target_id = finding.invariant_id
    if target_id and target_id in by_inv:
        tf = by_inv[target_id]
        if tf.verdict != Verdict.PROVED:
            return CandidateResult(
                candidate_id=candidate_id,
                status=CandidateStatus.REJECTED,
                actions=actions,
                rejected_by=RejectedReason(
                    reason=f"invariant {target_id} is {tf.verdict.value}",
                    invariant_id=target_id,
                    witness=tf.witness,
                ),
                rationale=rationale,
            )

    for prev_id in sorted(base_proved):
        nf = by_inv.get(prev_id)
        if nf is None or nf.verdict != Verdict.PROVED:
            return CandidateResult(
                candidate_id=candidate_id,
                status=CandidateStatus.REJECTED,
                actions=actions,
                rejected_by=RejectedReason(
                    reason=f"breaks previously proved invariant {prev_id}",
                    invariant_id=prev_id,
                    witness=nf.witness if nf else None,
                ),
                rationale=rationale,
            )

    # Check all keeps on shared Domains
    domains = Domains.from_config(config, declared=inv_file.traits)
    old_enc = encode_config(config, domains=domains)
    new_enc = encode_config(new_config, domains=domains)

    keep_summaries: list[dict[str, object]] = []
    for keep in inv_file.keeps:
        if time.monotonic() > deadline:
            return CandidateResult(
                candidate_id=candidate_id,
                status=CandidateStatus.REJECTED,
                actions=actions,
                rejected_by=RejectedReason(reason="timeout", keep=keep.id),
                rationale=rationale,
            )
        kres: KeepResult = (
            preserve_check(old_enc, new_enc, keep, timeout_ms=timeout_ms)
            if keep.mode == "preserve"
            else keep_absolute(new_enc, keep, timeout_ms=timeout_ms)
        )
        if kres.result == "VIOLATED":
            return CandidateResult(
                candidate_id=candidate_id,
                status=CandidateStatus.REJECTED,
                actions=actions,
                rejected_by=RejectedReason(
                    reason=f"breaks {keep.id}: {keep.description}",
                    keep=keep.id,
                    witness=kres.witness,
                ),
                rationale=rationale,
            )
        if kres.result == "UNKNOWN":
            return CandidateResult(
                candidate_id=candidate_id,
                status=CandidateStatus.REJECTED,
                actions=actions,
                rejected_by=RejectedReason(
                    reason="keep_unknown",
                    keep=keep.id,
                    witness=kres.witness,
                ),
                rationale=rationale,
            )
        entry: dict[str, object] = {"id": keep.id, "result": kres.result}
        if kres.note:
            entry["note"] = kres.note
        keep_summaries.append(entry)

    tracked_feats = sorted({f for inv in inv_file.invariants for f in invariant_features(inv)})
    delta = state_delta(old_enc, new_enc, tracked_feats)
    delta_size = len(delta.added) + len(delta.removed)

    cov = new_doc.coverage
    proof = ProofBlock(
        invariants_checked=[inv.id for inv in inv_file.invariants],
        result=Verdict.PROVED,
        keeps_checked=[k.id for k in inv_file.keeps],
        coverage=PlanCoverage(
            rules_total=cov.rules_total,
            rules_supported=cov.rules_supported,
        ),
        config_sha256=config.config_sha256,
    )
    return CandidateResult(
        candidate_id=candidate_id,
        status=CandidateStatus.ACCEPTED,
        actions=actions,
        rollback=inverse(actions, config),
        proof=proof,
        keeps=keep_summaries,
        delta_size=delta_size,
        affected_features=_action_affected_features(config, actions),
        rationale=rationale,
    )


def generate_fixes(
    config: ConfigModel,
    inv_file: InvariantFile,
    finding: Finding,
    *,
    max_candidates: int = MAX_FIX_CANDIDATES,
    extra_candidates: list[list[Action]] | None = None,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> FixResult:
    """Generate, prove, rank, and partition ACCEPTED vs REJECTED fix candidates."""
    base_doc = verify(config, inv_file, timeout_ms=timeout_ms)
    base_proved_ids = {
        f.invariant_id
        for f in base_doc.findings
        if f.verdict == Verdict.PROVED and f.invariant_id is not None
    }

    raw_candidates: list[list[Action]] = list(template_candidates(config, inv_file, finding))
    if extra_candidates:
        raw_candidates.extend(extra_candidates)

    seen_keys: set[str] = set()
    accepted: list[CandidateResult] = []
    rejected: list[CandidateResult] = []

    seq = 0
    for actions in raw_candidates:
        key = "|".join(a.model_dump_json() for a in actions)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        seq += 1
        cid = f"C{seq}"
        res = prove_candidate(
            config,
            inv_file,
            finding,
            actions,
            timeout_ms=timeout_ms,
            base_proved_ids=base_proved_ids,
            candidate_id=cid,
        )
        if res.status == CandidateStatus.ACCEPTED:
            accepted.append(res)
        else:
            rejected.append(res)

    accepted.sort(key=lambda c: (len(c.actions), c.delta_size))
    return FixResult(
        finding_id=finding.id,
        accepted=accepted[:max_candidates],
        rejected=rejected,
    )


def write_plan(
    candidate: CandidateResult,
    finding: Finding,
    out_dir: Path = DEFAULT_FIXES_DIR,
    *,
    environment: str = "demo",
    created_by: str = "template",
) -> Path:
    """Atomically allocate fixes/P-xxxx.yaml and write the proved fix plan."""
    if candidate.status != CandidateStatus.ACCEPTED or candidate.proof is None:
        raise UsageError("Cannot write a plan file for an unaccepted candidate")

    out_dir.mkdir(parents=True, exist_ok=True)
    for num in range(1, 10000):
        plan_id = f"P-{num:04d}"
        dest = out_dir / f"{plan_id}.yaml"
        plan = Plan(
            version=1,
            plan_id=plan_id,
            environment=environment,
            for_findings=[finding.id],
            created_by=created_by,
            status="PROPOSED",
            actions=candidate.actions,
            proof=candidate.proof,
            rollback=candidate.rollback,
        )
        body = yaml.safe_dump(
            plan.model_dump(mode="json"),
            sort_keys=False,
            allow_unicode=False,
        )
        try:
            fd = os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            continue
        try:
            os.write(fd, body.encode("utf-8"))
        finally:
            os.close(fd)
        return dest

    raise UsageError(f"No free plan ID left in {out_dir}")


def load_plan(path: Path) -> Plan:
    """Parse and validate a fix plan YAML file."""
    if not path.is_file():
        raise UsageError(f"Plan file not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise UsageError(f"Could not parse plan {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise UsageError(f"Plan {path} must be a YAML mapping")
    try:
        return Plan.model_validate(raw)
    except ValidationError as exc:
        err = exc.errors()[0]
        loc = ".".join(str(x) for x in err.get("loc") or ())
        raise UsageError(f"{path.name}: {loc}: {err['msg']}") from exc


def prove_plan(
    plan: Plan,
    config: ConfigModel,
    inv_file: InvariantFile,
    *,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> CandidateResult:
    """Re-prove a loaded Plan from scratch against config and inv_file (S-04)."""
    if plan.environment != config.environment:
        raise UsageError(
            f"Plan environment {plan.environment!r} does not match config {config.environment!r}"
        )

    base_doc = verify(config, inv_file, timeout_ms=timeout_ms)
    base_proved_ids = {
        f.invariant_id
        for f in base_doc.findings
        if f.verdict == Verdict.PROVED and f.invariant_id is not None
    }
    target_finding = next(
        (f for f in base_doc.findings if f.id in plan.for_findings),
        Finding(
            id=plan.for_findings[0] if plan.for_findings else "F-0001",
            kind="invariant",
            invariant_id=None,
            verdict=Verdict.VIOLATED,
            severity=inv_file.invariants[0].severity if inv_file.invariants else "high",  # type: ignore[arg-type]
            coverage=base_doc.coverage,
            config_sha256=config.config_sha256,
            created_at=base_doc.generated_at,
        ),
    )

    res = prove_candidate(
        config,
        inv_file,
        target_finding,
        plan.actions,
        timeout_ms=timeout_ms,
        base_proved_ids=base_proved_ids,
        candidate_id=plan.plan_id,
    )
    if res.status == CandidateStatus.ACCEPTED:
        # Re-check all invariants if for_findings had multiple or no exact hit
        new_cfg = apply_actions(config, plan.actions)
        new_doc = verify(new_cfg, inv_file, timeout_ms=timeout_ms)
        bad = [f for f in new_doc.findings if f.verdict != Verdict.PROVED]
        if bad:
            first_bad = bad[0]
            return CandidateResult(
                candidate_id=plan.plan_id,
                status=CandidateStatus.REJECTED,
                actions=plan.actions,
                rejected_by=RejectedReason(
                    reason=f"invariant {first_bad.invariant_id} is {first_bad.verdict.value}",
                    invariant_id=first_bad.invariant_id,
                    witness=first_bad.witness,
                ),
            )
    return res

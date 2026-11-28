"""Orchestrate full invariant verification over a ConfigModel."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Literal

import z3
from pydantic import BaseModel, Field

from flagproof import __version__
from flagproof.config.model import ConfigModel, Coverage, ServeState, Witness
from flagproof.constants import (
    EXIT_OK,
    EXIT_UNKNOWN,
    EXIT_VIOLATED,
    SOLVER_TIMEOUT_MS,
    FindingStatus,
    Severity,
    UnknownReason,
    Verdict,
)
from flagproof.engine.replay import confirm_violation, replay_user
from flagproof.invariants.compile import (
    compile_expr,
    eval_invariant_violation_concrete,
    expr_features,
    invariant_features,
)
from flagproof.invariants.schema import InvariantFile
from flagproof.solver.domains import Domains
from flagproof.solver.encode import encode_config, evaluate_concrete
from flagproof.solver.queries import check_invariant, run_query
from flagproof.solver.witness import build_witness


class ToolInfo(BaseModel):
    """Tool and dependency version metadata for findings.json."""

    name: str = "flagproof"
    version: str = __version__
    engine_version: str
    z3_version: str


class Finding(BaseModel):
    """Single invariant, keep, diff, or lint finding."""

    id: str
    kind: Literal["invariant", "change", "lint", "keep", "parity_bug"] = "invariant"
    invariant_id: str | None = None
    keep_id: str | None = None
    description: str = ""
    verdict: Verdict
    status: FindingStatus | None = None
    reason: str | None = None
    severity: Severity
    witness: Witness | None = None
    explanation: str | None = None
    coverage: Coverage
    config_sha256: str
    created_at: str
    vacuous: bool = False


class FindingsSummary(BaseModel):
    """Aggregate verdict counts."""

    proved: int = 0
    violated: int = 0
    unknown: int = 0


class FindingsDoc(BaseModel):
    """Top-level schema for out/findings.json (flagproof.findings/1)."""

    schema_id: str = Field(default="flagproof.findings/1", alias="schema")
    environment: str
    config_sha256: str
    generated_at: str
    summary: FindingsSummary
    coverage: Coverage
    findings: list[Finding] = Field(default_factory=list)
    lint: list[dict[str, Any]] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    tool: ToolInfo

    model_config = {"populate_by_name": True}


def _engine_version() -> str:
    try:
        return version("flagsmith-flag-engine")
    except PackageNotFoundError:
        return "unknown"


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def verify(
    config: ConfigModel,
    inv_file: InvariantFile,
    *,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
    roster: list[dict[str, Any]] | None = None,
    all_segments: bool = False,
    check_keeps: bool = False,
    parity_bugs_path: Path = Path("out/parity_bugs.jsonl"),
) -> FindingsDoc:
    """Verify all invariants in inv_file against config with engine confirmation."""
    domains = Domains.from_config(config, declared=inv_file.traits)
    enc = encode_config(config, domains=domains, all_segments=all_segments)
    cov = enc.coverage()

    findings: list[Finding] = []
    notes: list[str] = list(inv_file.warnings)

    for fname in sorted(enc.identity_override_counts):
        cnt = enc.identity_override_counts[fname]
        if cnt > 0:
            notes.append(
                f"{cnt} identities have overrides for feature {fname}; not covered by the proof"
            )

    roster_traits: list[dict[str, Any]] | None = None
    roster_weights: list[float] | None = None
    roster_served: list[dict[str, ServeState]] | None = None
    if roster is not None:
        roster_traits = []
        roster_weights = []
        for idx, entry in enumerate(roster):
            if "traits" in entry:
                traits = entry["traits"]
                weight = entry.get("weight", 1.0)
                if not isinstance(traits, dict):
                    raise ValueError(f"Roster entry {idx} traits must be an object")
            else:
                traits = entry
                weight = 1.0
            try:
                numeric_weight = float(weight)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Roster entry {idx} weight must be numeric") from exc
            if not math.isfinite(numeric_weight) or numeric_weight < 0:
                raise ValueError(f"Roster entry {idx} weight must be finite and non-negative")
            roster_traits.append(traits)
            roster_weights.append(numeric_weight)
        if not roster_traits or sum(roster_weights) <= 0:
            raise ValueError("Roster weights must have a positive total")
        roster_served = [
            replay_user(config, traits, f"fp-roster-{idx:04d}")
            for idx, traits in enumerate(roster_traits)
        ]

    finding_seq = 0
    proved_cnt = 0
    violated_cnt = 0
    unknown_cnt = 0

    for inv in sorted(inv_file.invariants, key=lambda i: i.id):
        finding_seq += 1
        fid = f"F-{finding_seq:04d}"
        inv_feats = invariant_features(inv)
        qres = check_invariant(enc, inv, timeout_ms=timeout_ms)

        if qres.vacuous and qres.verdict == Verdict.PROVED:
            notes.append(f"{inv.id} is vacuously proved (constant/contradictory expression)")

        if qres.verdict == Verdict.PROVED:
            proved_cnt += 1
            findings.append(
                Finding(
                    id=fid,
                    kind="invariant",
                    invariant_id=inv.id,
                    description=inv.description,
                    verdict=Verdict.PROVED,
                    status=None,
                    reason=None,
                    severity=inv.severity,
                    witness=None,
                    coverage=cov,
                    config_sha256=config.config_sha256,
                    created_at=_now_iso(),
                    vacuous=qres.vacuous,
                )
            )
            continue

        if qres.verdict == Verdict.UNKNOWN or qres.model is None:
            unknown_cnt += 1
            findings.append(
                Finding(
                    id=fid,
                    kind="invariant",
                    invariant_id=inv.id,
                    description=inv.description,
                    verdict=Verdict.UNKNOWN,
                    status=None,
                    reason=qres.reason.value if qres.reason else UnknownReason.TIMEOUT.value,
                    severity=inv.severity,
                    witness=None,
                    coverage=cov,
                    config_sha256=config.config_sha256,
                    created_at=_now_iso(),
                    vacuous=qres.vacuous,
                )
            )
            continue

        # SAT -> extract witness and confirm via real engine
        witness = build_witness(enc, qres.model, inv_feats)
        if witness.identifier is None:
            unknown_cnt += 1
            findings.append(
                Finding(
                    id=fid,
                    kind="invariant",
                    invariant_id=inv.id,
                    description=inv.description,
                    verdict=Verdict.UNKNOWN,
                    status=FindingStatus.UNCONFIRMED,
                    reason=UnknownReason.UNREALISED_BUCKET.value,
                    severity=inv.severity,
                    witness=witness,
                    coverage=cov,
                    config_sha256=config.config_sha256,
                    created_at=_now_iso(),
                )
            )
            continue

        # Compute solver served state for mismatch diagnostics (skip if symbolic unsupported bools)
        bucket_vals = {
            int(k) if k.isdigit() else k: note.value for k, note in witness.buckets.items()
        }
        try:
            solver_served: dict[str, ServeState] | None = evaluate_concrete(
                enc, witness.traits, bucket_vals
            )
        except KeyError:
            solver_served = None
        confirm = confirm_violation(
            config,
            inv,
            witness,
            solver_served=solver_served,
            parity_bugs_path=parity_bugs_path,
        )

        if not confirm.confirmed:
            unknown_cnt += 1
            findings.append(
                Finding(
                    id=fid,
                    kind="invariant",
                    invariant_id=inv.id,
                    description=inv.description,
                    verdict=Verdict.UNKNOWN,
                    status=FindingStatus.UNCONFIRMED,
                    reason=UnknownReason.MODEL_MISMATCH.value,
                    severity=inv.severity,
                    witness=witness,
                    coverage=cov,
                    config_sha256=config.config_sha256,
                    created_at=_now_iso(),
                )
            )
            continue

        relevant_served = {
            f: confirm.served[f] for f in inv_feats if f in confirm.served
        } or confirm.served
        witness.served = relevant_served

        if roster_traits is not None and roster_served is not None and roster_weights is not None:
            matches = sum(
                1
                for traits, srv in zip(roster_traits, roster_served, strict=True)
                if eval_invariant_violation_concrete(inv, traits, srv, inv_file.traits)
            )
            weighted_total = sum(roster_weights)
            weighted_matches = sum(
                weight
                for traits, srv, weight in zip(
                    roster_traits, roster_served, roster_weights, strict=True
                )
                if eval_invariant_violation_concrete(inv, traits, srv, inv_file.traits)
            )
            witness.roster_matches = (matches, len(roster_traits))
            witness.roster_weighted_share = weighted_matches / weighted_total

        violated_cnt += 1
        findings.append(
            Finding(
                id=fid,
                kind="invariant",
                invariant_id=inv.id,
                description=inv.description,
                verdict=Verdict.VIOLATED,
                status=FindingStatus.CONFIRMED,
                reason=None,
                severity=inv.severity,
                witness=witness,
                coverage=cov,
                config_sha256=config.config_sha256,
                created_at=_now_iso(),
            )
        )

    if check_keeps:
        for keep in sorted(inv_file.keeps, key=lambda k: k.id):
            if keep.mode != "absolute":
                continue
            finding_seq += 1
            fid = f"F-{finding_seq:04d}"
            pop_z3 = compile_expr(enc, keep.population)
            exp_z3 = compile_expr(enc, keep.expect)
            qr = run_query(
                [*enc.domains.bucket_constraints(), pop_z3, z3.Not(exp_z3)],
                timeout_ms=timeout_ms,
            )
            if qr.status == "unsat":
                proved_cnt += 1
                findings.append(
                    Finding(
                        id=fid,
                        kind="keep",
                        keep_id=keep.id,
                        description=keep.description,
                        verdict=Verdict.PROVED,
                        severity=Severity.HIGH,
                        coverage=cov,
                        config_sha256=config.config_sha256,
                        created_at=_now_iso(),
                    )
                )
            elif qr.status == "sat" and qr.model is not None:
                k_feats = expr_features(keep.expect)
                w = build_witness(enc, qr.model, k_feats)
                violated_cnt += 1
                findings.append(
                    Finding(
                        id=fid,
                        kind="keep",
                        keep_id=keep.id,
                        description=keep.description,
                        verdict=Verdict.VIOLATED,
                        status=FindingStatus.CONFIRMED,
                        severity=Severity.HIGH,
                        witness=w,
                        coverage=cov,
                        config_sha256=config.config_sha256,
                        created_at=_now_iso(),
                    )
                )
            else:
                unknown_cnt += 1
                findings.append(
                    Finding(
                        id=fid,
                        kind="keep",
                        keep_id=keep.id,
                        description=keep.description,
                        verdict=Verdict.UNKNOWN,
                        reason=UnknownReason.TIMEOUT.value,
                        severity=Severity.HIGH,
                        coverage=cov,
                        config_sha256=config.config_sha256,
                        created_at=_now_iso(),
                    )
                )

    return FindingsDoc(
        environment=config.environment,
        config_sha256=config.config_sha256,
        generated_at=_now_iso(),
        summary=FindingsSummary(
            proved=proved_cnt,
            violated=violated_cnt,
            unknown=unknown_cnt,
        ),
        coverage=cov,
        findings=findings,
        lint=[],
        notes=notes,
        tool=ToolInfo(
            engine_version=_engine_version(),
            z3_version=z3.get_version_string(),
        ),
    )


def exit_code_for(doc: FindingsDoc) -> int:
    """Map verification FindingsDoc to canonical CLI exit code."""
    if doc.summary.violated > 0:
        return EXIT_VIOLATED
    if doc.summary.unknown > 0:
        return EXIT_UNKNOWN
    return EXIT_OK

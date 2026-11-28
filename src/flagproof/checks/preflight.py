"""Experiment Pre-flight verification (U3 / FR-29): E1..E4 arm & pinning analysis."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, cast

import yaml
import z3
from pydantic import BaseModel, Field, model_validator

from flagproof.config.model import ConfigModel, Coverage, Witness
from flagproof.constants import SOLVER_TIMEOUT_MS, PreflightVerdict
from flagproof.engine.replay import confirm_violation, replay_user
from flagproof.errors import UsageError
from flagproof.invariants.compile import compile_invariant_violation, invariant_features
from flagproof.invariants.schema import InvariantFile
from flagproof.solver.domains import Domains
from flagproof.solver.experiments import (
    arm_state_formula,
    compile_audience_formula,
    encode_experiment_config,
)
from flagproof.solver.queries import run_query
from flagproof.solver.witness import build_witness


class ExperimentSpec(BaseModel):
    """Input definition for flagproof preflight and Interlock create_experiment."""

    experiment: str
    feature: str
    arms: dict[str, float]
    audience: dict[str, Any] = Field(default_factory=lambda: {"all": True})

    @model_validator(mode="after")
    def _validate_arms(self) -> ExperimentSpec:
        if not self.arms:
            raise ValueError("Experiment must specify at least one arm")
        total = sum(self.arms.values())
        if any(pct < 0.0 or pct > 100.0 for pct in self.arms.values()):
            raise ValueError("Arm percentages must be in [0, 100]")
        if abs(total - 100.0) > 1e-6:
            raise ValueError(f"Experiment arm percentages must sum to 100, got {total}")
        return self


class ArmPreflight(BaseModel):
    variant: str
    percent: float
    reachable: bool
    invariants: Literal["PROVED", "VIOLATED", "UNKNOWN"] = "PROVED"
    violated: list[str] = Field(default_factory=list)
    witness: dict[str, Any] | None = None


class PinnedCohort(BaseModel):
    segment: str
    priority: int
    serves: str
    example: dict[str, Any] = Field(default_factory=dict)


class PreflightSuggestion(BaseModel):
    kind: Literal["remove_arm", "exclude_audience"]
    variant: str | None = None
    segment: str | None = None
    because: str


class PreflightResult(BaseModel):
    """Output schema flagproof.preflight/1."""

    schema_id: str = Field(default="flagproof.preflight/1", alias="schema")
    experiment: str
    feature: str
    verdict: PreflightVerdict
    arms: list[ArmPreflight] = Field(default_factory=list)
    pinned: list[PinnedCohort] = Field(default_factory=list)
    suggestions: list[PreflightSuggestion] = Field(default_factory=list)
    coverage: Coverage
    assumptions: list[str] = Field(
        default_factory=lambda: [
            "Users decided by a segment override keep that override instead of arm weights"
        ]
    )

    model_config = {"populate_by_name": True}


def load_experiment_spec(path: Path) -> ExperimentSpec:
    """Parse experiment YAML or JSON file."""
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise UsageError(
            f"Could not read experiment file {path}: {exc}", path="experiment"
        ) from exc
    if not isinstance(raw, dict):
        raise UsageError("Experiment file must be a mapping", path="experiment")
    try:
        return ExperimentSpec.model_validate(raw)
    except Exception as exc:  # noqa: BLE001
        raise UsageError(f"Invalid experiment spec: {exc}", path="experiment") from exc


def preflight_experiment(
    config: ConfigModel,
    inv_file: InvariantFile,
    spec: ExperimentSpec,
    *,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> PreflightResult:
    """Run E1 (arm invariants), E2 (override pinning), E3 (arm reachability), E4 (coverage)."""
    domains = Domains.from_config(config, declared=inv_file.traits)
    enc, exp_cfg = encode_experiment_config(
        config,
        feature_name=spec.feature,
        arms=spec.arms,
        domains=domains,
    )
    cov = enc.coverage()
    buckets = domains.bucket_constraints()
    aud = compile_audience_formula(enc, spec.audience)
    feat = exp_cfg.features[spec.feature]

    # E2: Identify segment overrides that decide audience users before arm randomization
    pinned: list[PinnedCohort] = []
    ov_terms: list[z3.BoolRef] = []
    for ov in feat.overrides:
        seg = exp_cfg.segments[ov.segment_id]
        seg_m = enc.segment_match(ov.segment_id)
        prior_not = [cast(z3.BoolRef, z3.Not(t)) for t in ov_terms]
        qr = run_query([*buckets, aud, seg_m, *prior_not], timeout_ms=timeout_ms)
        ov_terms.append(seg_m)
        if qr.status == "sat" and qr.model is not None:
            w = build_witness(enc, qr.model, [spec.feature])
            serves_str = str(ov.state.value if ov.state.value is not None else ov.state.enabled)
            pinned.append(
                PinnedCohort(
                    segment=seg.name,
                    priority=ov.priority,
                    serves=serves_str,
                    example=dict(w.traits),
                )
            )

    no_override: z3.BoolRef = (
        cast(z3.BoolRef, z3.And(*[z3.Not(t) for t in ov_terms]))
        if ov_terms
        else cast(z3.BoolRef, z3.BoolVal(True))
    )

    # E1 + E3 per arm
    any_blocked = False
    any_unknown = bool(cov.unsupported)
    arms_out: list[ArmPreflight] = []
    suggestions: list[PreflightSuggestion] = []

    for variant, pct in spec.arms.items():
        arm_f = arm_state_formula(enc, spec.feature, variant)
        reach_qr = run_query([*buckets, aud, no_override, arm_f], timeout_ms=timeout_ms)
        reachable = reach_qr.status == "sat"
        if reach_qr.status == "unknown":
            any_unknown = True
        if not reachable and pct > 0.0 and reach_qr.status == "unsat":
            any_blocked = True

        violated_ids: list[str] = []
        first_witness: Witness | None = None
        arm_inv_status: Literal["PROVED", "VIOLATED", "UNKNOWN"] = "PROVED"

        relevant_invs = [
            inv for inv in inv_file.invariants if spec.feature in invariant_features(inv)
        ]
        for inv in relevant_invs:
            viol = compile_invariant_violation(enc, inv)
            cone_bad = enc.cone_unsupported(invariant_features(inv))
            qr = run_query([*buckets, aud, arm_f, viol], timeout_ms=timeout_ms)
            if qr.status == "unknown" or (qr.status == "unsat" and cone_bad):
                arm_inv_status = "UNKNOWN"
                any_unknown = True
            elif qr.status == "sat" and qr.model is not None:
                w = build_witness(enc, qr.model, [spec.feature, *invariant_features(inv)])
                if w.identifier is not None:
                    cres = confirm_violation(exp_cfg, inv, w)
                    if cres.confirmed:
                        violated_ids.append(inv.id)
                        if first_witness is None:
                            first_witness = w
                    else:
                        replay_ok = replay_user(exp_cfg, w.traits, w.identifier)
                        _ = replay_ok
                        arm_inv_status = "UNKNOWN"
                        any_unknown = True
                else:
                    arm_inv_status = "UNKNOWN"
                    any_unknown = True

        if violated_ids:
            arm_inv_status = "VIOLATED"
            any_blocked = True
            suggestions.append(
                PreflightSuggestion(
                    kind="remove_arm",
                    variant=variant,
                    because=", ".join(violated_ids),
                )
            )

        arms_out.append(
            ArmPreflight(
                variant=variant,
                percent=pct,
                reachable=reachable,
                invariants=arm_inv_status,
                violated=violated_ids,
                witness=dict(first_witness.traits) if first_witness else None,
            )
        )

    for p in pinned:
        suggestions.append(
            PreflightSuggestion(
                kind="exclude_audience",
                segment=p.segment,
                because=f"pinned by override at priority {p.priority}",
            )
        )

    if any_blocked:
        verdict = PreflightVerdict.BLOCKED
    elif any_unknown:
        verdict = PreflightVerdict.UNKNOWN
    elif pinned:
        verdict = PreflightVerdict.CAUTION
    else:
        verdict = PreflightVerdict.CLEAN

    return PreflightResult(
        experiment=spec.experiment,
        feature=spec.feature,
        verdict=verdict,
        arms=arms_out,
        pinned=pinned,
        suggestions=suggestions,
        coverage=cov,
    )

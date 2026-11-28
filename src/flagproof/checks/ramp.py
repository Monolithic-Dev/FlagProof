"""Symbolic percentage-split ramp pre-proof (U4 / FR-30)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, cast

import yaml
import z3
from pydantic import BaseModel, Field, model_validator

from flagproof.config.loader import canonical_sha256
from flagproof.config.model import ConfigModel, Coverage, Witness
from flagproof.constants import SOLVER_TIMEOUT_MS, Verdict
from flagproof.engine.replay import confirm_violation
from flagproof.errors import UsageError
from flagproof.invariants.compile import compile_invariant_violation, invariant_features
from flagproof.invariants.schema import Invariant, InvariantFile
from flagproof.solver.domains import Domains
from flagproof.solver.encode import encode_config
from flagproof.solver.queries import run_query
from flagproof.solver.witness import build_witness


class RampPlan(BaseModel):
    """Schema for ramp.yaml / ramp pre-proof input."""

    segment: str
    from_pct: float = Field(alias="from")
    to_pct: float = Field(alias="to")
    steps: list[float] = Field(default_factory=list)

    model_config = {"populate_by_name": True}

    @model_validator(mode="after")
    def _validate_bounds(self) -> RampPlan:
        if not (0.0 <= self.from_pct <= 100.0 and 0.0 <= self.to_pct <= 100.0):
            raise ValueError("Ramp percentages must be in [0, 100]")
        if self.from_pct > self.to_pct:
            raise ValueError(f"Ramp 'from' ({self.from_pct}) must be <= 'to' ({self.to_pct})")
        return self


class RampResult(BaseModel):
    """Outcome of a symbolic percentage-ramp pre-proof (flagproof.ramp/1)."""

    schema_id: str = Field(default="flagproof.ramp/1", alias="schema")
    plan_id: str = "R-0001"
    segment: str
    from_pct: float
    to_pct: float
    verdict: Verdict
    violated_invariant: str | None = None
    first_unsafe_split: float | None = None
    witness: Witness | None = None
    ramp_basis_sha256: str
    coverage: Coverage
    notes: list[str] = Field(default_factory=list)

    model_config = {"populate_by_name": True}


def load_ramp_plan(path: Path) -> RampPlan:
    """Parse ramp.yaml (accepts optional top-level 'ramp:' wrapper)."""
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise UsageError(f"Could not read ramp plan {path}: {exc}", path="plan") from exc
    if not isinstance(raw, dict):
        raise UsageError("Ramp file must be a YAML mapping", path="plan")
    inner = raw.get("ramp", raw)
    try:
        return RampPlan.model_validate(inner)
    except Exception as exc:  # noqa: BLE001
        raise UsageError(f"Invalid ramp plan: {exc}", path="plan") from exc


def compute_ramp_basis_sha256(config: ConfigModel, segment_id: int) -> str:
    """Compute canonical config hash with PERCENTAGE_SPLIT literals on segment_id abstracted."""
    dumped: dict[str, Any] = config.model_dump(mode="json")
    seg_key = str(segment_id)
    if seg_key in dumped.get("segments", {}):

        def _abstract(rule: dict[str, Any]) -> None:
            for c in rule.get("conditions") or []:
                if c.get("operator") == "PERCENTAGE_SPLIT":
                    c["value"] = "<SYMBOLIC_RAMP>"
            for sr in rule.get("rules") or []:
                _abstract(sr)

        for r in dumped["segments"][seg_key].get("rules") or []:
            _abstract(r)
    dumped.pop("raw", None)
    return canonical_sha256(dumped)


def _find_min_unsafe_split(
    constraints: list[z3.BoolRef],
    t_sym: z3.ArithRef,
    from_pct: float,
    timeout_ms: int,
) -> tuple[float, z3.ModelRef | None]:
    opt = z3.Optimize()
    opt.set("timeout", timeout_ms)
    for c in constraints:
        opt.add(c)
    opt.minimize(t_sym)
    if opt.check() != z3.sat:
        return from_pct, None
    model = opt.model()
    val = model.eval(t_sym, model_completion=True)
    if isinstance(val, z3.RatNumRef):
        return round(float(val.as_fraction()), 4), model
    if isinstance(val, z3.IntNumRef):
        return float(val.as_long()), model
    return from_pct, model


def check_ramp(
    config: ConfigModel,
    inv_file: InvariantFile,
    plan: RampPlan,
    *,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> RampResult:
    """Prove all split values T in [from_pct, to_pct] in a single symbolic Z3 query."""
    try:
        seg = config.segment_by_name(plan.segment)
    except UsageError as exc:
        raise UsageError(str(exc), path="segment") from exc

    t_sym = z3.Real(f"ramp_split_{seg.id}")
    domains = Domains.from_config(config, declared=inv_file.traits)
    enc = encode_config(config, domains=domains, split_symbols={seg.id: t_sym})
    cov = enc.coverage()
    basis_sha = compute_ramp_basis_sha256(config, seg.id)

    bounds: list[z3.BoolRef] = [
        cast(z3.BoolRef, t_sym >= z3.RealVal(repr(plan.from_pct))),
        cast(z3.BoolRef, t_sym <= z3.RealVal(repr(plan.to_pct))),
        *domains.bucket_constraints(),
    ]

    for inv in inv_file.invariants:
        assert isinstance(inv, Invariant)
        viol = compile_invariant_violation(enc, inv)
        qr = run_query([*bounds, viol], timeout_ms=timeout_ms)
        if qr.status == "unknown":
            return RampResult(
                segment=seg.name,
                from_pct=plan.from_pct,
                to_pct=plan.to_pct,
                verdict=Verdict.UNKNOWN,
                ramp_basis_sha256=basis_sha,
                coverage=cov,
                notes=[qr.reason or "timeout"],
            )
        if qr.status == "sat" and qr.model is not None:
            min_t, min_model = _find_min_unsafe_split(
                [*bounds, viol], t_sym, plan.from_pct, timeout_ms
            )
            model_to_use = min_model or qr.model
            # Evaluate at clamped split for engine confirmation
            test_split = max(plan.from_pct, min(plan.to_pct, min_t))
            w_enc = encode_config(
                config,
                domains=domains,
                split_symbols={},
            )
            # Re-encode with the concrete split applied so engine replay validates exact threshold
            from flagproof.actions.apply_memory import apply_actions
            from flagproof.actions.model import SetConditionValue

            conc_cfg = apply_actions(
                config,
                [
                    SetConditionValue(
                        kind="set_condition_value",
                        segment=seg.name,
                        operator="PERCENTAGE_SPLIT",
                        value=str(
                            int(round(test_split)) if test_split.is_integer() else test_split
                        ),
                    )
                ],
            )
            conc_enc = encode_config(conc_cfg, domains=domains)
            feats = invariant_features(inv)
            witness = build_witness(conc_enc, model_to_use, feats)
            if witness.identifier is not None:
                cres = confirm_violation(conc_cfg, inv, witness)
                if cres.confirmed:
                    witness.served = {f: cres.served[f] for f in feats if f in cres.served}
            _ = w_enc
            return RampResult(
                segment=seg.name,
                from_pct=plan.from_pct,
                to_pct=plan.to_pct,
                verdict=Verdict.VIOLATED,
                violated_invariant=inv.id,
                first_unsafe_split=round(test_split, 4),
                witness=witness,
                ramp_basis_sha256=basis_sha,
                coverage=cov,
            )

    if cov.unsupported:
        note_verdict: Literal[Verdict.UNKNOWN, Verdict.PROVED] = Verdict.UNKNOWN
        return RampResult(
            segment=seg.name,
            from_pct=plan.from_pct,
            to_pct=plan.to_pct,
            verdict=note_verdict,
            ramp_basis_sha256=basis_sha,
            coverage=cov,
            notes=["unsupported rule in config"],
        )

    return RampResult(
        segment=seg.name,
        from_pct=plan.from_pct,
        to_pct=plan.to_pct,
        verdict=Verdict.PROVED,
        ramp_basis_sha256=basis_sha,
        coverage=cov,
        notes=[f"All splits in [{plan.from_pct:g}, {plan.to_pct:g}] proved safe in one query"],
    )

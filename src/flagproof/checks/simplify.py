"""Provably redundant no-op override janitor (U9 / FR-35)."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import Change, RemoveSegmentOverride
from flagproof.checks.diff import diff_change
from flagproof.checks.fixprove import (
    CandidateResult,
    PlanCoverage,
    ProofBlock,
    write_plan,
)
from flagproof.checks.verify import Finding
from flagproof.config.model import ConfigModel, Coverage
from flagproof.constants import SOLVER_TIMEOUT_MS, CandidateStatus, Tier, Verdict
from flagproof.invariants.schema import InvariantFile


class SimplifyItem(BaseModel):
    feature: str
    segment: str
    priority: int
    tier: Tier = Tier.T0
    plan_path: str | None = None


class SimplifyReport(BaseModel):
    schema_id: str = Field(default="flagproof.simplify/1", alias="schema")
    environment: str
    overrides_tested: int
    removable: list[SimplifyItem] = Field(default_factory=list)
    coverage: Coverage

    model_config = {"populate_by_name": True}


def find_simplifications(
    config: ConfigModel,
    inv_file: InvariantFile,
    *,
    plan_out_dir: Path | None = None,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> SimplifyReport:
    """Test removing each segment override; keep only overrides where behaviour_equal is UNSAT."""
    tested = 0
    removable: list[SimplifyItem] = []
    last_cov = Coverage(rules_total=0, rules_supported=0)

    for fname in sorted(config.features):
        feat = config.features[fname]
        for idx, ov in enumerate(feat.overrides, start=1):
            tested += 1
            seg_name = config.segments[ov.segment_id].name
            act = RemoveSegmentOverride(
                kind="remove_segment_override",
                feature=fname,
                segment=seg_name,
            )
            dres = diff_change(
                config,
                inv_file,
                Change(environment=config.environment, actions=[act]),
                timeout_ms=timeout_ms,
            )
            last_cov = dres.coverage
            if dres.verdict == Verdict.PROVED and dres.exposure.behaviour_equal:
                plan_str: str | None = None
                if plan_out_dir is not None:
                    stub_f = Finding(
                        id=f"SIMP-{len(removable) + 1:03d}",
                        kind="lint",
                        invariant_id=None,
                        description=f"Provably redundant override {fname}/{seg_name}",
                        verdict=Verdict.PROVED,
                        severity="low",  # type: ignore[arg-type]
                        coverage=last_cov,
                        config_sha256=config.config_sha256,
                        created_at="2026-11-28T00:00:00Z",
                    )
                    new_cfg = apply_actions(config, [act])
                    cand = CandidateResult(
                        candidate_id=f"C-SIMP-{len(removable) + 1:03d}",
                        status=CandidateStatus.ACCEPTED,
                        actions=[act],
                        proof=ProofBlock(
                            invariants_checked=[i.id for i in inv_file.invariants],
                            result=Verdict.PROVED,
                            keeps_checked=[k.id for k in inv_file.keeps],
                            coverage=PlanCoverage(
                                rules_total=last_cov.rules_total,
                                rules_supported=last_cov.rules_supported,
                            ),
                            config_sha256=new_cfg.config_sha256,
                        ),
                        rationale=(
                            f"Removing {fname}/{seg_name} leaves all user behaviour unchanged (T0)."
                        ),
                    )
                    p = write_plan(
                        cand,
                        stub_f,
                        out_dir=plan_out_dir,
                        environment=config.environment,
                    )
                    plan_str = str(p)
                removable.append(
                    SimplifyItem(
                        feature=fname,
                        segment=seg_name,
                        priority=idx,
                        tier=Tier.T0,
                        plan_path=plan_str,
                    )
                )

    return SimplifyReport(
        environment=config.environment,
        overrides_tested=tested,
        removable=removable,
        coverage=last_cov,
    )

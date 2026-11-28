"""Dead-rule lint: shadowed overrides, unreachable variants, impossible segments."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from flagproof.config.model import ConfigModel, Coverage
from flagproof.constants import SOLVER_TIMEOUT_MS
from flagproof.solver.domains import Domains
from flagproof.solver.encode import encode_config
from flagproof.solver.queries import (
    impossible_segments,
    shadowed_overrides,
    unreachable_variants,
)


class LintFinding(BaseModel):
    """Single lint finding matching data-model.md section 5."""

    id: str
    lint: Literal["shadowed_override", "unreachable_variant", "impossible_segment"]
    feature: str | None = None
    segment: str | None = None
    variant: str | None = None
    detail: str


class LintReport(BaseModel):
    """Complete lint result payload with findings, coverage, and solver notes."""

    environment: str
    config_sha256: str
    findings: list[LintFinding] = Field(default_factory=list)
    coverage: Coverage
    notes: list[str] = Field(default_factory=list)


def run_lint(
    config: ConfigModel,
    *,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> tuple[list[LintFinding], Coverage, list[str]]:
    """Run shadowed_overrides, unreachable_variants, and impossible_segments."""
    domains = Domains.from_config(config)
    enc = encode_config(config, domains=domains, all_segments=True)

    findings: list[LintFinding] = []
    notes: list[str] = []
    seq = 0

    for fname in sorted(config.features):
        shadowed, s_notes = shadowed_overrides(enc, fname, timeout_ms=timeout_ms)
        notes.extend(s_notes)
        for item in shadowed:
            seq += 1
            findings.append(
                LintFinding(
                    id=f"L-{seq:04d}",
                    lint="shadowed_override",
                    feature=item.feature,
                    segment=item.segment,
                    detail=(
                        f"override of '{item.segment}' on {item.feature} never applies: "
                        f"every matching user is already matched by '{item.shadowed_by_segment}' "
                        f"(priority {item.shadowed_by_priority})"
                    ),
                )
            )

    for fname in sorted(config.features):
        unreach, u_notes = unreachable_variants(enc, fname, timeout_ms=timeout_ms)
        notes.extend(u_notes)
        for var in unreach:
            seq += 1
            findings.append(
                LintFinding(
                    id=f"L-{seq:04d}",
                    lint="unreachable_variant",
                    feature=fname,
                    variant=var,
                    detail=f"variant '{var}' of {fname} can never be served",
                )
            )

    imposs_ids, i_notes = impossible_segments(enc, timeout_ms=timeout_ms)
    notes.extend(i_notes)
    for seg_id in imposs_ids:
        seq += 1
        seg = config.segments[seg_id]
        findings.append(
            LintFinding(
                id=f"L-{seq:04d}",
                lint="impossible_segment",
                segment=seg.name,
                detail=f"segment '{seg.name}' can match no possible user",
            )
        )

    return findings, enc.coverage(), notes

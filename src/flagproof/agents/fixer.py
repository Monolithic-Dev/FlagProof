"""Fixer agent: proposes action-DSL fix candidates that the solver re-proves."""

from __future__ import annotations

import os
from collections.abc import Callable
from importlib.resources import files
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from flagproof.actions.model import (
    Action,
    AddSegmentCondition,
    RemoveSegmentOverride,
    SetEnvironmentDefault,
    SetOverridePriority,
    SetSegmentOverride,
)
from flagproof.agents.guard import build_summary, restore_names
from flagproof.agents.llm import LLMInvalidOutput, LLMUnavailable, call_structured
from flagproof.checks.fixprove import (
    CandidateResult,
    FixResult,
    generate_fixes,
)
from flagproof.checks.verify import Finding
from flagproof.config.model import ConfigModel
from flagproof.constants import (
    FIXER_MAX_ROUNDS,
    MAX_FIX_CANDIDATES,
    SOLVER_TIMEOUT_MS,
)
from flagproof.invariants.schema import InvariantFile

# Action union permitted from the Fixer LLM in v1 (excludes set_condition_value)
FixerAction = Annotated[
    SetEnvironmentDefault
    | SetSegmentOverride
    | RemoveSegmentOverride
    | SetOverridePriority
    | AddSegmentCondition,
    Field(discriminator="kind"),
]


class FixerCandidate(BaseModel):
    """Single LLM-proposed repair candidate with rationale."""

    model_config = ConfigDict(extra="forbid")

    actions: list[FixerAction]
    rationale: str = ""


class FixerOutput(BaseModel):
    """Structured tool-submission schema for the Fixer agent."""

    model_config = ConfigDict(extra="forbid")

    candidates: list[FixerCandidate] = Field(default_factory=list, max_length=3)


def _load_system_prompt() -> str:
    return files("flagproof.agents").joinpath("prompts/fixer.system.md").read_text(encoding="utf-8")


def fix(
    config: ConfigModel,
    inv_file: InvariantFile,
    finding: Finding,
    *,
    max_rounds: int = FIXER_MAX_ROUNDS,
    max_candidates: int = MAX_FIX_CANDIDATES,
    use_llm: bool = True,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
    verbose: bool = False,
    client_factory: Callable[[], Any] | None = None,
) -> FixResult:
    """Generate and prove template fixes, plus iterative LLM candidates if enabled."""
    current = generate_fixes(
        config,
        inv_file,
        finding,
        max_candidates=max_candidates,
        timeout_ms=timeout_ms,
    )
    has_key_or_replay = bool(
        os.getenv("ANTHROPIC_API_KEY")
        or os.getenv("FLAGPROOF_LLM_REPLAY")
        or client_factory is not None
    )
    if not use_llm or not has_key_or_replay or len(current.accepted) >= max_candidates:
        return current

    system_prompt = _load_system_prompt()
    all_accepted: list[CandidateResult] = list(current.accepted)
    all_rejected: list[CandidateResult] = list(current.rejected)
    seen_keys: set[str] = {
        "|".join(a.model_dump_json() for a in c.actions) for c in (*all_accepted, *all_rejected)
    }

    for _round in range(max_rounds):
        if len(all_accepted) >= max_candidates:
            break
        summary, amap = build_summary(config, inv_file, finding, rejected=all_rejected)
        try:
            llm_out = call_structured(
                system_prompt,
                summary,
                FixerOutput,
                verbose=verbose,
                client_factory=client_factory,
            )
        except (LLMUnavailable, LLMInvalidOutput):
            break

        round_actions: list[tuple[list[Action], str]] = []
        for cand in llm_out.candidates:
            try:
                restored: list[Action] = [restore_names(a, amap) for a in cand.actions]
            except LLMInvalidOutput:
                continue
            key = "|".join(a.model_dump_json() for a in restored)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            round_actions.append((restored, cand.rationale))

        if not round_actions:
            continue

        proving = generate_fixes(
            config,
            inv_file,
            finding,
            max_candidates=max_candidates,
            extra_candidates=[acts for acts, _ in round_actions],
            timeout_ms=timeout_ms,
        )
        rationale_by_key = {
            "|".join(a.model_dump_json() for a in acts): f"AI-written: {rat}"
            if rat
            else "AI-written"
            for acts, rat in round_actions
        }
        for c in proving.accepted:
            ckey = "|".join(a.model_dump_json() for a in c.actions)
            if ckey in rationale_by_key:
                all_accepted.append(c.model_copy(update={"rationale": rationale_by_key[ckey]}))
        for r in proving.rejected:
            rkey = "|".join(a.model_dump_json() for a in r.actions)
            if rkey in rationale_by_key:
                all_rejected.append(r.model_copy(update={"rationale": rationale_by_key[rkey]}))

    all_accepted.sort(key=lambda c: (len(c.actions), c.delta_size))
    return FixResult(
        finding_id=finding.id,
        accepted=all_accepted[:max_candidates],
        rejected=all_rejected,
    )

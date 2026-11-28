"""Explainer agent: generates plain-English witness explanations with safe template fallback."""

from __future__ import annotations

import os
from collections.abc import Callable
from importlib.resources import files
from typing import Any

from pydantic import BaseModel, ConfigDict

from flagproof.agents.guard import build_summary, restore_names
from flagproof.agents.llm import LLMInvalidOutput, LLMUnavailable, call_structured
from flagproof.checks.verify import Finding
from flagproof.config.model import ConfigModel
from flagproof.engine.replay import explain_decided_by
from flagproof.invariants.schema import InvariantFile


class ExplainerOutput(BaseModel):
    """Structured output for the Explainer agent."""

    model_config = ConfigDict(extra="forbid")

    explanation: str


def _load_system_prompt() -> str:
    return (
        files("flagproof.agents")
        .joinpath("prompts/explainer.system.md")
        .read_text(encoding="utf-8")
    )


def template_explanation(config: ConfigModel, finding: Finding) -> str:
    """Deterministic fallback explanation generated strictly from verified witness data."""
    w = finding.witness
    if w is None:
        return f"Invariant {finding.invariant_id or finding.id} was violated."
    traits_str = ", ".join(f"{k}={v}" for k, v in sorted(w.traits.items())) or "matching rules"
    decided = explain_decided_by(config, w)
    inv_id = finding.invariant_id or finding.id
    parts: list[str] = []
    for fname, st in sorted(w.served.items()):
        state = (
            f"= {st.value}" if st.value is not None else ("enabled" if st.enabled else "disabled")
        )
        dec_seg = (
            decided[fname].segment if fname in decided and decided[fname].segment else "default"
        )
        parts.append(f"{fname} {state} (decided by {dec_seg})")
    served_desc = " and ".join(parts) if parts else "the violating combination"
    return (
        f"A user with {traits_str} exists. "
        f"The real engine serves {served_desc}, which {inv_id} forbids."
    )


def explain_finding(
    config: ConfigModel,
    inv_file: InvariantFile,
    finding: Finding,
    *,
    use_llm: bool = True,
    verbose: bool = False,
    client_factory: Callable[[], Any] | None = None,
) -> str:
    """Return a concise explanation for a CONFIRMED finding, falling back cleanly offline."""
    has_key_or_replay = bool(
        os.getenv("ANTHROPIC_API_KEY")
        or os.getenv("FLAGPROOF_LLM_REPLAY")
        or client_factory is not None
    )
    if not use_llm or not has_key_or_replay:
        return template_explanation(config, finding)

    summary, amap = build_summary(config, inv_file, finding)
    try:
        out = call_structured(
            _load_system_prompt(),
            summary,
            ExplainerOutput,
            verbose=verbose,
            client_factory=client_factory,
        )
        restored = restore_names(out.explanation, amap)
        if isinstance(restored, str) and restored.strip():
            return restored.strip()
    except (LLMUnavailable, LLMInvalidOutput):
        pass
    return template_explanation(config, finding)

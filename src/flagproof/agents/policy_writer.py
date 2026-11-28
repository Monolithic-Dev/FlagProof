"""Policy Writer agent: turns plain English into validated draft proposals."""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from importlib.resources import files
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from flagproof.agents.guard import build_summary, restore_names
from flagproof.agents.llm import LLMInvalidOutput, call_structured
from flagproof.config.model import ConfigModel, Witness
from flagproof.constants import SOLVER_TIMEOUT_MS, Verdict
from flagproof.engine.replay import confirm_violation
from flagproof.errors import UsageError
from flagproof.invariants.compile import invariant_features
from flagproof.invariants.parser import validate_invariant
from flagproof.invariants.schema import Invariant, InvariantFile
from flagproof.solver.domains import Domains
from flagproof.solver.encode import encode_config
from flagproof.solver.queries import check_invariant
from flagproof.solver.witness import build_witness

DEFAULT_PROPOSALS_DIR = Path("proposals")
_SLUG_RE = re.compile(r"[^a-z0-9]+")


class PolicyWriterOutput(BaseModel):
    """Structured tool-submission schema for the Policy Writer agent."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "cannot_express"]
    invariant: Invariant | None = None
    reason: str | None = None

    @model_validator(mode="after")
    def _check_fields(self) -> PolicyWriterOutput:
        if self.status == "ok" and self.invariant is None:
            raise ValueError("status='ok' requires invariant")
        return self


class Proposal(BaseModel):
    """Result of Policy Writer execution including optional written draft path."""

    status: Literal["ok", "cannot_express"]
    draft_path: Path | None = None
    invariant: Invariant | None = None
    dry_check_verdict: Verdict | None = None
    dry_check_witness: Witness | None = None
    reason: str | None = None
    warnings: list[str] = []


def _load_system_prompt() -> str:
    return (
        files("flagproof.agents")
        .joinpath("prompts/policy_writer.system.md")
        .read_text(encoding="utf-8")
    )


def _make_slug(text: str) -> str:
    cleaned = _SLUG_RE.sub("-", text.lower()).strip("-")
    if not cleaned:
        cleaned = "proposal"
    return cleaned[:60].rstrip("-") or "proposal"


def _next_placeholder_id(inv_file: InvariantFile) -> str:
    existing = set()
    for inv in inv_file.invariants:
        if inv.id.startswith("I-") and inv.id[2:].isdigit():
            existing.add(int(inv.id[2:]))
    cand = 900
    while cand in existing and cand < 999:
        cand += 1
    return f"I-{cand:03d}"


def _write_proposal_atomic(proposals_dir: Path, slug: str, body: str) -> Path:
    proposals_dir.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, 50):
        name = f"{slug}.yaml" if attempt == 1 else f"{slug}-{attempt}.yaml"
        dest = proposals_dir / name
        try:
            fd = os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            continue
        try:
            os.write(fd, body.encode("utf-8"))
        finally:
            os.close(fd)
        return dest
    raise UsageError(f"Too many colliding proposal files for {slug!r}")


def propose(
    text: str,
    config: ConfigModel,
    inv_file: InvariantFile,
    *,
    proposals_dir: Path = DEFAULT_PROPOSALS_DIR,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
    verbose: bool = False,
    client_factory: Callable[[], Any] | None = None,
) -> Proposal:
    """Draft one invariant from natural language, validate, dry-check, and save to proposals/."""
    summary, amap = build_summary(config, inv_file, rule_text=text)
    system_prompt = _load_system_prompt()
    out = call_structured(
        system_prompt,
        summary,
        PolicyWriterOutput,
        verbose=verbose,
        client_factory=client_factory,
    )

    if out.status == "cannot_express" or out.invariant is None:
        return Proposal(
            status="cannot_express",
            reason=out.reason or "Rule cannot be expressed over current features and traits.",
        )

    restored_inv: Invariant = restore_names(out.invariant, amap)
    placeholder_id = _next_placeholder_id(inv_file)
    restored_inv = restored_inv.model_copy(update={"id": placeholder_id})

    errors, warnings = validate_invariant(restored_inv, config, inv_file.traits)
    if errors:
        raise LLMInvalidOutput("Draft invariant failed validation: " + "; ".join(errors))

    domains = Domains.from_config(config, declared=inv_file.traits)
    enc = encode_config(config, domains=domains)
    qres = check_invariant(enc, restored_inv, timeout_ms=timeout_ms)
    verdict = qres.verdict
    witness: Witness | None = None
    if verdict == Verdict.VIOLATED and qres.model is not None:
        witness = build_witness(enc, qres.model, invariant_features(restored_inv))
        if witness.identifier is None:
            verdict = Verdict.UNKNOWN
        else:
            c_res = confirm_violation(config, restored_inv, witness)
            if not c_res.confirmed:
                verdict = Verdict.UNKNOWN
            else:
                witness.served = {
                    f: c_res.served[f]
                    for f in invariant_features(restored_inv)
                    if f in c_res.served
                }

    doc = {
        "proposed_by": "policy-writer",
        "source_text": summary["rule_text"],
        "status": "DRAFT",
        "invariants": [restored_inv.model_dump(mode="json", by_alias=True, exclude_none=True)],
    }
    yaml_text = yaml.safe_dump(doc, sort_keys=False, allow_unicode=False).replace(
        f"id: {placeholder_id}",
        f"id: {placeholder_id}  # placeholder; human assigns final ID in PR",
    )
    slug = _make_slug(str(summary["rule_text"]))
    draft_path = _write_proposal_atomic(proposals_dir, slug, yaml_text)

    return Proposal(
        status="ok",
        draft_path=draft_path,
        invariant=restored_inv,
        dry_check_verdict=verdict,
        dry_check_witness=witness,
        warnings=warnings,
    )

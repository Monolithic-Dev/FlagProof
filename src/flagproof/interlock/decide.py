"""Interlock policy decision engine (02 §3.1): never returns 'allow'."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import Action, Change
from flagproof.checks.diff import DiffResult, diff_change
from flagproof.checks.preflight import PreflightResult, preflight_experiment
from flagproof.config.model import ConfigModel
from flagproof.constants import SOLVER_TIMEOUT_MS, PreflightVerdict, Verdict
from flagproof.interlock.adapters.flagsmith_mcp import (
    BashWriteBlocked,
    MappedChangeCall,
    MappedExperimentCall,
    ReadOnlyCall,
    TranslatedCall,
    UnmappedWrite,
)
from flagproof.invariants.schema import InvariantFile

MAX_REASON_CHARS = 1200


@dataclass(frozen=True)
class InterlockOutcome:
    """Decision from the Interlock evaluator before hook JSON serialization."""

    decision: str | None  # "deny" | "ask" | None (None -> silent pass for read-only)
    reason: str
    additional_context: str = ""
    receipt_id: str | None = None
    verdict_label: str = "OK"
    finding_ids: tuple[str, ...] = ()
    approved_actions: tuple[Action, ...] = ()

    def to_hook_json(self) -> dict[str, Any] | None:
        if self.decision is None:
            return None
        # Security invariant (S-09): Interlock must NEVER return "allow"
        safe_decision = self.decision if self.decision in ("deny", "ask") else "ask"
        out: dict[str, Any] = {
            "permissionDecision": safe_decision,
            "permissionDecisionReason": self.reason[:MAX_REASON_CHARS],
        }
        if self.additional_context:
            out["additionalContext"] = self.additional_context[:400]
        return {"hookSpecificOutput": out}


def _clip(text: str) -> str:
    if len(text) <= MAX_REASON_CHARS:
        return text
    return text[: MAX_REASON_CHARS - 3].rstrip() + "..."


def _format_action_line(action: Action) -> str:
    data = action.model_dump()
    kind = data.get("kind", "")
    if kind == "set_segment_override":
        srv = data.get("serve") or {}
        val = srv.get("value") if srv.get("value") is not None else srv.get("enabled")
        prio = data["priority"]
        return f"set_segment_override {data['feature']} / {data['segment']} -> {val} ({prio})"
    if kind == "remove_segment_override":
        return f"remove_segment_override {data['feature']} / {data['segment']}"
    if kind == "set_condition_value":
        return f"set_condition_value {data['segment']} {data['operator']}={data['value']}"
    return f"{kind}"


def decide_for_diff(diff_res: DiffResult) -> InterlockOutcome:
    """Convert a DiffResult into deny (with witness + safe alternatives) or ask (with receipt)."""
    cov = diff_res.coverage
    if diff_res.verdict == Verdict.VIOLATED:
        v_list = diff_res.new_violations
        keep_broken = [k for k in diff_res.keeps if k.result == "VIOLATED"]
        lines: list[str] = []
        fids: list[str] = []
        if v_list:
            f0 = v_list[0]
            fids.append(f0.id)
            lines.append(
                f"Flagproof BLOCKED this write: {f0.invariant_id} VIOLATED ({f0.description})."
            )
            if f0.witness:
                t_str = " ".join(f"{k}={v}" for k, v in f0.witness.traits.items())
                lines.append(f"Witness (engine confirmed): {t_str} id={f0.witness.identifier}")
        elif keep_broken:
            k0 = keep_broken[0]
            lines.append(f"Flagproof BLOCKED this write: keep {k0.id} VIOLATED.")
            if k0.witness:
                t_str = " ".join(f"{k}={v}" for k, v in k0.witness.traits.items())
                lines.append(f"Witness: {t_str} id={k0.witness.identifier}")

        if diff_res.alternatives:
            accepted = [c for alt in diff_res.alternatives for c in alt.accepted][:2]
            if accepted:
                lines.append("Safe alternative (ACCEPTED, all invariants and keeps proved):")
                for cand in accepted:
                    act_summary = "; ".join(_format_action_line(a) for a in cand.actions)
                    lines.append(f"  {act_summary}")
        lines.append("Revise the change and call again. You cannot approve invariants.")
        return InterlockOutcome(
            decision="deny",
            reason=_clip("\n".join(lines)),
            receipt_id=diff_res.receipt_id,
            verdict_label="VIOLATED",
            finding_ids=tuple(fids),
        )

    if diff_res.verdict == Verdict.UNKNOWN:
        reasons = ", ".join(sorted({u.reason or "unknown" for u in diff_res.unknowns})) or "unknown"
        reason_txt = _clip(
            "\n".join(
                [
                    f"Flagproof · UNKNOWN ({reasons}) · env {diff_res.environment}",
                    f"rules {cov.rules_supported}/{cov.rules_total} covered · not proved",
                    f"receipt {diff_res.receipt_id[:18]}…",
                ]
            )
        )
        return InterlockOutcome(
            decision="ask",
            reason=reason_txt,
            additional_context=f"Flagproof UNKNOWN receipt={diff_res.receipt_id}",
            receipt_id=diff_res.receipt_id,
            verdict_label="UNKNOWN",
        )

    # PROVED -> ALWAYS ask human with receipt summary (NEVER allow)
    total_inv = len(diff_res.still_proved) + len(diff_res.new_violations)
    kept = sum(1 for k in diff_res.keeps if k.result == "PRESERVED")
    tot_k = len(diff_res.keeps)
    exp_cls = diff_res.exposure.exposure_class.value.lower()
    exp_lines: list[str] = []
    for fname, fexp in diff_res.exposure.features.items():
        if fexp.gained and fexp.examples:
            ex = " ".join(f"{k}={v}" for k, v in fexp.examples[0].items())
            exp_lines.append(f"{fname} newly reaches: ({ex})")
            break
    if diff_res.pre_existing_violations:
        pre_ids = ", ".join(f.invariant_id or f.id for f in diff_res.pre_existing_violations)
        exp_lines.append(f"note: pre-existing violation {pre_ids}, not caused by this change")

    header = (
        f"Flagproof · PROVED · tier {diff_res.tier.value} {exp_cls} · env {diff_res.environment}"
    )
    stats = (
        f"invariants {len(diff_res.still_proved)}/{total_inv} proved · "
        f"keeps {kept}/{tot_k} preserved · rules {cov.rules_supported}/{cov.rules_total} covered"
    )
    footer = (
        f"receipt {diff_res.receipt_id[:18]}… · base config {diff_res.base_config_sha256[:18]}…"
    )
    lines = [header, stats, *exp_lines, footer]
    return InterlockOutcome(
        decision="ask",
        reason=_clip("\n".join(lines)),
        additional_context=f"Flagproof {diff_res.tier.value} receipt={diff_res.receipt_id}",
        receipt_id=diff_res.receipt_id,
        verdict_label="PROVED",
    )


def decide_for_preflight(res: PreflightResult) -> InterlockOutcome:
    """Convert PreflightResult into deny (BLOCKED) or ask (CAUTION/CLEAN/UNKNOWN)."""
    cov = res.coverage
    if res.verdict == PreflightVerdict.BLOCKED:
        bad_arms = [a for a in res.arms if a.invariants == "VIOLATED" or not a.reachable]
        lines = [f"Flagproof BLOCKED create_experiment '{res.experiment}' on {res.feature}:"]
        for arm in bad_arms[:2]:
            if arm.violated:
                w = " ".join(f"{k}={v}" for k, v in (arm.witness or {}).items())
                lines.append(
                    f"  arm {arm.variant} violates {', '.join(arm.violated)} (witness: {w})"
                )
            else:
                lines.append(f"  arm {arm.variant} is unreachable for unpinned audience")
        for sug in res.suggestions[:2]:
            lines.append(f"  suggestion: {sug.kind} {sug.variant or sug.segment} ({sug.because})")
        lines.append("Revise the experiment and call again. You cannot approve invariants.")
        return InterlockOutcome(
            decision="deny", reason=_clip("\n".join(lines)), verdict_label="BLOCKED"
        )

    lines = [
        f"Flagproof · Experiment {res.verdict.value} · '{res.experiment}' on {res.feature}",
        f"rules {cov.rules_supported}/{cov.rules_total} covered",
    ]
    if res.pinned:
        segs = ", ".join(f"{p.segment}->{p.serves}" for p in res.pinned[:3])
        lines.append(f"Pinned cohorts (decided by overrides): {segs}")
    return InterlockOutcome(
        decision="ask",
        reason=_clip("\n".join(lines)),
        additional_context=f"Flagproof experiment preflight={res.verdict.value}",
        verdict_label=res.verdict.value,
    )


def evaluate_translated_call(
    translated: TranslatedCall,
    config: ConfigModel,
    inv_file: InvariantFile,
    *,
    pending_actions: list[Action] | None = None,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> InterlockOutcome:
    """Evaluate a translated tool call against (config + pending_actions)."""
    if isinstance(translated, ReadOnlyCall):
        return InterlockOutcome(decision=None, reason="")

    if isinstance(translated, BashWriteBlocked):
        return InterlockOutcome(
            decision="deny",
            reason=_clip(f"Flagproof BLOCKED direct API write: {translated.reason}"),
            verdict_label="BLOCKED_BASH",
        )

    if isinstance(translated, UnmappedWrite):
        unmapped_policy = os.getenv("FLAGPROOF_INTERLOCK_UNMAPPED", "ask").strip().lower()
        decision = "deny" if unmapped_policy == "deny" else "ask"
        return InterlockOutcome(
            decision=decision,
            reason=_clip(
                f"UNVERIFIED WRITE: cannot translate '{translated.tool}'. {translated.reason}"
            ),
            verdict_label="UNMAPPED",
        )

    composed_cfg = apply_actions(config, pending_actions) if pending_actions else config

    if isinstance(translated, MappedExperimentCall):
        pre = preflight_experiment(composed_cfg, inv_file, translated.spec, timeout_ms=timeout_ms)
        return decide_for_preflight(pre)

    assert isinstance(translated, MappedChangeCall)
    diff_res = diff_change(
        composed_cfg,
        inv_file,
        Change(environment=composed_cfg.environment, actions=translated.change.actions),
        timeout_ms=timeout_ms,
        alternatives=True,
    )
    outcome = decide_for_diff(diff_res)
    if outcome.decision == "ask" and outcome.verdict_label == "PROVED":
        return InterlockOutcome(
            decision=outcome.decision,
            reason=outcome.reason,
            additional_context=outcome.additional_context,
            receipt_id=outcome.receipt_id,
            verdict_label=outcome.verdict_label,
            finding_ids=outcome.finding_ids,
            approved_actions=tuple(translated.change.actions),
        )
    return outcome

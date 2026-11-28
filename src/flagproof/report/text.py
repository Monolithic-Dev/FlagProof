"""Human-readable terminal output renderers for verify, diff, fix, lint, explain."""

from __future__ import annotations

from typing import TYPE_CHECKING

from flagproof.checks.diff import DiffResult
from flagproof.checks.fixprove import FixResult
from flagproof.checks.lint import LintFinding
from flagproof.checks.verify import FindingsDoc
from flagproof.config.model import Coverage, ServeState
from flagproof.constants import Verdict
from flagproof.engine.replay import DecidedByEntry
from flagproof.report.strings import MSG_NO_FIX_FOUND, MSG_NO_INVARIANTS

if TYPE_CHECKING:
    from flagproof.actions.model import Action


def render_text(
    doc: FindingsDoc,
    *,
    color: bool = True,
    ascii_icons: bool = False,
    report_path: str = "out/report.html",
    roster_note: bool = False,
) -> str:
    """Render terminal summary matching docs/api-spec.md section 1."""
    del color
    cov = doc.coverage
    lines: list[str] = [
        f"flagproof verify  env={doc.environment}  "
        f"config={doc.config_sha256[:11]}…  "
        f"rules {cov.rules_supported}/{cov.rules_total} supported",
        "",
    ]

    if not doc.findings:
        lines.append(MSG_NO_INVARIANTS)
        return "\n".join(lines)

    for f in doc.findings:
        target_id = f.invariant_id or f.keep_id or f.id
        if f.verdict == Verdict.VIOLATED:
            icon = "[X] " if ascii_icons else ""
            verdict_str = f"{icon}VIOLATED"
            confirmed = (
                "confirmed by the Flagsmith engine"
                if f.status and f.status.value == "CONFIRMED"
                else "unconfirmed"
            )
            lines.append(f"  {target_id:<6} {f.severity.value:<9} {verdict_str:<10} {confirmed}")
            if f.description:
                lines.append(f"         {f.description}")
            if f.witness is not None:
                traits_str = " ".join(f"{k}={v}" for k, v in f.witness.traits.items())
                ident_str = f"id={f.witness.identifier}" if f.witness.identifier else "id=<none>"
                lines.append(f"         witness: {traits_str}  {ident_str}")
                if roster_note and f.witness.roster_matches is not None:
                    m, tot = f.witness.roster_matches
                    lines.append(f"         matches {m} of {tot:,} roster users")
                    if f.witness.roster_weighted_share is not None:
                        lines.append(
                            f"         weighted population share: "
                            f"{f.witness.roster_weighted_share:.2%}"
                        )
        elif f.verdict == Verdict.PROVED:
            icon = "[OK] " if ascii_icons else ""
            verdict_str = f"{icon}PROVED"
            lines.append(
                f"  {target_id:<6} {f.severity.value:<9} {verdict_str:<10} "
                "for every possible user "
                f"({cov.rules_supported} of {cov.rules_total} rules covered)"
            )
        else:
            icon = "[?] " if ascii_icons else ""
            verdict_str = f"{icon}UNKNOWN"
            reason = f.reason or "unknown"
            lines.append(f"  {target_id:<6} {f.severity.value:<9} {verdict_str:<10} ({reason})")

    lines.append("")
    s = doc.summary
    lines.append(
        f"{s.violated} violated, {s.proved} proved, {s.unknown} unknown.  Report: {report_path}"
    )
    if s.violated > 0:
        first_f = next((f.id for f in doc.findings if f.verdict == Verdict.VIOLATED), "F-0001")
        lines.append(f"Try: flagproof fix --finding {first_f}  ·  flagproof lint")
    return "\n".join(lines)


def _format_actions(actions: list[Action]) -> str:
    parts: list[str] = []
    for a in actions:
        kind = a.kind
        if kind == "set_segment_override":
            parts.append(
                f"set override: {a.feature} -> {a.serve.value or a.serve.enabled} "  # type: ignore[union-attr]
                f"for segment {a.segment} ({a.priority})"  # type: ignore[union-attr]
            )
        elif kind == "add_segment_condition":
            parts.append(
                f"add condition on {a.segment}: {a.property} {a.operator} {a.value}"  # type: ignore[union-attr]
            )
        elif kind == "set_condition_value":
            parts.append(
                f"set {a.segment} {a.operator} = {a.value}"  # type: ignore[union-attr]
            )
        elif kind == "set_environment_default":
            parts.append(
                f"set default: {a.feature} -> {a.serve.value or a.serve.enabled}"  # type: ignore[union-attr]
            )
        else:
            parts.append(kind)
    return "; ".join(parts)


def render_diff_text(
    res: DiffResult,
    *,
    ascii_icons: bool = False,
) -> str:
    """Render terminal output for flagproof diff."""
    cov = res.coverage
    lines: list[str] = [
        f"flagproof diff  env={res.environment}  "
        f"base={res.base_config_sha256[:11]}…  "
        f"rules {cov.rules_supported}/{cov.rules_total} supported",
        f"verdict: {res.verdict.value}",
    ]
    if res.notes:
        lines.append("notes: " + "; ".join(res.notes))
    if res.new_violations:
        icon = "[X]" if ascii_icons else "✖"
        for f in res.new_violations:
            lines.append(f"  {icon} NEW VIOLATION {f.invariant_id}: {f.description}")
            if f.witness:
                tstr = " ".join(f"{k}={v}" for k, v in f.witness.traits.items())
                lines.append(f"     witness: {tstr}  id={f.witness.identifier}")
    if res.pre_existing_violations:
        lines.append(
            "  pre-existing violations: "
            + ", ".join(f.invariant_id or f.id for f in res.pre_existing_violations)
        )
    if res.still_proved:
        icon = "[OK]" if ascii_icons else "✔"
        lines.append(f"  {icon} still proved: " + ", ".join(res.still_proved))
    for k in res.keeps:
        icon = (
            ("[OK]" if ascii_icons else "✔")
            if k.result == "PRESERVED"
            else ("[X]" if ascii_icons else "✖")
        )
        lines.append(f"  {icon} keep {k.id}: {k.result}" + (f" ({k.note})" if k.note else ""))
    if res.alternatives:
        for alt in res.alternatives:
            lines.append(
                f"  alternatives for {alt.finding_id}: {len(alt.accepted)} accepted, "
                f"{len(alt.rejected)} rejected"
            )
    return "\n".join(lines)


def render_fix_text(
    fix_res: FixResult,
    written_plans: list[tuple[str, str]] | None = None,
    *,
    ascii_icons: bool = False,
) -> str:
    """Render Flow B terminal output for flagproof fix."""
    if not fix_res.accepted and not fix_res.rejected:
        return MSG_NO_FIX_FOUND

    ok_icon = "[OK]" if ascii_icons else "✔"
    bad_icon = "[X]" if ascii_icons else "✖"
    lines: list[str] = [f"{fix_res.finding_id}  fix candidates"]
    for c in fix_res.accepted:
        cid = c.candidate_id or "C1"
        lines.append(f"  {cid}  {ok_icon} ACCEPTED  {_format_actions(c.actions)}")
        if c.proof:
            inv_str = " ".join(c.proof.invariants_checked)
            keep_ids = " ".join(str(k.get("id", "")) for k in c.keeps)
            keep_part = f"keeps {keep_ids} preserved" if keep_ids else "no keeps"
            lines.append(f"      proved {inv_str} · {keep_part} · state delta {c.delta_size}")
    for c in fix_res.rejected:
        cid = c.candidate_id or "C?"
        lines.append(f"  {cid}  {bad_icon} REJECTED  {_format_actions(c.actions)}")
        if c.rejected_by:
            lines.append(f"      {c.rejected_by.reason}")
    if written_plans:
        wrote = ", ".join(f"{path} ({cid})" for path, cid in written_plans)
        lines.append(f"Wrote {wrote}")
    if not fix_res.accepted:
        lines.append(MSG_NO_FIX_FOUND)
    return "\n".join(lines)


def render_lint_text(
    findings: list[LintFinding],
    cov: Coverage,
    *,
    ascii_icons: bool = False,
) -> str:
    """Render terminal output for flagproof lint."""
    icon = "[?]" if ascii_icons else "⚠"
    lines: list[str] = [
        f"flagproof lint  rules {cov.rules_supported}/{cov.rules_total} supported",
        "",
    ]
    if not findings:
        lines.append("No dead rules or unreachable variants found.")
        return "\n".join(lines)
    for item in findings:
        lines.append(f"  {item.id:<6} {icon} {item.lint:<20} {item.detail}")
    lines.append("")
    lines.append(f"{len(findings)} lint finding(s).")
    return "\n".join(lines)


def render_explain_text(
    identifier: str,
    served: dict[str, ServeState],
    decided: dict[str, DecidedByEntry],
    *,
    invariants: list[tuple[str, bool]] | None = None,
    ascii_icons: bool = False,
) -> str:
    """Render terminal output for flagproof explain."""
    arrow = "<-" if ascii_icons else "←"
    lines: list[str] = [f"flagproof explain  id={identifier}", ""]
    for fname in sorted(served):
        st = served[fname]
        state_str = "enabled" if st.enabled else "disabled"
        val_str = f" {st.value}" if st.value is not None else ""
        dec = decided[fname].decided_by if fname in decided else "environment_default"
        lines.append(f"  {fname:<20} {state_str}{val_str:<10} {arrow} {dec}")
    if invariants:
        lines.append("")
        for inv_id, ok in invariants:
            status = "SATISFIED" if ok else "VIOLATED"
            lines.append(f"  {inv_id}: {status}")
    return "\n".join(lines)

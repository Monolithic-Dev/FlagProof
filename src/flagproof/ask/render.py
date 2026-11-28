"""Human-readable terminal renderer for flagproof ask and why-not answers."""

from __future__ import annotations

from flagproof.ask.ir import Answer
from flagproof.checks.whynot import WhyNotResult


def render_answer_text(ans: Answer) -> str:
    """Render Answer as concise sentence + optional witness + coverage line."""
    lines = [
        f"[{ans.verdict.value}] {ans.answer}",
    ]
    if ans.witness is not None:
        t_str = " ".join(f"{k}={v}" for k, v in ans.witness.traits.items())
        lines.append(f"  witness: {t_str}  id={ans.witness.identifier}")
    lines.append(
        f"  coverage: {ans.coverage.rules_supported} of {ans.coverage.rules_total} rules covered"
    )
    if ans.truncated:
        lines.append("  (results truncated)")
    return "\n".join(lines)


def render_whynot_text(res: WhyNotResult) -> str:
    """Render WhyNotResult cleanly for flagproof why-not CLI."""
    lines = [
        f"flagproof why-not  feature={res.feature}  wanted={res.wanted_state}  "
        f"actual=enabled={res.actual_state.enabled},value={res.actual_state.value}",
    ]
    if res.already_satisfied:
        lines.append("  User already receives the requested state.")
    else:
        if res.blocking_rule:
            lines.append(
                f"  blocking rule: {res.blocking_rule.decided_by} "
                f"{res.blocking_rule.segment or ''} (priority={res.blocking_rule.priority})"
            )
        if res.one_trait_fixes:
            lines.append("  One-trait changes (engine-confirmed):")
            for fix in res.one_trait_fixes:
                fl = fix.changes[0]
                lines.append(f"    - {fl.trait}: {fl.from_value} -> {fl.to_value}")
        elif res.best_multi_fix:
            changes = ", ".join(
                f"{c.trait}: {c.from_value} -> {c.to_value}" for c in res.best_multi_fix.changes
            )
            lines.append(f"  Best multi-trait change (engine-confirmed): {changes}")
        else:
            lines.append("  No trait change achieves the wanted state with this identifier bucket.")
    lines.append(f"  rules {res.coverage.rules_supported}/{res.coverage.rules_total} supported")
    return "\n".join(lines)

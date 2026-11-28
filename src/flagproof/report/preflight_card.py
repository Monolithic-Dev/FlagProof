"""Text and summary renderer for Experiment Pre-flight and Ramp Pre-proof results."""

from __future__ import annotations

from flagproof.checks.preflight import PreflightResult
from flagproof.checks.ramp import RampResult
from flagproof.constants import Verdict


def render_preflight_text(res: PreflightResult) -> str:
    """Render concise terminal output for flagproof preflight."""
    lines = [
        (
            f"flagproof preflight  experiment={res.experiment}  feature={res.feature}  "
            f"verdict={res.verdict.value}"
        ),
        (f"rules {res.coverage.rules_supported}/{res.coverage.rules_total} supported"),
        "",
    ]
    for arm in res.arms:
        w_str = ""
        if arm.witness:
            w_str = "  witness: " + " ".join(f"{k}={v}" for k, v in arm.witness.items())
        v_str = f" ({', '.join(arm.violated)})" if arm.violated else ""
        lines.append(
            f"  arm {arm.variant:<10} {arm.percent:5.1f}%  "
            f"reachable={str(arm.reachable).lower():<5}  invariants={arm.invariants}{v_str}{w_str}"
        )
    if res.pinned:
        lines.append("")
        lines.append("Pinned cohorts (decided by segment override before randomization):")
        for p in res.pinned:
            ex = " ".join(f"{k}={v}" for k, v in p.example.items())
            lines.append(f"  segment={p.segment} priority={p.priority} serves={p.serves} ({ex})")
    if res.suggestions:
        lines.append("")
        lines.append("Suggestions:")
        for sug in res.suggestions:
            target = sug.variant or sug.segment or ""
            lines.append(f"  - {sug.kind} {target}: {sug.because}")
    return "\n".join(lines)


def render_ramp_text(res: RampResult) -> str:
    """Render concise terminal output for flagproof ramp."""
    lines = [
        (
            f"flagproof ramp  segment={res.segment}  range=[{res.from_pct:g}, {res.to_pct:g}]  "
            f"verdict={res.verdict.value}  basis={res.ramp_basis_sha256[:18]}..."
        ),
        f"rules {res.coverage.rules_supported}/{res.coverage.rules_total} supported",
    ]
    if res.verdict == Verdict.VIOLATED:
        lines.append(
            f"  {res.violated_invariant} first unsafe split T={res.first_unsafe_split:g}%"
            if res.first_unsafe_split is not None
            else f"  {res.violated_invariant} VIOLATED"
        )
        if res.witness:
            t = " ".join(f"{k}={v}" for k, v in res.witness.traits.items())
            lines.append(f"  witness: {t}  id={res.witness.identifier}")
    else:
        for note in res.notes:
            lines.append(f"  {note}")
    return "\n".join(lines)

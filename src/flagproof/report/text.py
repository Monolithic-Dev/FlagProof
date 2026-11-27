"""Terminal text report formatting for verification findings."""

from __future__ import annotations

from flagproof.checks.verify import FindingsDoc
from flagproof.constants import FindingStatus, Verdict


def render_text(
    doc: FindingsDoc,
    *,
    color: bool = True,
    ascii_icons: bool = False,
    report_path: str = "out/report.html",
) -> str:
    """Render FindingsDoc in the canonical CLI text format."""
    if not doc.findings:
        return (
            "No invariants defined in flagproof.yaml. Nothing to prove. "
            'Try: flagproof propose-invariant "..."'
        )

    short_sha = doc.config_sha256
    if short_sha.startswith("sha256:"):
        short_sha = f"sha256:{short_sha[7:11]}…"

    cov = doc.coverage
    lines: list[str] = [
        f"flagproof verify  env={doc.environment}  config={short_sha}  "
        f"rules {cov.rules_supported}/{cov.rules_total} supported",
        "",
    ]

    for f in doc.findings:
        target_id = f.invariant_id or f.keep_id or f.id
        if f.verdict == Verdict.VIOLATED:
            status_note = (
                "confirmed by the Flagsmith engine"
                if f.status == FindingStatus.CONFIRMED
                else "unconfirmed"
            )
            icon = "[X] " if ascii_icons else ""
            verdict_str = f"{icon}VIOLATED"
            lines.append(f"  {target_id:<6} {f.severity.value:<9} {verdict_str:<10} {status_note}")
            if f.description:
                lines.append(f"         {f.description}")
            if f.witness is not None:
                traits_str = " ".join(f"{k}={v}" for k, v in f.witness.traits.items())
                ident_str = f"id={f.witness.identifier}" if f.witness.identifier else "id=<none>"
                lines.append(f"         witness: {traits_str}  {ident_str}")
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
    return "\n".join(lines)

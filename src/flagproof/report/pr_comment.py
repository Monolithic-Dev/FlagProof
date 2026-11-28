"""Pull-request markdown comment renderer (with in-place update marker)."""

from __future__ import annotations

from flagproof.checks.fixprove import CandidateResult
from flagproof.checks.verify import FindingsDoc
from flagproof.constants import CandidateStatus, Verdict
from flagproof.receipt import Receipt

PR_COMMENT_MARKER = "<!-- flagproof -->"


def render_pr_comment(
    doc: FindingsDoc,
    plan_results: list[tuple[str, CandidateResult]] | None = None,
    receipt: Receipt | None = None,
) -> str:
    """Render a concise Markdown PR comment starting with <!-- flagproof -->."""
    short_sha = doc.config_sha256.removeprefix("sha256:")[:12]
    s = doc.summary
    cov = doc.coverage
    lines: list[str] = [
        PR_COMMENT_MARKER,
        f"### Flagproof · env `{doc.environment}` · config `{short_sha}`",
        (
            f"**Result: ✖ {s.violated} violated · ✔ {s.proved} proved · "
            f"? {s.unknown} unknown** · coverage {cov.rules_supported}/{cov.rules_total} rules"
        ),
        "",
        "| | Invariant | Severity | Result |",
        "|---|---|---|---|",
    ]
    for f in doc.findings:
        inv_id = f.invariant_id or f.id
        desc = f.description or ""
        if f.verdict == Verdict.VIOLATED:
            icon = "✖"
            res_str = "VIOLATED (confirmed by the Flagsmith engine)"
        elif f.verdict == Verdict.PROVED:
            icon = "✔"
            res_str = "PROVED for every possible user"
        else:
            icon = "?"
            res_str = f"UNKNOWN ({f.reason or 'unknown'})"
        lines.append(f"| {icon} | {inv_id} {desc} | {f.severity.value} | {res_str} |")

    for f in doc.findings:
        if f.verdict == Verdict.VIOLATED and f.witness is not None:
            tstr = " ".join(f"{k}={v}" for k, v in f.witness.traits.items())
            lines.extend(
                [
                    "",
                    f"<details><summary>Witness for {f.invariant_id or f.id}</summary>",
                    "",
                    f"`{tstr}` · `{f.witness.identifier}`",
                    "</details>",
                ]
            )

    if plan_results:
        lines.append("")
        for plan_id, cres in plan_results:
            if cres.status == CandidateStatus.ACCEPTED and cres.proof is not None:
                invs = ", ".join(cres.proof.invariants_checked)
                keeps = ", ".join(cres.proof.keeps_checked)
                keep_part = f" · ✔ keeps {keeps} preserved" if keeps else ""
                lines.append(
                    f"Plan {plan_id} · ✔ proved {invs}{keep_part} "
                    "· re-proved against the live environment just now."
                )
            else:
                reason = cres.rejected_by.reason if cres.rejected_by else "rejected"
                lines.append(f"Plan {plan_id} · ✖ REJECTED ({reason}).")

    if receipt is not None:
        exp_cls = receipt.exposure.exposure_class.value
        lines.extend(
            [
                "",
                (
                    f"**Receipt `{receipt.receipt_id[:18]}…`** · tier **{receipt.tier.value}** "
                    f"(`{exp_cls}`) · base `{receipt.base_config_sha256[:18]}…`"
                ),
            ]
        )

    lines.extend(["", "Full report attached as the `flagproof-report` artifact."])
    return "\n".join(lines)

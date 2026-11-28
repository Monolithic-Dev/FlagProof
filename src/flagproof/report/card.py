"""Single-file static HTML report renderer using Jinja2 with autoescape."""

from __future__ import annotations

from jinja2 import Environment, PackageLoader

from flagproof.checks.fixprove import FixResult
from flagproof.checks.lint import LintFinding
from flagproof.checks.verify import FindingsDoc
from flagproof.constants import Verdict
from flagproof.engine.replay import DecidedByEntry
from flagproof.report.strings import MODELLING_GAPS, REPORT_OFFLINE_FOOTER


def render_report(
    doc: FindingsDoc,
    *,
    lint: list[LintFinding] | None = None,
    fixes: dict[str, FixResult] | None = None,
    roster_note: bool = False,
    decided_by: dict[str, dict[str, DecidedByEntry]] | None = None,
) -> str:
    """Render an offline, single-file HTML report with witness cards and proofs."""
    env = Environment(
        autoescape=True,
        loader=PackageLoader("flagproof.report", "templates"),
    )
    template = env.get_template("report.html.j2")
    violated = [f for f in doc.findings if f.verdict == Verdict.VIOLATED]
    proved = [f for f in doc.findings if f.verdict == Verdict.PROVED]
    unknown = [f for f in doc.findings if f.verdict == Verdict.UNKNOWN]
    return template.render(
        doc=doc,
        violated_findings=violated,
        proved_findings=proved,
        unknown_findings=unknown,
        lint=lint or [],
        fixes=fixes or {},
        roster_note=roster_note,
        decided_by=decided_by or {},
        modelling_gaps=MODELLING_GAPS,
        offline_footer=REPORT_OFFLINE_FOOTER,
    )

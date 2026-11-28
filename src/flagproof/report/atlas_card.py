"""Single-file static HTML and terminal renderers for Atlas (U6 / FR-32)."""

from __future__ import annotations

from jinja2 import Environment, PackageLoader

from flagproof.checks.atlas import AtlasReport


def render_atlas_text(report: AtlasReport) -> str:
    """Render concise terminal summary for flagproof atlas."""
    lines = [
        (
            f"flagproof atlas  env={report.environment}  "
            f"config={report.config_sha256[:18]}...  "
            f"rules {report.coverage.rules_supported}/{report.coverage.rules_total} supported"
        ),
        (
            f"features ({len(report.features)}): {', '.join(report.features)}  "
            f"reachable: {report.reachable_count} of {report.theoretical_combinations} combinations"
        ),
    ]
    if report.truncated:
        lines.append("WARNING: state limit hit (not all states shown).")
    if report.depth_histogram:
        hist_str = " · ".join(f"depth {d}: {cnt}" for d, cnt in report.depth_histogram.items())
        lines.append(f"overlap depth histogram: {hist_str}")
    lines.append("")
    for idx, entry in enumerate(report.states, start=1):
        chips = ", ".join(
            f"{f}={entry.served[f].value if entry.served[f].value is not None else entry.served[f].enabled}"  # noqa: E501
            for f in report.features
        )
        viol = (
            f"  [VIOLATED: {', '.join(entry.violated_invariants)}]"
            if entry.violated_invariants
            else ""
        )
        prefix = "<=" if entry.depth_upper_bound else ""
        lines.append(f"  S{idx:02d} depth={prefix}{entry.overlap_depth}  {chips}{viol}")
    return "\n".join(lines)


def render_atlas_html(report: AtlasReport) -> str:
    """Render standalone offline single-file HTML Atlas map (no external requests)."""
    env = Environment(
        autoescape=True,
        loader=PackageLoader("flagproof.report", "templates"),
    )
    template = env.get_template("atlas.html.j2")
    max_depth = max(report.depth_histogram.keys(), default=1) or 1
    return template.render(report=report, max_depth=max_depth)

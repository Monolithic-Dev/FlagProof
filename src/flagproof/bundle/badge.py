"""Offline deterministic SVG badge generator for proof bundles (U10)."""

from __future__ import annotations

import html
from pathlib import Path

from flagproof.checks.verify import FindingsDoc


def render_badge_svg(doc: FindingsDoc) -> str:
    """Render an offline self-contained status badge SVG."""
    s = doc.summary
    cov = doc.coverage
    if s.violated > 0:
        color = "#dc2626"
        right = f"{s.violated} violated | {cov.rules_supported}/{cov.rules_total} rules"
    elif s.unknown > 0:
        color = "#d97706"
        right = f"{s.unknown} unknown | {cov.rules_supported}/{cov.rules_total} rules"
    else:
        color = "#16a34a"
        right = (
            f"{s.proved}/{len(doc.findings)} proved | {cov.rules_supported}/{cov.rules_total} rules"
        )

    left = "flagproof"
    lw = 70
    rw = max(140, len(right) * 7 + 20)
    tot = lw + rw
    right_esc = html.escape(right)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{tot}" height="20" role="img" '
        f'aria-label="{left}: {right_esc}">\n'
        f'  <rect width="{lw}" height="20" fill="#1e293b"/>\n'
        f'  <rect x="{lw}" width="{rw}" height="20" fill="{color}"/>\n'
        f'  <text x="{lw // 2}" y="14" fill="#ffffff" font-family="Verdana,sans-serif" '
        f'font-size="11" text-anchor="middle">{left}</text>\n'
        f'  <text x="{lw + rw // 2}" y="14" fill="#ffffff" font-family="Verdana,sans-serif" '
        f'font-size="11" text-anchor="middle">{right_esc}</text>\n'
        "</svg>\n"
    )


def write_badge_svg(doc: FindingsDoc, dest: Path) -> Path:
    """Write offline badge SVG to dest."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(render_badge_svg(doc), encoding="utf-8")
    return dest

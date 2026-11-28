"""Run Flagproof across Flagsmith's own engine-test-data conformance environments (X2)."""

from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path

from flagproof.checks.atlas import build_atlas
from flagproof.checks.lint import run_lint
from flagproof.engine.parity import (
    DEFAULT_ENGINE_TEST_DATA,
    _config_from_case,
    _declared_specs_from_case,
    _strip_json5_comments,
)
from flagproof.invariants.schema import InvariantFile
from flagproof.solver.domains import Domains
from flagproof.solver.encode import encode_config

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_MD = REPO_ROOT / "bench" / "results" / "corpus.md"


def main() -> int:
    cases_dir = REPO_ROOT / DEFAULT_ENGINE_TEST_DATA / "test_cases"
    case_files = sorted(cases_dir.glob("*.json"))
    t0 = time.perf_counter()

    loaded = 0
    not_loadable = 0
    crashes = 0
    total_rules = 0
    supported_rules = 0
    lint_findings_total = 0
    atlas_states_total = 0
    unsupported_ops: dict[str, int] = {}

    for cf in case_files:
        try:
            raw = json.loads(_strip_json5_comments(cf.read_text(encoding="utf-8")))
            cfg = _config_from_case(raw)
        except Exception:
            not_loadable += 1
            continue

        loaded += 1
        try:
            specs = _declared_specs_from_case(raw)
            domains = Domains.from_config(cfg, declared=specs)
            enc = encode_config(cfg, domains=domains)
            cov = enc.coverage()
            total_rules += cov.rules_total
            supported_rules += cov.rules_supported
            for u in cov.unsupported:
                unsupported_ops[u.operator] = unsupported_ops.get(u.operator, 0) + 1

            lint_findings, _, _ = run_lint(cfg)
            lint_findings_total += len(lint_findings)

            if 1 <= len(cfg.features) <= 8:
                atlas = build_atlas(
                    cfg,
                    InvariantFile(version=1, environment=cfg.environment, traits=specs or {}),
                )
                atlas_states_total += atlas.reachable_count
        except Exception:
            crashes += 1

    elapsed = time.perf_counter() - t0
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    ops_str = ", ".join(f"`{k}` ({v})" for k, v in sorted(unsupported_ops.items())) or "none"
    md = "\n".join(
        [
            "# Flagsmith `engine-test-data` Corpus Run (`make corpus`)",
            "",
            f"- **Date:** {date.today().isoformat()}",
            f"- **Source:** `{DEFAULT_ENGINE_TEST_DATA.as_posix()}/test_cases` "
            f"(`{len(case_files)}` files)",
            f"- **Environments loaded:** `{loaded}` (`{not_loadable}` not loadable)",
            f"- **Crashes:** `{crashes}`",
            f"- **Rules covered:** `{supported_rules} / {total_rules}`",
            f"- **Unsupported operators observed:** {ops_str}",
            f"- **Lint findings across corpus:** `{lint_findings_total}`",
            f"- **Reachable Atlas states summed (<= 8 features):** `{atlas_states_total}`",
            f"- **Elapsed:** `{elapsed:.2f}s`",
            "",
        ]
    )
    OUT_MD.write_text(md, encoding="utf-8")
    print(md)
    return 1 if crashes > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())

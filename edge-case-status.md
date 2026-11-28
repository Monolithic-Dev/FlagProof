# Edge-Case & Security Coverage Status

Status of edge cases from [`docs/edge-cases.md`](edge-cases.md) and security checks from [`docs/security-privacy.md`](security-privacy.md).

## Edge Cases

| Range | Area | Status | Verified In |
|---|---|---|---|
| E-01 .. E-07 | Document loading, key validation, retries, large slicing, duplicate names | Implemented & Tested | `tests/unit/test_loader.py`, `tests/e2e/test_cli_exit_codes.py`, `tests/perf/test_perf.py` |
| E-10 .. E-20 | Supported/unsupported operators, type coercion, `PERCENTAGE_SPLIT`, nested rules, MV bounds | Implemented & Tested | `tests/unit/test_encode.py`, `tests/unit/test_domains.py`, `tests/e2e/test_unsupported_downgrade.py`, `tests/parity/test_parity.py` |
| E-21 .. E-29 | Solver timeout/error `UNKNOWN`, replay mismatch, bucket search, vacuous invariants, identity overrides, state cap, determinism | Implemented & Tested | `tests/unit/test_queries.py`, `tests/unit/test_witness.py`, `tests/unit/test_states.py`, `tests/property/test_determinism.py` |
| E-30 .. E-38 | Parser errors with line numbers, diff no-op/pre-existing, keeps preservation/rejection, fix candidates | Implemented & Tested | `tests/unit/test_parser.py`, `tests/unit/test_diff.py`, `tests/unit/test_keeps.py`, `tests/unit/test_fixprove.py`, `tests/e2e/test_scene3.py` |
| E-40 .. E-51 | Stale apply abort, write/post-verify/loud rollback, v2 error, webhook rate limit, watcher dedup/outage/draft PR, bot author guard, CI concurrency | Implemented & Tested | `tests/e2e/test_apply_gating.py`, `tests/e2e/test_apply_rollback.py`, `tests/e2e/test_apply_stale.py`, `tests/e2e/test_webhook.py`, `tests/e2e/test_watcher.py`, `tests/e2e/test_author_guard.py`, `tests/unit/test_action_yaml.py` |
| E-60 .. E-66 | MCP error handling, stateless calls, Fixer retry/fallback, injection aliasing, Policy Writer semantics | Implemented & Tested | `tests/e2e/test_mcp_stdio.py`, `tests/agents/test_fixer.py`, `tests/agents/test_injection.py`, `tests/agents/test_policy_writer.py`, `tests/agents/test_guard.py`, `tests/agents/test_no_leak.py` |
| E-70 .. E-73 | HTML Jinja escaping, empty report, ASCII terminal rendering, output path errors | Implemented & Tested | `tests/unit/test_report.py`, `tests/unit/test_text.py`, `tests/unit/test_cli_errors.py`, `tests/e2e/test_report_golden.py` |

## Security Checks (`S-01 .. S-08`)

- **S-01 (`test_key_separation.py`):** Read commands and MCP tools never touch `FLAGSMITH_ADMIN_KEY`.
- **S-02 (`test_import_rules.py`):** AST matrix enforces `flagproof.flagsmith.writer` imported only from `flagproof.apply`, and `engine` / `solver` / `mcp` / `watch` module boundaries.
- **S-03 (`test_apply_gating.py`):** `apply` requires CI env (`GITHUB_ACTIONS=true`, `GITHUB_REF=refs/heads/main`) or explicit `--i-know-this-is-not-ci` + `FLAGPROOF_DEMO=1`, and restricts plan paths to `fixes/`.
- **S-04 (`test_apply_rollback.py`, `test_apply_stale.py`):** Pre-write live re-proof, `.flagproof/rollback-<id>.json` (`0600`), post-write verification, automatic reverse rollback, audit entry `write=true`.
- **S-05 (`CODEOWNERS`, `docs/branch-protection.md`):** Human code-owner approval required for `flagproof.yaml` and `fixes/**`.
- **S-06 (`test_author_guard.py`):** Blocks PR commits touching `flagproof.yaml` authored by `*[bot]` or AI assistant identities.
- **S-07 (`test_webhook.py`, `test_webhook_signature.py`):** Constant-time HMAC-SHA256 verification, 256 KiB cap, 10 req / 10 s rate limit, untrusted payload discarded.
- **S-08 (`test_redaction.py`, `test_no_leak.py`):** Server keys, admin keys, and real identifiers never appear in stdout, reports, findings JSON, audit logs, watch state, MCP responses, or LLM prompts.

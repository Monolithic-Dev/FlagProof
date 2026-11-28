# Changelog

All notable changes to Flagproof are documented in this file.

## [0.1.0] - 2026-11-28

Initial hackathon release (**Flagsmith x WeMakeDevs "Toggle Wars" — Track 02**).

### Added
- **Environment Loader & Hashing (`FR-01`):** Load Flagsmith environment documents from live server-side API (`ser.*`) or local JSON snapshots with canonical SHA-256 hashing and deterministic XXH3/murmurhash percentage buckets matching `flagsmith-flag-engine==11.1.2`.
- **Z3 Logic Encoder & Witness Builder (`FR-02`..`FR-06`, `FR-11`):** Exact encoding for `EQUAL`, `NOT_EQUAL`, `GREATER_THAN`, `GREATER_THAN_INCLUSIVE`, `LESS_THAN`, `LESS_THAN_INCLUSIVE`, `IN`, `IS_SET`, `IS_NOT_SET`, `MODULO`, `PERCENTAGE_SPLIT`, nested `ALL`/`ANY`/`NONE`, segment priority overrides, multivariate splits, rule coverage tracking, and honest downgrade of unsupported rules (`REGEX`, unsupported JSONPath) to `UNKNOWN`.
- **Real Flagsmith Engine Oracle & Parity Gate (`FR-07`):** Every witness is replayed through `flagsmith-flag-engine`; `102/102` cases agree on `vendor/engine-test-data` with `0` disagreements and `5/5` encoder mutants killed.
- **Invariants, Diffs, Proved Fixes & Dead-Rule Lint (`FR-08`..`FR-10`, `FR-16`):** YAML invariants (`never`, `implies`, `keeps`), change impact diffs (`flagproof diff`), solver-verified fix candidates (`flagproof fix`, `flagproof prove`), and static lint (`flagproof lint`).
- **CLI, Single-File HTML Report & MCP Server (`FR-12`..`FR-14`):** Full Typer CLI (`verify`, `diff`, `fix`, `prove`, `lint`, `explain`, `report`, `parity`, `propose-invariant`, `watch`, `apply`, `mcp`), accessible offline HTML witness report, PR comment renderer, and 5 read-only MCP tools over stdio and streamable HTTP.
- **Aliased Agents & Prompt-Injection Guard (`FR-19`, `FR-20`):** Policy Writer, Fixer, and Explainer with alias isolation (`seg_NNN`, `feat_NNN`, `var_NNN`), no-leak guards, retry/fallback, and semantic equivalence tests.
- **Human Sign-Off CI, Applier with Rollback & Live Watcher (`FR-15`, `FR-17`, `FR-18`, `FR-21`):** Composite `action.yml`, bot author guard (`scripts/author_guard.py`), `CODEOWNERS`, CI-gated `flagproof apply` with `FLAGSMITH_ADMIN_KEY` isolation and automatic reverse rollback, HMAC-SHA256 rate-limited webhook handler, and continuous `flagproof watch` with draft fix PR creation.

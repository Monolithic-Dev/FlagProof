# Flagproof — Verification & Hardening Status

Updated: **2026-11-28** (`main`, version `0.2.0`)

## 1. Step 0 Baseline Measurements

| Gate | Command | Result |
|---|---|---|
| Day 0 | `uv run python scripts/day0_checks.py` | **PASS** — `flagsmith-flag-engine==11.1.2`, `z3-solver==5.4.1.0`, `vendor/engine-test-data`, `MCPServer (mcp 2.x)` |
| Full Test Suite | `uv run pytest -q` | **PASS** — `250 passed, 1 skipped` (zero failures across repository) |
| Parity (`G1`) | `uv run flagproof parity` | **PASS** — `agree 102 \| disagree 0 \| skipped-unsupported 0` |
| Scene 1 (`G2`) | `uv run pytest tests/e2e/test_scene1.py -q` | **PASS** — `1 passed` |
| Mutation check | `uv run python scripts/mutation_check.py` | **PASS** — `5/5 mutants killed` |
| Upgrades A (`G3U-a`) | `make gate-upgrades-a` | **PASS** — `11 passed` |
| Upgrades B (`G3U-b`) | `make gate-upgrades-b` | **PASS** — `17 passed` (including `X1` differential and `X5` bug-class examples) |
| Corpus (`X2`) | `make corpus` | **PASS** — `102/102` official Flagsmith test cases loaded with `0` crashes |
| Bench-lite (`U12`) | `uv run pytest tests/e2e/test_bench.py -q` | **PASS** — `16/16` match `bench/expected.json` (`7/7` unsafe blocked; recorded in `bench/results/latest.json`) |
| Proof Bundle (`U10`) | `uv run flagproof bundle ... && uv run flagproof bundle verify out/bundle` | **PASS** — `3/3` SMT-LIB 2.6 queries verified with `cvc5==1.4.2` |
| Lint & Types | `uv run ruff format --check src tests scripts && uv run ruff check . && uv run mypy --strict src/flagproof/solver src/flagproof/config` | **PASS** — `199 files already formatted`, `All checks passed!`, `14 source files` strict mypy clean |

## 2. Hardening Checklist (`H1`–`H12`)

| # | Check | Status | Evidence / Notes |
|---|---|---|---|
| **H1** | Clean-clone quickstart (no keys) | **PASS** | Fresh `git clone` into temp dir + fresh venv: `uv run flagproof verify --document demo/environment-document.json --invariants flagproof.yaml --out out --no-llm --roster demo/roster.json` exited `1` in `22.6s` (`1 violated, 2 proved, 0 unknown`) |
| **H2** | Determinism across runs | **PASS** | Two independent `flagproof verify` runs produced byte-identical `findings.json` after normalizing `generated_at` and `created_at` |
| **H3** | Witness replay | **PASS** | Every violation witness & `why-not` counterfactual replayed through `flagsmith-flag-engine` |
| **H4** | Canonical exit codes | **PASS** | Verified by `tests/e2e/test_cli_exit_codes.py` (`0` safe, `1` violated, `2` unknown, `3` usage, `4` infra, `5` policy/refused) |
| **H5** | Key separation (`S-01`, `S-02`, `S-10`) | **PASS** | `tests/unit/test_key_separation.py` + `tests/unit/test_import_rules.py` confirm canary `FLAGSMITH_ADMIN_KEY` never leaks and `interlock/` cannot import `flagsmith.writer` or `apply/` |
| **H6** | No secrets in output (`S-06`, `S-11`, `S-12`) | **PASS** | `receipt.py`, `bundle/`, `snapshots.py`, and `agents/guard.py` isolate identifiers/secrets |
| **H7** | Offline demo path | **PASS** | All CLI demo commands (`verify`, `atlas`, `ask`, `preflight`, `ramp`, `collide`, `simplify`, `bundle`) run offline with `--no-llm` and local `demo/` snapshots |
| **H8** | Single-file accessible HTML report | **PASS** | Self-contained HTML with inline CSS and explicit text verdicts (`VIOLATED`, `PROVED`, `UNKNOWN`); Playwright a11y test skips cleanly when Chromium is not installed |
| **H9** | Claims audit | **PASS** | `README.md`, `JUDGES.md`, and `docs/known-issues.md` state coverage bounds, engine trust, and unsigned hash-bound receipts explicitly |
| **H10** | Version pins | **PASS** | Pinned in `pyproject.toml`, `uv.lock`, and `README.md` (`flagproof 0.2.0`, `z3-solver==5.4.1.0`, `cvc5==1.4.2`, `flagsmith-flag-engine==11.1.2`, `mcp==2.3.0`) |
| **H11** | Explain-your-code cards (Rule 7) | **PASS** | `docs/modules.md` documents every package |
| **H12** | Measured numbers only | **PASS** | `docs/parity-report.md` and `bench/results/latest.json` (`2026-11-28`, `N=16`) |

## 3. Upgrade Tasks (`U1`–`U12`)

All 12 upgrades (`U1` Interlock, `U2` Exposure/Receipts, `U3` Experiment Pre-flight, `U4` Symbolic Ramp, `U5` Ask & Why-Not, `U6` Atlas, `U7` Collide, `U8` Structural Diff/Culprit/Bisect, `U9` Simplify, `U10` Proof Bundle + cvc5/SARIF/Badge, `U11` Agent Skill, `U12` Bench-lite + `JUDGES.md`) are implemented, tested, and merged to `main`.

> **Note on live Claude Code / Flagsmith MCP:** `.claude/settings.json` (`PreToolUse` hook), `scripts/discover_flagsmith_mcp.py`, and `tests/e2e/test_interlock_hook.py` / `test_interlock_fail_closed.py` are verified offline; live official Flagsmith MCP server tool-name mapping and `bypassPermissions` behavior depend on the user's connected Claude Code + Flagsmith MCP environment.

## 4. Post-freeze continuation

The following deferred capabilities were subsequently implemented and merged:

| Capability | Evidence |
|---|---|
| Closed-domain `CONTAINS` / `NOT_CONTAINS` | PR #17; `tests/unit/test_encode.py` |
| Feature prerequisites for fix plans and proofs | PR #16; `tests/unit/test_encode.py` |
| Closed-domain numeric SemVer comparisons | PR #18; `tests/unit/test_encode.py` |
| Weighted roster population shares | PR #19; `tests/unit/test_report.py` |
| No-Z3 finite fallback evaluator | PRs #20–#21; `tests/unit/test_fallback.py` |
| Live Interactive Web UI & Showcase | `docs/index.html`; `make ui`; GitHub Pages workflow `.github/workflows/deploy-pages.yml` |

The pinned `vendor/engine-test-data` submodule must be initialized (`git submodule update --init --recursive`) before parity; with it initialized, parity reports `agree 102 | disagree 0 | skipped-unsupported 0`.

The GitHub Actions workflow is currently blocked before runner allocation by an account billing/spending-limit error. This is an external GitHub account issue; local tests and lint remain green.

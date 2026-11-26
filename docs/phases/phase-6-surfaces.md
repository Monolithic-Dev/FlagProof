# Phase 6 — Surfaces: Report, CLI and MCP Server (Gate G3)

## Header

- **Goal (done means):** every check from phases 4 and 5 is reachable from the CLI with the documented exit codes; the offline HTML report shows witness cards; the MCP server exposes the five read-only tools; terminal text, JSON, HTML and PR-comment outputs are golden-tested (**Gate G3, Nov 27 end of day**).
- **Preconditions:** `phase-5-complete`.
- **Implements:** `ux-flows.md` sections 1 to 7; `api-spec.md` sections 1 to 3; `distribution.md` section 4 (MCP config); `prd.md` FR-12 to FR-14; `edge-cases.md` E-60 to E-62, E-70 to E-73; `security-privacy.md` S-01 (key separation for these commands), S-08.
- **Streams:** B owns report and CLI; C owns the MCP server; D owns the video storyboard input (witness card appearance).
- **Plan at a glance:** see `phase-1-scaffolding.md`.

## Task breakdown

### 1. Report renderers (B) — `src/flagproof/report/`

- [ ] `card.py::render_report(doc: FindingsDoc, *, lint: list[LintFinding] | None, fixes: dict[str, FixResult] | None, roster_note: bool) -> str` using Jinja2 (`Environment(autoescape=True, loader=PackageLoader("flagproof.report", "templates"))`, E-70). Templates: `templates/report.html.j2` (page) and `templates/witness_card.html.j2` (one card).
- [ ] Card contents exactly per `ux-flows.md` section 3: header (`✖ VIOLATED`, severity, invariant id), witness table (traits and identifier with bucket note), "What the real Flagsmith engine serves this user ✔ confirmed" with decided-by lines (from `explain_decided_by`), the roster line only when `roster_note` and a roster count exist, the AI-written explanation block only when `Finding.explanation` is set (labelled "AI-written explanation (not verified)"), and the fixes section (`<details>`) listing ACCEPTED then REJECTED candidates with proof and keep badges.
- [ ] Report page per section 3: header strip (environment, first 12 chars of the hash, time, tool versions), summary strip, cards, proof list for PROVED invariants with the coverage sentence ("Proved for every possible user under the supported operators: 14 of 14 rules covered, 0 unsupported."), lint section, "Not covered" footer (identity overrides count, unsupported rules, modelling gaps from `solver-encoding.md` section 10), generated-offline footer.
- [ ] Technical requirements: single file, inline CSS, **no external requests**, `<details>` for expand/collapse (no JS needed), light/dark via `prefers-color-scheme`, system font stack, `lang="en"`, landmarks and heading order, contrast at least 4.5:1, print stylesheet with `break-inside: avoid` on cards, ASCII icon fallback not needed in HTML.
- [ ] `text.py::render_text` finalised against the reference output (add lint, diff and fix renderers: `render_diff_text`, `render_fix_text` matching `ux-flows.md` Flow B); respects `NO_COLOR` and `--no-color` and non-UTF-8 locales (`[X] [OK] [?]`) (E-72).
- [ ] `pr_comment.py::render_pr_comment(doc, plan_results) -> str` per `ux-flows.md` section 6 with the marker `<!-- flagproof -->` as the first line.
- [ ] `strings.py` holds all user-facing strings used by the renderers and the error messages of `ux-flows.md` section 5 (exact copy).

### 2. CLI completion (B) — `src/flagproof/cli.py`

Wire each command in `api-spec.md` section 1; every command: load config, run, write outputs under `--out`, append an audit entry, map errors to exit codes.

- [ ] `lint` (`--strict`), `diff --change FILE` (`--alternatives`), `explain --traits JSON [--identifier]`, `fix --finding F-0001 [--no-llm] [--max N]` (the LLM path is phase 7; here `--no-llm` is the only path and `fix` without LLM is the default when no `ANTHROPIC_API_KEY`), `prove --plan FILE`, `report --findings FILE`, `parity` (from phase 3). `apply`, `watch`, `mcp` and `propose-invariant` are registered as stubs that print `implemented in phase N` and exit 3 until their phase; `mcp` is implemented in this phase (section 3).
- [ ] Finding ID stability for `fix --finding F-0001`: `fix` re-runs `verify` (deterministic) and picks the finding by ID; unknown ID → `UsageError`.
- [ ] `fix` writes plans for ACCEPTED candidates to `fixes/` (exit 0 if at least one accepted, 1 if none, E-38 message "No automatic fix found; see witness"), prints the Flow B output.
- [ ] `explain`: validates `--traits` as a JSON object (else `UsageError`), generates `fp-explain-000001` if no identifier is given, runs `replay_user` plus `explain_decided_by`, and prints per feature `enabled/value ← decided by`; if the concrete evaluator and the engine disagree print a warning and write `parity_bugs.jsonl`.
- [ ] Global behaviours: `--format json` prints the JSON document only (no other stdout); progress and notes go to stderr; `-v` enables per-query timings on stderr; unwritable `--out` → `UsageError` (E-73).
- [ ] `make demo` implemented: runs `flagproof verify --document demo/environment-document.json --invariants flagproof.yaml --out out/ --no-llm --roster demo/roster.json`, then opens `out/report.html` (`webbrowser.open` with a try/except, skipped when `NO_BROWSER=1`, prints the path regardless).

### 3. MCP server (C) — `src/flagproof/mcp/server.py`, `tools.py`

- [ ] `server.py`: `FastMCP("flagproof", instructions=<the text in api-spec.md section 3.6>)`; register five tools; `run(transport="stdio")` default; `--http --port` uses streamable HTTP if the installed SDK supports it (Day 0 item 6), else print a clear error. The server reads **only** `FLAGSMITH_SERVER_KEY`, `FLAGSMITH_API_URL`, optional `FLAGPROOF_DOCUMENT` (a file path, for demos) and `ANTHROPIC_API_KEY`; never the admin key (S-01).
- [ ] `tools.py` functions with pydantic-typed arguments and the exact names and I/O of `api-spec.md` sections 3.1 to 3.5:
  - `flagproof_list_invariants(include_status: bool = False)`;
  - `flagproof_verify_change(change: Change, alternatives: bool = False)` → `diff_change` result (JSON dump, truncated to 5 findings and 500-char strings, `truncated` flag);
  - `flagproof_explain_user(traits: dict, identifier: str | None = None)`;
  - `flagproof_suggest_fix(finding_id: str | None = None, change: Change | None = None)` (exactly one; both or neither → error object `invalid_arguments`); no files written;
  - `flagproof_propose_invariant(text: str)` → stub returning `{"error": {"code": "llm_unavailable"}}` until phase 7.
- [ ] Error handling: every tool wraps its body; `FlagproofError` → `{"error": {"code": <snake_case class>, "message": str, "path": optional}}`; unexpected exceptions → `{"error": {"code": "internal", "message": "see server log"}}` and the traceback goes to stderr only (E-60).
- [ ] Config caching: the environment document is re-fetched at most once per 5 s per server process (a tiny TTL cache keyed by nothing; invalidated when `config_sha256` changes); verdicts are **never** cached across hashes (E-61).
- [ ] Cancellation: if the client disconnects, the tool coroutine is cancelled and the Z3 call is bounded by `SOLVER_TIMEOUT_MS`; no partial files are written (tools write nothing) (E-62).
- [ ] Audit: one entry per tool call (`actor="mcp"`), without arguments' contents (only the tool name and result).

### 4. Golden outputs (B) — `tests/e2e/golden/`

- [ ] Generate and commit goldens after reviewing them by eye: `verify.txt` (reference output of `api-spec.md`), `verify.findings.json` (with volatile fields normalised: timestamps, tool versions), `report.html`, `diff_agent.json`, `fix.txt`, `pr_comment.md`, `lint.txt`. A helper `tests/e2e/golden.py::assert_golden(name, text)` supports `UPDATE_GOLDEN=1` to regenerate.

### 5. Tests for this phase

`tests/unit/test_report.py`: `::test_zero_findings_has_summary_no_card` (E-71), `::test_html_escapes_trait_values` (E-70), `::test_no_external_urls_in_html` (regex for `http://`/`https://` outside `<a>`-free text; allow none), `::test_details_present_for_fixes`, `::test_roster_line_only_when_given`, `::test_ai_label_present_when_explanation`.
`tests/unit/test_text.py`: `::test_ascii_icons_fallback` (E-72), `::test_no_color_env`.
`tests/unit/test_cli_errors.py`: `::test_unwritable_out_exit_3` (E-73), `::test_bad_traits_json_exit_3`, `::test_unknown_finding_exit_3`.
`tests/e2e/test_cli_exit_codes.py` (extend from phase 4): `lint --strict` exit 1, `diff` exits 0/1/2, `fix` exits 0/1, `prove` exits 0/1.
`tests/e2e/test_mcp_stdio.py`: starts `flagproof mcp` as a subprocess with `FLAGPROOF_DOCUMENT=demo/environment-document.json`, uses the MCP Python client to `list_tools` (exactly 5 names), calls each tool with valid input and asserts the shapes of `api-spec.md`; malformed change → structured error (E-60); closing the client mid-call leaves no files (E-62).
`tests/e2e/test_report_golden.py`, `tests/e2e/test_text_golden.py`.
`tests/unit/test_key_separation.py::test_read_commands_never_touch_admin_key` (S-01): run `verify`, `lint`, `diff`, `explain`, `fix`, `prove`, `report`, and the MCP tools with `FLAGSMITH_ADMIN_KEY=ser.CANARY-ADMIN` set and a mock transport; assert no request header, log line or output contains the canary.
Accessibility smoke (if Playwright is installed): `tests/e2e/test_report_a11y.py` loads `out/report.html`, asserts one `<h1>`, landmark roles, every `<table>` has `<th>`, no console errors; skipped with a visible warning otherwise.

## Real-world engineering concerns

- **Output safety:** all report text is autoescaped; witness strings come from synthetic values but trait constants come from the document (hostile input possible).
- **Exit codes are a contract:** a single `exit_code_for` function (phase 4) is reused everywhere; test it exhaustively.
- **MCP resilience:** tool functions are stateless and bounded; no tool can block more than `SOLVER_TIMEOUT_MS * (number of invariants + keeps)`; document the worst case in the tool description.
- **Logging:** structured stderr lines (`level=info cmd=verify ms=812 verdicts=1v/2p/0u`), no secrets.

## Definition of done (Gate G3)

- [ ] `make gate-product` (`pytest tests/e2e -q -k "not watcher"`) is green: verify, diff, fix proving including a rejected candidate, lint, CLI exit codes, MCP tools, goldens.
- [ ] `claude mcp add flagproof -- flagproof mcp` (with `FLAGPROOF_DOCUMENT` set) lets Claude Code call `flagproof_verify_change` and receive the VIOLATED witness (manual check recorded in `docs/g3-notes.md`).
- [ ] `make demo` opens a report whose first visible element is the violated I-001 card; the card shows the witness, "confirmed", decided-by lines, roster line `0 of 2,000`, and (expanded) 1 or 2 accepted fixes and 1 rejected fix.
- [ ] `git tag phase-6-complete`.
- [ ] If G3 fails: cut per `roadmap.md` section 5 (Action first) and record the decision; the witness and fix story must still work.

## Risks and blockers

| Risk | Mitigation |
|---|---|
| MCP SDK API differs from assumptions | Pin the version; use the SDK's documented `FastMCP` decorators; keep the tool logic in plain functions so only the registration changes |
| Golden files churn | Normalise volatile fields; regenerate only with `UPDATE_GOLDEN=1` and review the diff |
| Report looks plain | Reserve 2 hours of design polish on the witness card only; the card is the demo's hero element |
| Typer exit-code handling surprises | Wrap the app entry in a small `main()` that catches `FlagproofError` once |

## Time budget

12% of effort (about 10 h), Nov 27 12:00 to 24:00, overlapping the end of phase 5. **Cut first:** accessibility smoke test, `report` command (re-render), `explain` CLI command (keep the MCP tool), PR-comment renderer polish (keep the plain table). **Never cut:** the witness card and `verify`/`diff`/`fix` output.

## Handoff

Phase 7 can assume: a working CLI, report and MCP server with the `propose-invariant` tool stubbed, goldens, `Finding.explanation` slot rendered, `fix --no-llm` path. Phase 8 can assume: `prove` and `report` commands, PR-comment renderer, audit logging. Commit message `phase 6: report, CLI, MCP (G3 passed)`; tag `phase-6-complete`.

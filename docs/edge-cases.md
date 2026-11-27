# Flagproof — Edge Cases and Failure Modes

Each row has an ID (`E-xx`), the situation, the required behaviour, and the test that proves it. IDs are referenced from `testing.md`. Constants and exit codes: `architecture.md` section 7.

## 1. Document loading

| ID | Situation | Required behaviour | Test |
|---|---|---|---|
| E-01 | Document has zero segments or zero features | Verify runs; invariants over missing features are validation errors (exit 3); empty config with only boolean defaults is valid | `unit/test_loader.py` |
| E-02 | Document shape differs from `ConfigModel` expectation (new field, renamed field) | Unknown fields ignored; missing required fields → exit 4 with the JSON path of the problem | `unit/test_loader.py` |
| E-03 | Client-side key instead of `ser.` key | Exit 3 with the message in `ux-flows.md` section 5 | `e2e/test_cli_exit_codes.py` |
| E-04 | HTTP 401/403/404/5xx/timeouts | Exit 4; GETs retried `HTTP_MAX_RETRIES`; watcher keeps last good state | `unit/test_client_retries.py` |
| E-05 | Very large document (more than 200 features or 500 segments) | Warn; proceed; dependency-cone slicing per invariant keeps queries small | `unit/test_slicing.py` |
| E-06 | Invariants reference an environment different from the loaded one | Refuse unless `--environment` override (exit 3) | `unit/test_parser.py` |
| E-07 | Duplicate feature or segment names | Action DSL cannot address them: exit 3 for DSL operations; `verify` works (uses IDs internally) | `unit/test_actions.py` |

## 2. Encoding and operators

| ID | Situation | Required behaviour | Test |
|---|---|---|---|
| E-10 | Unsupported operator (REGEX, unsupported CONTAINS, float modulo) | Free Bool, counted, listed; PROVED touching it downgrades to UNKNOWN (`unsupported_rule`) | `unit/test_unsupported.py` |
| E-11 | Rule value cannot be coerced to the trait's type | Condition is constant False (engine behaviour); counted as supported | `parity` case |
| E-12 | Trait unset | `isset[t]` false; all operators false except IS_NOT_SET | `parity/unset_not_equal` |
| E-13 | Percentage threshold at 0 or 100, or exactly equal to the bucket | `<=` semantics; 0 matches only bucket 0; 100 matches all | `parity/percentage_boundary` |
| E-14 | Same trait compared as int in one rule and string in another | Validation error (exit 3), message names both rules | `unit/test_domains.py` |
| E-15 | Empty ALL / ANY / NONE node | Matches `flag_engine` `context_matches_rule`: empty `conditions` or empty `rules` evaluates to `True` (even in `ANY`); `conds_match and rules_match` | `parity` & `unit/test_encode.py` |
| E-16 | Deep nesting (more than 6 levels) in segments | Supported (no depth cap for segments); invariant expressions capped at 6 | `unit/test_nesting.py` |
| E-17 | Multivariate allocations sum above 100 or negative | Treat as invalid document (exit 4) | `unit/test_loader.py` |
| E-18 | Segment shared by several features | One `segment_match` term per segment in `Encoding` (memoised); `bucket[segment_id]` shared across features (same user, same bucket) | `property/test_encoder_vs_engine.py` |
| E-19 | Two segments with percentage splits | Separate bucket variables (different keys); a user can be in both | same |
| E-20 | Numeric trait with decimal constants | Real sort; comparison semantics match engine on `engine-test-data` | `parity` |

## 3. Solver, witness and replay

| ID | Situation | Required behaviour | Test |
|---|---|---|---|
| E-21 | Z3 timeout | UNKNOWN (`timeout`), exit 2, never PROVED | `unit/test_timeout.py` (tiny timeout on a hard formula) |
| E-22 | Z3 internal error | UNKNOWN (`solver_error`), logged | `unit/test_solver_error.py` |
| E-23 | Witness does not replay | Status UNCONFIRMED, reason `model_mismatch`, written to `parity_bugs.jsonl`, not counted as violation, exit unchanged by it (exit 2 if it leaves an UNKNOWN) | `e2e/test_mismatch.py` (inject a deliberately wrong encoder) |
| E-24 | No identifier realises the bucket cells | Status UNCONFIRMED, reason `unrealised_bucket`, verdict UNKNOWN | `unit/test_witness.py` (cell of width 1e-9) |
| E-25 | Model leaves a trait unconstrained | Omit the trait if `isset` false; else choose `0`, `false`, or `other-value` | `unit/test_witness.py` |
| E-26 | Invariant is trivially true or trivially false (for example `never` of a contradiction) | PROVED with note "vacuous"; `never` of a tautology → VIOLATED with an arbitrary witness; parser warns on constant expressions | `unit/test_vacuous.py` |
| E-27 | Identity overrides exist for features in an invariant | Report "N identities have overrides for feature X; not covered by the proof" in coverage notes; PROVED still allowed | `unit/test_identity_overrides.py` |
| E-28 | `reachable_states` hits `MAX_REACHABLE_STATES` | `truncated: true`; state delta marked partial | `unit/test_states.py` |
| E-29 | Two witnesses possible for the same finding | Deterministic: same input → same witness (fixed seed, sorted iteration) | `property/test_determinism.py` |

## 4. Invariants, changes and keeps

| ID | Situation | Required behaviour | Test |
|---|---|---|---|
| E-30 | Invariant references unknown feature, trait or value | Exit 3 with `flagproof.yaml:LINE` | `unit/test_parser.py` |
| E-31 | Change refers to a segment or feature that does not exist | `invalid_change` error with JSON path; exit 3; MCP error object | `unit/test_actions.py` |
| E-32 | Change is a no-op | verdict PROVED if base is PROVED, with note "no effective change" | `unit/test_diff.py` |
| E-33 | Base config already violates an invariant, change keeps violating it | `new_violations` empty; response lists `pre_existing_violations`; exit 1 only if the change introduces new ones or the plan claims to fix and does not | `unit/test_diff.py` |
| E-34 | Keep with empty population (UNSAT population) | Warning "keep K-xxx matches no user"; counts as preserved | `unit/test_keeps.py` |
| E-35 | Fix candidate resolves the finding but violates a keep | REJECTED with keep ID and witness (the demo's C3) | `e2e/test_scene3.py` |
| E-36 | Fix candidate fixes F-0001 but breaks a previously PROVED invariant | REJECTED, reason names the invariant and witness | `unit/test_fixprove.py` |
| E-37 | `add_segment_condition` affects other features using that segment | Allowed; proof covers all invariants; plan summary lists the other features affected | `unit/test_actions.py` |
| E-38 | Template generator finds no candidate | Exit 1 from `fix` with message "No automatic fix found; see witness" | `e2e/test_fix_none.py` |

## 5. Apply, watcher and CI

| ID | Situation | Required behaviour | Test |
|---|---|---|---|
| E-40 | Environment changed between PR approval and apply (stale plan) | Applier re-fetches and re-proves; if no longer proved or keeps violated → exit 1, nothing written | `e2e/test_apply_stale.py` |
| E-41 | Write fails midway through a multi-action plan | Restore snapshots for completed actions; exit 5; plan status ROLLED_BACK | `e2e/test_apply_rollback.py` |
| E-42 | Verification after apply fails | Same as E-41 | same |
| E-43 | Rollback itself fails | Exit 5, loud message with manual steps and the snapshots path; audit entry `rollback_failed` | `e2e/test_apply_rollback.py` |
| E-44 | v2 feature versioning environment | Exit 3, clear message | `e2e/test_apply_gating.py` |
| E-45 | Watcher: webhook storm | Debounce `WATCH_DEBOUNCE_SECONDS`; rate limit 10 requests / 10 s | `e2e/test_webhook.py` |
| E-46 | Watcher: webhook missed | Poll catches it within `WATCH_POLL_SECONDS` | `e2e/test_watcher.py` |
| E-47 | Watcher: same violation persists across polls | Alert once per `config_sha256`; re-alert only on hash change or after 24 h | `e2e/test_watcher.py` |
| E-48 | Watcher: fetch fails 3 times | Alert "cannot verify", keep last good state, never report PROVED for stale data | `e2e/test_watcher.py` |
| E-49 | Draft PR creation fails (token missing) | Print the fix plan path and continue; do not crash | `e2e/test_watcher.py` |
| E-50 | PR touches `flagproof.yaml` and an author is a bot | Author guard fails the check with an explanatory message | `e2e/test_author_guard.py` |
| E-51 | Two plans applied close together | Apply workflow `concurrency` group `flagsmith-prod` serialises runs | workflow config review |

## 6. MCP and agents

| ID | Situation | Required behaviour | Test |
|---|---|---|---|
| E-60 | Agent sends malformed change | Structured error, no crash | `e2e/test_mcp_stdio.py` |
| E-61 | Agent calls `verify_change` in a loop with tiny variations | Each call is stateless and bounded by timeout; no caching of verdicts across config hashes | `e2e/test_mcp_stdio.py` |
| E-62 | MCP client disconnects mid-call | Server cancels the solver call; no partial files | `e2e/test_mcp_stdio.py` |
| E-63 | LLM returns invalid JSON / unknown alias / empty candidates | Retry once, then fallback (`ai-pipeline.md` section 7) | `agents/test_fixer.py` |
| E-64 | Segment or feature named with injection text | Aliasing removes it from prompts; output unchanged | `agents/test_injection.py` |
| E-65 | Policy Writer receives a rule that cannot be expressed | Returns `cannot_express` with reason; nothing written | `agents/test_policy_writer.py` |
| E-66 | Policy Writer draft weaker than intended (broader `never` or narrower population) | Caught only by human review; the dry-check verdict is shown and `equivalent()` eval measures this in tests | `agents/test_policy_writer.py` |

## 7. Reporting

| ID | Situation | Required behaviour | Test |
|---|---|---|---|
| E-70 | Trait or constant text contains HTML | Escaped in the report (Jinja autoescape on) | `unit/test_report_escape.py` |
| E-71 | Report for zero findings | Shows the summary strip with all PROVED and coverage; no empty card | `unit/test_report.py` |
| E-72 | Non-UTF-8 terminal | ASCII icons | `unit/test_text.py` |
| E-73 | Output directory not writable | Exit 3 with path | `unit/test_cli_errors.py` |

## 8. Out-of-scope behaviours (documented, not handled)

- Time-based rules, rollouts that change over time, scheduled flag changes.
- Edge Proxy transformations, SDK caching delays, client-side evaluation differences.
- Segments defined only inside experiments (unless Day 0 item 1 shows them).
- Multi-environment invariants.

## 9. Assumptions and open items

- Rows E-11 to E-15 depend on engine behaviour; if a parity test disagrees with this table, the parity result wins and this table is updated the same day.
- E-33 needs a precise definition of "claims to fix": a plan's `for_findings` field.

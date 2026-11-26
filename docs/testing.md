# Flagproof — Testing and Quality

The credibility of the whole product rests on one claim: **the encoder agrees with Flagsmith's engine.** The test plan is built around proving that claim continuously. IDs: requirement IDs (`prd.md`), edge cases (`edge-cases.md`), security checks (`security-privacy.md`), gates (`architecture.md` section 8).

## 1. Test pyramid

| Layer | Location | Count target | Runs |
|---|---|---|---|
| Unit | `tests/unit/` | 100+ | every commit |
| Property / differential | `tests/property/` | 6 properties, 200 examples each in CI, 2000 in `make gate-parity` | every commit (small), gate (large) |
| Parity (`engine-test-data`) | `tests/parity/` | all supported cases | every commit, gate G1 |
| Agents | `tests/agents/` | 40+ recorded cases | every commit (offline), live evals manually |
| End to end | `tests/e2e/` | 20+ | every commit |
| Golden outputs | `tests/e2e/golden/` | terminal text, JSON, HTML, PR comment | every commit |

Tools: `pytest`, `hypothesis`, `respx` (HTTP mocking), `syrupy` or plain golden files, `pytest-timeout` (60 s default).

## 2. Parity harness (`flagproof parity`, gate G1)

For every case in `engine-test-data` (path pinned in `vendor/`):

1. Load the case's environment and identity.
2. Evaluate with the real engine (`engine/replay.py`).
3. If the case uses only supported operators (per `solver/unsupported.py`), also evaluate with the encoder by **fixing the user variables to the case's traits and bucket values** (a concrete evaluation through the Z3 terms with the trait and bucket values substituted) and compare `(enabled, value)` for every feature.
4. Report: `agree N`, `disagree M` (each printed with case ID), `skipped-unsupported K` (each printed with reason). Silent skips are a test failure: the runner asserts `agree + disagree + skipped == total`.

Pass: `disagree == 0`. Pinned to the `engine-test-data` version in `pyproject.toml` (a sub-rule bug was fixed in May 2026; use a version that includes it).

## 3. Differential property tests (the core)

`tests/property/test_encoder_vs_engine.py` with hypothesis strategies:

- `st_config()`: random environment with 1 to 4 features (boolean or multivariate), 1 to 6 segments, rules built from supported operators with nesting up to 3, constants drawn from small pools so collisions occur, 0 to 3 overrides per feature with random priorities, a percentage split in about a third of the segments.
- `st_user(config)`: random traits (including unset), random identifier.

Properties:

| ID | Property |
|---|---|
| P1 | **Encoder = engine:** for every generated config and user, the concrete evaluation of the encoder terms equals the engine's output for every feature |
| P2 | **Witness replay:** for every generated invariant that the solver reports VIOLATED, the witness replays to a state that satisfies the forbidden expression |
| P3 | **Soundness of PROVED:** for every generated invariant the solver reports PROVED, 2000 random users (and for the finite fragment, all region representatives) all satisfy the invariant under the engine |
| P4 | **Fallback = Z3 verdicts** on the finite fragment (`test_fallback_vs_z3.py`, FR-26) |
| P5 | **Determinism:** two runs give identical findings (`test_determinism.py`) |
| P6 | **Lint soundness:** a reported shadowed override never wins for 2000 random users; a reported unreachable variant is never served |

A failing example is shrunk by hypothesis and saved to `tests/property/regressions/` as a permanent test.

## 4. Unit tests by module (examples; one file per row)

| Module | Must cover |
|---|---|
| `config/loader` | demo snapshot loads to 5 features, 9 segments, 14 rules; hash stable under key reordering; identity overrides hashed; E-01, E-02, E-04, E-17 |
| `config/model` | segment ID/name mapping; multivariate allocations |
| `solver/domains` | trait type inference and conflict (E-14); enum with `__other__` |
| `solver/encode` | each operator in isolation; nesting; ALL/ANY/NONE; coercion (E-11); unsupported counting |
| `solver/queries` | demo I-001 VIOLATED, I-002 and I-003 PROVED; reachable states; timeout (E-21) |
| `solver/witness` | bucket cells; identifier search; unrealised bucket (E-24); unconstrained traits (E-25) |
| `invariants/parser` | every example in `invariant-language.md` parses; every validation rule has a failing fixture with the right line number |
| `invariants/compile` | atoms to Z3 and `eval_concrete`; `equivalent(a, b)` |
| `actions/*` | each action kind applies correctly; inverse/rollback restores the original; E-31, E-37 |
| `checks/*` | verify, diff (E-32, E-33), keeps (E-34), fix proving (E-35, E-36), lint on demo (1 shadowed, 1 unreachable) |
| `report/*` | HTML escaping (E-70), golden snapshots, accessibility lint with `axe`-style checks via a headless browser in the gate |
| `import rules` | table in `project-structure.md` section 2 enforced (S-02) |

## 5. Security tests (each security check has one)

| Check | Test file |
|---|---|
| S-01 | `unit/test_key_separation.py` (canary admin key never leaves) |
| S-02 | `unit/test_import_rules.py` |
| S-03 | `e2e/test_apply_gating.py` (env var matrix: missing `GITHUB_ACTIONS`, wrong ref, plan outside `fixes/`, local override without `FLAGPROOF_DEMO`) |
| S-04 | `e2e/test_apply_rollback.py`, `e2e/test_apply_stale.py` (mock Flagsmith with fault injection at each step) |
| S-05 | `e2e/test_author_guard.py` |
| S-06 | `agents/test_no_leak.py`, `agents/test_injection.py` |
| S-07 | `e2e/test_webhook.py` |
| S-08 | `unit/test_redaction.py` |

## 6. Agent tests

| Test | Method |
|---|---|
| Schema adherence | replay recorded responses (valid, invalid, extra fields, unknown aliases) through the same validation code |
| Policy Writer equivalence | 10 plain-language rules with expected invariants; compare with `equivalent()`; at least 8 pass; none broader |
| Fixer loop | scripted LLM returns (a) a good candidate, (b) a candidate rejected by K-002, (c) invalid JSON; assert final ranking and fallback to templates |
| Injection | documents with hostile names; assert request bodies contain only aliases |
| No-leak | assert no key, identifier or raw document string in the request body |
| Live eval (manual, not a gate) | 10 live Fixer runs on F-0001; report acceptance rate in the README |

## 7. End-to-end tests

| Test | Scenario | Requirement |
|---|---|---|
| `test_scene1.py` | `verify` on the demo snapshot: I-001 VIOLATED, confirmed, shape of witness; I-002, I-003 PROVED; coverage 14/14 | FR-05 to FR-07, G2 |
| `test_cli_exit_codes.py` | exit 0, 1, 2, 3, 4 each triggered | FR-12 |
| `test_scene3.py` | `fix` on F-0001: C1 accepted, C3 rejected by K-002, plan file written | FR-10 |
| `test_diff_agent_change.py` | `agent_rollout_change.json` VIOLATED then corrected change PROVED | FR-09 |
| `test_lint.py` | 1 shadowed override, 1 unreachable variant | FR-16 |
| `test_mcp_stdio.py` | start server, list tools (5), call each, malformed input, disconnect | FR-14 |
| `test_watcher.py` | feed the baseline snapshot, then the edited snapshot; alert once; draft PR call made on a mock | FR-18 |
| `test_apply_*` | see section 5 | FR-21 |
| `test_report_golden.py` | HTML and text golden files | FR-13 |
| `test_quickstart.sh` | clean venv, `pip install .`, `make demo` | G4 |

All e2e tests run offline using the demo snapshot and mock HTTP.

## 8. Performance tests

| Test | Budget |
|---|---|
| Demo verify end to end | under 3 s (NFR-01) |
| Synthetic large config (50 features, 100 segments, 400 rules, 20 invariants) | under 60 s; otherwise timeouts show as UNKNOWN and the report says which |
| Witness search worst case (cells 30% and 5%) | under 100 ms median |

## 9. CI (`.github/workflows/ci.yml`)

1. `ruff check`, `mypy --strict` on `solver` and `config`.
2. `pytest -q -x --timeout=60` (unit, property small, parity, agents, e2e).
3. `pip-audit`.
4. On `main` and tags: `make gate-freeze`.
5. Artifacts: `out/report.html`, parity summary, golden diffs.

## 10. Definition of done per tier

| Tier | Done when |
|---|---|
| 0 | G1 and G2 green; P1 and P2 pass at 2000 examples |
| 1 | G3 green; all FR marked M pass; golden files committed |
| 2 | Watcher, agents, apply, rollback tests green; backup video recorded |
| Submission | G4 green; README quickstart verified on a clean machine; video uploaded; submission form complete |

## 11. Assumptions and open items

- `engine-test-data` case format allows fixing traits and extracting the expected feature states; the parity runner adapts to the actual layout on Day 0 item 2.
- Concrete evaluation through Z3 terms uses `z3.substitute` or a model-evaluation with fixed assignments; whichever is faster after measurement.
- The headless-browser accessibility check uses Playwright if available in CI, otherwise it is skipped with a visible warning.

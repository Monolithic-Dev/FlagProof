# Phase 4 — Verify, Witness and Replay (Gate G2)

## Header

- **Goal (done means):** `flagproof verify --document demo/environment-document.json` reports I-001 **VIOLATED and confirmed by the real engine** with a witness user, I-002 and I-003 **PROVED**, coverage 14 of 14, in under 3 s (**Gate G2, Nov 26 22:00 IST**).
- **Preconditions:** `phase-3-complete` (gate G1 passed) and `phase-2-complete` (demo snapshot loads). If G1 failed, this phase is run on the fallback engine per `docs/g1-decision.md`.
- **Implements:** `solver-encoding.md` sections 5 to 8; `invariant-language.md` sections 1 to 4; `data-model.md` sections 3, 5, 7; `architecture.md` section 3; `prd.md` FR-04 to FR-08, FR-11, FR-12 (verify exit codes), NFR-01 to NFR-04; `edge-cases.md` E-21 to E-30.
- **Streams:** A: queries, witness, replay. B: invariants parser/compile, `verify`, text output, CLI `verify`. D: `flagproof.yaml` demo file and e2e test.
- **Plan at a glance:** see `phase-1-scaffolding.md`.

## Task breakdown

### 1. Invariant schema and parser (B) — `src/flagproof/invariants/schema.py`, `parser.py`

- [ ] `schema.py`: pydantic models exactly as `data-model.md` section 3 (`FeatureAtom`, `UserAtom`, `AllExpr`, `AnyExpr`, `NotExpr`, `ImpliesExpr`, `Invariant`, `Keep`, `TraitSpec` reuse from `solver/domains.py`, `InvariantFile`). Validators: ID regexes `^I-\d{3}$` / `^K-\d{3}$`; `severity` enum; `description` at most 200 chars; exactly one of `never` / `implies` (model validator); expression depth at most 6; at most 200 invariants and 200 keeps (section 3 rules 5, 6, 8).
- [ ] `parser.py::load_invariants(path: Path, config: ConfigModel, *, environment_override: str | None = None) -> InvariantFile`:
  - read text; if missing → `UsageError("flagproof.yaml not found")`;
  - `yaml.safe_load` for data and `yaml.compose` for positions; build `line_of(path_tuple) -> int` so every validation error prints `flagproof.yaml:LINE: message` (`invariant-language.md` section 3);
  - cross-validate against `config`: unknown feature, value not in `feature.values` (warning if the feature has free-form values), unknown or undeclared trait (E-30), `environment` mismatch unless `environment_override` (E-06), duplicate IDs;
  - warn on constant expressions (E-26): an expression with no atoms, or `all: []`;
  - all errors collected then raised as one `UsageError` listing every problem (max 20 lines).
- [ ] `flagproof.yaml` at the repo root: exactly the file in `invariant-language.md` section 1 (I-001..I-003, K-001..K-002).

### 2. Compile invariants (B) — `src/flagproof/invariants/compile.py`

- [ ] `compile_expr(enc: Encoding, expr: Expr) -> z3.BoolRef`: atoms per `invariant-language.md` section 4 (`enabled`, `serves`, `serves_not`, user atoms reusing `Encoding.condition_match`-style logic through a small helper `user_atom_term(enc, trait, op, value)` so semantics are identical to segment conditions).
- [ ] `compile_invariant_violation(enc, inv) -> z3.BoolRef`: `never` → `compile_expr(never)`; `implies` → `And(compile_expr(if), Not(compile_expr(then)))`.
- [ ] `eval_concrete(expr: Expr, traits: dict, served: dict[str, ServeState]) -> bool`: pure-Python evaluator of the same grammar for replay checks (user atoms use the same operator semantics: unset trait false except `is_set: false`).
- [ ] `equivalent(enc, a: Expr, b: Expr) -> bool`: UNSAT of `a xor b` (used in phase 7 evals).

### 3. Queries (A) — `src/flagproof/solver/queries.py`

- [ ] `@dataclass QueryResult: status: Literal["sat","unsat","unknown"]; model: z3.ModelRef | None; reason: str | None`.
- [ ] `run_query(formulas: list[z3.BoolRef], timeout_ms: int = SOLVER_TIMEOUT_MS) -> QueryResult`: new `z3.Solver()`, `s.set("timeout", timeout_ms)`; map `z3.sat/unsat/unknown`; `unknown` becomes `reason="timeout"`; catch `z3.Z3Exception` → `reason="solver_error"` (E-21, E-22).
- [ ] `check_invariant(enc: Encoding, inv: Invariant, timeout_ms) -> InvariantResult` where `InvariantResult` has `verdict`, `reason`, `model`, `dependency_cone_unsupported: list[...]`. Assert the violation formula; `unsat` → PROVED; `sat` → candidate violation; `unknown` → UNKNOWN. **Downgrade:** if PROVED but the dependency cone of the features mentioned (via `Encoding.feature_dependency_cone`) touches any unsupported free Bool → UNKNOWN with `reason="unsupported_rule"` (`solver-encoding.md` section 8).
- [ ] `reachable_states(enc, features: list[str], cap: int = MAX_REACHABLE_STATES) -> ReachableStates` with `states: list[State]`, `truncated: bool`; blocking-clause enumeration over the tuple `(enabled[f], value[f])` for each `f`; each state keeps one example model (used in phase 5 `state_delta`) (FR-04, E-28).

### 4. Witness builder (A) — `src/flagproof/solver/witness.py`

- [ ] `build_witness(enc: Encoding, model: z3.ModelRef, features: list[str]) -> Witness` per `solver-encoding.md` section 6:
  1. traits: for each trait with `isset` true in the model read `val` (int/float/bool direct; string enum member → literal; `__other__` → `"other-value"`); unconstrained numeric → `0`, unconstrained bool → `False` (E-25);
  2. bucket cells: for each bucket key used in the formula, sorted threshold list `T_k` from the encoder (`Encoding.bucket_thresholds(key)`), then the cell containing `model(bucket)` with `(lo, hi]` semantics, first cell `[0, t1]`;
  3. identifier search: for `n in range(1, WITNESS_SEARCH_MAX_ATTEMPTS + 1)`: `identifier = f"fp-witness-{n:06d}"`; compute each bucket with `percentage_bucket(key, identity_key(env_key, identifier))`; first identifier inside every cell wins (deterministic);
  4. none found → `Witness(identifier=None)` with the caller marking `reason="unrealised_bucket"` (E-24).
- [ ] `BucketNote` records `{value, cell: [lo, hi], rule}` where `rule` is a human string such as `beta_pro: split <= 30`.

### 5. Replay and confirmation (A) — `src/flagproof/engine/replay.py`

- [ ] Extend `replay_user` (signature unchanged): returns `dict[str, ServeState]` for **all** features.
- [ ] `confirm_violation(config: ConfigModel, inv: Invariant, witness: Witness) -> ConfirmResult` with `confirmed: bool`, `served: dict[str, ServeState]`: replays the witness identifier and traits, then evaluates `eval_concrete(violation_expr, witness.traits, served)`; confirmed only if it is true.
- [ ] On `confirmed == False`: append a JSON line to `out/parity_bugs.jsonl` (`{ts, invariant_id, config_sha256, witness, solver_served, engine_served}`, no keys, no raw document) (E-23).

### 6. Verify check (B) — `src/flagproof/checks/verify.py`

- [ ] `verify(config: ConfigModel, inv_file: InvariantFile, *, timeout_ms: int, roster: list[dict] | None = None, all_segments: bool = False) -> FindingsDoc` implementing `architecture.md` section 3 steps 3 to 6:
  - one `Domains` and one `Encoding` for all invariants;
  - for each invariant sorted by ID: `check_invariant` → on sat: `build_witness` → `confirm_violation` → `Finding(status=CONFIRMED, verdict=VIOLATED)` or `Finding(status=UNCONFIRMED, verdict=UNKNOWN, reason=model_mismatch | unrealised_bucket)`;
  - finding IDs `F-0001`, `F-0002`, ... assigned in invariant order across the run;
  - `roster` (if given): count roster users for whom `eval_concrete(violation_expr, user_traits, replay_user(...))` is true and attach as `Witness.roster_matches = (n, total)`;
  - coverage from the tracker; summary counts; `config_sha256`; tool versions (`flag_engine`, `z3`);
  - identity-override note (E-27) and vacuous-invariant note (E-26) in `FindingsDoc.notes`.
- [ ] `FindingsDoc` pydantic model matches `findings.json` in `data-model.md` section 5 (`schema: "flagproof.findings/1"`).
- [ ] Exit code function `exit_code_for(doc) -> int`: 1 if any CONFIRMED violation, else 2 if any UNKNOWN, else 0.

### 7. CLI `verify` and text output (B) — `src/flagproof/cli.py`, `src/flagproof/report/text.py`

- [ ] `cli.py`: typer app; global options per `api-spec.md` section 1 (a shared `common_options` callback); `verify` command options `--keeps`, `--all-segments`, `--roster PATH`, `--format`, `--out`, `--timeout-ms`; errors: `FlagproofError` → print message → `raise typer.Exit(code=error.exit_code)`.
- [ ] `verify` flow: `load_config` → `load_invariants` → `verify` → write `out/findings.json` (create `out/`; unwritable → `UsageError` E-73) → `render_text` → audit entry (`append_audit(actor="cli", command="verify", ...)`) → exit code.
- [ ] `report/text.py::render_text(doc, *, color: bool, ascii_icons: bool) -> str` matching the reference output in `api-spec.md` section 1 (golden file created in phase 6).

### 8. Tests for this phase

`tests/unit/test_parser.py`: `::test_valid_file_parses`, `::test_every_example_in_invariant_language_md_parses` (extract YAML blocks), `::test_unknown_feature_line_number`, `::test_unknown_trait`, `::test_bad_id_format`, `::test_both_never_and_implies`, `::test_depth_over_6`, `::test_environment_mismatch_exit_3` (E-06), `::test_collects_multiple_errors`.
`tests/unit/test_compile.py`: `::test_serves_requires_enabled`, `::test_serves_not`, `::test_user_atoms_match_segment_semantics`, `::test_eval_concrete_matches_z3_on_random_users`, `::test_equivalent_true_and_false`.
`tests/unit/test_queries.py`: `::test_demo_i001_sat`, `::test_demo_i002_unsat`, `::test_demo_i003_unsat`, `::test_timeout_gives_unknown` (E-21, 1 ms timeout), `::test_unsupported_in_cone_downgrades` (E-10), `::test_reachable_states_demo`, `::test_reachable_truncated` (E-28), `::test_vacuous_never_proved_with_note` (E-26).
`tests/unit/test_witness.py`: `::test_demo_witness_shape` (region EU, plan pro, signup_year < 2022, app_build >= 420, bucket for `beta_pro` <= 30), `::test_identifier_search_deterministic` (E-29), `::test_unrealised_bucket` (E-24, a cell of width 1e-9), `::test_unconstrained_traits_defaults` (E-25), `::test_other_string_literal`.
`tests/unit/test_replay.py`: `::test_confirm_true_for_demo_witness`, `::test_mismatch_written_to_parity_bugs` (inject a wrong witness), `::test_mismatch_not_counted_as_violation` (E-23).
`tests/property/test_encoder_vs_engine.py`: add **P2** (witness replay) and **P3** (PROVED soundness by 2000 random users) at 200 examples in CI; `tests/property/test_determinism.py::test_same_input_same_findings` (P5).
`tests/e2e/test_scene1.py` (**the G2 test**): runs the CLI as a subprocess on the demo snapshot; asserts exit code 1; I-001 `VIOLATED` and `CONFIRMED`; I-002 and I-003 `PROVED`; coverage `14/14`; witness shape; `out/findings.json` validates against `FindingsDoc`; runtime under 3 s (NFR-01). Also `tests/e2e/test_cli_exit_codes.py::test_verify_exit_codes` for 0 (a clean config), 1, 2 (inject unsupported REGEX), 3 (bad YAML), 4 (missing document).

## Real-world engineering concerns

- **Timeouts:** every Z3 call has `SOLVER_TIMEOUT_MS`; a timeout is UNKNOWN and never PROVED.
- **Never claim more than proven:** PROVED with an unsupported rule in the cone is downgraded; UNCONFIRMED witnesses are never shown as violations.
- **Determinism:** fixed seeds, sorted iteration, deterministic identifier order (NFR-03).
- **Observability:** `-v` prints per-query time and result; the audit log gets one entry per run.
- **Concurrency:** none (single-threaded); Z3 contexts are not shared across threads (the watcher in phase 8 creates a fresh `Encoding` per run).

## Definition of done (Gate G2)

- [ ] `make gate-scene1` passes `tests/e2e/test_scene1.py`.
- [ ] `flagproof verify --document demo/environment-document.json --invariants flagproof.yaml` prints the reference output of `api-spec.md` section 1 and exits 1 in under 3 s.
- [ ] P2, P3, P5 pass at 2000 examples; no regressions file left unresolved.
- [ ] `python demo/sample_check.py` prints `Checked 2000 users: 0 in a forbidden state` (uses the real engine through `replay_user`).
- [ ] `git tag phase-4-complete`.
- [ ] If G2 fails at 22:00: decision recorded in `docs/g2-decision.md`: pivot per `roadmap.md` section 4 (Trust Ladder or Track 01). Do not continue to phase 5.

## Risks and blockers

| Risk | Mitigation |
|---|---|
| Witness does not replay (modelling gap) | The replay catches it; fix encoder using the saved `parity_bugs.jsonl` example; add the example as a regression test |
| Bucket cell search slow or fails | Cells are wide in the demo (30%); raise attempts only up to `WITNESS_SEARCH_MAX_ATTEMPTS` |
| Z3 enum performance | Switch the enum sort to Int codes behind `Domains` only |
| YAML line numbers hard with PyYAML | If it takes more than 30 min, report path-based messages (`invariants[0].never.all[1]`) instead and note it; line numbers are polish |
| Verify slower than 3 s | Slice by dependency cone per invariant (encode only the cone's segments) |

## Time budget

18% of effort (about 15 h; the longest phase), Nov 26 12:00 to 22:00 in parallel streams. **Cut first:** `--roster` count, YAML line numbers (use paths), `equivalent()` (needed only in phase 7 evals), `reachable_states` truncation tests; never the confirm-by-replay path.

## Handoff

Phase 5 can assume: parsed invariants, `Encoding`, `check_invariant`, `reachable_states`, witness builder, replay and `confirm_violation`, `verify()`, `FindingsDoc`, working `flagproof verify`, `flagproof.yaml`. Commit message `phase 4: verify + witness + replay (G2 passed)`; tag `phase-4-complete`.

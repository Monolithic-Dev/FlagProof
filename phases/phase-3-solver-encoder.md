# Phase 3 — Solver Encoder and Parity (Gate G1)

## Header

- **Goal (done means):** the Z3 encoder produces, for every supported operator and every nesting form, a served state identical to Flagsmith's real engine on all supported `engine-test-data` cases (**Gate G1, Nov 26 12:00 IST**), with unsupported rules counted and listed, never silently skipped.
- **Preconditions:** phase 1 complete (constants, `ConfigModel`, engine pinned). Phase 2's adapter may still be in progress: develop against a hand-built `ConfigModel` fixture (`tests/fixtures/mini_config.py`) and switch to the demo snapshot when `phase-2-complete` lands.
- **Implements:** `solver-encoding.md` sections 1 to 5, 8 and 9 (fallback as a stretch), `testing.md` sections 2 and 3, `edge-cases.md` E-10 to E-20, `prd.md` FR-02, FR-03, FR-11.
- **Streams:** A (solver core) owns everything here. B may start the invariant parser (phase 4) in parallel.
- **Plan at a glance:** see `phase-1-scaffolding.md`.

## Task breakdown

### 1. Domains — `src/flagproof/solver/domains.py`

- [ ] `class TraitSpec(BaseModel): name: str; type: Literal["string","int","float","bool"]; allowed_values: list[str] | None`.
- [ ] `infer_trait_specs(config: ConfigModel, declared: dict[str, TraitSpec] | None) -> dict[str, TraitSpec]`: for every condition with a `property`, collect constants; declared types win; otherwise infer (all ints → int; any decimal → float; `true`/`false` → bool; else string). Conflicting inferred types raise `UsageError` naming both rules (E-14).
- [ ] `class Domains`: holds per trait `isset: z3.BoolRef`, `val` (Int/Real/Bool or an enum `z3.Datatype` sort with members = rule constants + `__other__`), and a dict `buckets: dict[int | str, z3.ArithRef]` created on demand with bounds `0 <= b < 100`. Method `bucket(key) -> z3.ArithRef` (memoised, E-18, E-19).
- [ ] `coerce_constant(trait: TraitSpec, raw: str) -> object | None`: returns the typed constant or `None` when un-coercible (E-11); bool accepts `true/false` case-insensitively.
- [ ] Enum construction: `z3.Datatype`'s `declare` for each string trait, built once per `Domains`; member names sanitised (`m0`, `m1`, ...) with a reverse map to real strings (never use user strings as Z3 identifiers).

### 2. Operator support table — `src/flagproof/solver/unsupported.py`

- [ ] `SUPPORTED_OPERATORS = {"EQUAL","NOT_EQUAL","GREATER_THAN","GREATER_THAN_INCLUSIVE","LESS_THAN","LESS_THAN_INCLUSIVE","IN","IS_SET","IS_NOT_SET","MODULO","PERCENTAGE_SPLIT"}`; Tier 3 adds CONTAINS/NOT_CONTAINS under `allowed_values`.
- [ ] `class CoverageTracker`: `record_supported(condition)`, `record_unsupported(condition, reason)`; `coverage() -> Coverage` (the `Coverage` model of `data-model.md` section 5); `rules_total` counts leaf conditions of **segments referenced by overrides** (default) or all segments (`all_segments=True`).
- [ ] MODULO on float traits and REGEX are unsupported; unknown operators are unsupported with reason `unknown_operator:<name>`.

### 3. Encoder — `src/flagproof/solver/encode.py`

- [ ] `class Encoding`: fields `config`, `domains`, `tracker`, `unsupported_bools: dict[str, z3.BoolRef]`; methods `condition_match(cond) -> BoolRef`, `rule_match(rule) -> BoolRef`, `segment_match(segment_id) -> BoolRef` (memoised), `served(feature_name) -> ServedTerm` (dataclass with `enabled: BoolRef`, `value: ExprRef`, `value_sort_map`), `feature_dependency_cone(feature_name) -> set[int]` (segment ids reachable from the feature's overrides, used for the UNKNOWN downgrade).
- [ ] `encode_config(config, domains, *, all_segments=False) -> Encoding`: builds nothing eagerly except what is asked for (lazy memoised terms keep queries small, E-05).
- [ ] Condition encoding exactly per `solver-encoding.md` section 3 table: EQUAL/NOT_EQUAL require `isset`; comparisons only for int/float (else `False`); IN splits on commas and trims; IS_SET/IS_NOT_SET; MODULO `divisor|remainder` for int traits (`val % d == r` with Z3 `%`); PERCENTAGE_SPLIT: `bucket(segment_id) <= v` (the segment's id, `float(v)`).
- [ ] Rule nesting per section 3: `ALL` = `And`, `ANY` = `Or`, `NONE` = `Not(Or(...))`, empty-list behaviour as written (E-15; the parity tests may force a change: if so, update `solver-encoding.md` section 3 and `edge-cases.md` E-15 the same day).
- [ ] Un-coercible constants → `z3.BoolVal(False)` counted as supported (E-11).
- [ ] Unsupported condition → fresh `z3.Bool(f"u_{cond.id}")`, recorded via `tracker.record_unsupported`.
- [ ] Served state: override chain as nested `z3.If` in ascending priority; default state with multivariate allocation intervals over `bucket(feature.state_id)` per `solver-encoding.md` section 4; the value is an enum over `feature.values` (a `z3.Datatype` per feature) so `value == B` is a cheap equality.
- [ ] Identity overrides: not encoded by default; `Encoding.identity_override_counts[feature] = n` for coverage notes (E-27).
- [ ] Prerequisites only if FR-25 is on (Day 0 item 3); otherwise no-op.
- [ ] Determinism: iterate features, segments and overrides in sorted id order; set `z3.set_param("smt.random_seed", 0)` and `("sat.random_seed", 0)` in `solver/__init__.py`.

### 4. Concrete evaluation for parity — `src/flagproof/solver/encode.py::evaluate_concrete`

- [ ] `evaluate_concrete(enc: Encoding, traits: dict[str, object], buckets: dict[int | str, float]) -> dict[str, ServeState]`: substitutes fixed values for the domain variables (`z3.substitute` or `z3.simplify` with a model built by `z3.Solver().add(equalities)`; choose the faster after a 10-minute measurement) and reads `enabled`/`value` for every feature. Unset traits set `isset=False`.

### 5. Parity runner — `src/flagproof/engine/replay.py` (minimal) and `src/flagproof/engine/parity.py`

- [ ] `engine/replay.py::replay_user(config: ConfigModel, traits: dict, identifier: str) -> dict[str, ServeState]`: builds `EnvironmentModel` from `config.raw` using the engine's own classes, builds an `IdentityModel` with `TraitModel`s, evaluates all feature states with the engine function recorded in `docs/day0-notes.md`, returns `{feature_name: ServeState}`. (Phase 4 extends this file; keep this signature stable.)
- [ ] `engine/parity.py::run_parity(engine_test_data: Path) -> ParityReport` where `ParityReport` has `agree`, `disagree` (list of `(case_id, feature, expected, got)`), `skipped_unsupported` (list of `(case_id, reasons)`). For each case: load environment + identity + expected feature states from the case file; adapter-convert the case environment to a `ConfigModel`; choose `buckets` by calling `percentage_bucket` for each segment/feature id the case uses with the case identity; compare engine output (`replay_user`) with `evaluate_concrete`; mark cases containing unsupported conditions as skipped with reasons.
- [ ] Assertion at the end: `agree + len(disagree) + len(skipped) == total_cases`; raise `AssertionError` otherwise (no silent skips).
- [ ] CLI hook `flagproof parity [--engine-test-data PATH]` (typer command in `cli.py`, skeleton here): prints the table `agree N | disagree M | skipped-unsupported K` then each disagreement and each skip with reason; exit 0 only if `disagree == 0`, else 1. Missing path → `UsageError`.
- [ ] `make gate-parity` runs `pytest tests/parity -q && flagproof parity` and prints the counts.

### 6. Differential property test (starts here, finished in phase 4) — `tests/property/test_encoder_vs_engine.py`

- [ ] hypothesis strategies `st_config()` and `st_user(config)` as in `testing.md` section 3 (supported operators only; constants from small pools; up to 4 features, 6 segments, nesting depth 3; percentage splits in about a third of segments). Property P1: for every `(config, user, buckets from the real hash)`, `evaluate_concrete == replay_user` for every feature. 200 examples in CI, 2000 for `make gate-parity`.
- [ ] Regressions saved automatically to `tests/property/regressions/`.

### 7. Finite-abstraction fallback (stretch, only if G1 fails or time remains after 12:00)

- [ ] `src/flagproof/solver/fallback.py::enumerate_regions(config, domains) -> Iterator[dict]` per `solver-encoding.md` section 9, and `check_never_fallback(config, expr) -> list[Witness]` evaluating each region representative through `replay_user`. Test P4 `tests/property/test_fallback_vs_z3.py` is added in phase 4/5, not here.

### 8. Unit tests for this phase

`tests/unit/test_domains.py`: `::test_infer_int`, `::test_infer_float`, `::test_infer_bool`, `::test_conflicting_types_raise_usage_error`, `::test_string_enum_has_other`, `::test_coerce_failure_returns_none`.
`tests/unit/test_encode.py`: one test per operator — `::test_equal`, `::test_not_equal_unset_false`, `::test_gt`, `::test_gte`, `::test_lt`, `::test_lte`, `::test_in_list_trims`, `::test_is_set`, `::test_is_not_set`, `::test_modulo_int`, `::test_percentage_split_boundary` (E-13), `::test_all_any_none_nesting`, `::test_empty_nodes` (E-15), `::test_uncoercible_is_false` (E-11), `::test_override_priority_first_match`, `::test_multivariate_default_allocation`, `::test_segment_term_memoised`, `::test_shared_segment_shares_bucket` (E-18), `::test_two_splits_two_buckets` (E-19), `::test_unsupported_becomes_free_bool_and_is_counted` (E-10), `::test_coverage_counts_demo_14_of_14`.
`tests/parity/test_parity.py::test_all_supported_cases_agree`, `::test_totals_add_up`, `::test_unsupported_cases_listed_with_reason`.
`tests/unit/test_determinism_encode.py::test_same_config_same_terms_repr`.

## Real-world engineering concerns

- **Soundness over precision:** any doubt about an operator's semantics means encoding it as unsupported, never guessing (`solver-encoding.md` section 1, rule 2). Parity disagreement on a case with a supported operator is a **blocking bug**, not a skip.
- **Performance:** lazy memoised terms; per-query dependency-cone slicing is added in phase 4; Z3 timeouts are enforced by queries in phase 4 (`SOLVER_TIMEOUT_MS`).
- **Float precision:** buckets are Reals in Z3 but floats in the engine; boundary tests (`percentage_boundary`) use exact thresholds; never compare floats for equality in tests, compare with `<=` using the engine's own function.
- **Z3 string safety:** user strings never become Z3 identifiers (reverse map).

## Definition of done (Gate G1)

- [ ] `make gate-parity` prints `disagree 0` and a skip list; total adds up.
- [ ] Property P1 passes at 2000 examples with no failing example saved.
- [ ] All unit tests listed above are green; `mypy --strict src/flagproof/solver` is clean.
- [ ] `evaluate_concrete` on the demo snapshot (when phase 2 lands) agrees with `replay_user` for 200 random users.
- [ ] If any parity case disagrees and cannot be fixed by 12:00: **decision recorded in `docs/g1-decision.md`: switch to the finite-abstraction fallback** for the demo fragment (do not continue to phase 4 on a disagreeing encoder).
- [ ] `git tag phase-3-complete` (only after G1 passes).

## Risks and blockers

| Risk | Mitigation |
|---|---|
| Engine semantics differ from the spec (unset NOT_EQUAL, percentage `<=`, empty nodes) | Parity cases pin them; update `solver-encoding.md` and `edge-cases.md` immediately |
| `engine-test-data` case format hard to adapt | Budget 30 min; if no case format is adaptable by 11:00, write 30 hand cases from engine runs (`tests/fixtures/engine_cases/`) and report the count honestly |
| Multivariate override shape unclear | Support the shapes Day 0 found; list others as unsupported |
| Sub-rule bug (May 2026) | Use an `engine-test-data` and engine version that includes the fix; pin in `pyproject.toml` |
| Z3 slow on enum sorts | Measure; fall back to Int encoding of enum members if needed |

## Time budget

12% of effort. The calendar window is only 2 hours (10:00 to 12:00) because gate G1 is at 12:00, so this is the **tightest window in the plan** and needs at least two engineers (A plus one from B) working on encoder and parity runner in parallel. If you are one person, G1 will not pass at 12:00: take the fallback decision at 12:00 (`docs/g1-decision.md`) rather than slipping the gate silently. **Cut first:** fallback engine (item 7), then MODULO, then IN with more than 10 values (mark unsupported), never the parity runner.

## Handoff

Phase 4 can assume: `Encoding`, `evaluate_concrete`, `replay_user`, `run_parity`, `flagproof parity`, coverage bookkeeping, deterministic Z3. Commit message `phase 3: encoder + parity gate G1 passed`; tag `phase-3-complete`.

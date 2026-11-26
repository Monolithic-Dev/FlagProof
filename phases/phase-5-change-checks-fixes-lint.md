# Phase 5 — Change Checks, Proved Fixes and Lint

## Header

- **Goal (done means):** a proposed change (the action DSL) can be applied in memory and checked (`diff`), "keep" examples are enforced, fix candidates are generated, **re-proved against all invariants and all keeps**, and written as plan files; the dead-rule lint reports the demo's one shadowed override and one unreachable variant.
- **Preconditions:** `phase-4-complete` (verify, witness, replay working; gate G2 passed).
- **Implements:** `data-model.md` sections 4 and 6; `solver-encoding.md` section 5 (preserve_check and lint queries); `architecture.md` section 4; `ai-pipeline.md` section 5 (template candidates only; the LLM part is phase 7); `prd.md` FR-09, FR-10, FR-16; `edge-cases.md` E-31 to E-38.
- **Streams:** B owns actions, diff, fix proving, plans. A owns the lint and preserve queries. D prepares `demo/agent_rollout_change.json`.
- **Plan at a glance:** see `phase-1-scaffolding.md`.

## Task breakdown

### 1. Action DSL (B) — `src/flagproof/actions/model.py`

- [ ] Pydantic models exactly as `data-model.md` section 4: `ServeState`, `SetEnvironmentDefault`, `SetSegmentOverride`, `RemoveSegmentOverride`, `SetOverridePriority`, `AddSegmentCondition`, `SetConditionValue`, `AddPrerequisite` (kept but rejected by validation unless FR-25 is on); `Action = Annotated[Union[...], Field(discriminator="kind")]`; `Change(BaseModel): environment: str; actions: list[Action]`.
- [ ] `load_change(path: Path) -> Change` (JSON or YAML by extension); errors raise `UsageError` with the JSON path of the problem (`actions[0].segment`) (E-31).

### 2. In-memory application (B) — `src/flagproof/actions/apply_memory.py`

- [ ] `apply_actions(config: ConfigModel, actions: list[Action]) -> ConfigModel`: deep copy then mutate; **pure**, no I/O. Name resolution via `config.feature_by_name` / `segment_by_name`, raising `UsageError(f"unknown segment '{name}'", path)` (E-31).
  - `set_segment_override`: replace the existing override of that segment on that feature or insert; `priority` `top` → renumber so it is 1 and others shift by 1; `bottom` → last; an int places it at that position;
  - `remove_segment_override`: remove or raise if absent;
  - `set_override_priority`: reorder only;
  - `set_environment_default`: replace `Feature.default`;
  - `set_condition_value`: find the condition in `segment` by `operator` (and `property` when given); zero or several matches → `UsageError` naming the segment and operator; replace its `value`; `_patch_raw` updates the same condition in the raw document;
  - `add_segment_condition`: append a `Condition` (id `f"{segment_id}.add.{n}"`) to the segment's first top-level rule if it is `ALL`, else wrap the existing rules in a new `ALL` rule with the added condition (section 4 of `data-model.md`: "added to the segment's top-level ALL rule"); return the list of other features using that segment for plan summaries (E-37);
  - recompute `config_sha256` over the mutated `raw` document: keep `raw` consistent by also mutating a deep copy of `raw` (needed so replay of a witness on the changed config uses the real engine). Implement `_patch_raw(raw, action)` per action kind using the adapter's `RAW` map from phase 2; this is the riskiest function, so test it against the engine (see tests).
- [ ] `inverse(actions: list[Action], before: ConfigModel) -> list[Action]`: for each action the action that restores the pre-state (`set_segment_override` on a new override → `remove_segment_override`; on an existing one → `set_segment_override` with the old state and priority; and so on). Property: `apply_actions(apply_actions(c, a), inverse(a, c)) == c` (compare normalised dumps).

### 3. State delta — `src/flagproof/checks/states.py`

- [ ] `state_delta(base_enc: Encoding, new_enc: Encoding, features: list[str]) -> StateDelta` with `added`, `removed` (each a list of `State`), `truncated: bool`, using `reachable_states` on both and set difference over `(enabled, value)` tuples (FR-04, E-28). `features` = every feature mentioned in any invariant.

### 4. Keeps (A) — `src/flagproof/solver/queries.py`

- [ ] `preserve_check(old_enc: Encoding, new_enc: Encoding, keep: Keep, timeout_ms) -> KeepResult`: both encodings **share user variables and bucket variables**; implement by building `new_enc` with `encode_config(new_config, domains=old_enc.domains)` so `Domains` (traits, buckets) are the same objects (buckets keyed by the same segment/feature-state ids). Assert `population ∧ expect(old) ∧ ¬expect(new)`; sat → `KeepResult(result="VIOLATED", witness=...)` (witness built and replayed on the **new** config via `replay_user(new_config, ...)` to confirm); unsat → PRESERVED; unknown → `UNKNOWN` (treated as not preserved, so a candidate depending on it is rejected with reason `keep_unknown`).
- [ ] `keep_absolute(enc, keep)` for `mode: absolute`.
- [ ] E-34: an empty population (UNSAT `population` alone) returns PRESERVED with `note="matches no user"`.

### 5. Change check — `src/flagproof/checks/diff.py`

- [ ] `diff_change(config, inv_file, change, *, timeout_ms, alternatives: bool=False) -> DiffResult` implementing `api-spec.md` section 2:
  1. `new_config = apply_actions(config, change.actions)`;
  2. `base_doc = verify(config, inv_file)` and `new_doc = verify(new_config, inv_file)`;
  3. `new_violations` = confirmed violations in `new_doc` whose invariant was not violated in `base_doc`; `pre_existing_violations` = violated in both (E-33);
  4. keeps: `preserve_check` for every keep (`preserve` mode vs the base; `absolute` keeps vs the new config);
  5. `state_delta`; coverage from the new config;
  6. verdict: VIOLATED if `new_violations` or any keep VIOLATED; UNKNOWN if any UNKNOWN; else PROVED; a no-op change returns the base verdict with note `no effective change` (E-32);
  7. if `alternatives`: for each new violation call `generate_fixes` (section 6) with the change as context.
- [ ] `DiffResult` model matches the JSON of `api-spec.md` section 2 (`schema: "flagproof.diff/1"`).

### 6. Fix candidates and proving — `src/flagproof/actions/templates.py`, `src/flagproof/checks/fixprove.py`

- [ ] `templates.py::template_candidates(config, inv_file, finding) -> list[list[Action]]` per `ai-pipeline.md` section 5 (templates 1 to 3):
  - **override-to-safe:** for the finding's `never` over atoms `A` and `B`: find the segments in the witness's decided-by chain (via `explain_decided_by(config, witness)` in `engine/replay.py`, added here: a pure evaluator returning, per feature, the deciding override or `environment_default`); emit `set_segment_override(feature=A.feature, segment=<segment that makes B true>, serve=<A feature default state>, priority="top")`. For the demo this yields C1;
  - **narrow-segment:** `add_segment_condition(segment=<segment that makes A true>, operator="NOT_EQUAL", property=<trait of the witness that differs>, value=<witness trait value>)` for each user trait in the witness that appears in the other segment's rules. For the demo this yields C3 (`beta_pro` + `region NOT_EQUAL EU`);
  - **prerequisite:** `add_prerequisite(feature=A.feature, requires=B.feature)` only if FR-25 is on;
  - de-duplicate; at most 6 candidates enter proving.
- [ ] `fixprove.py::prove_candidate(config, inv_file, finding, actions, *, timeout_ms) -> CandidateResult`:
  1. `new_config = apply_actions(config, actions)` (any `UsageError` → candidate REJECTED, reason `invalid_action`);
  2. `new_doc = verify(new_config, inv_file)`; the finding's invariant must be PROVED; no invariant that was PROVED in the base may become non-PROVED (E-36); otherwise REJECTED with the invariant ID and witness;
  3. every keep via `preserve_check`; any VIOLATED or UNKNOWN → REJECTED with `rejected_by={keep, witness}` (E-35);
  4. ACCEPTED candidates get `proof` (invariants checked, keeps checked, coverage, `config_sha256`), `state_delta` size, other features affected;
  5. rollback actions via `inverse`.
- [ ] `generate_fixes(config, inv_file, finding, *, max_candidates=MAX_FIX_CANDIDATES, extra_candidates: list[list[Action]] = []) -> FixResult` ranking ACCEPTED by `(len(actions), delta_size)`, truncating to `max_candidates`, and returning **all** REJECTED candidates too. (The Fixer agent in phase 7 passes `extra_candidates`.)
- [ ] Plan files: `write_plan(result_candidate, finding, out_dir=Path("fixes")) -> Path` producing `fixes/P-000N.yaml` in the exact shape of `data-model.md` section 6 with the next free number; `load_plan(path) -> Plan` with validation; `prove_plan(plan, config, inv_file) -> CandidateResult` re-proves a plan from file (used by `flagproof prove` and the applier).

### 7. Lint — `src/flagproof/solver/queries.py`, `src/flagproof/checks/lint.py`

- [ ] `shadowed_overrides(enc, feature) -> list[Shadowed]`, `unreachable_variants(enc, feature) -> list[str]`, `impossible_segments(enc) -> list[int]` exactly per `solver-encoding.md` section 5 table (each with `SOLVER_TIMEOUT_MS`; timeouts skip the item and add a `note`).
- [ ] `checks/lint.py::run_lint(config, *, timeout_ms) -> list[LintFinding]` with IDs `L-0001...`; messages: `"override of 'eu_legacy_retired' on recs_v2 never applies: every matching user is already matched by 'mobile_modern' (priority 1)"`, `"variant 'urgency' of checkout_cta can never be served"`.

### 8. Demo inputs (D)

- [ ] `demo/agent_rollout_change.json` (the change the agent proposes in the agent-loop scene: raise the `beta_pro` split from 30 to 50):
  ```json
  {"environment": "demo",
   "actions": [{"kind": "set_condition_value", "segment": "beta_pro",
                "operator": "PERCENTAGE_SPLIT", "value": "50"}]}
  ```
- [ ] `demo/agent_rollout_change.corrected.json`: the same action plus `{"kind": "set_segment_override", "feature": "new_pricing", "segment": "eu_legacy_retired", "serve": {"enabled": true, "value": "control"}, "priority": "top"}` (what the agent submits after reading the witness).
- [ ] Spec note: the action kind `set_condition_value` was added to the spec set when this plan was written (it was missing; the agent scene needs to change an existing split). It is already present in `data-model.md` section 4 and `architecture.md` section 7. It is valid in change files and plans and is **not** offered to the Fixer agent in v1.

### 9. Tests for this phase

`tests/unit/test_actions.py`: `::test_set_override_top_renumbers`, `::test_set_override_replaces_existing`, `::test_remove_override`, `::test_reorder_only`, `::test_set_default`, `::test_add_condition_and_affected_features` (E-37), `::test_set_condition_value_split`, `::test_unknown_names_error_with_path` (E-31), `::test_inverse_roundtrip_all_kinds`, `::test_apply_is_pure` (input unchanged), `::test_raw_patch_matches_model` (the patched `raw` evaluated by the real engine for 200 random users equals `evaluate_concrete` on the mutated `ConfigModel`).
`tests/unit/test_diff.py`: `::test_noop_change` (E-32), `::test_agent_change_violates`, `::test_pre_existing_violation_not_new` (E-33), `::test_state_delta_added_state`.
`tests/unit/test_keeps.py`: `::test_k001_preserved_by_c1`, `::test_k002_violated_by_c3`, `::test_empty_population_note` (E-34), `::test_unknown_keep_rejects_candidate`, `::test_shared_user_variables` (sanity: same domains object).
`tests/unit/test_fixprove.py`: `::test_c1_accepted_with_proof`, `::test_c3_rejected_by_k002` (E-35), `::test_candidate_breaking_other_invariant_rejected` (E-36, synthetic), `::test_ranking_prefers_fewer_actions`, `::test_rejected_listed`, `::test_plan_roundtrip_and_reprove`, `::test_no_candidates_returns_empty` (E-38 data side).
`tests/unit/test_lint.py`: `::test_demo_one_shadowed_one_unreachable_zero_impossible`.
`tests/property/test_encoder_vs_engine.py`: add **P6** (lint soundness: reported shadowed override never wins for 2000 random users; reported unreachable variant never served).
`tests/e2e/test_scene3.py` (spec: `testing.md` section 7): `fix` flow on F-0001 returns C1 ACCEPTED, C3 REJECTED by K-002, plan file `fixes/P-0001.yaml` written to a temp dir and re-proved by `prove_plan`.
`tests/e2e/test_diff_agent_change.py`: `agent_rollout_change.json` gives VIOLATED with a witness; the corrected change (agent change plus the C1 override) gives PROVED with keeps preserved.

## Real-world engineering concerns

- **Never trust a plan's own proof:** `prove_plan` recomputes everything from the live config and the invariants file (S-04 foundation).
- **Idempotence:** `apply_actions` on the same inputs always yields the same config; plan numbering is the only stateful part (file scan, atomic create with `O_EXCL`; retry on collision).
- **Safety of `add_segment_condition`:** it can silently change other features; proving covers all invariants, and the summary lists the other affected features.
- **Timeouts:** proving N candidates multiplies solver calls; each candidate has a budget of `4 * SOLVER_TIMEOUT_MS`; exceeding it rejects the candidate with reason `timeout`.

## Definition of done

- [ ] `pytest tests/unit/test_actions.py tests/unit/test_diff.py tests/unit/test_keeps.py tests/unit/test_fixprove.py tests/unit/test_lint.py tests/e2e/test_scene3.py tests/e2e/test_diff_agent_change.py -q` is green.
- [ ] On the demo snapshot: diff of the agent change is VIOLATED; fix candidates: C1 ACCEPTED, C3 REJECTED (K-002); lint reports exactly 1 shadowed override (`recs_v2` / `eu_legacy_retired`) and 1 unreachable variant (`checkout_cta` / `urgency`).
- [ ] P6 passes at 2000 examples.
- [ ] `docs/spec-corrections.md` logs the `set_condition_value` addition (already applied in `data-model.md` section 4 and `architecture.md` section 7) and any other spec corrections found during phases 1 to 5.
- [ ] `git tag phase-5-complete`.

## Risks and blockers

| Risk | Mitigation |
|---|---|
| `_patch_raw` produces a document the engine evaluates differently from the mutated `ConfigModel` | The test `test_raw_patch_matches_model` runs on every action kind; if one kind is hard (`add_segment_condition`), restrict plans to the other kinds plus a documented limitation |
| Shared bucket variables between old and new encodings wrong | Key buckets by stable ids (segment id, feature state id) which actions do not change; test with C1 and C3 |
| Prerequisite candidate unavailable | Demo uses C1 + rejected C3; do not block on FR-25 |
| Proof time explodes with many candidates | Cap 6 candidates, per-candidate budget, slice by dependency cone |

## Time budget

14% of effort (about 12 h), Nov 27 08:00 to 16:00. **Cut first:** `AddPrerequisite` support, `set_override_priority` (keep the other kinds), the "other features affected" summary, then lint's `impossible_segments`. **Never cut:** keeps and the rejected-candidate listing (it is a demo moment).

## Handoff

Phase 6 can assume: `diff_change`, `generate_fixes`, `prove_plan`, `write_plan`/`load_plan`, `run_lint`, `explain_decided_by`, `preserve_check`, the full action DSL with `set_condition_value`, demo change files. Commit message `phase 5: actions, diff, keeps, proved fixes, lint`; tag `phase-5-complete`.

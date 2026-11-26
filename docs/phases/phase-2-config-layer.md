# Phase 2 — Config Layer and Demo Data

## Header

- **Goal (done means):** `load_config()` turns either a local environment document or a live Flagsmith fetch into a validated `ConfigModel` with a stable `config_sha256`; the frozen demo snapshot `demo/environment-document.json` loads to exactly 5 features, 9 segments and 14 rules; the roster file and sample check exist.
- **Preconditions:** phase 1 complete (tag `phase-1-complete`); `docs/day0-notes.md` has the real document shape and the engine's hash function name.
- **Implements:** `data-model.md` sections 2, 5 and 9; `solver-encoding.md` section 6 (hash wrapper only); `edge-cases.md` E-01 to E-07, E-17; `prd.md` FR-01, NFR-06; `security-privacy.md` S-08 (identifier hashing).
- **Streams:** C owns the loader and client; A owns `hashing.py`; D owns the demo files.
- **Plan at a glance** is in `phase-1-scaffolding.md`. This phase runs in parallel with phase 3 (see time budget).

## Task breakdown

### 1. Document adapter (C) — `src/flagproof/config/model.py`

- [ ] `from_environment_document(doc: dict, *, environment_name: str) -> ConfigModel`. Walks the raw document (shape from `docs/day0-notes.md`) and fills the classes in `data-model.md` section 2. This is the **only** function that knows raw field names; keep a module constant `RAW = {...}` mapping logical names to raw keys so a Day 0 difference is a one-line fix.
- [ ] Segment conditions: id each condition `f"{segment_id}.{path}.{index}"` where `path` is the dotted nesting path (`0`, `0.1`, ...). Property field name: use `property_` if the raw JSON has it, else `property`; PERCENTAGE_SPLIT conditions get `property=None`.
- [ ] Features: `kind` from the raw type and presence of multivariate options (`boolean`, `multivariate`, `string`, `int`); `values` = the default value plus every multivariate option value; `state_id` = the feature state's numeric id used as the hash key for multivariate allocation (record exactly which raw field in `docs/day0-notes.md`).
- [ ] Segment overrides: from segment feature states with `priority`; sort by priority ascending; ties break by segment id ascending (deterministic).
- [ ] Identity overrides: hash identifiers immediately: `identifier_hash = "sha256:" + hashlib.sha256(identifier.encode()).hexdigest()`; never store the raw identifier in `ConfigModel`.
- [ ] Validation and error handling inline: missing `feature_states`/`project`/`segments` keys raise `FetchError(f"document missing {path}")` (exit 4, E-02); allocations sum > 100 or negative raise `FetchError` (E-17); unknown extra keys are ignored; zero features or zero segments is valid (E-01).
- [ ] Prerequisites: fill `Feature.prerequisites` only if Day 0 item 3 found them in the document; otherwise leave empty.

### 2. Loader (C) — `src/flagproof/config/loader.py`

- [ ] `canonical_sha256(doc: dict) -> str`: `json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)` then sha256, returned as `"sha256:<hex>"`. Test that key reordering does not change it.
- [ ] `load_document_from_file(path: Path) -> dict`: `UsageError` if the file is missing or not JSON (exit 3).
- [ ] `fetch_document(api_url: str, server_key: str) -> dict`: `httpx.Client(timeout=HTTP_TIMEOUT_SECONDS)`; `GET {api_url}/api/v1/environment-document/` with header `X-Environment-Key`. Validation: reject keys not starting with `ser.` with the exact message from `ux-flows.md` section 5 (E-03; exit 3); do **not** include the key in any exception message. Retries (idempotent GET only): up to `HTTP_MAX_RETRIES` with sleeps 1, 2, 4 s on connect errors, timeouts and 5xx; 401/403/404 are not retried and raise `FetchError("Could not fetch the environment document (HTTP 401). Check the key and FLAGSMITH_API_URL.")` (E-04).
- [ ] `load_config(*, document: Path | None, environment: str | None, api_url: str, server_key: str | None) -> tuple[ConfigModel, str]`: returns `(config, config_sha256)`. If `document` is given use it (offline, NFR-06); else require `server_key` or raise `UsageError` with the exact missing-key message. `config.raw` keeps the unmodified dict for replay.
- [ ] Redaction (S-08): a `_mask(key) -> str` helper returning the first 4 characters plus `…`; the loader logs only masked keys.
- [ ] Snapshots (used by the watcher in phase 8): `save_snapshot(raw, sha)` writes `.flagproof/snapshots/<sha>.json` with mode 0600 and prunes to the newest 20.

### 3. Hashing wrapper (A) — `src/flagproof/config/hashing.py`

- [ ] `percentage_bucket(object_id: int | str, identity_key: str) -> float`: thin wrapper over the engine's `get_hashed_percentage_for_object_ids([object_id, identity_key])` (exact argument shape from Day 0 item 2). Returns a float in `[0, 100)`.
- [ ] `identity_key(environment_key: str, identifier: str) -> str`: the engine's composite-key rule (Day 0 item 2). The environment key used for witnesses is the constant `"fp-demo-env"` when replaying a file document (the document's own `api_key` otherwise), so that witness buckets are the same in the solver search and in replay. Document this in the function docstring.
- [ ] Unit test pins three known (object id, identity key) → bucket values copied from a real engine run, so a library upgrade that changes hashing fails loudly.

### 4. Demo data (D) — `demo/`

- [ ] `demo/environment-document.json`: build it by running `demo/seed_demo.py` against the Day 0 project **or** by hand-editing `demo/raw-document-day0.json` so it contains exactly the features, segments, overrides and priorities in `data-model.md` section 9 (5 features, 9 segments, 14 conditions; overrides table). Then freeze: commit the file and never regenerate without updating tests.
- [ ] `demo/seed_demo.py`: uses `FLAGSMITH_ADMIN_KEY` once to create the project content through the Management API (routes confirmed in Day 0 item 4). Idempotent (checks by name before creating); prints a summary; refuses to run if the environment name is not `demo`.
- [ ] `demo/environment-document.after-dashboard-edit.json`: copy of the frozen snapshot with the `new_signups` override of `bulk_discount` moved to priority 1 (the watcher scene edit in `data-model.md` section 9).
- [ ] `demo/roster.json`: 2,000 synthetic users (`[{"region": ..., "plan": ..., "signup_year": ..., "app_build": ..., "is_internal": ..., "seats": ...}, ...]`) generated by `demo/make_roster.py` with `random.Random(42)`. Constraint enforced by an assertion in the script: **no user** has `region == "EU" and plan == "pro" and signup_year < 2022 and app_build >= 420`.
- [ ] `demo/sample_check.py`: for each roster user, builds an engine identity (`fp-roster-{i:04d}`) and evaluates it with the real engine via `engine/replay.py::replay_user` (created in phase 3; until it exists import it lazily and exit with a clear message). Counts users in the forbidden state of I-001. Prints `Checked 2000 users: 0 in a forbidden state`. Exit 0.

### 5. Unit tests for this phase

- `tests/unit/test_loader.py::test_demo_snapshot_shape` (5 features, 9 segments, 14 conditions, override counts per feature as in the table),
- `::test_hash_stable_under_key_reorder`, `::test_hash_changes_when_value_changes`,
- `::test_missing_key_without_document_exits_3_message`, `::test_client_key_rejected`,
- `::test_http_401_not_retried`, `::test_http_503_retried_three_times_then_fetch_error` (respx),
- `::test_key_never_in_exception_text`,
- `::test_identity_overrides_are_hashed` (fixture with an identity override; assert the raw identifier string is absent from `ConfigModel.model_dump_json()`),
- `::test_allocations_over_100_raises` (E-17), `::test_missing_segments_key_raises_fetch_error` (E-02), `::test_empty_document_valid` (E-01),
- `tests/unit/test_hashing.py::test_pinned_bucket_values`, `::test_bucket_in_range`,
- `tests/unit/test_demo_files.py::test_roster_has_no_forbidden_user`, `::test_after_edit_differs_only_in_bulk_discount_priority`,
- `tests/unit/test_snapshots.py::test_prunes_to_20`, `::test_file_mode_0600`.

## Real-world engineering concerns

- **Timeouts and retries** only on idempotent GETs, bounded (`HTTP_TIMEOUT_SECONDS`, `HTTP_MAX_RETRIES`); a watcher loop (phase 8) must not stack requests, so `fetch_document` is synchronous and single-flight.
- **Determinism:** sorted overrides, stable ids, canonical hash.
- **Memory hygiene:** `raw` is excluded from dumps and logs.
- **Graceful degradation:** a malformed single segment fails the whole load with a path-specific message rather than silently dropping rules (silent drops would make PROVED unsound).

## Definition of done

- [ ] `flagproof.config.loader.load_config(document=Path("demo/environment-document.json"), ...)` returns a `ConfigModel` with 5 features, 9 segments, 14 conditions and a `sha256:` hash.
- [ ] `pytest tests/unit/test_loader.py tests/unit/test_hashing.py tests/unit/test_demo_files.py -q` is green.
- [ ] `python demo/make_roster.py` regenerates an identical `demo/roster.json` (checked by hash in a test).
- [ ] No test output, log line or exception contains the canary key `ser.CANARY0000`.
- [ ] `git tag phase-2-complete`.

## Risks and blockers

| Risk | Mitigation |
|---|---|
| Real multivariate/segment-override shape is awkward | Keep the quirk inside `from_environment_document`; if the live document cannot express the demo exactly, hand-edit the frozen JSON (the demo must be the spec's demo) |
| Seeding via the Management API is slow to get right | `seed_demo.py` is optional for the offline demo; the frozen JSON is what tests use. Cut it first |
| Hash wrapper arguments wrong | Pinned test values plus phase 4 replay catch it; escalate to A immediately |

## Time budget

5% of effort (about 4 h across C, A and D; about 2 h elapsed in parallel). **Cut first:** `seed_demo.py` (use the hand-edited frozen file), then snapshots pruning (keep the writer), then the `after-dashboard-edit` file (build it in phase 8).

## Handoff

Phase 3 and 4 can assume: `load_config`, `ConfigModel` for the demo, `percentage_bucket`, `identity_key`, roster, sample-check script skeleton. Commit message `phase 2: loader, adapter, hashing, demo data`; tag `phase-2-complete`.

# Phase 8 — Integrations and Human Sign-off

## Header

- **Goal (done means):** the human-sign-off pipeline works end to end: a pull request touching `flagproof.yaml` or `fixes/` is checked by the GitHub Action (including the agent-author guard); a merged plan is applied only by a CI job that holds the write key, after re-proving, with verification and automatic rollback; the live watcher detects a dashboard edit, alerts within seconds, and opens a **draft** fix PR without applying anything.
- **Preconditions:** `phase-6-complete` (CLI, report, PR comment renderer, MCP) and `phase-7-complete` (fix generation). `docs/day0-notes.md` confirms the Management API write routes and webhook signature scheme (Day 0 item 4); if any route is unconfirmed, confirm it **first** (section 1).
- **Implements:** `security-privacy.md` S-01 to S-08; `api-spec.md` sections 4 to 6; `architecture.md` sections 4, 5, 9; `data-model.md` sections 6 to 8; `prd.md` FR-15, FR-17, FR-18, FR-21; `edge-cases.md` E-40 to E-51.
- **Streams:** C owns all of it; D reviews the demo flow; B supports PR-comment output.
- **Plan at a glance:** see `phase-1-scaffolding.md`.

## Task breakdown

### 1. Management API writer — `src/flagproof/flagsmith/writer.py`

- [ ] Re-confirm, with one real request each on the demo environment, the routes in `api-spec.md` section 6 (create/change override, delete override, update priorities, update segment rule, read states); record exact paths, payloads and responses in `docs/day0-notes.md` and **correct `api-spec.md` section 6 in place**.
- [ ] `class HttpWriter(FlagsmithWriter)` implementing the Protocol from `api-spec.md` section 6: `resolve(names) -> IdMap` (project, environment, features, segments by name; unknown or duplicate name → `UsageError`), `apply(action, ids) -> AppliedChange` (one method per action kind: `_set_segment_override`, `_remove_segment_override`, `_set_override_priority`, `_set_environment_default`, `_add_segment_condition`, `_set_condition_value`), `snapshot(feature) -> FeatureSnapshot` (default state, all segment overrides with priorities and states, and any segment rules touched), `restore(snapshot)`.
- [ ] `httpx.Client(timeout=HTTP_TIMEOUT_SECONDS, headers={"Authorization": f"Api-Key {admin_key}"})`; **writes are never retried automatically**; reads (resolve, snapshot) retried per `HTTP_MAX_RETRIES`; non-2xx → `FlagproofError` with status and path but not the key or the body of the request.
- [ ] Environment with feature versioning v2 → detect from the environment object (field name confirmed on Day 0) → `UsageError("This environment uses feature versioning v2, which apply does not support yet.")` exit 3 (E-44).
- [ ] Import isolation: `writer.py` is imported **only** by `flagproof/apply/*` (S-02); add `# noqa: write-client` marker and the import-rule test in section 8.
- [ ] `tests/e2e/mock_flagsmith.py`: an in-process fake (httpx `MockTransport`) holding an environment document and the write routes; supports **fault injection** (`fail_on_call=N`, `fail_on_path=...`, `corrupt_after_apply=True` to simulate a write that does not take effect); used by all apply tests.

### 2. Applier — `src/flagproof/apply/applier.py`, `rollback.py`

- [ ] `check_apply_gating(env: Mapping[str, str], plan_path: Path, *, local_override: bool) -> None` (S-03): requires `GITHUB_ACTIONS == "true"`, `GITHUB_REF == "refs/heads/main"`, `plan_path` resolved under `fixes/`; the local override (`--i-know-this-is-not-ci`) is allowed only if `FLAGPROOF_DEMO == "1"`, prints a warning and is recorded in the audit entry; otherwise raise `UsageError` (exit 3) naming the failed condition.
- [ ] `apply_plan(plan_path: Path, *, invariants_path: Path, api_url: str, server_key: str, admin_key: str, writer: FlagsmithWriter | None = None, local_override: bool = False) -> ApplyResult` with the exact order of S-04:
  1. gating check; `load_plan` (invalid → `UsageError`); environment of the plan must equal the invariants file's environment;
  2. fetch the live document (`fetch_document` with the **server key**) → `ConfigModel`, `before_sha`;
  3. **re-prove** with `prove_plan` (phase 5): not ACCEPTED (stale or no longer proved, E-40) → raise `VerificationError` (exit 1), nothing written, audit entry `write=false`;
  4. `ids = writer.resolve(...)`; `snapshots = [writer.snapshot(f) for each affected feature/segment]` **before any write**;
  5. apply actions in plan order; any exception at step *k* → `rollback(snapshots, completed=k)` → `RolledBackError` (exit 5) (E-41);
  6. re-fetch the document; poll up to 3 times at 1 s intervals until `config_sha256` differs from `before_sha` (eventual consistency); if it never changes → treat as failure (the write did not take effect);
  7. re-verify: every invariant that was PROVED before must be PROVED, and the target finding's invariant must be PROVED, keeps `preserve` vs `before` config; failure → `rollback` (E-42) → `RolledBackError`;
  8. success → audit entry (`actor="apply"`, `write=true`, plan id, before/after hashes), print `verified: N/N invariants PROVED after apply`.
- [ ] `rollback.py::rollback(writer, snapshots, completed) -> RollbackResult`: restores in **reverse order**, each restore wrapped; after restoring, re-fetch and compare the hash to `before_sha` when possible; if a restore fails (E-43): raise `RolledBackError` with the message `ROLLBACK FAILED. Restore manually from <path to snapshots file>` and write the snapshots to `.flagproof/rollback-<plan_id>.json` (mode 0600) **before** the first write (so they exist even if the process dies).
- [ ] The plan file's `status` field is **advisory**: the applier does not edit files in the repo (the workflow cannot push to a protected branch); status is recorded in the audit log and the workflow summary. (Clarifies `data-model.md` section 6; add the sentence there.)
- [ ] CLI `apply --plan FILE [--i-know-this-is-not-ci]` wired; reads `FLAGSMITH_SERVER_KEY` and `FLAGSMITH_ADMIN_KEY` (the only command allowed to read the admin key).

### 3. GitHub workflows and Action — `action.yml`, `.github/workflows/`

- [ ] `action.yml` (composite): inputs and outputs per `api-spec.md` section 4; steps: `actions/setup-python@v5` (3.11), `pip install "flagproof==${{ inputs.version }}"` (or from the repo path in the demo repo), run author guard, run `flagproof verify` when `flagproof.yaml` changed, run `flagproof prove --plan` for each changed `fixes/*.yaml`, render the PR comment, post/update it using `gh api` with the `<!-- flagproof -->` marker (find the existing comment id, `PATCH` if found, else `POST`), upload `out/report.html` with `actions/upload-artifact@v4`. Exit codes propagate: exit 1 always fails; exit 2 fails only if `fail-on-unknown`. Pin third-party actions by version tag (and note commit SHAs to pin before release).
- [ ] Changed files: `git diff --name-only origin/${{ github.base_ref }}...HEAD` (requires `fetch-depth: 0`).
- [ ] `scripts/author_guard.py` (S-05, E-50): reads the commits of the PR (`git log --format=%H%x09%an%x09%ae%x09%(trailers:key=Generated-by,valueonly) origin/<base>..HEAD -- flagproof.yaml`); fails (exit 1, message `flagproof.yaml was edited by an agent identity (<name>). Invariants must be authored by a human.`) if any commit touching `flagproof.yaml` has an author name or email matching `*[bot]*`, equal to `flagproof-agent`, or a `Generated-by: flagproof-agent` trailer. Unit-testable pure function `is_agent_author(name, email, trailers) -> bool`.
- [ ] `.github/workflows/flagproof-check.yml`: `on: pull_request` with `paths: ["flagproof.yaml", "fixes/**"]`; permissions `contents: read`, `pull-requests: write`; uses the local action (`uses: ./`) in the demo repo with `document: demo/environment-document.json` so the check works without secrets in forks; a second job variant with the live `server-key` secret for the main repo.
- [ ] `.github/workflows/flagproof-apply.yml`: `on: push` to `main` with `paths: ["fixes/**"]`; `concurrency: {group: flagsmith-prod, cancel-in-progress: false}` (E-51); `environment: flagsmith-prod` (required reviewers, created on Day 0 item 8; holds the `FLAGSMITH_ADMIN_KEY` and `FLAGSMITH_SERVER_KEY` secrets); steps: checkout, install, find plans changed in the push (`git diff --name-only ${{ github.event.before }} ${{ github.sha }} -- fixes/`), `flagproof apply --plan <each>` in sorted order, write a job summary with the result. The admin key is **not** defined as a repository-level secret, only as an environment secret.
- [ ] `.github/CODEOWNERS` verified; branch protection: require PR, require code-owner review, require the `flagproof` check, no direct pushes to `main` (settings checklist in `docs/branch-protection.md`).

### 4. Watcher — `src/flagproof/watch/watcher.py`, `state.py`; `src/flagproof/flagsmith/webhook.py`

- [ ] `state.py`: `WatchState` dataclass + `load_state(path)`/`save_state(path, state)` for `.flagproof/state.json` (`data-model.md` section 8), atomic writes (write temp then `os.replace`).
- [ ] `webhook.py::verify_signature(secret: str, body: bytes, header_value: str | None) -> bool` using `hmac.compare_digest` over `hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()` (scheme confirmed Day 0 item 4); missing header → False.
- [ ] `watcher.py::run_watch(*, interval: int = WATCH_POLL_SECONDS, webhook_port: int | None, open_draft_pr: bool, repo: str | None, document_loader: Callable[[], tuple[ConfigModel, str]], invariants_path: Path, state_path: Path, clock=time, alert: Callable[[AlertEvent], None]) -> None`: loop:
  1. wait for the next poll tick **or** a debounced webhook signal (`WATCH_DEBOUNCE_SECONDS`, E-45);
  2. fetch the document; on failure increment `consecutive_fetch_failures`; at 3 failures emit a `cannot_verify` alert and **never** report PROVED for stale data (E-48); keep `last_good_sha256`;
  3. if `config_sha256 == last_good_sha256` do nothing (E-46 relies on polling);
  4. new hash → save snapshot (`save_snapshot`), build a **fresh** `Encoding` (no Z3 objects reused across runs), run `verify`;
  5. any CONFIRMED violation → alert once per `config_sha256` (E-47: store `last_alert_sha256`; re-alert if the hash changes or after 24 h); alert text per `ux-flows.md` Flow D, including the witness and (if the audit-log webhook payload names an actor) the actor;
  6. if `open_draft_pr`: `fix(..., use_llm=False)` → best ACCEPTED candidate → `write_plan` into a temp dir → `open_draft_pr(repo, plan_text, finding)` (below); failures print the plan path and continue (E-49);
  7. update state; sleep.
- [ ] Webhook receiver (optional extra `watch`): FastAPI app `POST /webhook/flagsmith`: body size cap 256 KiB; verify signature → `401` on failure; JSON parse → `400` on failure; sliding-window rate limit 10 requests / 10 s per process → `429`; on success enqueue a signal and return `202`; **never use the body's contents** beyond logging the event type.
- [ ] `open_draft_pr(repo, plan_text, finding, *, token)` via the GitHub REST API with `httpx`: get default branch sha → create branch `flagproof/fix-<finding-id>-<short-sha>` → `PUT /contents/fixes/P-xxxx.yaml` (base64) → `POST /pulls` with `draft: true`, a body generated by `pr_comment.py`, and label `flagproof` (ignore label failure). Never merges or applies. Missing token → skip with the E-49 message.
- [ ] CLI `watch` options per `api-spec.md`; Ctrl-C exits cleanly (state saved).
- [ ] `demo/watch_demo.sh`: starts `flagproof watch --document-source demo/watch_feed/` where the loader reads the newest file in a directory (a test seam: the demo and tests copy `environment-document.json` then, on cue, `environment-document.after-dashboard-edit.json` into the feed folder). For the live Flagsmith scene, the real loader is used.

### 5. Security checks, final form (S-01 to S-08)

- [ ] `tests/unit/test_import_rules.py::test_import_matrix` implements the whole table of `project-structure.md` section 2 by parsing every module's imports with `ast` (S-02: `flagproof.flagsmith.writer` imported only under `flagproof.apply`).
- [ ] `tests/unit/test_redaction.py`: run `verify`, `watch` (one cycle), `apply` (mock) and the MCP tools end to end with canary key `ser.CANARY-SERVER`, canary admin key `CANARY-ADMIN`, and a document containing an identity override for `canary-identifier@example.com`; grep every produced file, stdout, stderr and the audit log: none of the three strings may appear (S-08).
- [ ] `.gitignore` entry is auto-added on first run of any command writing `.flagproof/` if `.gitignore` exists and lacks it (S-08, section 5 of `security-privacy.md`); directory mode 0700.

### 6. Tests for this phase

`tests/e2e/test_apply_gating.py` (S-03): matrix `GITHUB_ACTIONS` unset/true × `GITHUB_REF` main/other × plan inside/outside `fixes/` × local override with/without `FLAGPROOF_DEMO`; only the allowed combinations proceed; `::test_v2_versioning_exit_3` (E-44).
`tests/e2e/test_apply_rollback.py` (S-04, FR-21): `::test_happy_path_verifies_and_audits`, `::test_failure_at_each_step_rolls_back` (parametrised over `fail_on_call=1..N`), `::test_verification_failure_rolls_back` (`corrupt_after_apply`), `::test_rollback_failure_message_and_snapshot_file` (E-43), `::test_snapshots_written_before_first_write`, `::test_exit_code_5`, `::test_nothing_written_when_reproof_fails`.
`tests/e2e/test_apply_stale.py` (E-40): the live document changes between approval and apply so the plan no longer proves → exit 1, zero write calls on the mock.
`tests/e2e/test_author_guard.py` (S-05, E-50): human commit passes; `dependabot[bot]`, `flagproof-agent`, and a `Generated-by: flagproof-agent` trailer fail; a bot touching only `fixes/` is not blocked by the guard (code owners still review it).
`tests/e2e/test_webhook.py` (S-07, E-45): valid signature 202, bad 401, malformed 400, storm triggers 429, body contents ignored (a malicious payload with a fake `environment` object does not change what is verified).
`tests/e2e/test_watcher.py` (FR-18, E-46 to E-49): baseline then edited snapshot → exactly one alert naming I-002 with a witness; second poll with the same hash → no repeat (E-47); missed webhook still caught by the poll (E-46); 3 failed fetches → `cannot_verify` alert and last good state kept (E-48); draft PR call made on a mocked GitHub (`respx`) with `draft: true` and **no** call to any apply or merge endpoint; missing token → plan path printed, loop continues (E-49).
`tests/unit/test_webhook_signature.py`, `tests/unit/test_watch_state.py::test_atomic_write`, `::test_corrupt_state_resets_safely`.
`tests/unit/test_action_yaml.py`: `action.yml` and both workflows parse; `flagproof-apply.yml` declares `environment: flagsmith-prod` and the concurrency group; `FLAGSMITH_ADMIN_KEY` appears **only** in `flagproof-apply.yml`.

## Real-world engineering concerns

- **Idempotency and races:** the apply workflow is serialised by the concurrency group; the applier re-proves against the live document so double application is harmless or rejected as stale; snapshots written before any write.
- **Retry policy:** reads retried, writes never retried; a failed write triggers rollback, not a blind retry.
- **Rate limiting:** webhook receiver limit; the watcher never polls faster than `WATCH_POLL_SECONDS` (minimum enforced: `--interval` below 5 is rejected).
- **Observability:** audit log for every command; workflow job summaries; watcher prints one line per poll with hash prefix and verdict counts at `-v`.
- **Graceful degradation:** no GitHub token → no draft PR but alerts continue; no webhook → polling only; LLM unavailable → template fixes.
- **Secrets hygiene:** the admin key exists only in the apply job's environment; masked in logs by GitHub and by `_mask`.

## Definition of done

- [ ] `pytest tests/e2e/test_apply_*.py tests/e2e/test_author_guard.py tests/e2e/test_webhook.py tests/e2e/test_watcher.py tests/unit/test_import_rules.py tests/unit/test_redaction.py tests/unit/test_key_separation.py -q` is green.
- [ ] A real demo run in the demo repo: open a PR editing `flagproof.yaml` as a human (check passes), open a PR with a plan (check comments with proof and keeps), merge, approve the `flagsmith-prod` environment, the apply job prints `verified: 3/3 invariants PROVED after apply` against the live demo Flagsmith environment; recorded in `docs/g-apply-notes.md` with a screenshot or log excerpt. If the live write routes cannot be made to work in time, the same flow is demonstrated against the mock and the README says so.
- [ ] Live watcher run: edit the `bulk_discount` override priority in the Flagsmith dashboard; within `WATCH_POLL_SECONDS` the terminal prints the alert with the I-002 witness and a draft PR link; nothing is applied.
- [ ] `grep -R "FLAGSMITH_ADMIN_KEY" src .github | grep -v apply` shows only the CLI `apply` command wiring and `flagproof-apply.yml`.
- [ ] `git tag phase-8-complete`.

## Risks and blockers

| Risk | Mitigation |
|---|---|
| Write routes differ or the segment-rule update is awkward | Support the action kinds that work; limit the demo plan (C1: `set_segment_override`) to the routes confirmed; mark others unsupported in `apply` with a clear message; demo against the mock if needed |
| GitHub Environment reviewers unavailable | Fall back to branch protection + code-owner review as the human gate and state it in the README |
| Watcher draft PR plumbing takes long | Cut the draft PR (print the plan path); keep alert and polling |
| Eventual consistency makes post-apply verification flaky | Poll up to 3 times; if still unchanged, treat as failure and roll back (safe default) |
| Webhook signature scheme unknown | Polling is authoritative; ship the receiver only if Day 0 confirmed the scheme |

## Time budget

14% of effort (about 12 h), Nov 28 08:00 to 18:00 (some Action and gating work can start Nov 27 evening). **Cut first (in this order):** webhook receiver, draft-PR creation, GitHub Action polish (keep `prove` + PR comment script), `HttpWriter` actions other than `set_segment_override`/`remove_segment_override`. **Never cut:** apply gating, re-prove, verify-after-apply with rollback, the author guard, CODEOWNERS (these *are* the Track 02 "human signs" story).

## Handoff

Phase 9 can assume: the complete feature set; all security checks implemented; workflows in place; the demo repo can run the check and apply flows. Commit message `phase 8: action, applier + rollback, watcher, security checks`; tag `phase-8-complete`.

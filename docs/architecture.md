# Flagproof — Architecture

Single source of truth for **names, constants, enums, IDs and exit codes** is section 7. Other files reference it.

---

## 1. Shape of the system

Flagproof ships as one Python package with several entry points. There is no server, database or frontend.

```
                     ┌────────────────────────────────────────────┐
  Flagsmith          │                 flagproof                  │
  (cloud/self-host)  │                                            │
  ┌────────────┐     │  config/    load + normalise document      │
  │ env doc    │────▶│  solver/    Z3 encoding, queries, witness  │
  │ (ser. key) │     │  engine/    replay via flagsmith-flag-engine│
  └────────────┘     │  checks/    verify, diff, lint, fix-prove  │
        ▲            │  agents/    Policy Writer, Fixer (LLM)     │
        │ webhook /  │  report/    witness card, PR comment, text │
        │ poll       │  watch/     poll + webhook receiver        │
        │            │  mcp/       MCP server (5 tools)           │
  ┌────────────┐     │  apply/     applier (CI only, write key)   │
  │ Management │◀────│                                            │
  │ API (write)│     └───────▲───────────▲───────────▲────────────┘
  └────────────┘             │           │           │
      CI job only        CLI user   Claude Code   GitHub Action
                                    (MCP client)  (PR check)
```

## 2. Components

| Component | Module | Responsibility | Talks to |
|---|---|---|---|
| Config loader | `config/loader.py` | Fetch document (live or file), compute `config_sha256`, return `ConfigModel` | Flagsmith read API |
| Config model | `config/model.py` | Normalised, typed view of features, segments, rules, overrides. The **only** module that knows the raw document shape | none |
| Encoder | `solver/encode.py` | `ConfigModel` → Z3 terms for each feature's served state | Z3 |
| Domains | `solver/domains.py` | Trait types, enum domains, bucket variables | none |
| Queries | `solver/queries.py` | `check_invariant`, `reachable_states`, `shadowed_overrides`, `unreachable_variants`, `impossible_segments`, `preserve_check` | Z3 |
| Witness builder | `solver/witness.py` | Model → concrete traits + identifier satisfying bucket intervals | engine hash function |
| Replay | `engine/replay.py` | Evaluate a user through the real engine; compare with the claim | `flagsmith-flag-engine` |
| Parity | `engine/parity.py` | Run `engine-test-data` through encoder and engine | engine, solver |
| Invariants | `invariants/*` | Parse and validate `flagproof.yaml`, compile atoms to Z3 | Z3 |
| Actions | `actions/*` | The action DSL, in-memory application to a `ConfigModel`, template fix generator | none |
| Checks | `checks/*` | Orchestrate verify, diff, lint, fix proving | solver, replay |
| Agents | `agents/*` | Policy Writer and Fixer; schema-validated output only | Anthropic API |
| Reports | `report/*` | Witness card HTML, PR comment markdown, terminal text, JSON | none |
| Watcher | `watch/*` | Poll, webhook, debounce, alert, draft PR | Flagsmith read API, GitHub API |
| MCP server | `mcp/*` | 5 tools over stdio or streamable HTTP | checks |
| Applier | `apply/*` | Re-prove, write via Management API, verify, rollback | Flagsmith write API |
| Audit | `audit.py` | Append-only JSONL log | filesystem |

## 3. Core data flow: `flagproof verify`

1. `loader` fetches or reads the document → `ConfigModel` + `config_sha256`.
2. `invariants.parser` loads `flagproof.yaml` → `Invariant[]`, `Keep[]` (validation errors exit 3).
3. `encode` builds one `Encoding` (shared trait variables, per-feature served-state terms).
4. For each invariant: solver asks SAT of `NOT invariant`.
   - UNSAT → `PROVED`.
   - SAT → model → `witness` builder → `replay`.
     - replay confirms → finding status `CONFIRMED`, verdict `VIOLATED`.
     - replay disagrees → finding status `UNCONFIRMED`, verdict stays `UNKNOWN`, reason `model_mismatch`; recorded as a parity bug (never shown as a violation).
   - timeout → `UNKNOWN`, reason `timeout`.
5. Coverage computed from encoder bookkeeping (`rules_total`, `rules_supported`, unsupported list). If any rule feeding the invariant is unsupported, `PROVED` is downgraded to `UNKNOWN` with reason `unsupported_rule` and the finding states "possible, unproven".
6. Output: terminal text, `out/findings.json`, `out/report.html` (witness cards), exit code.

## 4. Core data flow: fix proving

1. Candidates come from (a) `actions/templates.py` (deterministic) and (b) the Fixer agent (optional, `--no-llm` disables).
2. Each candidate is a list of `Action` (action DSL). `actions.apply_memory` produces `config'` (pure function, no network).
3. Re-encode `config'`. Check every invariant (PROVED required for the target finding's invariant; no previously PROVED invariant may become non-PROVED).
4. For every keep: `preserve_check(config, config')`. Any keep violation → candidate **rejected**, with the keep ID and a witness.
5. Rank accepted candidates by (number of actions, size of reachable-state delta). Keep at most `MAX_FIX_CANDIDATES` accepted plus all rejected ones (for the demo's "rejected by K-002" moment).
6. Write plan files `fixes/P-xxxx.yaml` including the proof block. The human merges via PR.

## 5. Trust boundaries

| Boundary | Rule |
|---|---|
| LLM output | Parsed against a pydantic schema; only action DSL objects or invariant drafts are accepted. Free text is display-only. LLM never sees keys, identity identifiers or raw documents (structural summary only; see `ai-pipeline.md`) |
| Flagsmith text (names, descriptions, segment names) | Treated as untrusted data; passed to the LLM only inside a JSON `data` field, never concatenated into instructions |
| Read credential | `FLAGSMITH_SERVER_KEY` (`ser.`): CLI, MCP, watcher, Action check job |
| Write credential | `FLAGSMITH_ADMIN_KEY`: only the `apply` job; the `apply` command refuses to run unless `GITHUB_ACTIONS=true` (override flag `--i-know-this-is-not-ci` exists for the local demo and is logged) |
| Invariants | Only humans change `flagproof.yaml` (CODEOWNERS + branch protection). Agents write to `proposals/` only |
| Solver verdict | Never decided by the LLM |

## 6. Technology choices

| Concern | Choice | Reason |
|---|---|---|
| Language | Python 3.11+ | `flagsmith-flag-engine` and `z3-solver` are Python; SDK offline handler is Python |
| Solver | `z3-solver` | Mature, python bindings, supports Int/Real/enum/Bool, timeouts |
| Engine oracle | `flagsmith-flag-engine` (pin version in `pyproject.toml` after Day 0 item 2) | Same engine Flagsmith SDKs use |
| Models | `pydantic` v2 | Validation and JSON Schema export |
| CLI | `typer` | Typed commands, quick |
| MCP | official `mcp` Python SDK (FastMCP) | stdio + streamable HTTP |
| HTTP | `httpx` | Sync client with timeouts and retries |
| Report | `jinja2` single-file HTML, inline CSS | No external requests, offline |
| Webhook receiver | `fastapi` + `uvicorn` (optional extra `watch`) | Tiny, only `POST /webhook/flagsmith` |
| LLM | `anthropic` SDK; model from `FLAGPROOF_MODEL` (default `claude-sonnet-5-5`) | Agents optional; core runs without |
| Tests | `pytest`, `hypothesis` | Differential/property tests are the credibility core |
| Lint/type | `ruff`, `mypy --strict` on `src/flagproof/solver` and `config` | Catch encoder mistakes early |
| CI | GitHub Actions | Required check + apply job |

## 7. Canonical names, constants, enums (do not redefine elsewhere)

**Product:** package `flagproof`; CLI `flagproof`; MCP server name `flagproof`; repo `flagproof`.

**Files:** `flagproof.yaml` (invariants and keeps), `proposals/` (agent drafts), `fixes/P-xxxx.yaml` (fix plans), `out/findings.json`, `out/report.html`, `.flagproof/audit.jsonl`, `.flagproof/state.json`.

**ID formats:** invariant `I-001`; keep `K-001`; finding `F-0001`; plan `P-0001`; witness identifier `fp-witness-{n:06d}`; config hash `sha256:<hex>`.

**Constants (`src/flagproof/constants.py`):**

| Name | Value | Used for |
|---|---|---|
| `SOLVER_TIMEOUT_MS` | 5000 | per-query Z3 timeout |
| `WITNESS_SEARCH_MAX_ATTEMPTS` | 20000 | identifiers tried to satisfy bucket intervals |
| `MAX_REACHABLE_STATES` | 64 | cap on enumerated states per query |
| `MAX_FIX_CANDIDATES` | 3 | accepted candidates shown |
| `FIXER_MAX_ROUNDS` | 3 | LLM repair rounds per finding |
| `WATCH_POLL_SECONDS` | 30 | watcher poll interval |
| `WATCH_DEBOUNCE_SECONDS` | 5 | collapse bursts of change events |
| `LLM_MAX_OUTPUT_TOKENS` | 2000 | per agent call |
| `HTTP_TIMEOUT_SECONDS` | 10 | Flagsmith API calls |
| `HTTP_MAX_RETRIES` | 3 | idempotent GETs only |

**Verdicts:** `PROVED`, `VIOLATED`, `UNKNOWN`. **Finding status:** `CONFIRMED`, `UNCONFIRMED`. **UNKNOWN reasons:** `timeout`, `unsupported_rule`, `model_mismatch`, `unrealised_bucket`, `solver_error`. **Candidate status:** `ACCEPTED`, `REJECTED`. **Severity:** `critical`, `high`, `medium`, `low`.

**Action kinds (action DSL):** `set_environment_default`, `set_segment_override`, `remove_segment_override`, `set_override_priority`, `add_segment_condition`, `set_condition_value`, `add_prerequisite` (only when FR-25 is available).

**Exit codes:**

| Code | Meaning |
|---|---|
| 0 | All invariants PROVED, coverage complete |
| 1 | At least one invariant VIOLATED (CONFIRMED finding) |
| 2 | No violation, but at least one UNKNOWN (timeout or unsupported) |
| 3 | Usage or file validation error (bad YAML, bad flag) |
| 4 | Could not fetch or parse the environment document |
| 5 | Apply failed verification and was rolled back |

**Environment variables:** `FLAGSMITH_API_URL` (default `https://api.flagsmith.com`), `FLAGSMITH_SERVER_KEY`, `FLAGSMITH_ADMIN_KEY`, `FLAGSMITH_ENVIRONMENT_KEY` (client key, used only by demo seeding), `ANTHROPIC_API_KEY`, `FLAGPROOF_MODEL`, `GITHUB_TOKEN` (watcher draft PRs), `FLAGPROOF_WEBHOOK_SECRET`, `FLAGPROOF_DEMO` (set to `1` to allow the local apply override, see `security-privacy.md` S-03).

**Demo configuration:** environment `demo`; features `new_pricing`, `legacy_tax_rules`, `bulk_discount`, `recs_v2`, `checkout_cta`; segments `beta_pro`, `eu_legacy_retired`, `eu_users`, `mobile_modern`, `free_tier`, `employee`, `high_value`, `new_signups`, `kr_beta`; traits `region`, `plan`, `signup_year`, `app_build`, `is_internal`, `seats`; invariants `I-001..I-003`; keeps `K-001..K-002`; 14 rules, 14 supported. Full table in `data-model.md` section 9.

## 8. Gates (referenced by `roadmap.md` and `testing.md`)

| Gate | When (IST) | Command | Pass condition |
|---|---|---|---|
| G0 | Nov 25 night | `make day0` | Day 0 checklist in `roadmap.md` section 2 complete |
| G1 | Nov 26 12:00 | `make gate-parity` | encoder agrees with engine on all supported `engine-test-data` cases; unsupported cases listed |
| G2 | Nov 26 22:00 | `make gate-scene1` | rare witness found and confirmed by the real engine on the demo snapshot |
| G3 | Nov 27 end of day | `make gate-product` | verify, diff, fix proving, CLI and MCP tools work on the demo |
| G4 | Nov 29 12:00 | `make gate-freeze` | full test suite green, README quickstart works from a clean clone |

## 9. Failure handling summary

| Failure | Behaviour |
|---|---|
| Flagsmith unreachable | exit 4; watcher keeps last good state and alerts after 3 failed polls |
| Z3 timeout | UNKNOWN (`timeout`), exit 2 |
| Witness does not replay | UNCONFIRMED, logged as parity bug, not shown as violation |
| LLM unavailable or invalid output | deterministic template fixes only; Policy Writer returns an error, nothing is written |
| Apply verification fails | rollback, exit 5, audit entry |

## 10. Assumptions and open items

- The `ConfigModel` adapter absorbs any difference between this spec's document shape and the real one (Day 0 item 1).
- Engine function names for hashing (`get_hashed_percentage_for_object_ids`) and evaluation (`get_identity_feature_states`) are assumed from `flagsmith-flag-engine`; pinned and confirmed Day 0 item 2.
- Streamable HTTP transport for MCP depends on the installed `mcp` SDK version; stdio is the default and always works.

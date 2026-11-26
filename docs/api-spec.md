# Flagproof — Interface Specification

Flagproof has no REST API of its own except one optional webhook receiver. Its interfaces are: CLI, MCP tools, GitHub Action, JSON output files, and the Flagsmith endpoints it consumes. Names, enums and exit codes: `architecture.md` section 7. Data shapes: `data-model.md`.

## 1. CLI

Global options (all commands): `--environment NAME`, `--document PATH` (use a local environment document instead of the live API), `--invariants PATH` (default `flagproof.yaml`), `--out DIR` (default `out/`), `--format text|json` (default `text`), `--timeout-ms INT` (default `SOLVER_TIMEOUT_MS`), `--no-llm`, `--no-color`, `-v/--verbose`.

| Command | Purpose | Key options | Exit codes |
|---|---|---|---|
| `flagproof verify` | Check every invariant against the environment | `--keeps` (also check absolute keeps), `--all-segments`, `--roster PATH` (JSON list of user trait maps; adds a "matches N of M roster users" line to witness cards, a plain count, evaluated through the real engine) | 0, 1, 2, 3, 4 |
| `flagproof lint` | Shadowed overrides, unreachable variants, impossible segments | `--strict` (exit 1 on any lint finding) | 0, 1, 3, 4 |
| `flagproof diff --change FILE` | Check a proposed change (action DSL JSON/YAML) | `--alternatives` (also generate safe alternatives) | 0 safe, 1 new violation or keep violated, 2 unknown, 3, 4 |
| `flagproof explain` | Show what a user would be served and which rule decided each feature | `--traits JSON` (required), `--identifier STR` | 0, 3, 4 |
| `flagproof fix --finding F-0001` | Generate fix candidates, re-prove, write plans | `--no-llm`, `--max N` | 0 at least one accepted, 1 none accepted, 3, 4 |
| `flagproof prove --plan FILE` | Re-prove an existing plan (used by the Action on PRs) | | 0 proved and keeps preserved, 1 not, 3, 4 |
| `flagproof apply --plan FILE` | Re-prove, write via the Management API, verify, rollback on failure | `--i-know-this-is-not-ci` | 0, 1 (re-proof failed, nothing written), 3, 4, 5 |
| `flagproof watch` | Continuous verification | `--interval SECONDS`, `--webhook-port PORT`, `--open-draft-pr` | runs until killed; 4 after startup failure |
| `flagproof mcp` | Start MCP server | `--http`, `--port 8765` | runs until killed |
| `flagproof parity` | Run `engine-test-data` through encoder and engine | `--engine-test-data PATH` | 0 all supported cases agree, 1 any disagreement |
| `flagproof report` | Re-render HTML from `findings.json` | `--findings FILE` | 0, 3 |
| `flagproof propose-invariant TEXT` | Policy Writer: writes a draft to `proposals/` | | 0, 3 |

**Text output of `verify` (reference format; golden-tested):**

```
flagproof verify  env=demo  config=sha256:9f2c…  rules 14/14 supported

  I-001  critical  VIOLATED   confirmed by the Flagsmith engine
         Never serve new_pricing=B while legacy_tax_rules is off.
         witness: region=EU plan=pro signup_year=2021 app_build=430  id=fp-witness-000067
  I-002  high      PROVED     for every possible user (14 of 14 rules covered)
  I-003  medium    PROVED     for every possible user (14 of 14 rules covered)

1 violated, 2 proved, 0 unknown.  Report: out/report.html
```

`--format json` writes the `findings.json` structure (`data-model.md` section 5) to stdout and the same file to `--out`.

**`change.json` / `change.yaml` format** (also used by the MCP tool):

```json
{
  "environment": "demo",
  "actions": [
    {"kind": "set_segment_override", "feature": "new_pricing", "segment": "beta_pro",
     "serve": {"enabled": true, "value": "B"}, "priority": "top"}
  ]
}
```

Actions are the action DSL (`data-model.md` section 4).

## 2. Results of `diff` (JSON)

```json
{
  "schema": "flagproof.diff/1",
  "environment": "demo",
  "base_config_sha256": "sha256:...",
  "verdict": "VIOLATED",
  "new_violations": [ { "...Finding..." } ],
  "still_proved": ["I-002", "I-003"],
  "keeps": [{"id": "K-001", "result": "PRESERVED"}, {"id": "K-002", "result": "VIOLATED", "witness": {}}],
  "state_delta": {"added": [{"new_pricing": "B", "legacy_tax_rules": "off"}], "removed": [], "truncated": false},
  "alternatives": [],
  "coverage": {"rules_total": 14, "rules_supported": 14, "unsupported": []}
}
```

`verdict` is `PROVED` (no invariant broken, no keep violated), `VIOLATED`, or `UNKNOWN`. `new_violations` contains only findings that were not violated in the base config.

## 3. MCP server

Transport: stdio by default (`flagproof mcp`); streamable HTTP with `--http --port 8765`. Server name `flagproof`. **Read-only**: there is no tool that writes to Flagsmith or edits `flagproof.yaml`.

Tool responses are JSON text; large strings truncated to 500 characters; at most 5 findings per response (`truncated: true` when more).

### 3.1 `flagproof_list_invariants`

Input: `{"include_status": false}` (boolean, optional; when true, runs `verify` and adds verdicts).
Output: `{"environment": "demo", "invariants": [{"id": "I-001", "description": "...", "severity": "critical", "verdict": "VIOLATED"}], "keeps": [{"id": "K-001", "description": "..."}]}` (`verdict` only when `include_status`).

### 3.2 `flagproof_verify_change`

Input: `{"change": <change object>, "alternatives": false}`.
Output: the `diff` JSON of section 2. If `alternatives` is true, each new violation gets up to `MAX_FIX_CANDIDATES` safe alternatives in the `alternatives` array (accepted candidates only, each with `actions` and `proof`).
Errors: `{"error": {"code": "invalid_change", "message": "...", "path": "actions[0].segment"}}`.

### 3.3 `flagproof_explain_user`

Input: `{"traits": {"region": "EU", "plan": "pro"}, "identifier": "optional string"}`.
Output:

```json
{
  "identifier": "fp-explain-000001",
  "served": {
    "new_pricing": {"enabled": true, "value": "B", "decided_by": "segment_override:beta_pro (priority 1)"},
    "legacy_tax_rules": {"enabled": true, "value": null, "decided_by": "environment_default"}
  },
  "invariants": [{"id": "I-001", "satisfied": true}],
  "engine_agrees": true
}
```

`served` comes from the real engine; `decided_by` comes from Flagproof's concrete evaluator and is cross-checked (`engine_agrees: false` is a parity bug and is logged). An identifier is auto-generated if omitted; caller identifiers are accepted but never logged.

### 3.4 `flagproof_suggest_fix`

Input: `{"finding_id": "F-0001"}` or `{"change": <change object>}` (exactly one).
Output: `{"candidates": [{"plan_id": null, "status": "ACCEPTED", "actions": [...], "proof": {...}, "keeps": [{"id": "K-001", "result": "PRESERVED"}], "explanation": "AI-written: ..."}, {"status": "REJECTED", "actions": [...], "rejected_by": {"keep": "K-002", "witness": {}}}]}`.
No file is written. `flagproof fix` (CLI) writes plan files.

### 3.5 `flagproof_propose_invariant`

Input: `{"text": "Never show beta features to EU free users"}`.
Output: `{"draft_path": "proposals/never-show-beta-features-to-eu-free-users.yaml", "draft": {...}, "validation": "ok", "note": "Draft only. A human must add this to flagproof.yaml in a pull request."}`.
Requires `ANTHROPIC_API_KEY`; without it returns `{"error": {"code": "llm_unavailable"}}`.

### 3.6 Agent loop contract (scene 5)

1. Agent plans a rollout and calls `flagproof_verify_change`.
2. If `verdict == "VIOLATED"`, the agent must read `new_violations[0].witness` and revise the change; the recommended instruction (placed in the MCP server `instructions` field): *"Before changing any Flagsmith flag, call flagproof_verify_change. Never apply a change whose verdict is VIOLATED. If it is VIOLATED, read the witness, revise, and call again. You cannot approve invariants."*
3. When the verdict is `PROVED`, the agent opens a PR with a fix plan or change file; the human approves.

## 4. GitHub Action (`action.yml`, composite)

Inputs:

| Input | Default | Meaning |
|---|---|---|
| `invariants` | `flagproof.yaml` | path |
| `environment` | (required) | environment name |
| `server-key` | (required, secret) | `FLAGSMITH_SERVER_KEY` |
| `api-url` | `https://api.flagsmith.com` | |
| `document` | (empty) | use a file instead of the live API (for the demo repo) |
| `fail-on-unknown` | `true` | exit 2 fails the check |
| `comment` | `true` | post PR comment |
| `version` | pinned release | `flagproof` version to install |

Outputs: `verdict` (`PROVED`, `VIOLATED`, `UNKNOWN`), `findings-path`, `report-path`.

Behaviour on a pull request:
1. If the PR touches `flagproof.yaml`: run `flagproof verify`; fail on exit 1 or 2 (with `fail-on-unknown`); also run the agent-author guard (`security-privacy.md` S-05).
2. For each changed `fixes/*.yaml`: run `flagproof prove --plan <file>`; fail on exit 1.
3. Upload `out/report.html` as an artifact and post the PR comment (`ux-flows.md` section 6).

The apply workflow (`flagproof-apply.yml`) is separate, triggers on push to `main` with `paths: fixes/**`, runs in the GitHub Environment `flagsmith-prod` (required reviewers), and is the only place `FLAGSMITH_ADMIN_KEY` exists.

## 5. Webhook receiver (optional, `flagproof watch --webhook-port`)

`POST /webhook/flagsmith`

| Item | Value |
|---|---|
| Header | `X-Flagsmith-Signature`: HMAC-SHA256 of the raw body, hex, using `FLAGPROOF_WEBHOOK_SECRET` (confirm header and format on Day 0 item 4; if Flagsmith's scheme differs, adapt `flagsmith/webhook.py` only) |
| Body | Flagsmith environment or audit-log webhook JSON |
| Behaviour | Verify signature (constant-time compare); on success, enqueue a re-fetch of the **document**; **never trust the body's contents**, it is only a signal |
| Responses | `202` accepted, `401` bad signature, `400` malformed, `429` more than 10 requests per 10 s |
| Debounce | `WATCH_DEBOUNCE_SECONDS` |

Flagsmith does not retry failed webhooks, so the poll loop (`WATCH_POLL_SECONDS`) is always on.

## 6. Flagsmith endpoints consumed

**Read path (confident):**

| Call | Auth | Used by |
|---|---|---|
| `GET {FLAGSMITH_API_URL}/api/v1/environment-document/` | header `X-Environment-Key: <ser. key>` | loader, watcher, Action |

**Write path (confirmed against self-hosted Flagsmith on Day 0; all calls live behind the `FlagsmithWriter` interface so only `flagsmith/writer.py` changes):**

| Need | Confirmed call | Auth |
|---|---|---|
| Resolve project/environment/feature/segment IDs | `GET /api/v1/projects/`, `/api/v1/environments/`, `/api/v1/projects/{id}/features/`, `/api/v1/projects/{id}/segments/` | `Authorization: Api-Key <admin key>` |
| Read feature states and segment overrides | `GET /api/v1/features/featurestates/?environment=…&feature=…`, `GET /api/v1/features/feature-segments/?environment=…&feature=…` | same |
| Create / change a segment override | `POST /api/v1/features/feature-segments/`, then `POST /api/v1/features/featurestates/` (or `PUT /api/v1/features/featurestates/{id}/`) with dict `feature_state_value` | same |
| Delete a segment override | `DELETE /api/v1/features/feature-segments/{id}/` | same |
| Reorder overrides | `POST /api/v1/features/feature-segments/update-priorities/` (`PUT` returns 403) | same |
| Add a segment condition | `PUT /api/v1/projects/{id}/segments/{segment_id}/` with the updated rules | same |
| Prerequisites | Not supported by Flagsmith (Day 0 item 3 confirmed; FR-25 off) | n/a |

`FlagsmithWriter` interface (`flagsmith/writer.py`):

```python
class FlagsmithWriter(Protocol):
    def resolve(self, names: NameSet) -> IdMap: ...
    def apply(self, action: Action, ids: IdMap) -> AppliedChange: ...
    def snapshot(self, feature: str) -> FeatureSnapshot: ...      # for rollback
    def restore(self, snapshot: FeatureSnapshot) -> None: ...
```

Environments using v2 feature versioning use a different write path (create version, then publish). The demo environment is created **without** v2 versioning; the applier detects v2 and exits 3 with a clear message ("v2 versioning not supported in this version").

HTTP behaviour: timeout `HTTP_TIMEOUT_SECONDS`; GETs retried `HTTP_MAX_RETRIES` times with exponential backoff (1 s, 2 s, 4 s); writes never retried automatically (idempotence unknown), a failed write triggers verify-then-rollback.

## 7. Assumptions and open items

- The webhook signature scheme and header name are assumed from Flagsmith documentation; Day 0 item 4 confirms.
- Management API paths in section 6 are recalled from the public API shape and must not be coded blind; confirm with one real request each on Day 1 morning.
- The MCP `instructions` field is supported by the installed `mcp` SDK; if not, ship the same text in the README as a CLAUDE.md snippet.

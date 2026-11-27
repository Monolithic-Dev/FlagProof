# Upgrade U1 + U2 — Flagproof Interlock, Receipts and Risk Tiers

Requirement IDs: **FR-27** (Interlock), **FR-28** (receipt and tier). Priority S. Cost about 8 h together (Interlock 5 h, receipt and tier 3 h). Depends on FR-09 `diff`, FR-10 fix proving, FR-14 MCP server. Names and constants follow `architecture.md` section 7; additions are listed in `08-schedule-and-integration.md`.

## 1. What it is, in one paragraph

Today the agent loop is **advisory**: the MCP instructions tell the agent to call `flagproof_verify_change`, and the agent may ignore them. Flagsmith ships its own official MCP server with about 21 write tools (for example `create_segment_override`, `update_environment_feature_state`, `update_feature_state`, `delete_feature_segment`, `create_experiment`). The **Interlock** is a Claude Code `PreToolUse` hook that intercepts those write calls, translates each into the action DSL, proves it with Flagproof, and returns either **deny** (with a witness the agent can read and fix) or **ask** (with a proof receipt the human reads before clicking yes). It never returns **allow**. The agent cannot write unless the solver has run and a human has said yes.

## 2. Verified protocol facts (Claude Code hooks docs, fetched Nov 27)

| Fact | Detail | Status |
|---|---|---|
| Hooks run for MCP tools | MCP tools "appear as regular tools" in `PreToolUse`; tool name format `mcp__<server>__<tool>` | Verified (docs) |
| Matcher | Letters, digits, `_`, `-`, space, `,`, `\|` only → exact name list; any other character → unanchored JS regex. `mcp__memory` alone matches nothing; use `mcp__memory__.*` | Verified (docs) |
| Stdin JSON | `session_id`, `transcript_path`, `cwd`, `permission_mode`, `hook_event_name`, `tool_name`, `tool_input`, `tool_use_id`; for MCP tools also `mcp_server: {name, source}` (Claude Code ≥ v2.1.274) | Verified (docs) |
| Decisions | `hookSpecificOutput.permissionDecision` ∈ `allow`, `deny`, `ask`, `defer`; `permissionDecisionReason`; `updatedInput`; `additionalContext` | Verified (docs) |
| Who sees the reason | `deny` → shown to **Claude**; `ask` → shown to the **user** in the permission prompt; `allow`/`defer` → debug log only | Verified (docs) |
| Precedence across hooks | `deny` > `defer` > `ask` > `allow`; all matching hooks run in parallel | Verified (docs) |
| `allow` and user rules | A hook `allow` does **not** override the user's deny or ask rules | Verified (docs) |
| Exit codes | `0` = parse stdout JSON; **`2` = block**, stderr is the reason, wins over JSON; any other code = **non-blocking error, the tool call proceeds** | Verified (docs) |
| Timeout | Default 600 s. A timed-out hook does **not** block unless `"onFailure": "block"` (Claude Code ≥ v2.1.295) | Verified (docs) |
| Exec form | With `args`, the command runs without a shell | Verified (docs) |
| `defer` | Works only with `-p` (headless). Ignored with a warning in interactive sessions | Verified (docs). We do not use it |
| Behaviour under `bypassPermissions`, and `ask` in headless runs | The docs excerpt we read is silent | **UNVERIFIED**. Test on Nov 27 (10 minutes). Demo runs in default mode |

Two consequences drive the design. First, **a crashing hook lets the tool call through**, so the Interlock must catch every exception itself and exit `2` (fail closed), and the settings must also set `onFailure: "block"` where supported. Second, because `allow` cannot raise privileges and `ask` always reaches a human, the Interlock is **monotone**: it can only subtract authority.

## 3. Design

```
Claude Code ── tool call mcp__flagsmith__update_… ──► PreToolUse hook: flagproof interlock
                                                        │ stdin JSON
                                                        ▼
                                      1 classify tool: read / write / unknown-write
                                      2 adapter: tool_input ──► action DSL (names via ConfigModel)
                                      3 load base config (live doc, 30 s cache, or FLAGPROOF_DOCUMENT)
                                      4 compose with pending ledger (changes already approved, not yet applied)
                                      5 diff: invariants + keeps (+ UNKNOWN handling) + tier
                                      6 decide ──► JSON on stdout, exit 0     (or exit 2 on any internal error)
```

### 3.1 Decision table (the whole policy)

| Situation | Decision | Reason text goes to | Content |
|---|---|---|---|
| Read-only tool of the server | no output, exit 0 (normal permission flow) | n/a | n/a |
| Write tool, mapped, verdict **VIOLATED** (new invariant violation or keep broken) | **deny** | Claude | Witness, deciding rule, up to 2 ACCEPTED safe alternatives, "revise and call again; you cannot approve invariants" |
| Write tool, mapped, verdict **UNKNOWN** (timeout, unsupported rule) | **ask** | user | Reason, coverage line, "not proved" |
| Write tool, mapped, verdict **PROVED** | **ask** | user | Receipt summary: tier, invariants, keeps, coverage, exposure cohort, receipt id |
| Write tool, **cannot be mapped** (unknown tool or shape) | **ask** (default) or **deny** (`FLAGPROOF_INTERLOCK_UNMAPPED=deny`) | user | "UNVERIFIED WRITE: Flagproof cannot translate this call" |
| `create_experiment` | runs the **pre-flight** (see `03-experiment-preflight-and-ramp.md`); BLOCKED → deny, CAUTION → ask with cohort note, CLEAN → ask | as above | Pre-flight summary |
| Internal error, Flagsmith unreachable and no snapshot, parse failure | **exit 2** (block), stderr = reason | Claude | "Flagproof could not verify; nothing was written" |

**Delta semantics when the base already violates an invariant.** The demo base violates I-001, so "VIOLATED" must mean something precise. The Interlock uses the same meaning as `diff` (`api-spec.md` section 2): a change is VIOLATED when a witness exists after the change that was **not** violating before (query `worse(I)`: exists user with `bad_new(I)` and not `bad_old(I)`), or when a keep is broken. The agent's 30→50 ramp on the unfixed base is therefore denied, because users with bucket in (30, 50] newly join the violating set. A change that leaves a pre-existing violation untouched and does not enlarge it is **ask**, with the note "pre-existing violation I-001, not caused by this change". Prototype check: violating grid cells on the unfixed base grow 96 → 160 for split 30 → 50, and stay at 0 after the fix.

Rules that never change:

1. The Interlock **never** returns `allow`. A proved change still waits for a human.
2. The Interlock **never** rewrites `tool_input` (`updatedInput` is not used). It offers a safe alternative in text; the agent re-proposes. This keeps "the agent proposes, the human signs" clean and avoids depending on unverified tool schemas.
3. Every decision is appended to `.flagproof/audit.jsonl` with the receipt id.
4. Interlock latency budget: `INTERLOCK_TIMEOUT_MS` = 15000 in total (document fetch ≤ 2 s from cache or network, solver ≤ `SOLVER_TIMEOUT_MS`), under the hook `timeout` of 20 s.

### 3.2 Settings snippet (printed by `flagproof interlock --print-settings --server-name flagsmith`)

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "mcp__flagsmith__.*",
        "hooks": [
          {
            "type": "command",
            "command": "flagproof",
            "args": ["interlock", "--environment", "demo"],
            "timeout": 20,
            "onFailure": "block",
            "statusMessage": "Flagproof is proving this change…"
          }
        ]
      }
    ]
  }
}
```

The server name in the matcher (`flagsmith`) is whatever the user chose in `claude mcp add`; the printer takes `--server-name`. Commit this as `.claude/settings.json` in the repo so a judge who opens the repo in Claude Code gets the Interlock without setup (Claude Code asks for trust on first open). `onFailure` needs Claude Code ≥ v2.1.295; pin the version in the README and keep the in-process try/except regardless.

### 3.3 Reason text (golden-tested)

Deny (Claude reads it; at most 1,200 characters):

```
Flagproof BLOCKED this write: I-001 VIOLATED (new_pricing=B while legacy_tax_rules is off).
Witness (confirmed by the Flagsmith engine): region=EU plan=pro signup_year=2021 app_build=430 id=fp-witness-000067
Safe alternative (ACCEPTED, all invariants and keeps proved):
  set_segment_override new_pricing / eu_legacy_retired -> control (top)
Revise the change and call again. You cannot approve invariants.
```

Ask (the human reads it in the permission prompt):

```
Flagproof · PROVED · tier T2 expanding · env demo
invariants 3/3 proved · keeps 2/2 preserved · rules 14/14 covered
new_pricing=B newly reaches: plan=pro, bucket in (30, 50]   (e.g. region=US plan=pro)
receipt sha256:7ac1… · base config sha256:9f2c…
```

`additionalContext` carries the same single line to Claude so its summary can cite the receipt.

### 3.4 Adapter layer (`interlock/adapters/flagsmith_mcp.py`)

| Official MCP tool (names from research) | Maps to action kind | Status |
|---|---|---|
| `create_segment_override` | `set_segment_override` | Input schema **undocumented**; confirm on Day 1 |
| `update_environment_feature_state` | `set_environment_default` | Same |
| `update_feature_state` | `set_environment_default` or override state, by fields | Same |
| `delete_feature_segment` | `remove_segment_override` | Same |
| segment rule/condition tools | `add_segment_condition`, `set_condition_value` | Same; may not exist |
| `create_experiment` | pre-flight input | Same |
| anything else with a write-looking name (`create_*`, `update_*`, `delete_*`, `set_*`) | **unmapped write** → policy in 3.1 | n/a |

Day 1 task (30 minutes): `scripts/discover_flagsmith_mcp.py` connects with the `mcp` Python SDK (installed here as `mcp` 2.3.0), calls `list_tools()`, and writes `interlock/flagsmith_mcp_tools.json`. Map only the five write tools you will demo. IDs in tool inputs (feature id, segment id) are resolved to names through `ConfigModel`; a failed resolution is an unmapped write. The adapter is a pure function `(tool_name, tool_input, ConfigModel) -> Change | Unmapped`, so it is unit-tested with canned JSON and needs no network.

Direct API bypass: the Interlock also registers a second matcher on `Bash` for commands that talk to the Flagsmith Management API with a write verb (`curl -X POST|PUT|PATCH|DELETE`, or `flagsmith` CLI writes) and denies them with "use the Flagsmith MCP tools so Flagproof can verify". Treat this as best-effort (stretch, 30 minutes). The honest limit is in section 8.

### 3.5 Pending ledger (links to collisions)

`.flagproof/pending.jsonl` records changes a human approved in this session but that are not applied yet (or that were applied but the cached document is stale). Each new call is verified against **base + pending**, not base alone. That catches the two-agents case in `05-atlas-collide-diff.md` inside one session. Entries expire after `PENDING_TTL_SECONDS` = 3600 or when the live document hash changes.

## 4. Receipts (FR-28)

```json
{
  "schema": "flagproof.receipt/1",
  "environment": "demo",
  "base_config_sha256": "sha256:…",
  "change_sha256": "sha256:…",
  "invariants_sha256": "sha256:…",
  "verdict": "PROVED",
  "tier": "T2",
  "exposure": {
    "class": "EXPANDING",
    "features": {"new_pricing": {"risky": "variant:B", "gained": true, "lost": false,
                                  "examples": [{"region": "US", "plan": "pro", "bucket": 40}]}}
  },
  "invariants": [{"id": "I-001", "result": "PROVED"}, {"id": "I-002", "result": "PROVED"}, {"id": "I-003", "result": "PROVED"}],
  "keeps": [{"id": "K-001", "result": "PRESERVED"}, {"id": "K-002", "result": "PRESERVED"}],
  "coverage": {"rules_total": 14, "rules_supported": 14, "unsupported": []},
  "tool": {"flagproof": "0.1.0", "z3": "…", "engine": "flagsmith-flag-engine==…"},
  "created_at": "2026-11-27T10:15:00Z",
  "receipt_id": "sha256:…"
}
```

`receipt_id` is the sha256 of the canonical JSON of every other field. A receipt is **valid only for the exact base document hash**. Uses:

| Where | How |
|---|---|
| Interlock ask prompt | One-line summary plus id |
| PR comment (`ux-flows.md` section 6) | Receipt block under the diff summary |
| `flagproof apply` | Re-fetches the live document; if `base_config_sha256` differs the plan is **re-proved**, not trusted; if the new receipt differs in verdict or tier, apply stops with exit 1 |
| Audit log | `receipt_id` on every entry |

Honest limit: a receipt is hash-bound, not signed. It detects drift and gives traceability; it does not stop a malicious local user from forging a file. GitHub's build attestation can sign it later (`06-simplify-bundle-skill-bench.md`, U10).

## 5. Risk tiers (FR-28)

### 5.1 Polarity (human-owned, in `flagproof.yaml`)

```yaml
risk:                       # protected by CODEOWNERS, like invariants and keeps
  new_pricing:      {risky: "variant:B"}
  bulk_discount:    {risky: enabled}
  checkout_cta:     {risky: "variant:urgency"}
  legacy_tax_rules: {risky: disabled}
  recs_v2:          {risky: enabled}
```

Allowed values: `enabled`, `disabled`, `variant:<name>`, `value:<literal>`. A feature with no entry is treated conservatively: any behaviour change on it counts as **gained** exposure.

### 5.2 Three solver queries per feature `f` (each bounded by `SOLVER_TIMEOUT_MS`)

| Query | Meaning | UNSAT means |
|---|---|---|
| `behaviour_equal` | exists user with any feature state differing between old and new | the change is provably a no-op |
| `gained_f` | exists user where `risky_f(new)` and not `risky_f(old)` | no user newly reaches the risky state |
| `lost_f` | exists user where `risky_f(old)` and not `risky_f(new)` | no user leaves the risky state |

A timeout on any query sets `exposure.unknown = true` and the tier becomes **T2**.

### 5.3 Tier definition and human action

| Tier | Condition | Verdict needed | Human action required (display and Interlock text; GitHub wiring below) |
|---|---|---|---|
| **T0** | `behaviour_equal` is UNSAT (provable no-op) | PROVED | One-click approve. Text: "no behaviour change (proved)" |
| **T1** | Behaviour changes, no feature gains risky exposure | PROVED | One approval from a repo writer. Shows who *lost* exposure |
| **T2** | Some feature gains risky exposure, or any exposure query timed out | PROVED | Code-owner approval of the flag's owning team, plus a ramp pre-proof if a split changed. Shows an example cohort that newly reaches the risky state |
| **T3** | VIOLATED, or UNKNOWN on an invariant or keep | not PROVED | **Cannot be approved.** Revise the change. An invariant owner may change `flagproof.yaml` in a separate PR |

A human approves every tier. Tiers change how much attention the approval needs, never whether it happens. GitHub wiring for v1: the Action prints the tier and adds a `tier-N` label; GitHub Environment `flagsmith-prod` required reviewers (already in S-03) is the enforcement for T1–T2. A separate "T2 needs a code-owner" status check is optional (cut first).

### 5.4 Prototype results (demo config, Z3 plus brute-force grid cross-check)

Counts are cells of the prototype's grid (5,760 users × 8 bucket cells = 46,080 cells). They show direction and relative size, not population. The real tool reports `gained`/`lost` as yes/no from the solver plus example cohorts.

| Change (on S1 = base + fix C1 unless noted) | Exposure class (feature) | Cells gained / lost | Invariants / keeps | Tier |
|---|---|---|---|---|
| C1 fix: `eu_legacy_retired` → control at top (on base) | CONTRACTING (`new_pricing=B`) | 0 / 96 | I-001 fixed | T1 |
| C3: `beta_pro` + `region != EU` (on base) | CONTRACTING | 0 / 864 | **K-002 broken** | T3 (contracting is not enough; keeps still gate) |
| Ramp `beta_pro` split 30→50 | EXPANDING | 2,816 / 0 | all proved | T2 |
| Ramp `beta_pro` split 30→100 | EXPANDING | 7,040 / 0 | all proved | T2 |
| Ramp `beta_pro` split 30→10 | CONTRACTING | 0 / 1,408 | all proved | T1 |
| Watcher edit: `new_signups` to priority 1 on `bulk_discount` | EXPANDING (`bulk_discount` enabled) | 2,688 / 0 | **I-002 violated** | T3 |
| Remove shadowed `recs_v2` / `eu_legacy_retired` | none | 0 / 0, behaviour equal | all proved | T0 |

Takeaway for the video: after the fix, the agent's 30→50 ramp is **T2 and proved safe**. Before the fix the same ramp was blocked. The fix protects the whole ramp.

## 6. Files, CLI, MCP, constants

| Item | Name |
|---|---|
| Modules | `src/flagproof/interlock/{__init__,hook,decide,pending,settings}.py`, `interlock/adapters/flagsmith_mcp.py`, `src/flagproof/checks/exposure.py`, `src/flagproof/receipt.py` |
| CLI | `flagproof interlock` (hook entry; reads stdin; flags `--environment`, `--print-settings`, `--server-name`), `flagproof receipt show <id>` |
| `diff` JSON additions | `"tier": "T2"`, `"exposure": {...}`, `"receipt_id": "sha256:…"` (schema stays `flagproof.diff/1`; new keys are additive) |
| MCP | `flagproof_verify_change` output gains `tier`, `exposure`, `receipt_id`. No new write tools; the MCP server stays read-only |
| Constants | `INTERLOCK_TIMEOUT_MS` 15000, `INTERLOCK_DOC_TTL_SECONDS` 30, `PENDING_TTL_SECONDS` 3600 |
| Env var | `FLAGPROOF_INTERLOCK_UNMAPPED` = `ask` (default) or `deny` |
| Enums | `Tier`: `T0`, `T1`, `T2`, `T3`. `ExposureClass`: `NO_CHANGE`, `CONTRACTING`, `EXPANDING`, `MIXED` (treated as T2) |
| Import rules | `interlock/` may import `checks`, `actions`, `config`, `report`, `flagsmith/client`; must **not** import `flagsmith/writer` (S-02) |

## 7. Security checks to add

| ID | Check | Test |
|---|---|---|
| S-09 | **Interlock fails closed.** Any exception in the hook path exits `2`; the Interlock never emits `allow`; unmapped writes are `ask` or `deny`, never silent | `tests/e2e/test_interlock_fail_closed.py`: inject exceptions, bad JSON, missing document, assert exit 2 or a deny/ask, assert `"allow"` never appears in any output across a fuzzed corpus |
| S-10 | **Interlock reads, never writes.** Interlock process reads only `FLAGSMITH_SERVER_KEY`; canary `FLAGSMITH_ADMIN_KEY` never appears in requests, logs or output | extend `tests/unit/test_key_separation.py` to include `interlock` |
| S-11 | **No secrets in receipts or reasons.** No keys, no raw identifiers; identity overrides hashed as in S-08 | `tests/unit/test_redaction.py` over receipts and interlock output |

## 8. What the Interlock does not protect against (state this in the README)

- Humans editing in the Flagsmith dashboard. That is the watcher's job (FR-18).
- Agents that bypass Claude Code hooks (other agent hosts) or write through channels the matcher does not cover. The advisory MCP verify tool and the apply-time re-proof remain as the second and third layers.
- Hook behaviour under `bypassPermissions` (UNVERIFIED). Do not run the demo in that mode.
- A user who edits `.claude/settings.json` to remove the hook. Organizations can enforce hooks through managed settings; mention it, do not build it.

## 9. Tests and acceptance

| Test | Asserts |
|---|---|
| `tests/unit/test_interlock_adapter.py` | Canned tool inputs map to the expected DSL; unknown shapes return `Unmapped` |
| `tests/unit/test_interlock_decide.py` | Decision table in 3.1 for every verdict and tier; reason text golden files; length ≤ 1,200 characters |
| `tests/e2e/test_interlock_hook.py` | Pipe hook JSON into `flagproof interlock` with `FLAGPROOF_DOCUMENT=demo/environment-document.json`: agent ramp on base → deny with I-001 witness; after fix → ask with T2 receipt; read tool → empty output |
| `tests/unit/test_exposure.py` | Table in 5.4 (direction and class, not exact cell counts) |
| `tests/unit/test_receipt.py` | Hash stability, drift detection, apply-time re-proof |
| Manual rehearsal (Nov 27, 10 min) | Hook fires in Claude Code for a mock MCP tool; deny reason visible to Claude; ask prompt visible to the human; `bypassPermissions` behaviour recorded |

Acceptance: the scene-3 script in `07-demo-and-judging-playbook.md` runs end to end twice in a row against both the mock MCP and (if the schemas allow) the real Flagsmith MCP.

## 10. Cut line

If time runs short: keep the receipt (3 h) and the **Interlock against a mock MCP with one mapped tool** (3 h). Drop the Bash bypass matcher, the pending ledger and the real-MCP adapter first. Never ship a Interlock that can emit `allow` or that lets a crash through.

## 11. Assumptions and open items

- Flagsmith MCP tool input schemas are undocumented in what I found. The adapter is Day 1 work and may map fewer tools than listed.
- Hook behaviour under `bypassPermissions` and headless `ask` are UNVERIFIED.
- `onFailure` requires Claude Code ≥ v2.1.295; older versions rely on the in-process fail-closed path.
- Flagsmith MCP may need OAuth or an Api-Key; the Interlock needs only the read-only server key to verify.

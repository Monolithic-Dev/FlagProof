# Schedule, Integration and Spec Corrections

How the upgrades fit into `roadmap.md`, the nine phase files and the gates. Written at **Nov 27 06:20 IST**. Remaining time: about 35 h to the proposed **upgrade freeze (Nov 28 18:00)**, about 59 h to the proposed submit time (Nov 29 17:00). Team size and the status of G1/G2 are unknown to me; section 1 handles both.

## 1. Rules that protect the core

1. **No upgrade starts on a red gate.** If G1 or G2 failed, follow the existing fallback (`roadmap.md` section 4) and do only the zero-dependency work in section 2.
2. **Upgrade budget: 20 focused hours total.** Stop adding when the cumulative column in section 3 reaches your budget.
3. **Upgrade freeze: Nov 28 18:00.** After that: backup video, README, bug fixes. G4 (Nov 29 12:00) is unchanged.
4. **Upgrades are additive.** Never change the meaning of an existing exit code, JSON key or enum value. New keys and values only.
5. **If G3 is red on Nov 27 at 18:00,** pause all upgrades except U2 (receipt and tier) until it is green.

## 2. Zero-dependency work: do this first (about 90 minutes, one person, no gate needed)

| # | Task | Output | Time |
|---|---|---|---|
| 1 | `scripts/discover_flagsmith_mcp.py`: connect to the official Flagsmith MCP with the `mcp` SDK, `list_tools()`, save the JSON | `interlock/flagsmith_mcp_tools.json` (tool names and input schemas) | 30 min |
| 2 | Hook rehearsal on a **mock MCP server** (one stub tool `create_segment_override`) with the settings snippet from `02-…` section 3.2 and a hook script that returns deny, then ask, then crashes (exit 1), then times out | Recorded facts: does deny reach the model, does ask show in the prompt, does a crash let the call through, what happens under `bypassPermissions` and in `-p` mode | 30 min |
| 3 | Draft `.claude/skills/flagproof/SKILL.md` (text in `06-…` U11) | file in repo | 15 min |
| 4 | `JUDGES.md` skeleton and the four organizer questions (`07-…` sections 5 and 8) | file, message posted | 15 min |
| 5 | Run the prototype and read it: `python3 prototype/0N_*.py` | familiarity with Atlas, ramp, why-not, recheck code to port | 15 min |

Task 2 settles the biggest unverified item (hook behaviour) before any code depends on it.

## 3. Build order, hours and cumulative budget

Costs assume the core primitives exist (FR-04, FR-05, FR-09, FR-10). "Gate" is the earliest point to start without risking the core.

| Order | Upgrade | FR | Hours | Cumulative | Earliest start | Owner stream |
|---|---|---|---|---|---|---|
| 1 | U2 receipt + tier | 28 | 3 | 3 | when `diff` runs on fixtures (Nov 27 ~10:00) | B |
| 2 | U1 Interlock (mock adapter first, real adapter second) | 27 | 5 | 8 | after task 2 above; reads `diff` | C |
| 3 | U4 ramp pre-proof | 30 | 1.5 | 9.5 | after encoder exposes symbolic split (Phase 3) | A |
| 4 | U3 experiment pre-flight (E1, E2 first) | 29 | 4 | 13.5 | after multivariate encoding (Phase 3) | A |
| 5 | U6 Atlas (text, then HTML) | 32 | 3 | 16.5 | after `reachable_states` (Phase 4) | A/B |
| 6 | U7 collision check | 33 | 2 | 18.5 | after `apply_memory` + `diff` | B |
| 7 | U5 Ask: `can_ever` + `why_not` offline (then full) | 31 | 2.5 (4.5) | 21 | after `explain` (Phase 4) | D |
| 8 | U10 recheck + SMT2 (then SARIF, badge) | 36 | 1.5 (3) | 22.5 | any time after queries exist | A |
| 9 | U12 bench-lite | 38 | 2 | 24.5 | after `diff` is stable | D |
| 10 | U11 skill | 37 | 1.5 | 26 | zero-dependency (section 2) | D |
| 11 | U8 culprit line (then bisect) | 34 | 2 (3) | 28 | after watcher (Nov 28 morning) | C |
| 12 | U9 simplify | 35 | 1.5 | 29.5 | after lint | B |

The cap of 20 h falls inside row 7. Rows 1–6 (18.5 h) are the recommended core of the upgrade set. Take U11 from the zero-dependency window (it costs 15 minutes for the draft) and treat rows 8–12 as "only if ahead".

### 3.1 By team size

| Team | Take | Skip |
|---|---|---|
| **1 person** | Section 2 tasks 1–2, then rows 1, 2, 4 (E1+E2 only). About 11 h in total, after G3 is green | everything else |
| **2 people** | Rows 1–6 plus the zero-dependency window | rows 7–12 |
| **3–4 people** | Rows 1–10, one owner each, every owner able to explain their module (Rule 7) | rows 11–12 unless ahead |

## 4. Timeline (IST, four streams; merge streams for smaller teams)

| When | A: solver | B: product | C: integrations | D: agents, demo, docs |
|---|---|---|---|---|
| **Nov 27 06:20–08:00** | Section 2 tasks 1–2 (one person, anyone) | Porting notes from the prototype | | Section 2 tasks 3–5 |
| **Nov 27 08:00–12:00** (existing: lint, coverage, fix proving, MCP 5 tools) | Existing lint + coverage. Expose encoder API (section 6 below) | Existing fix proving. **U2** receipt + tier (3 h) | Existing MCP server. **U1** Interlock skeleton on mock adapter | Existing prompts. **U5** IR + offline planner |
| **Nov 27 12:00–18:00** (existing: determinism, CLI, Action, Fixer) | **U4** ramp (1.5 h), then **U3** E1+E2 | Existing CLI + report. **U7** collide | **U1** decision table, fail-closed tests, settings printer | **U5** `can_ever`, `why_not` + tests. **U12** corpus |
| **Nov 27 18:00–24:00** (existing: integrate, **G3**) | **U6** Atlas text and depth | Receipt in PR comment; Atlas delta in `diff` | **U1** real adapter if schemas allow; e2e hook tests | `make bench` against real encoder |
| **Nov 27 24:00** | **G3U-a**: `make gate-upgrades-a` (section 7) | | | |
| **Nov 28 08:00–13:00** (existing: watcher, applier, MCP rehearsal) | **U10** recheck + SMT2 | **U6** Atlas HTML card | Watcher + **U8** culprit; applier re-checks receipt | **U1** rehearsal in Claude Code incl. `create_experiment` path |
| **Nov 28 12:00** | **G3U-b**: Interlock rehearsed in Claude Code; pre-flight A/B/C green | | | |
| **Nov 28 13:00–18:00** (existing: README, accessibility) | Stretch: SARIF + badge | Report accessibility incl. Atlas | Bundle in CI artifact | README table, `JUDGES.md`, `docs/modules.md` |
| **Nov 28 18:00** | **Upgrade freeze** | | | |
| **Nov 28 18:00–24:00** | Record backup video (storyboard v2) | | | |
| **Nov 29** | Unchanged: bug fixes to 12:00, G4, record, submit 17:00 | | | |

## 5. Cut order v2 (replaces `roadmap.md` section 5; first item is cut first)

1. All moonshots (`10-moonshots.md`)
2. U9 Simplify, U8 bisect, U10 SARIF and badge
3. U12 live-LLM bench (keep the deterministic corpus)
4. GitHub Action (keep `flagproof prove` and the PR comment script), including any Action-level collide step
5. U5 LLM planner and the `who_gets` / `overlap` kinds (keep offline `can_ever` + `why_not`)
6. U8 culprit line (keep the plain watcher alert)
7. Dead-rule lint output polish (keep the demo's two expected findings)
8. Roster and share features (keep the plain count line); watcher webhook (keep polling); LLM Explainer (keep the templated sentence)
9. U6 Atlas HTML (keep CLI text and a still image)
10. U7 collision CLI (keep the Interlock pending ledger if built)
11. U3 E3, E5 and suggestions; U4 ramp

**Never cut:** witness plus replay; proved fix with a keep check; human sign-off (CODEOWNERS and apply gating); the video; **U2 receipt**; the **Interlock decision core** (deny with witness, ask with receipt, fail closed); **U3 E1 and E2**. FR-22 (experiment coverage) is **absorbed by U3** and is no longer first in the cut order.

## 6. Integration with the nine phase files

| Phase | Existing work | Add (upgrade tasks) |
|---|---|---|
| 1 Scaffolding and Day 0 | repo, tooling, Day 0 | New packages `interlock/`, `ask/`, `bundle/`; `bench/`; extra `recheck`; Makefile targets; Day 0 items 9–12 (`09-verified-facts-and-open-questions.md` section 5) |
| 2 Config layer and demo data | model, loader, demo files | `risk:` block in `flagproof.yaml`; demo fixtures: `demo/experiment-checkout-cta.yaml` (+ `.fixed.yaml`), `demo/ramp-beta-pro.yaml`, `demo/changes/{X,Y,P1,P2}.json`; later `config/structdiff.py` (U8) |
| 3 Solver encoder and parity (G1) | encoder, parity | **Encoder API requirements** (below) so upgrades need no encoder rewrite |
| 4 Verify, witness, replay (G2) | verify, witness, replay | Atlas depth (`Optimize`), `why_not` queries with replay of every suggestion, `overlap` queries |
| 5 Change checks, fixes, lint | diff, keeps, fix proving, lint | **U2** exposure and tier, **U7** collide, **U4** ramp, **U3** pre-flight, **U9** simplify; fix proving prefers the smaller state delta |
| 6 Surfaces (G3) | report, CLI, MCP | Atlas card; receipt block in PR comment; new CLI commands; 4 new MCP tools (9 in total) |
| 7 Agents | Policy Writer, Fixer, Explainer, `agents/guard.py` | **U1** Interlock (note: `agents/guard.py` is the unrelated LLM-isolation module; the new hook lives in `interlock/`), **U5** planner, **U11** skill |
| 8 Integrations and sign-off | Action, watcher, applier | Applier re-checks the receipt and handles locked flags; watcher keeps snapshots and prints culprit; SARIF upload step; bundle artifact |
| 9 Hardening, demo, submission (G4) | storyboard, README, freeze | Storyboard v2 (`07-…`), `JUDGES.md`, README table, `docs/modules.md`, bench in the freeze gate |

### Encoder API requirements (hand this list to stream A before Phase 3 is finished)

1. `encode(config, split_symbols=None)`: any `PERCENTAGE_SPLIT` value can be replaced by a symbolic Real (ramp, U4).
2. Public per-feature **served-state term** and a **state table** (list of distinct states a feature can serve).
3. Public per-segment **match term**.
4. Two configurations encoded over the **same user variables** (needed for diff, exposure, equivalence, collisions).
5. A hook to **substitute the environment-default branch** of a multivariate feature with arm intervals (pre-flight).
6. A lazy **all-SAT enumerator** over state vectors with blocking clauses (Atlas) and an `Optimize` handle (depth, why-not).
7. `to_smt2(query)` that returns the exact query text used (bundle).

The prototype (`prototype/fp_z3.py`) implements each of these in under 100 lines for the demo; port the ideas, not the code, since the real encoder handles unset traits, `__other__` enum values and all operators.

## 7. New gates and Makefile targets

| Gate | When | Command | Pass condition |
|---|---|---|---|
| **G3U-a** | Nov 27 24:00 | `make gate-upgrades-a` | `diff` returns `tier` and `receipt_id`; Interlock decision table and fail-closed tests green; ramp demo PROVED on fixed config; `make bench` matches `bench/expected.json` on the real encoder; Ask answers the demo questions offline |
| **G3U-b** | Nov 28 12:00 | `make gate-upgrades-b` | Interlock rehearsed in Claude Code (recorded); pre-flight cases A, B, C; collide demo; Atlas text matches the prototype numbers (32/16/depth 4) |
| **Upgrade freeze** | Nov 28 18:00 | n/a | merge only bug fixes after this |

Targets: `make bench`, `make gate-upgrades-a`, `make gate-upgrades-b`, `make bundle`. `make gate-freeze` (G4) additionally runs `flagproof bundle verify out/bundle`.

If a G3U gate is red, apply cut order v2; do not move the gate.

## 8. Spec corrections to apply (file by file)

Apply these to the existing spec and plan files. Say so and I will make the edits and re-zip.

| File | Change |
|---|---|
| `architecture.md` §7 | Constants: `INTERLOCK_TIMEOUT_MS` 15000, `INTERLOCK_DOC_TTL_SECONDS` 30, `PENDING_TTL_SECONDS` 3600, `ATLAS_MAX_FEATURES` 8, `SNAPSHOT_KEEP` 50, `RECHECK_TIMEOUT_MS` 10000, `ASK_MAX_RESULTS` 20. Enums: `Tier` (T0–T3), `ExposureClass`, `PreflightVerdict`, `CollisionVerdict`, `EditRole`, `QueryKind`; UNKNOWN reason `recheck_mismatch`. Env var `FLAGPROOF_INTERLOCK_UNMAPPED`. IDs: ramp proof `R-0001`, receipt `sha256:…`. Files: `.flagproof/pending.jsonl`, `.flagproof/snapshots/`, `out/bundle/`. §8 gates: add G3U-a, G3U-b. §1–2 components: Interlock, Ask, Atlas, Bundle |
| `data-model.md` | §3: `risk:` block. New models: `Receipt`, `ExposureReport`, `ExperimentSpec`, `PreflightResult`, `RampPlan`, `RampResult`, `CollisionResult`, `AtlasState`, `Query` (IR), `Answer`. §7 audit entry: add `decision`, `receipt_id`. §9: fixtures and expected results for the new features (copy the tables from `03`, `04`, `05`, `06`) |
| `api-spec.md` | §1: commands `interlock`, `ask`, `why-not`, `preflight`, `ramp`, `atlas`, `collide`, `simplify`, `bundle`, `bisect`, `receipt show`, `diff --between`. §2: diff JSON adds `tier`, `exposure`, `receipt_id`. §3: tools `flagproof_ask`, `flagproof_collide`, `flagproof_preflight_experiment`, `flagproof_ramp_check`; update the MCP `instructions` text to mention tiers and receipts. New §: hook contract (stdin, stdout, exit codes). §6: experiments and audit log endpoints (UNVERIFIED) |
| `security-privacy.md` | Add S-09 (Interlock fails closed), S-10 (Interlock reads only the server key), S-11 (no secrets in receipts or reasons), S-12 (bundle and snapshots exclude raw identifiers). T10: "agent bypasses verification" → Interlock plus apply-time re-proof. §7 limits: hook coverage, receipts unsigned |
| `project-structure.md` | Tree additions (section 9 of this file); dependency rule: `interlock/` may import `checks`, `actions`, `config`, `report`, `flagsmith/client` and never `flagsmith/writer`; `ask/` may import `checks`, `agents/llm.py`; entry points; make targets |
| `prd.md` | Add FR-27 to FR-38 (section 9); FR-22 note "absorbed by FR-29"; §9 judging map: rows for Interlock, Experiments, receipts; §8 points to storyboard v2 |
| `roadmap.md` | Insert section 4 timeline, new gates, upgrade freeze, cut order v2 (replace §5), Day 0 items 9–12 |
| `testing.md` | New test files named in each upgrade file; perf tests for Atlas and Ask; `S-09`–`S-12` tests; bench in the pyramid |
| `ux-flows.md` | Flows F (Interlock deny, ask), G (pre-flight), H (Ask); receipt block in the PR comment; copy for Interlock errors |
| `distribution.md` | README table rows (07 section 4); `.claude/settings.json`; skill; `JUDGES.md`; `recheck` extra; submission pack row "Track 02 only" |
| `edge-cases.md` | Rows: locked flag at apply time; experiment plus override semantics; hook crash or timeout; MCP schema drift; stale pending ledger; Atlas truncation; recheck mismatch; hook version mismatch; Ask injection text |
| `phase-*.md` | Per the table in section 6 |

### 8.1 `project-structure.md` tree additions

```
src/flagproof/
├─ interlock/        hook.py  decide.py  pending.py  settings.py  adapters/flagsmith_mcp.py
├─ ask/              ir.py  planner.py  execute.py  render.py
├─ bundle/           writer.py  recheck.py  sarif.py  badge.py
├─ checks/           exposure.py  preflight.py  ramp.py  collide.py  atlas.py  whynot.py  overlap.py  simplify.py  culprit.py
├─ config/           structdiff.py
├─ solver/           experiments.py  export.py
├─ watch/            snapshots.py
├─ receipt.py
bench/               corpus/B01.json … B16.json  expected.json
.claude/             settings.json  skills/flagproof/SKILL.md
JUDGES.md
```

## 9. Daily checkpoints (add to `roadmap.md` section 6)

| When | Check |
|---|---|
| Nov 27 08:00 | Section 2 tasks 1–2 done: hook behaviour recorded, MCP schemas dumped |
| Nov 27 18:00 | G3 on track? If not, upgrades paused except U2 |
| Nov 27 24:00 | G3U-a decision out loud |
| Nov 28 12:00 | G3U-b decision out loud; list what is cut |
| Nov 28 18:00 | Upgrade freeze announced; backup recording starts |
| Nov 29 12:00 | G4 (unchanged) |

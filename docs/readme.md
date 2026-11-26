# Flagproof — Build Specification (index)

**What this is:** the full build specification for **Flagproof**, our entry in the Flagsmith x WeMakeDevs "Toggle Wars" hackathon, **Track 02 (AI Agents and Feature Flags)**. A coding agent or team can build the project from these files without further design decisions.

**One line:** *Don't sample your flags. Prove them.* Flagproof encodes Flagsmith targeting rules as logic, proves invariants for **every possible user** (or returns a concrete witness user, confirmed by Flagsmith's own engine), and proposes fixes that it re-proves before a human signs. The LLM proposes, the solver disposes, the human signs.

**Window:** Nov 26 08:00 IST to Nov 29 20:00 IST (84 hours). Submit Nov 29 17:00 IST.

## 1. Which documents, and why (Phase 0 decision)

Flagproof is a **package** (CLI + MCP server + GitHub Action + agent layer + static HTML report). It has no web frontend, no database and no cloud deployment. So the standard set is trimmed and extended like this:

| Document | Included | Reason |
|---|---|---|
| `prd.md` | yes | scope, requirement IDs, acceptance tests |
| `architecture.md` | yes | components, data flow, **canonical names, constants, exit codes, gates** |
| `project-structure.md` | yes | repo tree, module import rules, make targets |
| `solver-encoding.md` | **added** | the hardest part: Flagsmith rules to Z3, witness, replay, soundness |
| `invariant-language.md` | **added** | the human-owned rules file `flagproof.yaml` |
| `data-model.md` | yes | models, file formats, the fixed demo configuration and expected results |
| `api-spec.md` | yes (as interface spec) | CLI, MCP tools, Action, webhook, Flagsmith endpoints. No own REST API |
| `ai-pipeline.md` | yes | Policy Writer, Fixer, Explainer, guard, evals |
| `security-privacy.md` | yes | keys, human sign-off, injection, checks S-01..S-08 |
| `distribution.md` | yes (replaces deployment) | PyPI, Action, MCP setup, submission pack |
| `ux-flows.md` | yes (replaces UI design) | witness card, report, terminal, PR comment, flows |
| `edge-cases.md` | yes | E-01..E-73 with required behaviour and tests |
| `roadmap.md` | yes | 84-hour schedule, Day 0, gates, cut order |
| `testing.md` | yes | parity, differential property tests, gates |

**Left out on purpose:** a UI design system, a deployment guide, a database schema, an auth spec (none exist in this product).

## 2. Reading order for the build agent

1. `prd.md`, then `architecture.md` (section 7 is the naming reference).
2. `solver-encoding.md`, `invariant-language.md`, `data-model.md` (the core).
3. `project-structure.md`, `api-spec.md`.
4. `ai-pipeline.md`, `security-privacy.md`.
5. `ux-flows.md`, `distribution.md`.
6. `edge-cases.md`, `testing.md`, `roadmap.md`.

## 3. Build order (matches `roadmap.md`)

1. Day 0 checks (`roadmap.md` section 2): environment document shape, engine API names, prerequisite routes, write routes. Correct the spec where reality differs, in the `ConfigModel` adapter and `api-spec.md` section 6 only.
2. `config/` (adapter, loader, hashing) and `demo/environment-document.json` from `data-model.md` section 9.
3. `solver/` encoder + `engine/` replay + parity runner. **Stop at gate G1 (Nov 26 12:00).**
4. Queries, witness builder, `invariants/`, `verify`. **Gate G2 (Nov 26 22:00).**
5. `actions/`, `diff`, keeps, fix proving, lint, report, CLI, MCP. **Gate G3.**
6. Watcher, applier, agents, Action, README, video. **Freeze G4 at Nov 29 12:00.**

## 4. Definition of done (whole project)

- `make demo` on a clean clone prints I-001 VIOLATED (confirmed), I-002 and I-003 PROVED, coverage 14 of 14, and opens a report with a witness card.
- `make gate-freeze` is green.
- Every violation shown to a user was confirmed by the real engine; unconfirmed ones are logged as parity bugs.
- No output claims "safe" without "for every possible user, under the supported operators" and a coverage line.
- The write key exists only in the apply job; invariants change only through code-owner-approved PRs.
- The video is submitted.

## 5. Consistency conventions (all files obey)

- Names, constants, enums, IDs and exit codes are defined **only** in `architecture.md` section 7.
- The demo data and expected results are defined **only** in `data-model.md` section 9.
- Requirement IDs `FR-xx` / `NFR-xx` are defined in `prd.md`; edge cases `E-xx` in `edge-cases.md`; security checks `S-xx` in `security-privacy.md`; gates `G0..G4` in `architecture.md` section 8.
- Each file ends with "Assumptions and open items". Where a file says "confirm on Day 0", the item number refers to `roadmap.md` section 2.

## 6. What is unverified (consolidated)

| Item | Where it matters | Resolved by |
|---|---|---|
| Real environment-document shape (multivariate allocations, segment overrides, system segments) | `data-model.md`, `solver-encoding.md` | Day 0 item 1 |
| Engine function names, hash arguments, `engine-test-data` layout, `<=` percentage semantics, unset-trait semantics, empty-node semantics | `solver-encoding.md`, parity | Day 0 item 2, gate G1 |
| Prerequisite (dependency) data and routes | FR-25, fix candidate C2 | Day 0 item 3 |
| Management API write routes; webhook signature scheme | `api-spec.md` sections 5 and 6, applier | Day 0 item 4, Day 1 morning |
| Experiment segments in the document | FR-22 | Day 0 item 5 |
| MCP HTTP transport path and `instructions` support | `distribution.md` | Day 0 item 6 |
| Video length, submission format, AI disclosure | `distribution.md` section 6 | Day 0 item 7 |
| Name availability (`flagproof` on PyPI/GitHub) | `distribution.md` | Day 0 item 8 |
| Whether the competing entry (FlagRadius) or others exist in finished form | strategy only | cannot be verified from here |
| Live Fixer acceptance rate | `ai-pipeline.md` section 9 | measured on Nov 28 |

## 7. Honest limits to keep in the README and video

- A win cannot be guaranteed; judging is human.
- Proofs are only as exact as the supported operators; unsupported rules give UNKNOWN.
- Identity overrides are listed, not proven over.
- The verifier checks rule state at a moment; the watcher narrows the gap to seconds, not zero.

## 8. Assumptions and open items

- The earlier blueprint's demo used a SemVer `app_version`; this spec uses an integer `app_build` so the demo needs only Tier 0 operators (A3 in `prd.md`).
- The team size and skills are assumed sufficient for four workstreams; merge streams if smaller.

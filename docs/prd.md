# Flagproof — Product Requirements Document

**Hackathon:** Flagsmith x WeMakeDevs "Toggle Wars", Track 02 (AI Agents and Feature Flags)
**Window:** Nov 26 08:00 IST to Nov 29 20:00 IST (84 hours). Submit by Nov 29 17:00 IST.
**Tagline:** *Don't sample your flags. Prove them.*
**Reading order for the build agent:** `readme.md` → this file → `architecture.md` → the rest. Names, constants, IDs and exit codes are defined once in `architecture.md` section 7 and are not redefined elsewhere.

---

## 1. Problem

Feature-flag tools show which flags exist. They do not show which flag **combinations** the targeting rules make reachable. A preview over a roster of a few thousand users only sees the users in that roster. One user in ten thousand can still land in a state the team promised would never exist, and the more teams let AI agents edit flags, the more often that state is created by something that never read the rules.

## 2. Product in one paragraph

Flagproof reads a Flagsmith environment, encodes the targeting rules as logic, and asks a solver whether **any possible user** could receive a forbidden combination. If yes, it returns a concrete **witness user**, replays that user through Flagsmith's own engine to confirm, and proposes fixes that it **re-proves** (against the invariants and against "keep" examples) before a human sees them. If no, it reports **PROVED for every possible user**, with an explicit coverage line. Humans approve invariants and fixes. Agents draft, never approve.

Principle: **the LLM proposes, the solver disposes, the human signs.**

## 3. Users and jobs

| User | Job | What Flagproof gives them |
|---|---|---|
| Platform / DevOps engineer (primary, the hackathon user) | Make sure flag rules cannot produce a forbidden state | `flagproof verify` with proof or witness |
| Engineer or agent about to change a flag | Know what a change breaks before it ships | `flagproof diff` and the MCP tool `flagproof_verify_change` |
| Compliance / product owner | Express "never show X to Y" once and keep it enforced | Invariants as code, approved by pull request |
| AI coding agent (Claude Code etc.) | Plan a rollout without breaking invariants | MCP tools that return witnesses and safe alternatives |

## 4. Goals and non-goals

**Goals (hackathon):**
1. Exhaustive (not sampled) verification of invariants over the live Flagsmith environment document.
2. Every reported violation confirmed by the real Flagsmith engine, so no modelling false positives.
3. Fix candidates that are re-proved and checked against "keep" examples.
4. A visible agent boundary matching the Track 02 tip: where the agent acts alone, where it stops.
5. A 3-minute demo that a judge can follow without knowing what a solver is.

**Non-goals:**
- Not an approval gateway for MCP calls (generic gateways exist; do not compete on that).
- Not a replacement for Flagsmith's engine, change requests or experiments.
- No hosted service, no database, no login, no frontend app.
- No regex operator in the first version (reported as unsupported, never silently skipped).
- No claim that rules are safe when any rule is unsupported (the result is "possible, unproven").

## 5. Functional requirements

Priority: **M** must (Tier 0/1), **S** should (Tier 2), **C** could (Tier 3). IDs are used in `roadmap.md` and `testing.md`.

| ID | Pri | Requirement | Acceptance test |
|---|---|---|---|
| FR-01 | M | Load an environment document from the live API (server-side `ser.` key) or from a JSON file | `tests/unit/test_loader.py`; demo snapshot loads and yields 5 features, 9 segments, 14 rules |
| FR-02 | M | Encode supported operators exactly: EQUAL, NOT_EQUAL, GREATER_THAN, GREATER_THAN_INCLUSIVE, LESS_THAN, LESS_THAN_INCLUSIVE, IN, IS_SET, IS_NOT_SET, MODULO, PERCENTAGE_SPLIT; nesting ALL/ANY/NONE | Parity gate G1 |
| FR-03 | M | Segment override priority, first match wins, identity overrides above segments, env default last | `tests/property/test_encoder_vs_engine.py` |
| FR-04 | M | `reachable_states` for a set of features (bounded by `MAX_REACHABLE_STATES`) | unit test on demo config |
| FR-05 | M | `check_invariant` returns PROVED, VIOLATED or UNKNOWN | demo: I-001 VIOLATED, I-002 PROVED, I-003 PROVED |
| FR-06 | M | Witness builder: concrete traits plus an identifier whose hashed buckets satisfy all percentage constraints | demo witness replays to the forbidden state |
| FR-07 | M | Replay every witness through `flagsmith-flag-engine`; unconfirmed findings are marked UNCONFIRMED and excluded from "violations" | gate G2 |
| FR-08 | M | Invariant language in `flagproof.yaml` (`never`, `implies`, `keeps`) | `invariant-language.md` examples all parse |
| FR-09 | M | `flagproof diff --change change.json`: new violations with witnesses, newly reachable states | demo agent rollout produces a witness |
| FR-10 | M | Fix candidates (max `MAX_FIX_CANDIDATES`), each re-proved against all invariants and all keeps; rejected candidates listed with reason | demo: 2 accepted + 1 rejected by K-002 |
| FR-11 | M | Coverage line on every result: `rules_supported / rules_total` and unsupported list | demo: 14 / 14 |
| FR-12 | M | CLI with exit codes (architecture section 7) | `tests/e2e/test_cli_exit_codes.py` |
| FR-13 | M | Static HTML witness card and proof report (single file, no external requests) | e2e snapshot test |
| FR-14 | M | MCP server with 5 tools (`api-spec.md` section 3) | `tests/e2e/test_mcp_stdio.py` |
| FR-15 | M | Human sign-off: invariants and fix plans change only through pull requests protected by CODEOWNERS; the write key exists only in the apply job | `security-privacy.md` checks S-01..S-06 |
| FR-16 | S | Dead-rule lint: shadowed overrides, unreachable variants, impossible segments | demo: 1 shadowed override (recs_v2), 1 unreachable variant (checkout_cta `urgency`) |
| FR-17 | S | GitHub Action required check on PRs touching `flagproof.yaml`, `fixes/` | `action.yml` smoke test |
| FR-18 | S | Live watcher: poll every `WATCH_POLL_SECONDS`, optional webhook, alert, open draft fix PR | e2e watcher test with a mutated snapshot |
| FR-19 | S | Policy Writer agent: natural language to invariant draft (draft only) | `tests/agents/test_policy_writer.py` |
| FR-20 | S | Fixer agent: proposes candidates in the action DSL; solver re-proves | `tests/agents/test_fixer.py` |
| FR-21 | S | Apply job: re-prove, apply through the Flagsmith API, verify after apply, roll back on failure | `tests/e2e/test_apply_rollback.py` (mock Flagsmith) |
| FR-22 | S | Experiment coverage: user classes that can never enter an experiment | only if Day 0 item 1 shows experiment segments in the document |
| FR-23 | C | CONTAINS, NOT_CONTAINS, SemVer operators | parity gate re-run |
| FR-24 | C | Full roster mode: population **share** of a finding (the plain "matches N of M roster users" count via `--roster` is part of FR-13) | demo roster |
| FR-25 | C | Prerequisite (flag dependency) encoding | only if Day 0 item 3 shows data in the document |
| FR-26 | C | Finite-abstraction fallback engine (no Z3) | `tests/property/test_fallback_vs_z3.py` |

## 6. Non-functional requirements

| ID | Requirement | Target |
|---|---|---|
| NFR-01 | Verification latency on the demo config (5 features, 9 segments, 14 rules, 3 invariants) | under 3 s end to end on a laptop |
| NFR-02 | Solver timeout per query | `SOLVER_TIMEOUT_MS` (5000); a timeout yields UNKNOWN, never PROVED |
| NFR-03 | Determinism | same document + same invariants → same verdicts and same witness (fixed solver seed, fixed identifier search order) |
| NFR-04 | Honest coverage | every output states coverage; unsupported rules never produce PROVED |
| NFR-05 | No secrets in outputs | keys never appear in logs, reports, findings or MCP responses |
| NFR-06 | Runs offline | `flagproof verify --document demo/environment-document.json` needs no network and no LLM |
| NFR-07 | Install | `pip install flagproof` and `uvx flagproof mcp` work on Python 3.11+ Linux/macOS |

## 7. Success criteria

**Hackathon:**
- Scene 1 (rare witness, replay confirmed) works from a clean checkout in one command (`make demo`).
- Gates G1 to G3 in `roadmap.md` pass on schedule.
- Video submitted by Nov 29 17:00 IST.

**Product (stated honestly, not as a claim of safety):**
- 0 modelling false positives on the demo and on all property tests (every witness replays).
- 100% of `engine-test-data` cases that use only supported operators agree between encoder and engine; unsupported cases listed.

## 8. Demo scenario (fixed; all docs refer to it)

Defined in full in `data-model.md` section 9. Summary: environment `demo`, 5 features, 9 segments, 14 rules. Invariant I-001 ("never `new_pricing=B` while `legacy_tax_rules` is disabled") is violated by the witness `{region: EU, plan: pro, signup_year: 2021, app_build: 430}` with a matching percentage bucket. A 2,000-user roster check (`demo/sample_check.py`, our own illustration) finds nothing.

## 9. Judging map

| Criterion | Where it is shown |
|---|---|
| Use of Flagsmith | Environment document, segments, ALL/ANY/NONE rules, overrides with priority, multivariate, percentage split, identity overrides, the real engine as the oracle, Management API apply, webhooks, MCP |
| Impact | Guarantees instead of samples; works with no traffic; protects against agent-made changes |
| Creativity | Reachability proofs for flags, witness users, proved fixes with keep checks, live-state verification |
| Demo video | One rare user, one proof, one human approval, one agent corrected |
| Track 02 | Agent loop through MCP; Policy Writer and Fixer agents; human signs invariants and fixes |

## 10. Risks (summary; detail in `edge-cases.md` and `roadmap.md`)

1. Solver and engine disagree → replay every witness, parity gate G1, fallback engine.
2. Looks abstract in a video → lead with the rare user, never show formulas.
3. Unsupported operators → coverage line, "possible, unproven" label.
4. Tier 1 slips → cut order in `roadmap.md` section 5.

## 11. Assumptions and open items

- A1: The hackathon allows pre-built open-source libraries (Z3, flag engine) and AI assistance; confirm on Day 0 item 7.
- A2: The environment document exposes segments, overrides, multivariate options and rules in the shape documented by `flagsmith-flag-engine`; confirmed or corrected on Day 0 item 1 (`data-model.md` isolates this behind one adapter).
- A3: The demo uses `app_build` (integer) instead of a SemVer `app_version`, so the demo depends only on Tier 0 operators. This differs from the earlier blueprint text on purpose.
- A4: The name "Flagproof" must be checked on PyPI and GitHub on Day 0. Fallback names: `flagproof-cli`, `flagprove`.
- A5: Flag dependencies (prerequisites) may not be in the document; FR-25 is conditional.

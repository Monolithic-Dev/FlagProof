# Flagproof — Roadmap and Schedule

Real hackathon window: **Nov 26 08:00 IST to Nov 29 20:00 IST = 84 hours.** Submission target **Nov 29 17:00 IST**. Day 0 was planned for the night of Nov 25; any Day 0 item not finished by 08:00 on Nov 26 is done in the first two hours of Nov 26, in parallel with stream A's setup, and must be finished before gate G1. All times IST. Tiers and gates: `architecture.md` section 8; requirement IDs: `prd.md` section 5.

## 1. Workstreams (the team is assumed to have every skill; adapt to head-count)

| Stream | Owns | Primary files |
|---|---|---|
| A: Solver core | encoder, domains, queries, witness, parity | `solver/*`, `engine/*` |
| B: Product surface | invariants, actions, checks, CLI, report | `invariants/*`, `actions/*`, `checks/*`, `cli.py`, `report/*` |
| C: Integrations | loader, MCP, Action, watcher, applier | `config/loader.py`, `flagsmith/*`, `mcp/*`, `watch/*`, `apply/*`, workflows |
| D: Agents, demo and video | Policy Writer, Fixer, Explainer, demo data, README, video | `agents/*`, `demo/*`, docs |

With fewer people, merge A+B, C+D, and keep the order of gates unchanged.

## 2. Day 0 checklist (night of Nov 25, or the first two hours of Nov 26; gate G0)

| # | Task | Output | Fallback if it fails |
|---|---|---|---|
| 1 | Create a Flagsmith project and environment; create a `ser.` key; fetch the environment document; save as `demo/raw-document-day0.json`; inspect segments, overrides, multivariate shape, system segments for experiments | `ConfigModel` adapter notes | If the document lacks overrides in the expected shape, adapt `config/model.py` only |
| 2 | `pip install flagsmith-flag-engine z3-solver`; evaluate a few identities; find the hash function and evaluation function names; clone `engine-test-data`; pin versions | `pyproject.toml` pins; layout notes | If the engine API differs, wrap it in `engine/replay.py` and `config/hashing.py` |
| 3 | Check prerequisite (dependency) routes and whether dependencies appear in the document | FR-25 yes/no | Drop FR-25; demo uses two accepted candidates only if another template exists, otherwise one accepted plus one rejected |
| 4 | Check identities/traits endpoints, Management API write routes for overrides, priorities, segment rules; check webhook signature scheme; check Python SDK offline handler | `api-spec.md` section 6 corrected | Writes behind `FlagsmithWriter`; unverified routes stay behind `NotImplemented` and the demo applies via a mock |
| 5 | Hand-run one experiment cycle on a toy flag; note routes | FR-22 yes/no | Drop FR-22 (first cut anyway) |
| 6 | Claude Code connects to a hello-world MCP server over stdio and HTTP | transport decision | stdio only |
| 7 | Read the hackathon FAQ: video length, submission form, AI disclosure, repo rules, starting early | `distribution.md` section 6 adjusted | |
| 8 | Confirm Experimentation is enabled; check name availability on PyPI and GitHub; create the repo skeleton; create GitHub Environment `flagsmith-prod` | repo URL | Use the fallback names in A4 |

Day 0 ends with `make day0` green or a written list of what is missing.

## 3. Schedule

### Nov 26 (Thursday): Tier 0 engine

| Time | Stream A | Stream B | Stream C | Stream D |
|---|---|---|---|---|
| 08:00 to 10:00 | `config/model.py` adapter, domains, trait types | invariant schema and parser | loader (file + live), hashing wrapper | demo data: build `demo/environment-document.json` from `data-model.md` section 9; roster generator |
| 10:00 to 12:00 | encoder for EQUAL/NOT_EQUAL/IN/IS_SET/comparisons/MODULO/nesting + percentage split; parity runner | action DSL models and in-memory apply | CLI skeleton (typer, exit codes) | `sample_check.py` |
| **12:00** | **G1: parity gate** | | | |
| 12:00 to 16:00 | queries: `check_invariant`, `reachable_states`; witness builder; replay | compile invariants to Z3; `verify` check | text report; findings JSON | seed script outline; start README |
| 16:00 to 22:00 | property tests (encoder vs engine); fix mismatches | `diff` check; keeps `preserve_check` | HTML witness card | video storyboard from `ux-flows.md` |
| **22:00** | **G2: Scene 1, rare witness confirmed by the engine** | | | |

### Nov 27 (Friday): Tier 1 product

| Time | Work |
|---|---|
| 08:00 to 12:00 | A: lint queries, `unsupported` bookkeeping and coverage line. B: fix proving, templates, plan files. C: MCP server with 5 tools (stdio). D: Explainer and Policy Writer prompts, `guard.py` |
| 12:00 to 18:00 | A: timeouts, determinism, fallback engine skeleton (stretch). B: CLI commands `lint`, `explain`, `fix`, `prove`; report polish. C: GitHub Action and author guard. D: Fixer agent loop, recorded-response fixtures |
| 18:00 to 24:00 | Integrate everything on the demo snapshot. **G3: `make gate-product`** (verify, diff, fix proving, CLI, MCP tools). Cut the Action or lint if not green (section 5) |

### Nov 28 (Saturday): Tier 2 live and agents

| Time | Work |
|---|---|
| 08:00 to 13:00 | C: watcher (poll, webhook, draft PR). C: applier and rollback against a mock, then against the live demo environment. D: Claude Code MCP loop rehearsal |
| 13:00 to 18:00 | D: README, architecture diagram, sample report. B: report accessibility pass. A: Tier 3 only if everything above is green (CONTAINS, SemVer) |
| 18:00 to 24:00 | **Record the full backup video take.** Fix demo bugs. Clean-clone test on a second machine |

### Nov 29 (Sunday): freeze, record, submit

| Time | Work |
|---|---|
| 08:00 to 12:00 | Bug fixes only; run `make gate-freeze` repeatedly |
| **12:00** | **G4: feature freeze** (no exceptions). Tag `v0.1.0` after gate passes |
| 12:00 to 16:00 | Record and edit the final video (script: `demo/record.md`); upload |
| 16:00 to 17:00 | Final README pass; submission form; verify links logged-out |
| **17:00** | **Submit** (three hours before the 20:00 deadline) |
| 17:00 to 20:00 | Buffer only. Do not change code after submitting unless the submission is broken |

## 4. Gates in detail

| Gate | Pass | Fail action |
|---|---|---|
| G0 (Nov 25 night) | Day 0 items 1 to 8 answered | Record gaps; each has a fallback above |
| **G1 (Nov 26 12:00)** | Encoder agrees with engine on every `engine-test-data` case that uses only supported operators; unsupported cases printed as a list, never skipped silently | Switch to the finite-abstraction engine (`solver-encoding.md` section 9) for the demo fragment; keep Z3 for exploration. Do not continue Tier 1 work on a disagreeing encoder |
| **G2 (Nov 26 22:00)** | I-001 witness found by the solver and confirmed by the engine on the demo snapshot | Pivot to the Trust Ladder idea (spec exists in `03-` and `05-`) or Track 01 |
| G3 (Nov 27 end of day) | `verify`, `diff`, fix proving (including a rejected candidate), CLI, MCP tools working | Cut order below |
| G4 (Nov 29 12:00) | Full suite green; README quickstart works from a clean clone | Ship what works; remove unfinished claims from README |

## 5. Cut order (decided now, so it is not debated at 2 AM)

1. FR-22 experiment coverage
2. GitHub Action (keep `flagproof prove` and the PR comment script)
3. Dead-rule lint (FR-16)
4. Roster/share features (keep the plain count line)
5. Watcher webhook (keep polling)
6. LLM Explainer (keep templated sentence)

**Never cut:** witness plus replay, proved fix with a keep check, the human sign-off story (CODEOWNERS and apply gating), the video.

## 6. Daily checkpoints

| When | Check |
|---|---|
| Nov 26 08:00 | All streams have the repo and `make install` working |
| Nov 26 12:00 | G1 decision made out loud: go or fallback |
| Nov 26 22:00 | G2 decision made out loud |
| Nov 27 12:00 | Demo snapshot verify output matches `data-model.md` section 9 expected results |
| Nov 28 12:00 | Watcher scene works against the edited snapshot |
| Nov 28 24:00 | Backup video exists |
| Nov 29 12:00 | Freeze |

## 7. How you would most likely lose (restated for the build team)

1. Ignoring a failed G1 and continuing.
2. A weak video (a quarter of the score).
3. Claiming "proved" where the encoder is not exact.
4. Spending Day 1 on polish instead of witness and replay.
5. Starting to submit at 19:30.

## 8. Assumptions and open items

- Team size is unknown; streams are roles, not people.
- The schedule assumes about 14 productive hours per day; sleep is not scheduled, so adjust the hours to your team.
- If the hackathon allows submitting before the window closes without penalty, submitting at 17:00 is a risk-reduction choice, not a rule.

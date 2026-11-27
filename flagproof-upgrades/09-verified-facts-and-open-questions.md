# Verified Facts, Unverified Items and Day 0 Additions

Everything in the pack that I could check, I checked on **Nov 26–27 (IST)**. This file separates what I verified, what I only read, and what is still an assumption, so nobody builds on a guess without knowing it.

## 1. Verified in this session

| Fact | How verified | Used in |
|---|---|---|
| Hackathon rules: **one track per team, one project per team**; video "short", **no length limit stated**; README needs setup steps and "how you used Flagsmith"; AI tools allowed but you must be able to explain the code; team up to 4; deadline 20:00 IST Nov 29, late submissions not accepted | Fetched `wemakedevs.org/hackathons/flagsmith` and `/rules` | `01`, `07`, `08` |
| Four criteria without published weights; per-track judge hints | Hackathon page | `01` |
| Claude Code `PreToolUse` hook protocol: stdin fields, matcher rules, `permissionDecision` values (`allow`, `deny`, `ask`, `defer`), reason visibility, precedence `deny > defer > ask > allow`, exit code `2` blocks, other non-zero codes **do not block**, timeout does not block unless `onFailure: "block"` (≥ v2.1.295), exec form with `args`, MCP tools visible to hooks as `mcp__<server>__<tool>`, `mcp_server` field (≥ v2.1.274) | Fetched `code.claude.com/docs/en/hooks` (two passes; the page is long and I read the PreToolUse sections, not all 282k characters) | `02` |
| cvc5 Python API: `TermManager`, `Solver`, `SymbolManager`, `InputParser.setStringInput(InputLanguage.SMT_LIB_2_6, …)`, `nextCommand()`, `cmd.getCommandName()`, `cmd.invoke(slv, sm)`, `checkSat().isUnsat()` | Installed `cvc5` 1.4.2 and ran it | `06` |
| Z3 `Solver.to_smt2()` output (enum datatypes, Int, Real, Bool) parses in cvc5 and gives the **same verdict on 5 of 5 demo queries** | Ran it (`prototype/04_…`) | `06` |
| Demo config results: I-001 violated; I-002, I-003 proved; fix C1 accepted; C3 rejected by K-002; agent split 50 still violated on base; watcher edit violates I-002 | Re-ran the grid prototype; matches `data-model.md` section 9 | all |
| Python 3.13, `z3-solver` 5.4.1.0, `cvc5` 1.4.2, `mcp` 2.3.0, `pydantic` 2.13.5 import and run in this environment | `pip list` | `08` |

## 2. Prototype-verified numbers (Z3 and a brute-force grid; `prototype/`)

The grid is 5,760 users × 8 bucket cells = 46,080 cells (5 regions, 4 plans, 6 signup years, 6 builds, 2 internal flags, 4 seat counts). Counts of cells are directional, not populations.

| Item | Result |
|---|---|
| Atlas | 32 combinations, 16 reachable; depth histogram {0:1, 1:4, 2:5, 3:3, 4:3}; 5 states reachable with ≤ 1 segment, 11 need ≥ 2; I-001 state at depth 4; Z3 reachable set equals the grid; after C1: 15 states, exactly the violating state removed |
| Exposure | C1 contracting (0/96), C3 contracting (0/864) but breaks K-002, ramp 30→50 expanding (2,816/0), 30→100 (7,040/0), 30→10 contracting (0/1,408), watcher edit expanding (2,688/0), shadowed removal no change |
| Collision | X and Y each PROVED alone on S1; X+Y and Y+X VIOLATED (I-001, JP/KR free or trial users) |
| Order dependence | `recs_v2` priority moves P1, P2 differ for 512 cells (internal EU legacy users) |
| Ramp | Base: violated from the lower bound of the ramp; S1: PROVED for every T in [0, 100] in one query |
| Why-not | US free build 399, `recs_v2`: one-trait fixes region KR/JP, build ≥ 400, is_internal true. EU pro 2021 build 430 on S1, B: region non-EU, signup_year ≥ 2022, build < 420 |
| Simplify | 1 of 10 overrides provably removable (`recs_v2` / `eu_legacy_retired`) |
| Bisect | 9 snapshots, 3 solver checks to the culprit |
| Segment relations | `eu_legacy_retired` ⊂ `eu_users`, ⊂ `mobile_modern`; 6 disjoint pairs; 30 of 36 pairs overlap |
| Pre-flight | Case A BLOCKED (I-003 + pinned `free_tier`), case B CAUTION, case C CLEAN |
| Bench | 16 proposals: 7 blocked (5 invariants, 2 keeps), 9 pass (T0 ×2, T1 ×1, T2 ×6) |
| Recheck | 5 of 5 queries agree between Z3 and cvc5 |

Limits of the prototype: all traits assumed set (no `isset`), one bucket variable for `beta_pro`, a hand-written 14-rule model. It validates **ideas and expected numbers**, not the production encoder. If the real encoder disagrees with a number above, one of the two is wrong; find out which before shipping.

## 3. Unverified items

| # | Item | Why it matters | How to verify | When |
|---|---|---|---|---|
| U-1 | Flagsmith official MCP: **input schemas** of write tools; auth method that works in Claude Code (OAuth, Api-Key, stdio token) | Interlock adapter | `scripts/discover_flagsmith_mcp.py` (`list_tools`) | Nov 27 morning |
| U-2 | Hook behaviour under `bypassPermissions`; `ask` in headless `-p` runs; exact on-screen look of `ask` and `deny` | Demo realism and the "cannot bypass" claim | Rehearsal on a mock MCP (`08` section 2, task 2) | Nov 27 morning |
| U-3 | Whether `onFailure` and `mcp_server` exist in the Claude Code version the team uses | Fail-closed settings | `claude --version`, test | Nov 27 morning |
| U-4 | Experiment semantics: does an identity served by a segment override count as enrolled? | Meaning of "pinned" in pre-flight | Day 0 item 11 | Nov 27 |
| U-5 | Management API response when writing a flag **locked by a running experiment** | Apply must fail cleanly | Day 0 item 11 | Nov 27 |
| U-6 | Segment-override **priority edit semantics** (move to position, shift others?) | `apply_memory.py` must match the API | Day 0 item 12 | Nov 27 |
| U-7 | Audit log endpoint and fields (who, when) | Optional culprit enrichment | Day 0 item 12 | optional |
| U-8 | GitHub Code Scanning requirements for SARIF without code locations | SARIF upload claim | Throwaway repo test | Nov 28 (stretch) |
| U-9 | Claude Code project-skill path and frontmatter keys for the version in use | Skill discovery | Claude Code docs, test | Nov 27 |
| U-10 | `z3-solver` and `cvc5` wheel availability on the team's machines and CI runner (Python version, OS) | Install and CI | `pip install` on each | Nov 27 |
| U-11 | Whether multivariate allocation uses its own hash key and whether the encoder models it exactly | Pre-flight arm intervals | Existing parity gate plus a replay test on `checkout_cta` | with G1 |
| U-12 | Experiments availability on the free plan | Real `create_experiment` demo | Day 0 item 8 (existing) | Nov 27 |

## 4. Claims we must **not** make (until the item above is closed)

| Do not say | Say instead | Until |
|---|---|---|
| "The agent cannot bypass the Interlock" | "The Interlock covers writes through the Flagsmith MCP in Claude Code; other channels are listed under limits" | U-2 and a bypass test |
| "Pinned users are excluded from the experiment" | "Pinned users are decided by an override; they can never be served the other arms" | U-4 |
| "Proved safe" without a coverage line | "Proved for the modelled operators: 14 of 14 rules" | always |
| "Independently verified" | "Rechecked by a second solver (cvc5); witnesses replayed through the real Flagsmith engine" | always |
| Any bench or token figure | Only measured values with N, model, date | measured |
| "Signed attestation" | "Hash-bound receipt (unsigned)" | signing exists |
| "Works with Flagsmith experiments end to end" | "Pre-flight and Interlock on `create_experiment`" | U-1, U-12 |

## 5. Day 0 additions (extend `roadmap.md` section 2; items 1–8 are unchanged)

| # | Task | Output | Fallback |
|---|---|---|---|
| 9 | Hook rehearsal on a mock MCP server: deny, ask, crash, timeout, `bypassPermissions`, `-p` | Notes that settle U-2 and U-3 | If hooks cannot block in the team's version, ship the Interlock as `ask`-only and say so; keep the advisory MCP tool |
| 10 | Dump the official Flagsmith MCP `tools/list`; record auth steps | `interlock/flagsmith_mcp_tools.json` (settles U-1) | Demo the Interlock against the mock MCP, same adapter interface |
| 11 | Extend item 5: with a running experiment, (a) does an identity served by a segment override get enrolled, (b) what does a write to the locked flag return | Notes that settle U-4 and U-5 | Keep pre-flight wording at "who can be served each arm"; apply reports `locked` as exit 1 with nothing written |
| 12 | Extend item 4: reorder two segment overrides through the API and compare with `apply_memory.py`; check the audit log endpoint | Notes that settle U-6 and U-7 | Adjust `apply_memory.py` to the API semantics; show "unknown author" |

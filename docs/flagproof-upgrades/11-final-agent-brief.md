# Final Agent Brief — Finish, Harden, Win (give this file to your coding agent)

Written **Nov 28, 12:34 IST**. Upgrade freeze: **Nov 28 18:00** (about 5.5 h). Submit: **Nov 29 17:00** (about 28 h). Hard deadline: Nov 29 20:00, no late entries.

You are finishing **Flagproof**, a Z3-based verifier of Flagsmith targeting rules, for Track 02 of the Flagsmith × WeMakeDevs hackathon. Read, in this order: `00-start-here.md`, `08-schedule-and-integration.md`, `09-verified-facts-and-open-questions.md`, then the spec in `flagproof-spec/` (names, constants, exit codes are canonical in `architecture.md` section 7). The pack's recommendations were written without seeing the repository, so **step 0 is to measure the real state**.

## 0. Rules for you

1. Never rename or redefine anything in `architecture.md` section 7. Add new names only (the list is in `08` section 8).
2. A working, runnable core beats any feature. If something takes more than 30 minutes without progress, stop and apply cut order v2 (`08` section 5).
3. No new feature after **Nov 28 18:00**. After that: bugs, README, video, submission only.
4. Never claim anything listed in `09` section 4 until its item is verified. Every verdict shows its coverage line.
5. A human approves every Flagsmith write. Nothing you build may apply a change without a person saying yes.
6. After each task, update `STATUS.md` (task, result, command run, output). Do not mark done without running the acceptance command.

## 1. Step 0: measure (30 minutes)

Run and record in `STATUS.md`: `make day0`, `make gate-parity` (G1), `make gate-scene1` (G2), `make gate-product` (G3), the full test suite, and a **clean-clone test**: clone the repo into an empty directory on a machine without your keys, follow the README quickstart literally, time it. List what is red.

Then choose the branch:

| State | Do |
|---|---|
| G1, G2 or G3 red | Fix only that, in this order: parity (G1) → scene 1 (G2) → product (G3). No upgrades. Cut anything non-essential per the original roadmap fallbacks |
| All green, upgrades not started | Section 3 in order, stop at the 18:00 freeze |
| Upgrades partly done | Finish and harden what exists first (section 2), then continue section 3 |

## 2. Hardening checklist (do these before adding anything; each is a test or a command)

| # | Check | How to verify | Fix if it fails |
|---|---|---|---|
| H1 | **Clean-clone quickstart works with no keys** (`make demo`, offline snapshot) | Fresh directory, fresh virtualenv, README steps only | Fix the README or the Makefile, not the test |
| H2 | **Determinism**: `verify`, `fix`, `diff` outputs identical across two runs | `scripts/determinism_check.sh`; `diff` of outputs | Seed Z3 (`random_seed`), sort every collection before printing |
| H3 | **Witness replay**: every reported violation is CONFIRMED by the real engine; zero UNCONFIRMED shown as violations | `make gate-scene1`; property test vs engine | Treat as an encoder bug; add the case to the parity list |
| H4 | **Exit codes** match `architecture.md` section 7 for every command | `tests/e2e/test_cli_exit_codes.py` | Align code, not spec |
| H5 | **Key separation (S-01, S-02, S-10)**: canary `FLAGSMITH_ADMIN_KEY` never appears in logs, requests or output of any command except the apply job | Unit test with canary values | Remove the read; add the test |
| H6 | **No secrets in output (S-06, S-11, S-12)**: reports, receipts, bundle, snapshots, prompts contain no keys and no raw identifiers | Redaction tests | Hash identifiers (S-08) |
| H7 | **Offline everywhere in the video path**: with the network disabled, every demo command still works | Run the demo with the network off (`unshare -n` or airplane mode) | Use `FLAGPROOF_DOCUMENT`, `FLAGPROOF_LLM_REPLAY`, `NO_BROWSER=1` |
| H8 | **Report HTML is one file with no external requests** and passes the accessibility pass | Open with network off; run an accessibility checker; verdict shown in words, not only colour | Inline assets; add text labels |
| H9 | **Claims audit**: search README, `JUDGES.md`, video script and CLI messages for the forbidden claims in `09` section 4 | `grep -n -i -E "100%|cannot bypass|signed|independently verified|guarantee"` | Reword using the "say instead" column |
| H10 | **Version pins** written in README and lock files: Python, `z3-solver`, `cvc5` (extra), `flagsmith-flag-engine`, `mcp`, Claude Code | `pip freeze`, `claude --version` | Pin and record |
| H11 | **Explain-your-code cards** (Rule 7): `docs/modules.md` with five lines per module (what, why, how, how tested, who owns it) | Every team member reads the card for their module aloud | Write them |
| H12 | **Measured numbers only**: any timing, token or bench figure in README comes from a recorded run with N and date | Check each number has a source file in `bench/results/` | Remove or measure |

## 3. Upgrade tasks (only the ones not already done; stop at 18:00)

Each task has an acceptance command. Follow the detail in the named file.

| Order | Task | File | Acceptance |
|---|---|---|---|
| 1 | **Receipt + tier** in `diff` and the PR comment | `02` §4–5 | `diff` on the demo changes returns `tier` and `receipt_id`; tier table in `02` §5.4 reproduced in direction and class |
| 2 | **Interlock** (hook) with decision table, fail-closed behaviour, mock MCP adapter | `02` §3, §7, §9 | `tests/e2e/test_interlock_hook.py` green; injected exception exits 2; `"allow"` never appears in any output |
| 3 | **Hook rehearsal in Claude Code** (deny visible to the model, ask visible to the human, crash behaviour, `bypassPermissions`) and record the result in `STATUS.md` | `08` §2 | Short note with what happened; adjust README claims accordingly |
| 4 | **Ramp pre-proof** | `03` §3 | Base VIOLATED, fixed config PROVED over [0, 100] in one query |
| 5 | **Experiment pre-flight** E1 + E2 (cases A, B, C) | `03` §2 | Cases A, B, C give BLOCKED, CAUTION, CLEAN offline in under 2 s each |
| 6 | **Atlas** text output with overlap depth, then HTML card | `05` §1 | 32 combinations, 16 reachable, I-001 state at depth 4, 15 states after the fix |
| 7 | **Collision check** | `05` §2 | X and Y each PROVED alone, together JOINT_VIOLATION; P1/P2 ORDER_DEPENDENT |
| 8 | **Ask** offline: `can_ever`, `why_not` | `04` | The six demo questions answer as in `04` §3 |
| 9 | **Bench-lite** 16 proposals | `06` U12 | `make bench` matches `bench/expected.json` (7 blocked, 9 pass) on the real encoder. **A mismatch means the real encoder or the prototype is wrong; investigate before trusting either** |
| 10 | **Recheck + SMT2 export** | `06` U10 | `flagproof bundle verify out/bundle` passes; tampering with a query file makes it fail |
| 11 | **Skill + JUDGES.md** | `06` U11, `07` §5 | Files exist; skill lint test passes |

Port ideas from `prototype/` (all six scripts run as-is: `pip install z3-solver cvc5`), not the code; the real encoder handles unset traits and all operators.

## 4. Judge simulation (do this at 15:00 and again at 21:00)

Pretend to be each judge for 5 minutes, with a stopwatch, on a clean clone:

1. **Flagsmith engineer:** open the README. Within 30 seconds can you see the "How Flagproof uses Flagsmith" table, the engine-as-oracle statement and the parity result? Pick any claim and try to falsify it with the commands given.
2. **Agent judge:** can you reach the Interlock deny → human approval moment in under 2 minutes? Is it clear that a human approves every write?
3. **Product judge:** is the answer to "what would my team do on Monday?" in the first screen of the README (Action, PR comment, offline mode)?
4. **Skeptic:** run `verify` on the demo, then try to find a false positive or an overclaim. Check the coverage line and the limits section.
5. **Video-first judge:** watch only the first 15 seconds. Do you know what the product does and see something get blocked?

Write each failure as an issue in `STATUS.md` with the fix. Fix those before any polish.

## 5. Video (the largest source of score variance)

Follow `07` section 2 for the master cut (2:55) and cutdown (90 s), and the recording rules in section 3. Hard requirements:

- The first 14 seconds show a block with a named witness user. No logo intro.
- Every verdict on screen has its coverage line; no formulas.
- Recorded entirely from frozen files; run each beat twice and compare output.
- Record a **backup take by Nov 28 24:00**. Final takes by Nov 29 12:00.
- Captions on. Open the uploaded link logged out, on a second device.
- If the Interlock rehearsal showed the hook behaving differently from `02`, change the video script, not the facts.

## 6. Final 28 hours

| When (IST) | Do |
|---|---|
| Nov 28 12:34–13:30 | Step 0 measure; choose branch |
| Nov 28 13:30–18:00 | Section 2 hardening in parallel with section 3 tasks 1–5 (cut from the bottom as time runs out); judge simulation at 15:00 |
| **Nov 28 18:00** | **Upgrade freeze.** Tag `v0.1.0-rc1`; announce what is cut |
| Nov 28 18:00–24:00 | Backup video; README table, limits, AI-use, `JUDGES.md`, `docs/modules.md`; judge simulation at 21:00 |
| Nov 29 08:00–12:00 | Fix only issues from judge simulation; `make gate-freeze` (G4) green; tag `v0.1.0` |
| Nov 29 12:00–15:00 | Final video takes, upload, verify logged out |
| Nov 29 15:00–16:30 | Dry-run the submission form without submitting; re-read the rules page and hackathon page for any change |
| **Nov 29 17:00** | **Submit.** Screenshot the confirmation. Check links again |
| Nov 29 17:00–20:00 | Buffer only. Do not change the repository unless a link is broken |

## 7. Submission runbook (Nov 29)

- [ ] Track: **Track 02 only** (one track, one project per team)
- [ ] Repository public, licence present, README has setup steps **and** how Flagsmith is used
- [ ] `JUDGES.md` at the root; quickstart verified on a clean clone with no keys
- [ ] Video link works logged out; captions on; length acceptable (no limit stated; keep under 3 minutes)
- [ ] Submission text from `07` §6, edited to match what actually shipped (remove anything not built)
- [ ] AI-use statement present; each team member can explain their module
- [ ] Rules page and hackathon page re-read on Nov 29 morning for changes (I could not re-fetch them on Nov 27 night; the rules were last verified on Nov 27)
- [ ] Submitted by 17:00; confirmation saved

## 8. What not to do

Do not add features after the freeze. Do not change the encoder after G4. Do not add auto-apply. Do not demo anything that needs a live network or a live LLM. Do not mention other teams. Do not publish a number you did not measure. Do not leave the Interlock able to emit `allow`.

## 9. Pack corrections made during this review

Exit codes: new commands no longer reuse exit 1 for non-violation outcomes (`simplify` exits 0; a refused apply uses the widened exit 5). Hook feature renamed **Interlock** to avoid a clash with `agents/guard.py`. MCP additions reduced to four tools (nine in total). FR numbers used in the pack were checked against `prd.md` and match. Bench and prototype numbers were re-run and reproduce. Still unverified: official Flagsmith MCP write-tool schemas, experiment semantics with overrides, locked-flag write behaviour, hook behaviour under `bypassPermissions` (see `09`).

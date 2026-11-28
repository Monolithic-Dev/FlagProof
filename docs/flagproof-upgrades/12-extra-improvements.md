# Extra Improvements (second review pass, Nov 28 12:40 IST)

A fresh look for what is still missing after `00`–`11`. These are mostly **credibility, robustness and operations** items, not new headline features. Time is short (freeze Nov 28 18:00, submit Nov 29 17:00), so each item says whether it is allowed after the freeze. No win is guaranteed; these remove the ways a good project loses.

## 1. Summary

| ID | Improvement | Why it helps | Cost | Before freeze? | Status |
|---|---|---|---|---|---|
| X1 | **Differential test: solver vs brute force** on random configs | Strongest "is the proof real?" evidence | 2 h | yes (test only) | **Prototype run: 0 mismatches in 1,350 checks** |
| X2 | **Run on Flagsmith's own test environments** (`make corpus`) | Robustness and Use of Flagsmith; answers "is the demo rigged?" | 2 h | yes | Implemented; corpus gate completed after initializing the pinned submodule |
| X3 | **Interlock demo without Claude Code** (`make demo-interlock`) | Judges can see the safety moment without setup | 45 min | yes | Implemented; `scripts/demo_interlock.py` and `make demo-interlock` |
| X4 | **Show UNKNOWN on purpose** (unsupported-operator example) | Honesty is a trust signal | 30 min | yes | Implemented; `demo/unsupported-operator.json` and downgrade tests |
| X5 | **Three small example environments** (different bug classes) | Generality beyond one demo | 2 h | yes | Implemented; `examples/01`–`03` and `tests/e2e/test_examples.py` |
| X6 | **CI dogfooding badge** | "It is real and green" at a glance | 45 min | yes | Workflow exists; badge remains blocked by GitHub account billing before jobs start |
| X7 | **Sampling vs proof** beat, measured | Memorable video line | 1 h | optional | Measure only; no number exists yet |
| X8 | **Repo hygiene** (licence, topics, release, security note) | Impact and professionalism | 1 h | **after freeze OK** | Checklist |
| X9 | **Team operations**: sleep, owners, release captain, backups | Fatigue and single points of failure are real risks | 30 min planning | after freeze OK | Plan |
| X10 | **Failure drills** | Nothing breaks on camera or at submit time | 30 min | after freeze OK | Table |
| X11 | **Rule 7 rehearsal** (explain your own code) | Judges may ask | 45 min | after freeze OK | Script |

Order if time is limited: **X1, X4, X3, X8, X9, X10, X11, X6, X2, X5, X7**. The first three are cheap and have the best credibility return per hour.

## 2. Details

### X1. Differential test: solver vs brute force

**What.** Generate random small edits of the demo configuration (set, remove or reorder overrides, change a split, change a default, add a condition). For each, compare the Z3 verdict with a brute-force evaluation over a finite grid of boundary values. They must agree.

**Result so far.** I ran it on the prototype with three seeds, 150 random configs each and 3 invariants per config (1,350 checks, about 390 violated): **0 mismatches** (`prototype/07_random_differential.py`).

**Lesson from the run.** My first run showed 2 mismatches per seed. The cause was a harness bug, not the solver: the Z3 side tested an invariant against one exact served state `(on, None)`, while the grid tested "enabled". Invariants about "feature enabled" must be over the **enabled flag**, not one exact state or variant. Check that the real encoder's `enabled` predicate ignores the variant. This bug class is easy to ship and a differential test finds it.

**How (real repo).** Promote FR-26 (the finite-abstraction fallback) from "could" to a **test oracle**: `tests/property/test_solver_vs_bruteforce.py` using Hypothesis; grid values must include every boundary in the config (each constant, constant − 1, constant + 1) and the bucket cells around every split. Run 200 configs in CI under a time cap. **Acceptance:** 0 mismatches; any mismatch is investigated, not skipped.

**Claim it earns (once it passes on the real encoder):** "Verdicts are differentially tested against a brute-force oracle on N random configurations and agree." State N.

### X2. Run on Flagsmith's own test environments (`make corpus`)

**What.** The parity gate already loads `engine-test-data` (Flagsmith's own conformance cases, which include environment documents). Run `lint`, `atlas` and a generic "can any feature reach state S" check over every environment there and print one table: environments processed, rules covered, unsupported operators, crashes, findings, time.

**Why.** It shows the tool works on environments we did not design and uses Flagsmith's assets. It also tests robustness (zero crashes).

**Acceptance:** zero crashes; unsupported operators listed, not hidden; table saved to `bench/results/corpus.md` with date. **Unverified:** the exact shape of those documents; the G1 loader already handles it, so reuse it. If a document cannot be loaded, list it as "not loadable", never skip silently.

### X3. Interlock demo without Claude Code

**What.** `make demo-interlock` pipes the recorded hook JSON fixtures into `flagproof interlock` and prints the three decisions (deny with witness, ask with receipt, read passes). It is the same code path as the end-to-end test, formatted for humans.

**Why.** Many judges will not open Claude Code. They can still see the safety moment in one command. Put the command in `JUDGES.md`.

### X4. Show UNKNOWN on purpose

**What.** Add `demo/unsupported-operator.json`: one rule using an operator we do not model. `flagproof verify` returns **UNKNOWN**, coverage "13 of 14 rules", names the unsupported rule, and says exactly what is not proved. Put it in the README and, as a 5-second shot, in the video.

**Why.** A verifier that says "I don't know, here is why" is more believable than one that always says proved. Judges who try to break it find honesty, not a false PROVED.

### X5. Three small example environments

**What.** `examples/` with three short environments, each with a known bug class and a one-line `flagproof.yaml`: (1) a shadowed override, (2) a priority-order bug, (3) a percentage-split overlap between two segments. README table: environment, bug class, command, result. State plainly that the main demo was designed by us, and these show other shapes.

**Why.** Answers "you built a demo around your own tool". **Acceptance:** each example's expected verdict is a golden test.

### X6. CI dogfooding badge

**What.** A GitHub Actions workflow on `main` running tests, `make demo` (offline) and `flagproof verify` on the demo snapshot; README badge. The badge is only shown if the workflow is actually green on the final commit; check it on Nov 29 morning.

### X7. Sampling vs proof (optional, measured)

**What.** Use the repo's own roster generator and weights. Evaluate N random roster users against the demo config and count how many violate I-001; time the solver on the same question. Report the measured numbers with the roster weights stated. If the roster contains no violating user (as the spec's demo is designed), say "0 of 2,000"; do **not** invent "1 in 40,000" or any rate. If you cannot state the distribution honestly, skip it.

### X8. Repo hygiene (allowed after freeze)

Licence file; repository description and topics (`flagsmith`, `feature-flags`, `smt`, `z3`, `mcp`, `claude-code`, `hackathon`); social preview image (title plus the Atlas still); release `v0.1.0` with a built wheel; install line that works from the release; short `SECURITY.md` (key handling: server key read-only, admin key only in the apply job); `CONTRIBUTING.md` of ten lines; issue templates are optional. Check the repo is public and the default branch builds.

### X9. Team operations (allowed after freeze)

| Item | Plan |
|---|---|
| Sleep | Each person gets a real 5–6 hour block before the final 12 hours. Suggested: half the team sleeps about 01:00–07:00 Nov 29 while the other half records and reviews; swap. Bugs introduced when tired after Nov 29 08:00 are a listed risk (`01` §5) |
| Roles | One **release captain** (owns tags, README, submission, the only person who merges after freeze), one **video owner**, one **verifier** who runs the judge simulations in `11` §4 |
| Merge rule | After 18:00 Nov 28, merge only with the captain's approval and a green CI |
| Backups | Repository zip copied to two machines at 18:00 Nov 28 and 12:00 Nov 29; video stored locally plus two upload locations; submission text saved in a file |
| Communication | One channel, one status doc (`STATUS.md`), hourly one-line updates during the last 12 hours |

### X10. Failure drills (allowed after freeze; 30 minutes total, Nov 29 morning)

| Failure | Drill | Expected behaviour |
|---|---|---|
| Wi-Fi off | Run the full demo with the network disabled | Everything works offline |
| Flagsmith API down | Unset the server key and point the URL at nothing | Exit 4 with a clear message; offline snapshot still works |
| LLM down | Unset `ANTHROPIC_API_KEY` | Deterministic path works; agent features say what is unavailable |
| Hook does not fire | Run `make demo-interlock` | Judge still sees the three decisions |
| Solver wheel missing | Fresh machine, install steps only | README steps install `z3-solver`; the failure message names the fix |
| Python version differs | Run on the oldest and newest supported Python | Both pass or the README names the supported range |
| Video host fails | Open the second upload | Link works logged out |
| Submission form fails | Keep the text and links in a file | Resubmit within minutes; screenshot every step |

### X11. Rule 7 rehearsal (allowed after freeze)

Each team member answers the 14 questions in `07` §7 aloud, without notes, for the module they own, and explains one function of it line by line. Record the weak answers and fix the module card in `docs/modules.md`. Rule 7 says you must be able to explain your code; judges can ask.

## 3. Things I considered and do not recommend now

A web dashboard, multi-environment support, signed attestations, auto-apply, more agents, statistical power for experiments, a new encoder feature after the freeze. Each costs more than it can return in the time left, or contradicts the organizers' stance.

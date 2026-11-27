# Flagproof Upgrades — Start Here

You already have the spec (15 files) and the plan (9 phase files). This pack does not replace them. It adds **upgrades chosen to raise the chance of winning Track 02**, a demo and judging playbook, a schedule that fits your gates, and a list of spec corrections.

**No win is guaranteed.** Judging is subjective and I cannot see the other entries. What this pack does is close the gaps I found when I re-read the rules, the rubric and the public entries. I also do not know your team size or whether G1, G2 and G3 passed, so the plan is written to work either way.

## 1. Three changes that matter most

1. **Enforce, don't advise: the Interlock** (`02`). A Claude Code `PreToolUse` hook on the **official Flagsmith MCP**. Unsafe writes are denied with a witness the agent can read; safe ones are shown to a human with a proof receipt. It never allows by itself. This is the visible "agent plus human approval" moment the Track 02 judges look for.
2. **Make Experimentation a headline: experiment pre-flight and ramp proof** (`03`). The hackathon is about experiments, and the first design barely touched them. Pre-flight proves an experiment's arms obey your invariants and shows which cohorts overrides silently pin. One query proves a whole percentage ramp.
3. **Make proofs visible: Atlas, why-not, receipts, tiers** (`04`, `05`, `02`). Demo numbers from real Z3 runs: 16 reachable states of 32; the bad one needs **4 segments to overlap**, so per-segment tests cannot find it; the fix removes exactly that one state.

Two strategy changes:

- **Dropped** the "autonomy lane" (auto-applying safe changes). The organizers say an agent changing production flags without a human saying yes is what nobody will deploy. Instead, **risk tiers decide how much attention an approval needs; a human always approves**.
- **One track, one project** (rules page). The Agent Skill is a deliverable inside the Track 02 repo, not a second prize shot.

## 2. What to do, by situation

| Your situation | Do this |
|---|---|
| **G2 or G3 is red** | Do not add upgrades. Follow your existing fallback. Do only the zero-dependency items in `08` section 2 and copy the storyboard ideas into the README |
| **G3 green, solo** | `08` section 3.1 "1 person": receipt and tier, Interlock on a mock MCP, pre-flight E1+E2. About 11 h |
| **G3 green, 2 people** | Build order rows 1–6 of `08` (about 18.5 h) |
| **G3 green, 3–4 people** | Rows 1–10, one owner per upgrade, each owner able to explain their module (Rule 7) |
| **Anything is unclear** | Read `01` section 5 (pre-mortem) and apply cut order v2 in `08` section 5 |

Hard limits: upgrade budget **20 focused hours**; **upgrade freeze Nov 28 18:00**; G4 and the 17:00 Nov 29 submit time are unchanged.

## 3. First 90 minutes (no gate needed)

1. Dump the official Flagsmith MCP tool list and auth steps (settles whether the Interlock can map real tools).
2. Rehearse a hook on a **mock MCP**: does deny reach the model, how does ask look, does a crash let the call through (it does by default), what happens under `bypassPermissions`.
3. Draft `.claude/skills/flagproof/SKILL.md` and `JUDGES.md`.
4. Post the four organizer questions (`07` section 8).
5. Run `prototype/` and read it. It is working Z3 and cvc5 code for Atlas, ramp, why-not, collision, recheck, pre-flight.

## 4. File index

| File | What it holds |
|---|---|
| `00-start-here.md` | This file |
| `01-winning-strategy.md` | Verified rules, judge walk-throughs, rival positioning, pre-mortem, scoring matrix, what not to do |
| `02-interlock-receipts-tiers.md` | U1 + U2: hook protocol (verified), decision table, adapter, receipts, risk tiers, security S-09..S-11 |
| `03-experiment-preflight-and-ramp.md` | U3 + U4: experiment pre-flight (cases A/B/C), ramp pre-proof |
| `04-ask-and-why-not.md` | U5: typed query tool; why-not counterfactuals; demo answers |
| `05-atlas-collide-diff.md` | U6–U8: Atlas, collision check, behavioural diff, culprit, bisect |
| `06-simplify-bundle-skill-bench.md` | U9–U12: Simplify, proof bundle with cvc5 recheck, SARIF, Agent Skill, 16-proposal bench |
| `07-demo-and-judging-playbook.md` | Storyboard v2 (2:55 and 90 s), README and `JUDGES.md` text, submission draft, judge Q&A, organizer questions |
| `08-schedule-and-integration.md` | Build order, timeline, gates, cut order v2, encoder API requirements, spec corrections |
| `09-verified-facts-and-open-questions.md` | What I verified, what is still unverified, claims not to make, Day 0 items 9–12 |
| `10-moonshots.md` | Optional ideas with timeboxes and rules |
| `prototype/` | Runnable Z3 and cvc5 prototypes on your demo config (`pip install z3-solver cvc5`) |

## 5. Things I could not verify

The official Flagsmith MCP write-tool schemas; how experiments treat users served by overrides; what the API returns when writing a flag locked by an experiment; hook behaviour under `bypassPermissions`. All are listed with a test and a fallback in `09`. Until they are checked, the claims in `09` section 4 must be worded as given.

## 6. Next step from me

If you want, I can apply the spec corrections in `08` section 8 to your 15 spec files and 9 phase files and re-zip them, so the docs you build from stay consistent with the upgrades.

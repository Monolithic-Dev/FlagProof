# Flagproof Upgrades — Winning Strategy

Read `00-start-here.md` first. This file explains *why* these upgrades, using the judges' view, the rivals' view and a pre-mortem. No prize is guaranteed: scoring is subjective and other entries are unknown to us. Everything here raises the odds; none of it replaces a working core and a good video.

## 1. Facts we can rely on (checked on Nov 26–27)

| Fact | Source | Consequence |
|---|---|---|
| Four criteria, no weights published: **Use of Flagsmith, Impact, Creativity, Demo video** | hackathon page | Every upgrade must move at least one of these four, visibly |
| Track 02 judges look for: saves real time, a human approves changes, clear output | hackathon page (Track 02 list) | Tiered approvals and receipts are on-rubric; auto-apply is off-rubric |
| **One track per team, one project per team** (Rule 5, Rule 1) | rules page | The Track 04 Agent Skill is not a second prize shot. It is an extra deliverable inside the Track 02 repo |
| Video: "a short demo video of the working project"; **no length limit stated** (Rule 8) | rules page | Plan a 3:00 master plus a 60–90 s cutdown. "Short" is the signal |
| README must have setup steps **and how you used Flagsmith** (Rule 8) | rules page | The "Flagsmith features used" table is graded evidence. Upgrades add rows to it |
| AI tools allowed; **you must understand and be able to explain the code** (Rule 7) | rules page | Every module needs a 5-line "why and how" in the docs. Prepare for live questions |
| Team of up to 4; deadline 20:00 IST Nov 29, **late submissions not accepted** (Rule 3) | rules page | Submit at 17:00 as already planned |
| Flagsmith must be a **core part** of the project (Rule 5) | rules page | Verifying Flagsmith's own targeting rules qualifies. Using its MCP and Experiments makes it undeniable |
| Organizers' stance: "an agent that changes production flags without a human saying yes is the thing nobody will deploy" | organizers' blog (earlier research) | Dropped the "autonomy lane" idea. Humans always approve; tiers only change *how much attention* approval needs |
| Public rival entries seen so far are experiment-lifecycle agents with approvals; none verifies rule semantics | earlier research (public entries only; private or later entries unknown) | Our verifier is a different category. The gap we had: we under-used Experimentation and the official MCP |
| Organizers' idea list: query tool over flag/segment config, flag janitor, rollout assistant, config diff, experiment watchers | earlier research | We can honestly claim five of their listed ideas, each with proof instead of guesswork |

## 2. The core thesis, restated for judges

> Everyone else makes the agent better at **asking**. Flagproof makes the agent unable to be **wrong silently**.
> The LLM proposes, the solver disposes, the human signs.

The upgrades do three things to that thesis:

1. **Enforce it** (Interlock): from "the agent was told to call verify" to "the agent cannot write unless verified". Hooks run on the official Flagsmith MCP tools, so the claim applies to any agent in the session, including other teams' agents.
2. **Extend it to Experimentation** (Pre-flight, ramp proof): the hackathon's theme. We prove an experiment is clean *before* it runs, which is where silent event loss and contaminated arms start.
3. **Make it visible** (Atlas, why-not, receipts, tiers): proofs become pictures and sentences a non-expert reads in two seconds.

## 3. Judge walk-throughs (what each person does in their first five minutes)

| Judge | What they do | What wins them | What loses them | Our answer |
|---|---|---|---|---|
| **Flagsmith engineer / DevRel** | Skims README "How you used Flagsmith", opens repo, checks semantics | Deep use: engine as oracle, overrides/priority/multivariate/percentage split, webhooks, **their MCP**, **Experiments** | Wrong semantics; Flagsmith used only as a data source | Parity gate against `engine-test-data`; Interlock on the official MCP; Pre-flight for experiments; explicit "Flagsmith features used" table |
| **AI/agent judge** | Looks for a real agent loop and a human gate | An agent that gets blocked, self-corrects, then waits for a human | Agent that is a thin chat wrapper; auto-applying changes | Scene 3: Claude Code is denied with a witness, revises, human approves a receipt |
| **Product / ops judge (Impact)** | Asks "would a team deploy this on Monday?" | Works with no traffic, runs in CI, gives a decision not a dashboard | Needs a platform migration; abstract | GitHub Action, SARIF into Code Scanning, receipts, offline mode |
| **Skeptical engineer** | Tries to break the claim "proved" | Replay through the real engine, coverage line, honest limits, second-solver recheck | Overclaiming; false positives | Witness replay, "14 of 14 rules", UNKNOWN is a first-class verdict, cvc5 recheck, limits section |
| **Video-first judge** | Watches only the video, maybe at 1.25x | Hook in 15 s, one rare user, one visible block, one human approval | Slow intro, formulas, terminal walls | Storyboard v2 in `07-demo-and-judging-playbook.md` |

## 4. Rival landscape and positioning

Likely entries (inferred from the organizers' idea list and public entries): experiment-lifecycle agents (create, monitor, conclude), flag janitors by staleness, rollout assistants with approval, CLI or MCP wrappers, dashboards.

| Their strength | Our reply |
|---|---|
| Polished lifecycle UX | We do not compete on lifecycle. We provide the **safety layer any lifecycle agent sits behind** |
| Real Flagsmith experiments created end to end | Pre-flight checks the experiment before creation and Interlock intercepts `create_experiment` |
| Janitor by usage/staleness | Simplify removes only changes **proved** to be no-ops, and says so |
| Approvals | Approvals with **receipts and tiers**, and the receipt is re-checked at apply time |

Positioning rules (unchanged from the spec): do not name or criticise other entries in README or video. Say "approval gateways and sample previews solve a different half; Flagproof verifies rule state".

## 5. Pre-mortem: how we lose, by scenario

| # | Scenario | Early warning | Mitigation (already planned or added here) |
|---|---|---|---|
| 1 | Core not ready at G2 or G3 | G2 missed at 22:00 Nov 26; G3 red Nov 27 night | **No upgrade starts on a red gate** except zero-dependency items (`00-start-here.md` section 3). Follow the existing G1/G2 fallbacks |
| 2 | Demo flakes on stage or on camera | Any network call in the video path | Offline demo snapshot, `FLAGPROOF_DOCUMENT`, recorded LLM responses (`FLAGPROOF_LLM_REPLAY`), Interlock demo against a mock MCP as well as the real one |
| 3 | Video weak or too long | No cutdown exists by Nov 28 24:00 | Storyboard v2 with a 15 s hook and a 90 s cutdown; backup take Nov 28 |
| 4 | "Too academic" | Judges say "interesting math" | Lead with the rare user, never show formulas, use the Atlas picture and plain sentences |
| 5 | Judges cannot run it | Clean-clone test fails | `make demo` needs no keys; hosted sample report; `JUDGES.md` 30-second path |
| 6 | Overclaiming | Anyone says "100% safe" | Coverage line everywhere, UNKNOWN verdict, limits section, "proved within the modelled operators" wording |
| 7 | Engine mismatch found by a judge | Parity gate fails on a case | G1 parity list printed, disclosed in README, fallback engine for the demo fragment |
| 8 | Feature creep eats the core | Core PRs idle while upgrades merge | Upgrade budget cap (section 7), upgrade freeze Nov 28 18:00, cut order v2 |
| 9 | Cannot explain own code (Rule 7) | Team members unable to explain a module | One "why and how" box per module, Q&A in the playbook, every team member owns one upgrade |
| 10 | Official Flagsmith MCP schemas differ from assumptions | Day 1 `tools/list` dump disagrees with adapter | Adapter fails closed to `ask`, mock MCP for the demo, adapter limited to 5 write tools |
| 11 | Hook semantics differ by Claude Code version | Hook does not fire in rehearsal | Version pinned in README, 10-minute rehearsal on Nov 27, `.claude/settings.json` committed |
| 12 | Experiment semantics differ from assumption | Day 0 item 5 not done | Pre-flight output phrased as "who can ever be served each arm"; claims about enrollment only after item 5 |
| 13 | Beaten on polish by a rival UI | Report looks plain next to others | Atlas page and receipts are the polish budget. No SPA |
| 14 | Fatigue past hour 60 | Bugs introduced after Nov 29 08:00 | Freeze at G4 12:00, bug fixes only, buffer 17:00–20:00 |
| 15 | Submission mishap | Form not tried before 16:00 | Dry-run the form, verify links logged-out, submit at 17:00 |

## 6. Upgrade scoring (my judgement, 0–3 per criterion)

U = Use of Flagsmith, I = Impact, C = Creativity, V = Demo video. Cost is focused engineering hours assuming the core primitives exist (FR-04 `reachable_states`, FR-09 `diff`, FR-10 fix proving).

| ID | Upgrade | U | I | C | V | Σ | Cost (h) | Risk | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| U1 | **Interlock**: PreToolUse hook on the official Flagsmith MCP | 3 | 3 | 3 | 3 | 12 | 5 | Medium (MCP schemas unverified) | **Build** |
| U2 | **Receipt + risk tier** on every diff | 1 | 3 | 2 | 2 | 8 | 3 | Low | **Build** |
| U3 | **Experiment pre-flight** (absorbs FR-22) | 3 | 3 | 3 | 3 | 12 | 4 | Medium (experiment semantics) | **Build** |
| U4 | **Ramp pre-proof** (symbolic split) | 2 | 2 | 2 | 2 | 8 | 1.5 | Low | **Build** |
| U5 | **Ask + why-not** query tool | 2 | 3 | 3 | 2 | 10 | 4–5 | Low | **Build** (organizer-listed idea) |
| U6 | **Atlas** (reachable-state map, overlap depth) | 1 | 2 | 3 | 3 | 9 | 3 | Low | **Build** (best visual) |
| U7 | **Collision check** (joint violation, order dependence) | 2 | 3 | 3 | 2 | 10 | 2 | Low | **Build** (multi-agent beat) |
| U8 | **Behavioural diff + culprit + bisect** | 2 | 2 | 2 | 2 | 8 | 3 | Low | Build if time |
| U9 | **Simplify** (provable removals) | 1 | 1 | 1 | 1 | 4 | 1.5 | Low | Optional |
| U10 | **Proof bundle**: SMT2, cvc5 recheck, SARIF, badge | 1 | 2 | 2 | 1 | 6 | 3 | Low (cvc5 API verified) | Build if time |
| U11 | **Agent Skill** (`SKILL.md`) | 2 | 1 | 1 | 0 | 4 | 1.5 | Low | Cheap, do early |
| U12 | **Bench-lite** (16-proposal corpus) | 1 | 2 | 2 | 1 | 6 | 2 | Low | Build (doubles as golden tests) |

Selection rule: build if Σ ≥ 8 and cost ≤ 5 h and no unverified external dependency sits on the critical path. U11 and U12 qualify as side work because they cost little and strengthen the trust story.

## 7. Upgrade budget and what we deliberately do not do

Budget: at most **20 focused hours** of upgrades in total, before **Nov 28 18:00**. Anything not done by then is cut, not rushed.

Not recommended, with reasons:

| Idea | Why not |
|---|---|
| Auto-apply "autonomy lane" for safe changes | Contradicts the organizers' stated stance and the Track 02 rubric ("a human approves changes") |
| Web dashboard SPA | Large cost; the HTML report, Atlas page and PR comment carry the same information |
| Multi-environment or multi-project support | Scope; the demo is one environment |
| More LLM agents | We have three. More agents dilute "the solver disposes" |
| Statistical power or result prediction for experiments | That is the warehouse side and not our claim |
| Re-implementing the Flagsmith engine | The real engine is the oracle; that is the credibility |
| Signing or blockchain-style attestations | Hash-bound receipts are enough for v1. Say so honestly |

## 8. Honest odds

Before upgrades, the idea was differentiated but under-used Flagsmith's newest surfaces. After upgrades it uses the MCP, Experiments, the engine, webhooks and the Management API, and it ships a visible agent-safety moment. That should improve scores on Use of Flagsmith, Creativity and the video. It cannot fix a broken core, a long video, or an unrunnable repo. The largest variance in the outcome is still execution and the video.

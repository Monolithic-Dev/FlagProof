# Demo and Judging Playbook (storyboard v2)

Replaces the scene list in `ux-flows.md` / `demo/record.md` where they differ. The existing scenes 1–5 stay; upgrades add visible beats. The rules page says only "a short demo video of the working project" (no length limit), so plan a **2:55 master** and a **90-second cutdown**, and keep the first 15 seconds able to stand alone.

## 1. Principles (unchanged, restated)

1. Lead with the rare user and a visible block. Never show formulas.
2. One idea per beat. Each beat has one sentence of narration that a judge can repeat.
3. Everything on screen runs offline from the frozen demo files; no beat depends on a network call or a live LLM.
4. Say what is proved and what is not. The coverage line is on screen whenever a verdict is.
5. Never name or criticise other entries.

## 2. Master cut (2:55)

| Time | Beat | On screen | Narration (one or two sentences) | Source |
|---|---|---|---|---|
| 0:00–0:14 | **Hook: the Interlock denies an agent** | Claude Code. Prompt: "Roll the new pricing out to 50% of pro users." The agent calls the Flagsmith MCP. Status "Flagproof is proving this change…". Deny text with the witness | "An AI agent just tried to change a pricing flag. Flagproof blocked it, because one specific user would be charged wrongly." | 02 |
| 0:14–0:38 | **Verify, witness, replay** | `flagproof verify`: I-001 VIOLATED, witness card (EU, pro, signed up 2021, build 430), "confirmed by the Flagsmith engine". Then `sample_check`: 0 of 2,000 roster users | "Sampling two thousand users finds nothing. The solver finds the user, and the real Flagsmith engine confirms it. Don't sample your flags. Prove them." | existing scene 1 |
| 0:38–0:52 | **Atlas** | Atlas page: 16 reachable states, one red row, depth bar 4 | "Sixteen states are possible. One is wrong. You only reach it where four segments overlap, so no per-segment test finds it." | 05 |
| 0:52–1:14 | **Proved fix, rejected fix** | `flagproof fix`: C1 ACCEPTED with proof; C3 REJECTED by keep K-002 with its own witness. Atlas delta "removed 1 state, added 0" | "Fixes are proved too. One breaks something you promised to keep, so it is rejected, with a witness." | existing scene 2 + 05 |
| 1:14–1:20 | **Human sign-off** | PR with the receipt block; CODEOWNERS review; "Approve" | "A human signs. The agent cannot." | existing Flow B |
| 1:20–1:42 | **Interlock asks, ramp proved once** | Same agent request, now: Interlock shows `ask` with "PROVED · tier T2 · receipt". Human approves. `flagproof ramp`: "PROVED for every split 0–100" | "Now the same ramp is proved safe for every percentage in one query, and a person approves the receipt." | 02, 03 |
| 1:42–1:56 | **Collision** | Two proposals, each PROVED alone. `flagproof collide`: JOINT_VIOLATION, JP trial user | "Two safe changes can break a rule together. Git can't see that. Flagproof can." | 05 |
| 1:56–2:20 | **Experiment pre-flight** | `create_experiment` through the Interlock. Three runs: BLOCKED (arm `urgency` breaks I-003), CAUTION (free users pinned to `upgrade`), CLEAN | "Before an experiment starts, we prove its arms obey your rules and show who the overrides quietly exclude." | 03 |
| 2:20–2:34 | **Ask and why-not** | `flagproof ask "Why doesn't a US free user on build 399 get recs_v2?"` → three one-trait changes | "Ask a question, get a computed answer, with the smallest change that would flip it." | 04 |
| 2:34–2:46 | **Watcher culprit** | Dashboard edit; alert: "culprit: override `new_signups` moved from priority 3 to 1; I-002 violated; draft fix PR opened" | "When someone edits the dashboard, Flagproof says which edit broke which rule." | 05, existing Flow D |
| 2:46–2:55 | **Close** | Badge "3/3 proved · 14/14 rules · rechecked by a second solver"; tagline; repo URL | "The LLM proposes, the solver disposes, the human signs." | 06 |

### 2.1 Ninety-second cutdown

Hook (14 s) → Verify, witness, replay (18 s) → Proved fix, rejected fix, sign-off (20 s) → Interlock ask with receipt (14 s) → Experiment pre-flight, three states at double speed (14 s) → Close (8 s). Total about 88 s.

### 2.2 What to cut if the master runs long

Order of removal: Watcher culprit, Ask, Collision, Atlas (keep the still image in the README instead). Never remove: the Hook, verify with replay, the proved/rejected fix, the human sign-off, the close.

## 3. Recording rules

| Rule | Detail |
|---|---|
| Offline | `FLAGPROOF_DOCUMENT` for the Interlock and all commands, `FLAGPROOF_LLM_REPLAY` for any agent text, `NO_BROWSER=1`. The only live piece allowed is Claude Code itself; record a backup take with a scripted tool call if the model deviates |
| Determinism | Run each beat twice in a row before recording; outputs must be identical (`scripts/determinism_check.sh`) |
| Look | 1080p, 30 fps, terminal font 20 pt or larger, one window per beat, cursor highlight, captions on, no scrolling walls of text, verdict words in colour but also in words (accessibility) |
| Audio | Record narration separately, one take per beat, normalise volume; no music over narration |
| Pace | Under 150 words per minute. Pause one second after each verdict |
| Backups | Master and cutdown both exported; backup take recorded Nov 28 (existing plan); stored locally and uploaded unlisted |
| Verify | Open the final link logged out on a second device before submitting |

## 4. README changes

Keep the structure in `distribution.md` section 7 and make these edits.

1. **Hero**: a 20-second GIF of the Interlock denying the agent (beat 1), plus one still of the Atlas. Tagline unchanged.
2. **"How Flagproof uses Flagsmith"** (the rules require this; make it a table, near the top):

| Flagsmith surface | How Flagproof uses it |
|---|---|
| Environment document (server-side `ser.` key) | Source of truth for every proof |
| Flag engine (`flagsmith-flag-engine`) and `engine-test-data` | Oracle: every witness is replayed; parity gate G1 |
| Segments, ALL/ANY/NONE rules, operators | Encoded exactly; unsupported operators are listed and downgrade PROVED to UNKNOWN |
| Segment overrides and priority | First-match semantics, shadowed overrides, priority-edit proofs, collisions |
| Multivariate and percentage split | Bucket intervals; ramp pre-proof; experiment arm allocation |
| Identities and traits | Witness users, `explain`, why-not (identifiers hashed) |
| Management API | Apply with verify-after and rollback, only in CI with the write key |
| Webhooks | Watcher (HMAC verified) |
| **Official Flagsmith MCP** | The Interlock intercepts its write tools |
| **Experiments (beta)** | Pre-flight before creation; Interlock on `create_experiment` |
| Audit log (if available) | Optional author and time for the culprit line |

3. **Trust story**: add the sentence "Verdicts are rechecked by a second solver (cvc5); witnesses are replayed through the real engine. Solver agreement does not replace engine parity, which is why we run both."
4. **Limits** (explicit): modelled operators only; hook coverage (section 8 of `02-…`); experiment semantics assumption until confirmed; Atlas truncation; receipts unsigned.
5. **AI use**: AI coding assistants were used; the team can explain every module (list the five-line module cards in `docs/modules.md`).
6. Pin versions: Claude Code, Python, `z3-solver`, `cvc5`, `flagsmith-flag-engine`.

## 5. `JUDGES.md` (put it at the repo root; judges read it first)

```markdown
# For judges: 60 seconds

1. Run it (no keys needed):  `git clone <repo> && cd flagproof && make demo`
2. Try three commands:
   - `flagproof verify`                                  # a rare user breaks a rule; the engine confirms it
   - `flagproof atlas`                                   # the 16 reachable states; the bad one needs 4 overlapping segments
   - `flagproof ask "Can an EU free user ever get bulk_discount?"`   # answered by the solver
3. Agent safety: open this folder in Claude Code. `.claude/settings.json` installs the Interlock on the
   Flagsmith MCP. Ask the agent to ramp new_pricing; it is denied with a witness, then a human approves a receipt.

## Where Flagsmith is used
(see README table)

## What is proved, and what is trusted
Proved: invariants over the modelled operators, for every possible user. Trusted: the Flagsmith engine (oracle) and our encoder, checked by replay and parity.
Not covered: operators we list as unsupported; humans editing the dashboard (the watcher alerts instead).

## Where to look in the code
solver/ (encoding), checks/ (verify, diff, fix, preflight, atlas), interlock/ (hook), mcp/ (tools). Each module has a five-line "why and how" in docs/modules.md.
```

## 6. Submission text (draft; confirm the form fields on Nov 29)

**Tagline:** Don't sample your flags. Prove them.

**Description (about 125 words):**
Flagproof proves your Flagsmith targeting rules instead of sampling them. It encodes segments, overrides, priorities, percentage splits and multivariate allocation as logic and asks a solver whether any user can reach a state you forbid. When one can, it returns a witness user and replays them through the real Flagsmith engine to confirm. It then proves candidate fixes, rejects ones that break what you promised to keep, and waits for a human. For AI agents, a Claude Code hook sits in front of the official Flagsmith MCP: unsafe writes are denied with the witness; safe ones are shown to a person with a proof receipt. Before an experiment starts, Flagproof proves its arms obey your rules and shows which cohorts overrides pin. The LLM proposes, the solver disposes, the human signs.

**Track:** Track 02 (AI Agents and Feature Flags). One track, one project per team (Rules 1 and 5).

## 7. Likely judge questions (Rule 7: you must be able to explain your code)

| Question | Short answer |
|---|---|
| How do you know the solver model matches Flagsmith? | Every witness is replayed through `flagsmith-flag-engine`. A parity gate runs the engine's own test data through our encoder. Unconfirmed findings are labelled UNCONFIRMED and excluded |
| What about operators you do not support? | They become free variables, PROVED is downgraded to UNKNOWN, and the coverage line lists them |
| Why not just test more? | Tests sample. The demo violation needs four segments to overlap; a 2,000-user sample found none. The solver covers every user |
| How is percentage split handled? | As a bucket variable per hash key, with an identifier search that finds a real identifier whose hash lands in the interval. The engine confirms it |
| Is it sound? | Within the modelled operators. Two solvers agree on each query (Z3 and cvc5) and the engine replays witnesses; the encoder is property-tested against the engine |
| What does the LLM do? | Proposes: fix candidates, invariant drafts, question-to-query translation, wording. It cannot approve, cannot write, and the core runs with `--no-llm` |
| Why does the Interlock never allow? | It can only subtract authority. A person approves every write, which is also what the organizers say production teams require |
| Can an agent bypass the Interlock? | Other agent hosts and dashboard edits are outside it. Layers behind it: the advisory MCP tool, the apply-time re-proof, the watcher. Limits are in the README |
| False positives? | Every reported violation has a witness the real engine confirmed |
| Scale? | Per-query timeout, state-count caps, Atlas truncation banner, UNKNOWN rather than guessing. Report measured timings from `tests/perf` |
| How is this different from approval workflows or sample previews? | They govern the process or sample users. Flagproof verifies the rule state. They are complementary |
| Does it work on a real project? | `demo/seed_demo.py` builds the environment in a real Flagsmith project; the offline snapshot runs the same code |
| What did AI write? | Disclose AI coding assistance; the team explains the encoder, the witness replay and the Interlock decision table in person |
| What next? | Population weights for exposure, more operators, multiple environments, upstream parity reports |

## 8. Questions to put to the organizers (Discord or the help channel; do not block on answers)

1. Is Experimentation enabled for hackathon projects on the free plan, and is the experiments API reachable with a normal Management API key?
2. What does the Management API return when a flag is written while locked by a running experiment?
3. Are the official MCP server's write-tool input schemas documented anywhere beyond the tool names?
4. Are users served through a segment override counted as enrolled in a running experiment?

Draft message: "Hi, we are building a verifier for targeting rules (Track 02). Four quick questions about experiments and the official MCP: [list]. Happy to share what we find." Keep it short.

## 9. Recording-day checklist

- [ ] `make gate-freeze` green; tag `v0.1.0` (Nov 29 12:00)
- [ ] Interlock rehearsed twice in Claude Code against the mock MCP and (if schemas allow) the real one
- [ ] All beats recorded from frozen files; determinism check identical
- [ ] Master (2:55) and cutdown (90 s) exported; captions attached
- [ ] Backup take exists from Nov 28
- [ ] README table, limits, AI-use section, pinned versions done
- [ ] Links open logged out on a second device
- [ ] Submission form dry-run before 16:00; submit at 17:00; screenshot the confirmation

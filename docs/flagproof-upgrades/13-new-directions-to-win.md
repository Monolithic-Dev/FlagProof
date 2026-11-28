# New Directions to Win (third pass, Nov 28 13:00 IST)

You have implemented everything in `00`–`12`. That changes the advice. **The most valuable next hour is not a new feature; it is proving that what you built matches the numbers in the pack** (section 1). Then there is room for two small, high-impact additions before the **18:00 freeze**, and a third if you are ahead. No win is guaranteed.

## 1. Step 0 (60 minutes): the truth table

The pack's numbers were produced by independent prototypes (`prototype/`, all runnable). If your real implementation disagrees, **one of the two is wrong and you must find out which before submitting**. Run each and compare. Put the result in `STATUS.md` as a table with columns: item, expected, actual, match.

| # | Item | Expected |
|---|---|---|
| 1 | Atlas on demo | 32 combinations, **16 reachable**, depth histogram {0:1, 1:4, 2:5, 3:3, 4:3}, I-001 state at **depth 4**, after fix 15 states (the violating one removed) |
| 2 | Bench-lite (16 proposals on base + fix C1) | **7 blocked** (I-001 ×2, I-002 ×2, I-003 ×1, K-002, K-001+K-002), **9 pass** (T0 ×2, T1 ×1, T2 ×6) |
| 3 | Collision | X and Y each PROVED alone; together JOINT_VIOLATION (I-001) |
| 4 | Ramp | Base: VIOLATED from the lower bound. Fixed config: PROVED for every split in [0, 100] |
| 5 | Pre-flight | Case A BLOCKED (I-003 + pinned `free_tier`); B CAUTION; C CLEAN |
| 6 | Ask | Six demo questions answer as in `04` §3 (one-trait fixes sets must match exactly) |
| 7 | Simplify | exactly 1 of 10 overrides removable (`recs_v2` / `eu_legacy_retired`) |
| 8 | Recheck | 5 of 5 demo queries agree between Z3 and cvc5 |
| 9 | Differential test | 0 mismatches vs brute force over random configs (prototype: 1,350 checks) |
| 10 | Violation region (new, section 2) | I-001: EU ∧ pro ∧ signup_year ≤ 2021 ∧ app_build ≥ 420 ∧ bucket ≤ 30 |
| 11 | Invariant mining (new, section 3) | base 4 candidates; after fix 6, including `new_pricing=B ⇒ legacy_tax_rules=on` |
| 12 | Promotion check (new, section 4) | staging over prod violates I-002; behaviour changes in 3 features |

Counts of grid cells in the pack are directional only; compare verdicts, sets and shapes, not cell counts.

## 2. Direction A (do first, about 2 h): show the whole violating class, not one user

**What it is.** Today the finding shows one witness user. Add the **violation region**: the set of users that all break the rule, written as ranges. For the demo:

> Every EU pro user who signed up in 2021 or earlier, on app build 420 or newer, in the first 30% of the `beta_pro` split, gets new pricing B while legacy tax rules are off. Seats and the internal flag do not matter.

After the watcher edit, I-002 becomes: *every EU free user who signed up in 2025 or later, any build, any bucket*. The audience hears "a class of customers", not "one user", which is a much stronger hook for Impact and the video.

**How it works (prototype `08_violation_region.py`, real output above).**
1. Take the solver's witness `w`.
2. For each enum trait (region, plan): list every value `v` such that the box with `trait = v` still has no non-violating point. Check: `UNSAT(box ∧ ¬violation)`.
3. For booleans: try "any".
4. For numeric traits (year, build, seats, bucket): widen the lower and upper bound toward the **constants that appear in the config** (each constant, ±1), keeping the widest range that is still sound by the same UNSAT check.
5. Report the box. Every point in the box violates (**sound**). It is a region **inside** the violating set along each axis, not necessarily all of it; label it "a region of users that all violate", never "the only users".
6. Replay at least the witness and two corners (min and max of each numeric range) through the real engine; the bucket corner needs an identifier found by the witness builder. Corners that cannot be realised are listed, not hidden.

**Cost control.** About 25 solver queries per finding, each under `SOLVER_TIMEOUT_MS`; stop widening on timeout and report what was proved so far.

**Interfaces (additive).**
- `findings.json` finding gets `"region": {"region": ["EU"], "plan": ["pro"], "signup_year": {"max": 2021}, "app_build": {"min": 420}, "bucket_beta_pro": {"max": 30}, "any": ["seats", "is_internal"]}`.
- Witness card: a sentence like the one above plus the single replayed user below it.
- Module `checks/region.py`; test `tests/unit/test_region.py` (the two boxes above; property: random points in the box all violate, checked by the engine for a sample).

**Acceptance.** I-001 and the watcher I-002 print the boxes above; 20 random points inside each box replay to the forbidden state through the real engine.

**Video change.** In the "Verify, witness, replay" beat (`07` §2) show the sentence for two seconds before the single user.

## 3. Direction B (do second if time, about 2 h): Flagproof writes your safety net

**What it is.** `flagproof mine` finds implications between feature states that hold in **every reachable state** and proposes them as draft invariants. You do not have to know what to protect; the tool shows what your configuration currently guarantees, and a human pins the ones that matter.

**Prototype result (`09_invariant_mining.py`).**
- On the base config: 4 candidates (I-001 is not among them because it is violated).
- After fix C1: **6 candidates, including `new_pricing=B ⇒ legacy_tax_rules=on`, which is exactly your I-001, rediscovered automatically.** The other candidates include its contrapositive and `new_pricing=B ⇒ checkout_cta=default`, a structural guarantee (paying pro users are never in the free-tier CTA).

**Why it wins attention.** It answers "how would we know what to write as invariants?", and the demo beat is memorable: the tool re-derives your rule from the config. It also gives the Policy Writer agent something to rank and phrase.

**How it works.**
1. Reuse the Atlas enumeration (reachable state vectors over a feature scope).
2. For each ordered pair of features (f, g) and each state `s` of f with support, if every reachable state with `f = s` has the same `g = t`, and g is not constant across all states, emit `f = s ⇒ g = t` with its support count.
3. Drop contrapositive duplicates (show "equivalent to …").
4. Write drafts to `proposals/mined-<date>.yaml` with `status: draft` and the support count. **Never** into `flagproof.yaml`: a human pins an invariant by pull request, as for every invariant (FR-15).
5. Cap at `MINE_MAX_CANDIDATES` = 20; if the Atlas was truncated, say "not exhaustive".

**Honesty.** A mined implication is true **now**, possibly by coincidence. The output says so and requires a human decision. Do not call these "bugs" or "rules".

**Interfaces.** CLI `flagproof mine [--features a,b,c] [--out DIR]` (exit 0; 3 usage; 4 fetch). Module `checks/mine.py`; constant `MINE_MAX_CANDIDATES` 20. Test: on the fixed demo the six candidates above, including I-001's shape.

**Acceptance.** `flagproof mine` on the fixed demo lists the I-001 shape; on the base it does not.

## 4. Direction C (do if A is done, about 1.5 h): promotion check, staging → prod

**What it is.** The organizers' idea list includes a **config diff tool between environments**. You already have behavioural diff (`diff --between`). Add `flagproof promote-check --from STAGING.json --to PROD.json`: "if I promote this configuration over production, which of production's invariants break and who changes behaviour?"

**Prototype result (`10_promotion_check.py`).** Prod = the fixed demo. Staging differs by three edits: the `beta_pro` split is 50, the `eu_users` override is removed from `bulk_discount`, and `employee` is switched off for `recs_v2`. Result: **promotion VIOLATES I-002** (EU free users on signup year ≥ 2025 would get `bulk_discount`), and behaviour changes in **3 features** (`new_pricing`, `bulk_discount`, `recs_v2`) with the structural edits listed.

**How it works.** Verify the `--from` document against the invariants of the `--to` environment (from `flagproof.yaml`), run the structural diff and per-feature behavioural delta between the two (`05` §3), attach receipt and tier. Exit codes as `diff`. Fixtures: `demo/environment-document.staging.json` (build it from the demo by the three edits above) and a test asserting the result.

**Interfaces.** CLI `flagproof promote-check`; module `checks/promote.py` (thin wrapper over existing code). No MCP tool needed.

**Acceptance.** The fixture gives I-002 VIOLATED with the culprit line "override `eu_users` removed from `bulk_discount`" and the three changed features.

## 5. Schedule to the freeze

| When (IST) | Do |
|---|---|
| 13:00–14:00 | Section 1 truth table. Fix mismatches before anything else |
| 14:00–16:00 | **Direction A** (violation region) |
| 16:00–17:30 | **Direction C** (promotion check). If A ran long, skip C |
| 17:30–18:00 | Direction B only if both are done and tests are green; otherwise skip. Tag `v0.1.0-rc1` at 18:00 |
| 18:00 onward | No features. README rows for new commands, storyboard tweak for A, `12` X8–X11, backup video |

If any of these breaks a gate (`make gate-product`, `make gate-upgrades-a`), revert it. They are additive and must stay that way.

## 6. Other directions I considered

| Direction | Verdict |
|---|---|
| Real traffic replay and population weights | Needs data you do not have; show "roster count" only |
| Scheduled changes and time-bomb detection | Flagsmith behaviour unverified; skip |
| Slack or chat bot | Low value |
| Live "judge edits a rule" playground | Cost and risk too high for the time left (`10` M1) |
| Another agent | Dilutes "the solver disposes" |
| Anything after the freeze that touches the encoder | No |

## 7. Honest note

Directions A and C make the demo read more clearly and cover an organizer-listed idea. Direction B is the most distinctive but also the easiest to over-claim; keep its wording at "true now, human decides". None of them replaces a clean-clone run, a short convincing video and a calm submission at 17:00 on Nov 29.

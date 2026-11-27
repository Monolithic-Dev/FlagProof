# Upgrade U3 + U4 — Experiment Pre-flight and Ramp Pre-proof

Requirement IDs: **FR-29** (experiment pre-flight; absorbs and replaces **FR-22**), **FR-30** (ramp pre-proof). Priority S. Cost about 5.5 h (pre-flight 4 h, ramp 1.5 h). Depends on FR-04 reachable states, FR-05 `check_invariant`, multivariate encoding from `solver-encoding.md`.

## 1. Why this matters for this hackathon

The hackathon is about **Experimentation**. The first version of Flagproof only touched experiments through FR-22, which was first in the cut order. Upgrade U3 makes it a headline feature: before an experiment starts, prove that it is clean. Public rival entries seen so far manage the experiment lifecycle (create, watch, conclude) with approvals. Nobody we found checks whether the **targeting rules around the flag silently corrupt the experiment**. That is a real source of bad experiments: overrides that pin a cohort to one variant, arms that violate a company rule, arms nobody can reach.

## 2. Pre-flight: what it proves

Input `experiment.yaml` (also the shape the Interlock derives from a `create_experiment` call):

```yaml
experiment: checkout-cta-q4
feature: checkout_cta
arms: {default: 34, upgrade: 33, urgency: 33}     # percent allocation, must sum to 100
audience: {all: true}                              # or {segment: <name>} or {where: [<trait conditions>]}
```

| Check | Question answered | How (solver) | Output |
|---|---|---|---|
| **E1 arm-invariant** | Does any arm put any user in a forbidden state? | Replace the feature's environment-default allocation by the arms; for each invariant ask SAT(user in audience ∧ violation) | per invariant PROVED or VIOLATED with witness |
| **E2 override pinning** | Which audience users are decided by a segment override before the allocation applies, so they can never be randomised? | For each override on the feature: SAT(user in audience ∧ override segment matches) | list of pinned cohorts: segment, priority, state served, example user |
| **E3 arm reachability** | Is every arm reachable by someone who is not pinned? | SAT(user in audience ∧ no override matches ∧ bucket in arm interval) | per arm `reachable` or `UNREACHABLE` |
| **E4 coverage** | Were all rules understood? | Existing coverage bookkeeping | "14 of 14 rules" or unsupported list → UNKNOWN |
| **E5 lifecycle conflicts** (API only, optional) | Is there another running experiment on this flag? Is the flag locked? | Flagsmith API read | note only; skipped with a coverage note if the API is unavailable |

Verdict `PreflightVerdict`:

| Verdict | Rule | Interlock decision for `create_experiment` |
|---|---|---|
| **BLOCKED** | E1 VIOLATED for any invariant, or an arm is UNREACHABLE | deny, with witness |
| **CAUTION** | no E1 violation, but pinned cohorts exist in the audience | ask, with the cohort note and the suggested audience exclusion |
| **CLEAN** | E1 PROVED, all arms reachable, no pinned cohort | ask, with receipt (a human still approves) |
| **UNKNOWN** | timeout or unsupported rule | ask, labelled "not proved" |

### 2.1 Demo results (Z3 prototype on the frozen demo config; `prototype/06_experiment_preflight.py`)

| Case | Arms / audience | Result |
|---|---|---|
| A | default 34 / upgrade 33 / urgency 33, all users | **BLOCKED**: arm `urgency` violates **I-003** (never serve `urgency`). Also pinned: `free_tier` (plan free or trial) is decided by the priority-1 override and always gets `upgrade` |
| B | default 50 / upgrade 50, all users | **CAUTION**: I-003 PROVED, but free and trial users are pinned to `upgrade` and will never see `default`. The experiment does not measure them |
| C | default 50 / upgrade 50, audience "not `free_tier`" | **CLEAN**: I-003 PROVED, both arms reachable, no pinned cohort |

This is a natural three-step story for the video: blocked, then caution, then clean, in about 25 seconds.

### 2.2 Output (`flagproof preflight --experiment experiment.yaml --format json`)

```json
{
  "schema": "flagproof.preflight/1",
  "experiment": "checkout-cta-q4",
  "feature": "checkout_cta",
  "verdict": "BLOCKED",
  "arms": [
    {"variant": "default", "percent": 34, "reachable": true,  "invariants": "PROVED"},
    {"variant": "upgrade", "percent": 33, "reachable": true,  "invariants": "PROVED"},
    {"variant": "urgency", "percent": 33, "reachable": true,
     "invariants": "VIOLATED", "violated": ["I-003"], "witness": {"region": "US", "plan": "pro"}}
  ],
  "pinned": [{"segment": "free_tier", "priority": 1, "serves": "upgrade", "example": {"plan": "free"}}],
  "suggestions": [
    {"kind": "remove_arm", "variant": "urgency", "because": "I-003"},
    {"kind": "exclude_audience", "segment": "free_tier", "because": "pinned by override at priority 1"}
  ],
  "coverage": {"rules_total": 14, "rules_supported": 14, "unsupported": []},
  "assumptions": ["Users decided by a segment override are not allocated by arm weight (confirm: Day 0 item 5)"]
}
```

`flagproof preflight` exit codes: 0 CLEAN, 1 BLOCKED, 2 CAUTION or UNKNOWN, 3 usage, 4 fetch. The text output follows the style of `verify` (one line per check, coverage line last).

### 2.3 Modelling rules

1. The allocation applies **only on the environment-default path**. Users matched by any segment override (or identity override) are pinned to that override's state. This is how `serve` is already encoded; the pre-flight only swaps the default branch for the arms.
2. Arm intervals come from cumulative percentages over the multivariate bucket Real for the feature (the same bucket model the encoder uses for percentage split).
3. Suggestions are generated only for the two cases above (remove an arm that violates an invariant; exclude a pinned cohort). No LLM is needed. An LLM may only reword the sentence, marked "AI-written", as elsewhere.
4. The pre-flight never edits the experiment. Creating it is a Flagsmith write and goes through the Interlock and a human.

### 2.4 What I have **not** verified about Flagsmith Experimentation

From earlier research (Flagsmith docs, feature in beta; not re-verified in this session): a flag is locked while its experiment runs; one active experiment per flag; identities outside the rollout are not enrolled; events can be lost silently for several causes; a data warehouse is required for results.

| Open item | Why it matters | Where it is resolved |
|---|---|---|
| Does a user served through a segment override count as enrolled in the experiment? | Decides whether "pinned" means excluded, contaminated, or fine | Day 0 item 5 (hand-run one experiment on a toy flag) |
| What does the Management API do when you write a locked flag? | `flagproof apply` must fail cleanly (exit 1, nothing written) and say "locked by experiment" | Day 0 item 5 |
| Shape of the experiment objects in the environment document | FR-22 was gated on this; the pre-flight needs only the experiment definition, not the document | Day 0 item 1 |
| Tool input of the official MCP `create_experiment` | Interlock adapter for experiments | Day 1 `tools/list` dump (`02-interlock-receipts-tiers.md` section 3.4) |

Until Day 0 item 5 is done, the README and video phrase the result as **"who can ever be served each arm"**, not "who is enrolled".

## 3. Ramp pre-proof (FR-30)

A rollout assistant raises a percentage split in steps (30 → 50 → 75 → 100). Checking each step separately is slow and misses the point: **one query can prove the whole ramp**.

Encoding: replace the literal in the `PERCENTAGE_SPLIT` condition by a symbolic Real `T` and constrain `t_from <= T <= t_to`. Ask whether any `T` in the range admits a violating user. The condition is linear arithmetic over the bucket Real, so the query stays cheap. UNSAT proves every intermediate value, not just the listed steps. If SAT, minimise `T` (Z3 `Optimize`) to report the **first unsafe split**.

Input `ramp.yaml`:

```yaml
ramp: {segment: beta_pro, from: 30, to: 100, steps: [30, 50, 75, 100]}
```

| Case (prototype) | Result |
|---|---|
| Unfixed base, T in [30, 100] | **VIOLATED** at T = 30 already (witness EU, pro, signup_year < 2022, build ≥ 420). Violating grid cells: 96 at 30, 160 at 50, 256 at 100 |
| After fix C1 (S1), T in [0, 100] | **PROVED** for every T in one query. Violating grid cells at 0, 10, 30, 50, 100: all 0 |

Notes:

- The split condition lives on a **segment**, which can be shared by several features. The check evaluates the whole configuration, so a ramp that affects another feature's invariants is caught.
- **Step receipts.** A ramp proof records `ramp_basis_sha256`: the hash of the configuration with the split value abstracted. When a later step arrives (a Interlock call or a PR) and the basis hash is unchanged, its receipt says "covered by ramp proof R-xxxx". If anything else changed, the step is re-proved normally. A human still approves every step; the proof only removes repeated solver doubt, not repeated approval.
- Exposure for the ramp is **T2** (expanding) by definition (`02-interlock-receipts-tiers.md` section 5).

CLI and MCP: `flagproof ramp --plan ramp.yaml` (exit 0 proved, 1 violated, 2 unknown, 3, 4) and read-only tool `flagproof_ramp_check`.

## 4. Files, constants, enums

| Item | Name |
|---|---|
| Modules | `src/flagproof/checks/preflight.py`, `checks/ramp.py`, `solver/experiments.py` (arm encoding), `report/preflight_card.py` |
| Data models | `ExperimentSpec`, `PreflightResult`, `RampPlan`, `RampResult` in `data-model.md` (additions in `08-schedule-and-integration.md`) |
| CLI | `flagproof preflight`, `flagproof ramp` |
| MCP | `flagproof_preflight_experiment`, `flagproof_ramp_check` (both read-only) |
| Enum | `PreflightVerdict`: `CLEAN`, `CAUTION`, `BLOCKED`, `UNKNOWN` |
| Fixtures | `demo/experiment-checkout-cta.yaml` (case A), `demo/experiment-checkout-cta.fixed.yaml` (case C), `demo/ramp-beta-pro.yaml` |

## 5. Tests and acceptance

| Test | Asserts |
|---|---|
| `tests/unit/test_preflight.py` | Cases A, B, C above return BLOCKED, CAUTION, CLEAN; arm intervals correct; arms summing to ≠ 100 → exit 3 |
| `tests/property/test_preflight_vs_engine.py` | For random audience users, the engine-served variant matches the arm membership predicate; pinned cohort members are never served a non-pinned variant by the engine |
| `tests/unit/test_ramp.py` | Base VIOLATED at the lower bound; S1 PROVED on [0, 100]; symbolic query agrees with brute force at a list of fixed steps |
| `tests/e2e/test_interlock_experiment.py` | `create_experiment` through the Interlock: A → deny with witness, B → ask with cohort note, C → ask with receipt |

Acceptance: cases A, B, C run offline from the fixtures, in under 2 seconds each.

## 6. Cut line

Keep E1 and E2 (those are the story). Drop E3, E5 and the suggestions block first. Drop the ramp pre-proof last of the three, since it is only 1.5 h and reuses the same machinery. If Day 0 item 5 shows Experimentation is unavailable on the free plan or the API refuses writes, keep the pre-flight as a CLI and MCP tool (it needs no Flagsmith experiment access) and show the Interlock on segment overrides instead.

## 7. Assumptions and open items

- Section 2.4 lists everything unverified about Experimentation.
- The pre-flight models the allocation as a bucket over cumulative percentages. If Flagsmith's multivariate hashing differs (for example a different hash key per feature), `engine/replay.py` already replays witnesses, so a mismatch shows up as an UNCONFIRMED finding and a parity bug, not as a wrong "proved".

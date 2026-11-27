# Upgrades U6 + U7 + U8 — Atlas, Collision Check, Behavioural Diff and Bisect

Requirement IDs: **FR-32** (Atlas), **FR-33** (collision check), **FR-34** (behavioural diff, culprit, bisect). Priorities: Atlas S, collision S, behavioural diff C. Cost 3 h + 2 h + 3 h. Depends on FR-04 `reachable_states` (`MAX_REACHABLE_STATES` = 64), FR-09 `diff`, the watcher state (FR-18).

## 1. Atlas: the map of every state a user can be in

### 1.1 What it is

For a chosen set of features, the Atlas lists **every reachable combination of served states**, and for each one: a witness user, whether it breaks an invariant, and its **overlap depth**, the minimum number of segments that must match the same user at once. It is the picture version of `reachable_states`.

Why it is persuasive: tests are written one segment at a time. States that exist only where several segments overlap are the ones nobody tests, and the I-001 violation is one of them.

### 1.2 Prototype results (Z3 `Optimize`, demo config, 0.41 s; `prototype/02_atlas_overlap_depth.py`)

| Measure | Value |
|---|---|
| Features in scope | 5 (`new_pricing`, `legacy_tax_rules`, `bulk_discount`, `recs_v2`, `checkout_cta`) |
| Theoretical combinations | 32 |
| **Reachable combinations** | **16** (Z3 and the brute-force grid agree exactly) |
| Overlap depth histogram (min segments matching at once) | depth 0: 1 · depth 1: 4 · depth 2: 5 · depth 3: 3 · depth 4: 3 |
| Reachable by a user who matches **at most one** segment | 5 of 16 |
| Reachable only through **two or more** overlapping segments | **11 of 16** |
| The I-001 violating state | **depth 4**: the user must match `beta_pro`, `eu_legacy_retired`, `eu_users` and `mobile_modern` at the same time |
| After fix C1 | 15 reachable. The fix **removed exactly one state, the violating one, and created none** |

Video line: "Sixteen states are possible. One is wrong. You only reach it where four segments overlap. No per-segment test finds it."

### 1.3 Spec

```
flagproof atlas [--features a,b,c] [--invariants-only] [--format text|json|html]
```

| Aspect | Rule |
|---|---|
| Scope | Default: features referenced by invariants and keeps, plus up to `ATLAS_MAX_FEATURES` = 8 features chosen by override count. `--features` overrides |
| Enumeration | Lazy all-SAT over state vectors with blocking clauses, capped at `MAX_REACHABLE_STATES` = 64. Never enumerate the product |
| Depth | For each reachable vector, `Optimize.minimize(sum of segment-match indicators)`; timeout → depth shown as `≤ k` using the best bound found |
| Truncation | When the cap is hit: `truncated: true`, banner "not all states shown", and the headline statistic is **not** printed |
| Unsupported rules | Features whose rules include unsupported operators are marked "over-approximate" (extra states possible); counts carry the label "at least" |
| Witness | One per state, replayed through the real engine like any other witness |
| HTML | Single file, no external requests (FR-13 rules). One row per state, sorted by depth; one chip per feature state; violating rows outlined red with the invariant id; a depth bar; the witness card on click. Accessibility pass as the existing report |

### 1.4 Atlas delta (used by `diff`, `fix` and the PR comment)

`checks/states.py` already computes the reachable-state delta (`state_delta` in the diff JSON). Add the depth and invariant status of each added or removed state and the one-line summary "removed 1, added 0 (the removed state was the I-001 violation)". For fix proving this is a **blast-radius** measure: among ACCEPTED candidates, prefer the one with the smaller state delta. Prototype fact: C1 removes exactly the violating state.

### 1.4a Tests

`tests/unit/test_atlas.py`: demo gives 32/16, depth histogram above, one depth-4 violating state, after C1 15 states. `tests/property/test_atlas_vs_grid.py`: reachable set equals brute force on random small configs.

## 2. Collision check: two safe changes that are unsafe together

### 2.1 What it is

Two agents (or two PRs) each propose a change. Each passes the invariants alone. Applied together they violate one. Or they produce different behaviour depending on which merges first. Git cannot see either problem: the diffs touch different lines. Flagproof composes the changes in the action DSL and proves the composition.

### 2.2 Prototype results (`prototype/04_*.py`, `03_*.py`)

**Joint violation.** Base state S1 = demo plus fix C1 (all invariants proved).

| Change | Meaning | Alone | With the other |
|---|---|---|---|
| X: `new_pricing`: `kr_beta` → `B` (top) | A rollout agent extends the new pricing to KR and JP | **PROVED** | |
| Y: `legacy_tax_rules`: `free_tier` → disabled (top) | A cleanup agent turns off legacy tax rules for free and trial users, who are not billed | **PROVED** | |
| X + Y (either order) | | | **I-001 VIOLATED**: for example a JP trial user gets B while `legacy_tax_rules` is off |

(Choosing the pair needed care: my first attempt for Y used `kr_beta`, and Y alone then violated I-001 because KR and JP pro users already receive B. The final pair is independent on its own and collides only on the overlap of `kr_beta` and `free_tier`. The test must assert both "alone: PROVED" and "together: VIOLATED".)

**Order dependence.** Two priority moves on `recs_v2`, both invariant-safe:

| Move | Effect |
|---|---|
| P1: `eu_legacy_retired` to top (fixes the shadow) | EU legacy users get `recs_v2` off |
| P2: `employee` to top | internal users get `recs_v2` on |
| P1 then P2 → order `employee, eu_legacy_retired, …`; P2 then P1 → `eu_legacy_retired, employee, …` | The two merge orders behave **differently for 512 of 46,080 grid cells**, all internal EU legacy users (builds 420 and 430, signup years 2020 and 2021) |

No invariant covers `recs_v2`, so both orders are "safe", but the result depends on merge order. Flagproof reports `ORDER_DEPENDENT` as a warning with a witness, not a block.

### 2.3 Spec

```
flagproof collide A.json B.json [C.json …] [--max-orders 24]
```

| Step | Rule |
|---|---|
| 1 | Verify each change alone against the base (`diff`) |
| 2 | Compose in **every order** (up to `--max-orders`; with 4 changes that is 24) using the pure in-memory applier (`actions/apply_memory.py`); verify each composition |
| 3 | Compare final configurations across orders with an equivalence query (exists user and feature whose served state differs); a SAT result is an order-dependence witness |
| 4 | Verdict |

`CollisionVerdict`:

| Verdict | Condition | Exit | Interlock / PR behaviour |
|---|---|---|---|
| `SAFE_TOGETHER` | every composition PROVED, all orders equivalent | 0 | proceed |
| `ORDER_DEPENDENT` | compositions PROVED but orders differ | 2 | ask / comment with the witness |
| `JOINT_VIOLATION` | some composition VIOLATED while each change alone is PROVED | 1 | deny / failing check, witness shown |
| `INDIVIDUALLY_UNSAFE` | some change alone is not PROVED | 1 | handled by normal `diff` |

Integration points:

1. **Interlock**: verifies each call against base + pending ledger (`02-interlock-receipts-tiers.md` section 3.5). This is the in-session version.
2. **GitHub Action** (stretch): a `flagproof collide` step over all open PRs that touch change files for the same environment. Cut first if time is short; the CLI and Interlock cover the demo.
3. **MCP**: read-only tool `flagproof_collide` (input: list of change objects).

Modelling notes: `set_override_priority` semantics are "move to position, shift the others" and `priority: top` inserts at position 1. Both are defined in `actions/apply_memory.py` and must match what the Management API does; this is checked in Day 0 item 4 and in `tests/e2e/test_apply_rollback.py`.

### 2.4 Tests

`tests/unit/test_collide.py`: X and Y alone PROVED; X+Y and Y+X JOINT_VIOLATION; P1/P2 ORDER_DEPENDENT with a witness among internal EU legacy users; a pair of independent changes SAFE_TOGETHER.

## 3. Behavioural diff, culprit and bisect (FR-34)

### 3.1 The problem

The Flagsmith audit log says **what was edited**. It does not say **what behaviour changed**, and when something breaks after ten edits, nobody knows which edit did it. The watcher (FR-18) already detects that an invariant broke. Upgrade: say which edit caused it and how users are affected.

### 3.2 Behavioural diff between two documents

```
flagproof diff --between OLD.json NEW.json
```

1. **Structural diff** (`config/structdiff.py`): derive the atomic edits between two environment documents and express each as a DSL action (override added, removed, re-prioritised; default changed; condition added or value changed).
2. **Behavioural delta**: for each feature, solve "exists user with a different served state" and return up to 3 example users with before and after states.
3. **Culprit attribution**: for each atomic edit alone applied to OLD, check whether it reproduces the behavioural delta of the feature (or the new violation). Rank: edits that reproduce the violation alone are **culprits**; edits that only contribute together are **contributors**.

Output example for the demo's watcher scene:

```
Behaviour changed for 1 feature: bulk_discount
  culprit: override new_signups moved from priority 3 to priority 1  (dashboard edit)
  effect: EU free users with signup_year >= 2025 now get bulk_discount   ->  I-002 VIOLATED
  witness: region=EU plan=free signup_year=2025   confirmed by the Flagsmith engine
```

Prototype fact: moving `new_signups` to the top of `bulk_discount` changes behaviour for one feature only (2,688 grid cells), and the culprit is the single priority edit.

### 3.3 Snapshot bisect

The watcher keeps the last `SNAPSHOT_KEEP` = 50 environment documents in `.flagproof/snapshots/<timestamp>-<sha8>.json` (small JSON, hashed, identity identifiers hashed as in S-08).

```
flagproof bisect --invariant I-002 [--snapshots DIR]
```

Binary search over time-ordered snapshots: the first snapshot is known good, the last is known bad; each midpoint costs one solver check. Prototype: 9 snapshots (the base plus 8 edits, one of them the culprit) located the culprit in **3 solver checks** instead of reading 8 edits. In general ⌈log₂(N−1)⌉ checks for N snapshots (the first is known good, the last known bad). Output: the first bad snapshot, the structural edit list between it and its predecessor, and the culprit line from 3.2.

Optional enrichment (UNVERIFIED): who and when, from the Flagsmith audit log endpoint. Check availability on Day 0 item 4; show "unknown author" if absent.

### 3.4 Interfaces and constants

| Item | Name |
|---|---|
| CLI | `flagproof diff --between`, `flagproof bisect`, `flagproof atlas`, `flagproof collide` |
| MCP (read-only) | `flagproof_collide` only. The Atlas is a CLI and report feature; `flagproof_ask` can answer reachability questions |
| Constants | `ATLAS_MAX_FEATURES` 8, `SNAPSHOT_KEEP` 50 |
| Enums | `CollisionVerdict` (section 2.3), `EditRole`: `culprit`, `contributor` |
| Modules | `checks/atlas.py`, `checks/collide.py`, `config/structdiff.py`, `checks/culprit.py`, `watch/snapshots.py`, `report/atlas_card.py` |

### 3.5 Tests

`tests/unit/test_structdiff.py` (round-trip: structdiff of apply(change) recovers the change), `tests/e2e/test_watcher.py` extended to assert the culprit line on `demo/environment-document.after-dashboard-edit.json`, `tests/unit/test_bisect.py` (9 snapshots, one culprit, at most ⌈log₂ 8⌉ = 3 solver checks, as in the prototype).

## 4. Cut line and order

1. Atlas page and delta (3 h): best visual, build first.
2. Collision check CLI + Interlock integration (2 h): best multi-agent beat.
3. Structural diff and culprit line for the watcher scene (2 h of the 3).
4. Bisect (1 h): cut first. The video can say "culprit found" without showing bisect.

## 5. Assumptions and open items

- The Atlas is limited by `MAX_REACHABLE_STATES`; large environments show a scoped view with a truncation banner. Do not claim "all states" when truncated.
- Grid counts in this file come from the prototype grid and are directional only.
- Priority edit semantics in the Management API must match `apply_memory.py` (Day 0 item 4).

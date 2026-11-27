# Flagproof — Solver Encoding

How a `ConfigModel` becomes Z3 terms, how queries are asked, how witnesses are built, and how the encoding is kept honest. This is the hardest file to get right. Everything here is checked by differential testing against the real engine (`testing.md` section 3).

## 1. Principles

1. **Replay is the oracle.** Z3 proposes; `flagsmith-flag-engine` confirms. A violation is reported only if replay agrees.
2. **Soundness for PROVED.** PROVED is allowed only if the encoding over-approximates real behaviour (every real user is a model of the encoding). Where exactness is impossible the encoding adds freedom, never removes it.
3. **Unsupported means UNKNOWN.** Unsupported conditions become free Booleans (sound over-approximation) and are counted. A PROVED that depended on any free Boolean is downgraded to UNKNOWN (`unsupported_rule`).
4. **Engine behaviour wins over documentation.** Where this file and the parity tests disagree, change the encoder to match the engine and note it in `edge-cases.md`.

## 2. Variables

One `Encoding` object holds one set of user variables shared by every feature term (so queries can talk about one user across features).

| Variable | Z3 sort | Notes |
|---|---|---|
| `isset[t]` | Bool | one per trait `t`; false means the identity has no such trait |
| `val[t]` for `type: int` | Int | |
| `val[t]` for `type: float` | Real | used only if a rule constant is non-integer or the trait is declared float |
| `val[t]` for `type: bool` | Bool | |
| `val[t]` for `type: string` | enum sort `S_t` | members: every string constant appearing in any rule or invariant for `t`, plus one extra member `__other__` |
| `bucket[k]` | Real in `[0, 100)` | one per **hash key** `k`: a segment ID for percentage splits, or a feature-state ID for multivariate allocation |

**Why strings are an enum:** every supported string operator (EQUAL, NOT_EQUAL, IN) only distinguishes mentioned constants from everything else. `__other__` stands for "any other string", and the witness builder emits a concrete string such as `other-value` for it. This avoids Z3's string theory and keeps queries fast.

**Trait types** come from `flagproof.yaml` (`traits:` section). If a trait is missing there, the type is inferred from rule constants (all integers → int; any decimal → float; `true`/`false` → bool; else string). A conflict between inferred types is a validation error (exit 3).

**Coercion:** Flagsmith coerces the rule value to the trait's type; if it cannot, the condition is false. The encoder does this at encode time: an un-coercible constant makes the condition the constant `False` (counted as supported).

## 3. Conditions

Let `c` be a condition on property `p` with operator `op` and constant `v` (already coerced). Define `m(c)` (match):

| Operator | Encoding |
|---|---|
| EQUAL | `isset[p] ∧ val[p] == v` |
| NOT_EQUAL | `isset[p] ∧ val[p] != v` (unset trait → false; **confirm in parity test `unset_not_equal`**) |
| GREATER_THAN / GREATER_THAN_INCLUSIVE / LESS_THAN / LESS_THAN_INCLUSIVE | `isset[p] ∧ val[p] > v` etc. (numeric types only; on string/bool traits → `False`) |
| IN | `isset[p] ∧ Or(val[p] == x for x in v)` where `v` is the comma-separated list, trimmed |
| IS_SET | `isset[p]` |
| IS_NOT_SET | `Not(isset[p])` |
| MODULO | value format `divisor\|remainder`; `isset[p] ∧ (val[p] % divisor == remainder)` for int traits; float traits → mark **unsupported** for first version |
| PERCENTAGE_SPLIT | `bucket[k] <= v` where `k` = the segment ID. All split conditions in one segment share `bucket[k]`. Property field is ignored (the engine hashes the identity key, not a trait) |
| CONTAINS, NOT_CONTAINS | Tier 3 (FR-23): string traits become bounded enums, so contains is supported only when the trait's domain is closed by an `allowed_values` list in `flagproof.yaml`; otherwise **unsupported** |
| REGEX | **unsupported** (first version) |
| any unknown operator | **unsupported** |

`≤` for PERCENTAGE_SPLIT is an assumption from the engine implementation; parity test `percentage_boundary` pins it (bucket exactly equal to the threshold).

**Unsupported condition:** replaced by a fresh Bool `u_i`, recorded in `Encoding.unsupported` with the rule ID, segment and reason. The Bool is unconstrained.

**Rule structure:** a segment's rules are a list of rule nodes. Each node has `type` ALL, ANY or NONE, `conditions`, and nested `rules`.

```
node_match(n) =
  conds_match = True if n.conditions is empty else (And/Or/Not(Or) of cond_matches)
  rules_match = True if n.rules is empty else (And/Or/Not(Or) of child node_matches)
  node_match(n) = And(conds_match, rules_match)
segment_match(s) = And(node_match(r) for r in s.rules)   # top-level rules are ANDed
```

Confirmed against `flagsmith-flag-engine==11.1.2` (`context_matches_rule`): an empty `conditions` list or empty `rules` list evaluates to `True` even inside an `ANY` node, and `conditions` and `rules` are combined with `and`.

## 4. Feature served state

For each feature `f`, the encoder builds two terms: `enabled[f]` (Bool) and `value[f]` (an enum over the feature's possible values, e.g. `control`, `B`).

Evaluation order (highest first), matching the documented precedence:

1. **Identity overrides.** Finite list; each is a concrete identifier. Because the solver reasons about *all* users, identity overrides cannot be matched by trait variables. They are handled as follows: users with an identity override are a finite set outside the trait space; the encoding adds `has_identity_override[f]` as a Bool (free) only in `--include-identity-overrides` mode; by default identity overrides are listed in the report as "not covered by proofs; N identities have overrides for this feature". Coverage notes this. (Rationale: an invariant that fails only for a named identity is a data issue, found by the roster check, not a reachability issue.)
2. **Prerequisites** (flag dependencies), only if FR-25 is available: `enabled[f]` additionally requires `enabled[dep]` and `value[dep]` match.
3. **Segment overrides**, ordered by `priority` ascending (lower number wins). Let overrides be `o1..on` with segments `s1..sn`:

```
served(f) = If(segment_match(s1), state(o1),
            If(segment_match(s2), state(o2),
            ...
            default_state(f)))
```

4. **Environment default.** For a multivariate feature, the default state is determined by allocation intervals over `bucket[k_f]` (k_f = the feature-state ID). With variants `v1..vm` and percentage allocations `a1..am` (sum ≤ 100) and the control value for the remainder: variant `vi` is selected iff `bucket[k_f]` lies in `[sum(a_<i), sum(a_<=i))`. Zero-weight variants are never selected by the default state. Segment overrides can still serve a variant directly (override state holds an explicit value).

Which override states do multivariate segment overrides use? In Flagsmith, a segment override of a multivariate feature carries its own allocation; the encoder treats an override that holds an explicit value as that value, and an override with allocation weights as interval selection over `bucket[k_override]` with its own key. Day 0 item 1 confirms which shapes appear in the document.

The result for each feature is `(enabled[f], value[f])` where `value[f]` is the feature value constant (string/int/bool) or the selected variant.

**Sound over-approximation for hashing:** `bucket[k]` is a free Real in `[0, 100)`. This over-approximates (real buckets are a deterministic function of the identifier). The witness builder searches for an identifier to realise the bucket constraints; if none is found within `WITNESS_SEARCH_MAX_ATTEMPTS`, the finding gets status `UNCONFIRMED`, reason `unrealised_bucket`, and the verdict stays `UNKNOWN`. (Cells are almost never narrow enough to cause this; see section 6.)

## 5. Queries

| Query | Solver call |
|---|---|
| `check_invariant(inv)` | Assert `Not(inv_term)`; SAT → model (violation), UNSAT → PROVED |
| `reachable_states(features, base=True)` | Enumerate satisfying assignments of the tuple `(enabled[f], value[f])` for `f in features` with blocking clauses until UNSAT or `MAX_REACHABLE_STATES`; each state is recorded with one example model. If the cap is reached the result is flagged `truncated: true` |
| `preserve_check(config, config', keep)` | Encode both configs over **shared** user variables (including shared buckets with the same keys). Assert `population ∧ expect(config) ∧ Not(expect(config'))`. SAT → keep violated with witness. UNSAT → keep preserved |
| `keep_absolute(config', keep)` | Used when `mode: absolute`: assert `population ∧ Not(expect(config'))` |
| `shadowed_overrides(f)` | For each override `oi` with segment `si`, assert `segment_match(si) ∧ And(Not(segment_match(sj)) for j<i)`; UNSAT → shadowed (never the one that applies) |
| `unreachable_variants(f)` | For each variant `v`, assert `value[f] == v ∧ enabled[f]`; UNSAT → unreachable |
| `impossible_segments()` | For each segment, assert `segment_match(s)`; UNSAT → can never match |

Every query runs with `SOLVER_TIMEOUT_MS`. A `unknown` result from Z3 becomes verdict UNKNOWN with reason `timeout`.

**Determinism:** set `z3.set_param("smt.random_seed", 0)` and `("sat.random_seed", 0)`; iterate segments/features in sorted ID order; the witness search order is `fp-witness-000001`, `fp-witness-000002`, ...

## 6. Witness builder

Input: a Z3 model for a violating (or lint-witnessing) assignment. Output: a `Witness`.

1. **Traits.** For each trait with `isset[t]` true in the model, read `val[t]`:
   - int/float: model value (choose the model's value; if the model leaves it unconstrained, use `0`);
   - bool: model value;
   - string: enum member → literal; `__other__` → `"other-value"`.
   Traits with `isset[t]` false are omitted.
2. **Bucket intervals.** For each hash key `k`, collect the sorted constants `T_k` (percentage thresholds, plus cumulative allocation boundaries). Let `x = model(bucket[k])`. The allowed interval is the cell of `T_k ∪ {0, 100}` that contains `x`, using `<=` semantics: `(t_prev, t_next]`, with the first cell `[0, t_1]`. Any bucket in that cell satisfies exactly the same conditions as `x`.
3. **Identifier search.** For `n = 1..WITNESS_SEARCH_MAX_ATTEMPTS`: identifier `fp-witness-{n:06d}`; compute each bucket with the engine's own hash function (`config/hashing.py`, a thin wrapper over `get_hashed_percentage_for_object_ids`, called with the same object IDs the engine uses: segment ID or feature-state ID, plus the identity key); accept the first `n` whose buckets all fall inside their cells.
4. If no `n` succeeds, return `Witness(identifier=None, reason="unrealised_bucket")`.
5. Probability sanity: a violation needing two independent cells of widths 30% and 5% has acceptance probability 1.5%, so the expected attempts is about 67. The cap of 20000 only fails for cells narrower than about 0.02% combined.

**Rare-user note for the demo:** the witness card shows the trait values and the identifier, and the percentage note: "Bucket 17.4 of 100 for segment beta_pro (rule: ≤ 30)".

## 7. Replay (confirmation)

`engine/replay.py`:

1. Build an `EnvironmentModel` from the raw document (the same document, not the Z3 encoding).
2. Build an `IdentityModel(identifier=witness.identifier, identity_traits=[...])` using the engine's classes.
3. Evaluate all feature states for that identity with the engine's `get_identity_feature_states` (name pinned on Day 0).
4. Compare the served `(enabled, value)` for every feature mentioned in the invariant with the claim from the solver. For `VIOLATED`: replay must satisfy `Not(invariant)` evaluated concretely by `invariants.compile.eval_concrete`.
5. Mismatch → finding `UNCONFIRMED`, reason `model_mismatch`, saved in `out/parity_bugs.jsonl` with the full witness, document hash and both evaluations.

## 8. Coverage bookkeeping

`Encoding` counts:

- `rules_total`: number of leaf conditions across **all** segments referenced by any override (or all segments, in `verify --all-segments` mode; default is segments referenced by overrides).
- `rules_supported`: those encoded exactly.
- `unsupported`: list of `{rule_id, segment, operator, reason}`.

Coverage line: `Proved for every possible user under the supported operators: 14 of 14 rules covered, 0 unsupported.` If a PROVED invariant's dependency cone (features it mentions plus all segments in their overrides) includes any `u_i`, downgrade to UNKNOWN (`unsupported_rule`).

## 9. Fallback: finite-abstraction engine (FR-26, Tier 3)

For configs using only EQUAL, NOT_EQUAL, IN, IS_SET, IS_NOT_SET, comparisons and percentage splits, the user space splits into finitely many regions:

- numeric trait: cut points at every constant → intervals and the constants themselves (value `c`, a value just below, a value just above);
- string trait: each constant plus `__other__`;
- bool trait: two values; plus unset for every trait;
- buckets: cells of `T_k`.

Enumerate the Cartesian product (pruned by a segment-relevance filter) and evaluate each region's representative user through the real engine. It is slower and exponential, but needs no Z3 and is exact for that fragment. Used as: a cross-check in `tests/property/test_fallback_vs_z3.py`, and as the emergency engine if gate G1 fails.

## 10. Known modelling gaps (always listed in the report footer)

- Identity overrides are not covered by default.
- Experiments' system segments: not modelled unless Day 0 item 1 shows them in the document (FR-22).
- Flagsmith features outside the document (for example Edge Proxy transforms) are out of scope.
- Time-based behaviour is out of scope (rules cannot reference time).

## 11. Assumptions and open items

- S1: PERCENTAGE_SPLIT uses `bucket <= v` (parity test `percentage_boundary`).
- S2: NOT_EQUAL on an unset trait is false (parity test `unset_not_equal`).
- S3: empty ALL/ANY/NONE node semantics as in section 3 (parity tests).
- S4: Multivariate override allocation shapes in the document (Day 0 item 1).
- S5: Hash function name and argument order (Day 0 item 2).

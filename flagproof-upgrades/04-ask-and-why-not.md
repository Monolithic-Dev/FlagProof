# Upgrade U5 — Ask and Why-not (a query tool where the solver answers)

Requirement ID: **FR-31**. Priority S. Cost 4–5 h without the LLM planner, plus 1 h for the planner. Depends on FR-04, FR-05, `explain` (FR existing in the CLI table), `lint`. Matches an idea on the organizers' own list: **a query tool over flag and segment configuration**. Our twist: every answer is computed by the solver or the engine, never recalled by a model.

## 1. What it is

`flagproof ask "Can an EU free user ever get bulk_discount?"` returns a sentence, a verdict (`PROVED`, `VIOLATED`, `UNKNOWN`), a witness when there is one, and the coverage line. A language model only **translates the question into a typed query** and (optionally) rewrites the answer sentence. The answer itself comes from templates filled with solver results.

```
question ──► planner (LLM, or rules when offline) ──► typed Query IR (schema-validated)
                                                          │
                                                          ▼
                                             executor: solver / engine / structural
                                                          │
                                                          ▼
                                       renderer: templates ──► answer + verdict + witness + coverage
```

Safety by construction: the IR is a closed set; the LLM output is validated against a JSON schema and unknown shapes are refused (S-06 applies: no keys, no identifiers in prompts; no tool execution). A question the planner cannot map returns "I can only answer these kinds of questions" and the list, never a guess.

## 2. The closed set of queries

| IR kind | Question shape | Executor | Answer form |
|---|---|---|---|
| `can_ever` | "Can <trait constraints> ever get <feature> <state>?" | SAT(constraints ∧ served = state) | PROVED never, or VIOLATED-style witness "yes, for example …" |
| `who_gets` | "Who gets <feature> <state>?" | Structural: for override k, the effective condition is `seg_k` and not `seg_1 … seg_(k-1)`; each clause checked non-empty by the solver | List of clauses in plain words, each with one example user; shadowed clauses dropped and reported |
| `why` | "Why does <user> see <feature> <state>?" | Existing `explain` (real engine plus `decided_by`) | Deciding rule, priority, engine agreement |
| `why_not` | "Why doesn't <user> get <feature> <state>?" | Z3 `Optimize`: minimise the number of changed traits such that served = state (bucket held fixed) | Blocking rule plus **all minimal one-trait changes** and one best multi-trait change |
| `overlap` | "Do <segment A> and <segment B> overlap?" | SAT(A ∧ B), UNSAT(A ∧ not B) | disjoint, overlap with example, or A is a subset of B |
| `what_if` | "What happens if I <change>?" | Existing `diff` | Same as `flagproof diff` |
| `dead` | "What is dead config?" | Existing `lint` | Shadowed overrides, unreachable variants |
| `list` | "List overrides / segments of <feature>" | Structural | Table |

Trait constraints in `can_ever`, `why`, `why_not` are typed conditions over the declared traits (`flagproof.yaml` `traits`), for example `{region: EU, plan: free}`. Unknown trait names are refused.

## 3. Demo answers (prototype, Z3 on the frozen demo config)

| Question | Answer (computed) |
|---|---|
| "Can an EU free user ever get bulk_discount?" | **No. PROVED** for every possible user (14 of 14 rules covered). The `eu_users` override outranks `new_signups`; `high_value` needs enterprise; default is off |
| "Which segments contain other segments?" | `eu_legacy_retired` ⊂ `eu_users` and `eu_legacy_retired` ⊂ `mobile_modern`. Consequence: the `recs_v2` override for `eu_legacy_retired` can never decide anything (it is shadowed by `mobile_modern`) |
| "Which segments can never overlap?" | 6 disjoint pairs: `beta_pro`/`free_tier`, `beta_pro`/`high_value`, `eu_legacy_retired`/`new_signups`, `eu_legacy_retired`/`kr_beta`, `eu_users`/`kr_beta`, `free_tier`/`high_value`. The other 30 of 36 pairs overlap |
| "Why doesn't a US free user on build 399 get recs_v2?" | No override matches, so the default (off) applies. **Three one-trait changes would turn it on:** region KR or JP (`kr_beta`), app_build ≥ 400 (`mobile_modern`), is_internal true (`employee`) |
| "Why doesn't an EU pro user (signed up 2021, build 430, bucket 10) get new_pricing B?" (after fix C1) | Decided by the `eu_legacy_retired` override at priority 1 → control. **One-trait changes that restore B:** region non-EU (for example JP), signup_year ≥ 2022, app_build < 420 |
| "Who gets new_pricing B?" (after fix C1) | Pro users with bucket ≤ 30, **except** EU users who signed up before 2022 on build ≥ 420 (they are served control by the override that outranks `beta_pro`) |

The why-not answers are the video's "oh, that is useful" moment: they turn a proof engine into a debugging tool.

## 4. Why-not algorithm (`checks/whynot.py`)

```
inputs: user traits u0, bucket b0 (from the identifier), feature f, wanted state s
1  for each trait t in declared traits:
2      solve SAT(domain ∧ bucket = b0 ∧ served(f) = s ∧ every other trait = u0[other] ∧ t != u0[t])
3      if SAT: record (t -> value)                       # one-trait fixes (all of them)
4  Optimize: minimise Σ [trait != u0[trait]] subject to served(f) = s        # best multi-trait fix
5  blocking rule = first override (or default) that decided f for u0         # from explain
6  replay: for each reported fix, build the concrete user and confirm through the real engine
```

Step 6 is the credibility step: every suggested change is replayed. A suggestion that the engine does not confirm is dropped and logged as a parity bug (same policy as witnesses). Prototype reference: `prototype/04_z3_collide_ramp_whynot_simplify_bisect_cvc5.py` and `05_bench_corpus_and_segment_relations.py` (functions `why_not`, `all_min_changes`). Solve time for the demo: milliseconds.

Notes: the bucket is **held fixed** because it comes from the user's identifier hash, not from a trait the user can change. A trait change that would also change a different feature's outcome is not flagged here; use `diff` for that.

## 5. Planner (LLM and offline)

| Mode | Behaviour |
|---|---|
| LLM (default when `ANTHROPIC_API_KEY` is set) | One call, structured output validated against the IR schema (`agents/prompts/ask.system.md`), `LLM_MAX_OUTPUT_TOKENS` applies. Prompt contains only feature names, segment names, trait names and their enum values (structural summary, S-06) |
| Offline (`--no-llm`, or no key) | Regex rules for the six demo question shapes above. Anything else → "unsupported question" plus the list of supported shapes. Recorded LLM responses (`FLAGPROOF_LLM_REPLAY`) cover the video |

Renderer: templates in `report/ask_templates.py`. Optional "AI-written" one-line summary, labelled like other agent text; never changes the verdict.

## 6. Interfaces

| Item | Name |
|---|---|
| CLI | `flagproof ask "<question>"` (global options apply; exit 0 answered, 2 UNKNOWN, 3 unsupported or invalid question, 4 fetch). Also `flagproof why-not --traits JSON --feature F --state S` for scripts |
| MCP (read-only) | one tool, `flagproof_ask`, with input `{"question": str}` **or** a typed query `{"query": {"kind": "why_not", ...}}`. One tool keeps the MCP tool list short (token cost) |
| Constants | `ASK_MAX_RESULTS` = 20 (list answers truncated with `truncated: true`) |
| Modules | `src/flagproof/ask/{ir,planner,execute,render}.py`, `checks/whynot.py`, `checks/overlap.py` |
| Enum | `QueryKind`: `can_ever`, `who_gets`, `why`, `why_not`, `overlap`, `what_if`, `dead`, `list` |

Response JSON for MCP and `--format json`:

```json
{
  "schema": "flagproof.answer/1",
  "query": {"kind": "can_ever", "feature": "bulk_discount", "state": "enabled", "where": {"region": "EU", "plan": "free"}},
  "verdict": "PROVED",
  "answer": "No. For every possible user in the modelled rules, EU free users never get bulk_discount.",
  "witness": null,
  "because": ["segment_override:eu_users (priority 2) outranks new_signups (priority 3)"],
  "coverage": {"rules_total": 14, "rules_supported": 14, "unsupported": []}
}
```

## 7. Tests and acceptance

| Test | Asserts |
|---|---|
| `tests/unit/test_ask_ir.py` | Schema accepts the eight kinds, rejects unknown kinds, unknown traits, extra fields |
| `tests/unit/test_whynot.py` | The two why-not rows in section 3 (sets of one-trait fixes exact), replay confirms each |
| `tests/unit/test_overlap.py` | Subset pairs and 6 disjoint pairs on the demo |
| `tests/agents/test_ask_planner.py` | Recorded responses → expected IR; injection strings in the question do not change the IR kind or reach a tool |
| `tests/e2e/test_ask_cli.py` | The six demo questions offline produce the answers in section 3 (golden) |

Acceptance: the six questions answer correctly offline in under 1 s each; an out-of-scope question refuses cleanly.

## 8. Cut line

Order of value: `can_ever`, `why_not`, `overlap`, then `who_gets`. If only 2 h are available: `can_ever` + `why_not` + the offline rules, no LLM. Drop the MCP tool before the CLI (the Interlock and skill do not need it).

## 9. Assumptions and open items

- Natural-language trait extraction (for example "EU free user") depends on trait enum values being visible to the planner; the prototype uses `region` and `plan` enums. Free-text traits (strings with `__other__`) are described as "any other value".
- `who_gets` descriptions are structural, so they are exact for the supported operators and say "possible, unproven" for rules that use unsupported operators (same labelling as FR-11).

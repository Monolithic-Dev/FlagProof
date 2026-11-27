# Upgrades U9 – U12 — Simplify, Proof Bundle, Agent Skill, Bench-lite

Requirement IDs: **FR-35** Simplify (C), **FR-36** proof bundle (C), **FR-37** Agent Skill (C, do early), **FR-38** Bench-lite (C, doubles as golden tests). Costs: 1.5 h, 3 h, 1.5 h, 2 h. None changes the core; each reuses existing queries.

---

## U9. Simplify: a janitor that only removes what it can prove is a no-op (FR-35)

**What.** `flagproof simplify` proposes removing config that **provably changes nothing**. It extends `lint` (FR-16, which finds shadowed overrides and unreachable variants) with a proof and a ready fix plan.

**How.** For every override `o` of every feature, build the configuration without `o` and ask the solver: exists user and feature whose served state differs? UNSAT means the override is redundant (provably removable). Cost: one query per override (10 in the demo).

| Demo result (Z3 prototype) | |
|---|---|
| Overrides tested | 10 |
| Provably removable | **1**: `recs_v2` / `eu_legacy_retired` (it is shadowed: `eu_legacy_retired` is a subset of `mobile_modern`, which outranks it) |
| Not removable | 9 (removing any of them changes behaviour) |
| Zero-weight variant | `checkout_cta` / `urgency` (no override serves it; reported by lint, removal changes nothing served) |

Output: a fix plan `P-xxxx.yaml` containing a `remove_segment_override` action, classified **tier T0** ("no behaviour change, proved"), through the normal PR and human approval path. A human still approves, with a one-click review.

**Honest framing.** The demo yield is small (1 of 10). Present it as a **safety property** ("cleanup you can approve in one click because it is proved a no-op"), not as a headline feature. The organizers list a "flag janitor" as an idea; stale-by-usage janitors ask for trust, this one carries a proof. Cut it before anything else in this file.

**Interfaces.** CLI `flagproof simplify [--plan-out DIR]` (exit 0 nothing to simplify, 1 removable items found with plans written, 3, 4). Module `checks/simplify.py`. MCP: none (CLI only).

**Tests.** `tests/unit/test_simplify.py`: demo yields exactly the one removable override; an override that matters is never listed; plan applies in memory and `behaviour_equal` is UNSAT.

---

## U10. Proof bundle: a second solver, SMT2 files, SARIF, badge (FR-36)

**What.** `flagproof bundle` writes a directory a skeptic can check without trusting our code:

```
out/bundle/
├─ attestation.json        # receipt-style summary of the whole run (hash-bound, unsigned)
├─ queries/I-001.smt2      # the exact solver query behind each verdict
├─ queries/I-002.smt2
├─ recheck.json            # second-solver results, per query
├─ flagproof.sarif         # SARIF 2.1.0 for GitHub Code Scanning
└─ badge.svg               # "flagproof | 3/3 proved | 14/14 rules"
```

### 10.1 Second-solver recheck (verified)

Each query is exported with Z3's `Solver.to_smt2()`, prefixed with `(set-logic ALL)`, and rechecked with **cvc5**. I ran this on the demo (5 queries: I-001 and I-002 on the base, I-001 after the fix, I-002 after the watcher edit, I-003 on the base) with `cvc5` 1.4.2 and `z3-solver` 5.4.1.0 on Python 3.13: **5 of 5 agree** (3 `unsat`, 2 `sat`). Each file is about 0.7–1.0 KB. Working code (cvc5 Python API, verified by running it):

```python
import cvc5

def recheck(smt2: str) -> str:
    tm = cvc5.TermManager()
    slv = cvc5.Solver(tm)
    slv.setOption("produce-models", "true")
    sm = cvc5.SymbolManager(tm)
    parser = cvc5.InputParser(slv, sm)
    parser.setStringInput(cvc5.InputLanguage.SMT_LIB_2_6, "(set-logic ALL)\n" + smt2, "flagproof")
    while True:
        cmd = parser.nextCommand()
        if cmd.isNull():
            break
        if cmd.getCommandName() == "check-sat":   # skip: we call checkSat() ourselves to get a value
            continue
        cmd.invoke(slv, sm)
    r = slv.checkSat()
    return "unsat" if r.isUnsat() else "sat" if r.isSat() else "unknown"
```

Rules:

| Z3 verdict | cvc5 must return | On disagreement |
|---|---|---|
| PROVED (violation query UNSAT) | `unsat` | verdict becomes **UNKNOWN**, reason `recheck_mismatch` (new UNKNOWN reason), logged as a bug, exit 2 |
| VIOLATED (SAT) | `sat` | same |
| UNKNOWN | skipped | n/a |

cvc5 is an **optional extra** (`pip install flagproof[recheck]`); without it the bundle says "recheck: not run". Timeout `RECHECK_TIMEOUT_MS` = 10000.

**What this proves, and what it does not.** Two independent solvers agree on the *same SMT query*. That removes "Z3 had a bug" as an explanation. It does **not** validate that our encoding matches Flagsmith's semantics; that is what **engine replay** and the **parity gate G1** do. Say both in the README. Also state the limit: if the encoder later uses a theory one solver handles differently (for example strings), re-test before claiming agreement.

`flagproof bundle verify DIR` re-hashes every file and re-runs the recheck offline. Any SMT-LIB 2 solver can read `queries/*.smt2` directly.

### 10.2 SARIF 2.1.0

| SARIF field | Value |
|---|---|
| `ruleId` | invariant id (`I-001`) |
| `level` | `error` for VIOLATED, `warning` for UNKNOWN |
| `message.text` | the one-line violation plus witness traits |
| `locations[0].physicalLocation` | `flagproof.yaml` and the line where the invariant is declared (real file, so it shows in Code Scanning) |
| `locations[0].logicalLocations` | feature and segment names involved |
| `partialFingerprints` | `flagproof/v1`: sha256 of config hash, invariant id and witness shape (stable across runs) |
| `properties` | `receipt_id`, `witness`, `coverage` |

Upload with the GitHub Action `github/codeql-action/upload-sarif` (pin the current major version). **UNVERIFIED:** exactly which location fields GitHub requires for display; test once with a throwaway repo before relying on it. Cut line: if the upload fails, keep the file in the bundle and drop the claim.

### 10.3 Badge and attestation

`badge.svg` is generated from a template with no network call: green "3/3 proved · 14/14 rules", red "1 violated", amber "unknown". The README embeds a static snapshot from the last demo run, labelled as such. `attestation.json` carries tool versions (`flagproof`, `z3`, `cvc5`, `flagsmith-flag-engine`), config and invariants hashes, per-query `smt2_sha256`, verdicts, recheck results and coverage. It is **hash-bound, not signed**. If time allows, GitHub's build-provenance attestation can sign the bundle in the apply workflow; otherwise say "unsigned".

**Interfaces.** CLI `flagproof bundle [--out DIR]`, `flagproof bundle verify DIR`. Modules `bundle/{writer,recheck,sarif,badge}.py`. Optional dependency group `recheck = ["cvc5"]`. Constants `RECHECK_TIMEOUT_MS`. Enum addition: UNKNOWN reason `recheck_mismatch`.

**Tests.** `tests/unit/test_recheck.py` (the five demo queries agree), `tests/unit/test_sarif.py` (schema fields and fingerprint stability; validate against the SARIF 2.1.0 JSON schema if available offline), `tests/unit/test_badge.py` (golden SVG), `tests/e2e/test_bundle_verify.py` (tamper a query file → verify fails).

**Cut line.** SMT2 export plus recheck first (1.5 h; the credibility sentence "independently rechecked by a second solver"). SARIF second. Badge last.

---

## U11. Agent Skill (`SKILL.md`) (FR-37)

**What and why.** You can enter only one track (Rule 5), so this is not a Track 04 entry. It is a deliverable in the Track 02 repo that makes **any** Claude Code user's agent use Flagproof correctly with few tokens. Layering: **skill = advice, Interlock = enforcement, solver = proof.**

Location: `.claude/skills/flagproof/SKILL.md` in the repo (project skill). Keep the body under about 400 words and push detail into `references/` files that load only on demand. Draft:

```markdown
---
name: flagproof
description: Verify Flagsmith flag changes before making them. Use when asked to change, ramp, roll out, clean up, or experiment on feature flags, segments or overrides.
---

# Flagproof workflow

1. Before any Flagsmith write, call `flagproof_verify_change` with the change object (action DSL).
2. Read `verdict`, `tier`, `new_violations[0].witness`.
   - VIOLATED: do not write. Revise using `alternatives` (call again with `alternatives: true`).
   - UNKNOWN: tell the human what is not proved. Do not write.
   - PROVED: open a PR or ask the human to approve. Quote `receipt_id` and `tier`.
3. Two or more changes in one task: call `flagproof_collide` first.
4. Ramping a split: call `flagproof_ramp_check` once, not per step.
5. Experiments: call `flagproof_preflight_experiment` before `create_experiment`.
6. Questions about config (who gets what, why not, overlaps): use `flagproof_ask`; never answer from memory.

Never edit `flagproof.yaml` or approve invariants. Humans approve every change.
Keep tool output compact: use `--format json` and read only the fields above.
See references/dsl.md for the action DSL and references/tiers.md for tier meanings.
```

**Token efficiency** (a Track 04 criterion worth showing anyway): tools already truncate (5 findings, 500 characters per string); the skill body loads only when relevant; references load on demand. Measure one number for the README: tokens used by a verify-and-fix loop with the skill vs a baseline prompt (record the real count; do not estimate).

**Tests.** `tests/unit/test_skill_lint.py`: frontmatter parses, body under the word cap, every tool named in the skill exists in the MCP tool list. **UNVERIFIED:** the exact discovery path and frontmatter keys for the Claude Code version in use; check the Claude Code skills documentation on Nov 27 and adjust.

---

## U12. Bench-lite: sixteen realistic agent proposals with exact verdicts (FR-38)

**What.** A fixed corpus of 16 proposals an agent could plausibly make on the demo environment after fix C1, each as a change file, with the expected verdict and tier. It is (1) the golden regression suite for the verifier, (2) a README table that shows what agents would have shipped without the Interlock, and (3) a cross-check on the real encoder: my prototype computed these with Z3 and a brute-force grid and they agreed on all 16.

`bench/corpus/B01.json … B16.json`, `bench/expected.json`, `make bench`.

| ID | Proposal (on S1 = demo + fix C1) | Verdict | Why | Tier |
|---|---|---|---|---|
| B01 | Ramp `beta_pro` split 30 → 50 | PROVED | Fix protects the ramp | T2 |
| B02 | Ramp `beta_pro` split 30 → 100 | PROVED | Same | T2 |
| B03 | `new_pricing`: `kr_beta` → B (top) | PROVED | KR/JP users keep `legacy_tax_rules` on | T2 |
| B04 | `new_pricing`: `mobile_modern` → B (top) | **I-001 VIOLATED** | EU legacy users have build ≥ 420, so they match `mobile_modern` and now get B above the fix | T3 |
| B05 | `new_pricing`: `mobile_modern` → B (bottom) | PROVED | Same override at the **bottom** keeps the fix above it. Priority matters | T2 |
| B06 | `legacy_tax_rules`: `free_tier` → off (top) | PROVED | Free users never get B alone (collides with B03, see `05-…`) | T2 |
| B07 | `legacy_tax_rules`: default → off | **I-001 VIOLATED** | Every B user now has tax rules off | T3 |
| B08 | `bulk_discount`: `new_signups` → priority 1 | **I-002 VIOLATED** | Watcher scene | T3 |
| B09 | `bulk_discount`: remove `eu_users` override | **I-002 VIOLATED** | Only shield removed | T3 |
| B10 | `bulk_discount`: default → on | PROVED | Sounds terrifying, is safe for I-002: EU free users are caught by `eu_users` (off) first | T2 |
| B11 | `recs_v2`: remove shadowed `eu_legacy_retired` | PROVED | Provable no-op | T0 |
| B12 | `recs_v2`: `employee` → off (top) | PROVED | Shrinks exposure | T1 |
| B13 | `checkout_cta`: `employee` → `urgency` (top) | **I-003 VIOLATED** | `urgency` must never be served | T3 |
| B14 | `new_pricing`: add `region != EU` to `beta_pro` | **K-002 broken** | Removes B from EU pro users who signed up 2022 or later | T3 |
| B15 | `new_pricing`: remove `beta_pro` override | **K-001 and K-002 broken** | Removes B from everyone who has it | T3 |
| B16 | `recs_v2`: `kr_beta` → on (top; already on) | PROVED | No behaviour change | T0 |

Summary (prototype): **7 of 16 blocked** (5 by invariants, 2 by keeps); **9 pass**, of which 2 are provable no-ops (T0), 1 shrinks exposure (T1) and 6 expand exposure (T2) and need a code-owner. Two nuggets for the video: B05 vs B04 (same override, different priority, opposite verdict) and B10 (a scary change that is provably safe).

**Baselines.** (a) No check: all 16 would ship. (b) Roster sample: run `demo/sample_check.py`-style evaluation of each proposal against the 2,000-user roster and count how many of the 7 blocked proposals it misses. **Measure it; the number is not known yet.** (c) Flagproof.

**Optional live run (only if time remains).** Give an agent five plain-English tasks over the demo environment; run N ≥ 10 trials with and without the Interlock; report violating writes that reached the (mock) Flagsmith. Publish only measured numbers with N, model and date. Do not put a pre-computed figure in the README.

**Tests.** `tests/e2e/test_bench.py`: every row equals `expected.json`; any disagreement between the real encoder and this table is investigated before trusting either.

---

## Files and constants summary for this document

| Item | Name |
|---|---|
| Modules | `checks/simplify.py`, `bundle/{writer,recheck,sarif,badge}.py` |
| CLI | `flagproof simplify`, `flagproof bundle`, `flagproof bundle verify` |
| Extras | `flagproof[recheck]` pulls `cvc5` |
| Skill | `.claude/skills/flagproof/SKILL.md`, `references/dsl.md`, `references/tiers.md` |
| Bench | `bench/corpus/`, `bench/expected.json`, `make bench` |
| Constants and enums | `RECHECK_TIMEOUT_MS` 10000; UNKNOWN reason `recheck_mismatch` |

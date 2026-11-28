# Engine Parity & Mutation Report

Measured against `vendor/engine-test-data` (`flagsmith-flag-engine==11.1.2`, `z3-solver==5.4.1.0`) and `scripts/mutation_check.py`.

## Parity Gate (`flagproof parity`)

- **Total test cases:** `102`
- **Agreed:** `102`
- **Disagreed:** `0`
- **Skipped (unsupported operators):** `0`

Run via `uv run flagproof parity` or `uv run pytest tests/parity -q`.

## Differential Property Tests (`tests/property/`)

- **P1 (`test_encoder_vs_engine.py`):** Random configs across `EQUAL`, `NOT_EQUAL`, `GREATER_THAN`, `GREATER_THAN_INCLUSIVE`, `LESS_THAN`, `LESS_THAN_INCLUSIVE`, `IN`, `IS_SET`, `IS_NOT_SET`, `MODULO`, `PERCENTAGE_SPLIT`, and nested `ALL`/`ANY`/`NONE` compare identically between Z3 `evaluate_concrete` and `flagsmith-flag-engine`.
- **P2 / P3 (`test_encoder_vs_engine.py`):** Solver-found witnesses and `explain_decided_by` provenance agree with engine replay (`replay_user`).
- **Determinism (`test_determinism.py`):** Fixed Z3 random seed (`0`) and canonical sorted search yield identical verdicts and witnesses across repeated runs.

## Encoder Mutation Check (`uv run python scripts/mutation_check.py`)

Runs parity (`tests/parity/test_parity.py`), unit encoder (`tests/unit/test_encode.py`), and property P1 (`tests/property/test_encoder_vs_engine.py`) against 5 targeted encoder mutations:

| Mutant | Mutation | Status |
|---|---|---|
| M1 | `PERCENTAGE_SPLIT` `<=` mutated to `<` | KILLED |
| M2 | `IS_NOT_SET` mutated to positive `isset_var` | KILLED |
| M3 | `GREATER_THAN` `>` mutated to `>=` | KILLED |
| M4 | Rule group `ANY` (`Or`) mutated to `And` | KILLED |
| M5 | `MODULO` `== remainder` mutated to `!= remainder` | KILLED |

**Summary:** `5/5 mutants killed.`

## Performance Benchmarks (`tests/perf/test_perf.py`)

- Demo verification (`demo/environment-document.json`, 5 features, 9 segments, 14 rules, 3 invariants): **`0.068 s`** (target `< 3.0 s`).
- Large synthetic benchmark (`tests/perf/make_large.py`, 50 features, 100 segments, 400 rules, 20 invariants): **`5.202 s`** (target `< 60.0 s`).
- Witness identifier search median (`test_witness_search_median_under_100ms`): **`< 100 ms`**.

# Agent Evaluation Results

Measured offline against the deterministic replay fixtures (`tests/agents/rules.yaml` and `demo/environment-document.json`). Live Anthropic runs were not executed in the offline hackathon environment (`ANTHROPIC_API_KEY` not set).

## Policy Writer Equivalence (`tests/agents/rules.yaml`)

- **Rules evaluated:** 10 plain-language safety rules (`I-900`..`I-909`)
- **Semantic equivalence check (`Z3` unsatisfiability of difference):** **10 / 10 equivalent** (0 broader than intended) using recorded structured tool payloads under `tests/agents/test_policy_writer.py`.

## Fixer Candidate Proving (`F-0001` on `demo/environment-document.json`)

- **Deterministic template fallback (`--no-llm` / no API key):** **100%** produces `C1` ACCEPTED (`set_segment_override` `new_pricing` / `eu_legacy_retired` → `control`) + `C3` REJECTED (`K-002` keep violation witness).
- **Mocked/recorded LLM loop:** additional LLM candidates are schema-validated (`FixerAction`), stripped of unknown aliases, and re-proved by the solver (`prove_candidate`) before being surfaced.

## Guard & Injection Checks

- `tests/agents/test_guard.py`: 6/6 passed (deterministic aliasing, stripped descriptions/identifiers, 500-char input cap, cone truncation).
- `tests/agents/test_no_leak.py`: passed (0 occurrences of canary keys, segment names, identifiers, or raw markers in serialized Anthropic request bodies).
- `tests/agents/test_injection.py`: passed (hostile segment names aliased; unknown-alias responses dropped; output unchanged).

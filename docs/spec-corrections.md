# Spec Corrections Log (Phases 1 to 5)

This file records corrections and clarifications discovered against the initial design documents during implementation of Phases 1 through 5.

1. **`set_condition_value` added to the Action DSL (`data-model.md` §4, `architecture.md` §7):**
   - The agent-loop scenario (`demo/agent_rollout_change.json`) adjusts an existing segment condition (`beta_pro` `PERCENTAGE_SPLIT` from `30` to `50`).
   - Added `set_condition_value` to `src/flagproof/actions/model.py` and `apply_memory.py` (`operator`, optional `property`, `value`), valid in change files and plans, and excluded from Fixer agent actions in v1.
2. **Override priority indexing (`demo/environment-document.json` vs `data-model.md` §9):**
   - Flagsmith stores segment override priorities 0-based (`0, 1, 2, ...` with lowest integer winning).
   - `ConfigModel` and `apply_memory.py` sort overrides by `(priority, segment_id)` regardless of 0-based or 1-based numbering; `set_segment_override` with `priority="top"` assigns priority `1` and renumbers remaining overrides sequentially (`2, 3, ...`), and `lint` displays 1-based ordinal positions (`priority 1`) in user-facing detail strings.
3. **`Witness` and `BucketNote` placement (`config/model.py`):**
   - Placed in `src/flagproof/config/model.py` so `engine/replay.py` remains free of `solver/` imports (`project-structure.md` §2).
4. **Empty `ALL`/`ANY`/`NONE` rule node semantics (`edge-cases.md` E-15):**
   - Verified directly against `flagsmith-flag-engine==11.1.2`: `ANY` with empty `conditions` evaluates `conds_match` as `True`, combined as `conds_match and rules_match`.
5. **Added `src/flagproof/agents/explainer.py` and `prompts/explainer.system.md` (Phase 7):**
   - Added missing module and system prompt to `docs/project-structure.md` §1 to match `ai-pipeline.md` §6 and Phase 7 breakdown.

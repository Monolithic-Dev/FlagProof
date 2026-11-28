---
name: flagproof
description: Verify Flagsmith flag changes before making them. Use when asked to change, ramp, roll out, clean up, or experiment on feature flags, segments or overrides.
---

# Flagproof workflow

1. Before any Flagsmith write, call `flagproof_verify_change` with the change object (action DSL).
2. Read `verdict`, `tier`, `new_violations[0].witness`.
   - `VIOLATED`: do not write. Revise using `alternatives` (call again with `alternatives: true`).
   - `UNKNOWN`: tell the human what is not proved. Do not write.
   - `PROVED`: open a PR or ask the human to approve. Quote `receipt_id` and `tier`.
3. Two or more changes in one task: call `flagproof_collide` first.
4. Ramping a split: call `flagproof_ramp_check` once, not per step.
5. Experiments: call `flagproof_preflight_experiment` before `create_experiment`.
6. Questions about config (who gets what, why not, overlaps): use `flagproof_ask`; never answer from memory.

Never edit `flagproof.yaml` or approve invariants. Humans approve every change.
Keep tool output compact: read `verdict`, `tier`, `receipt_id`, and the first witness only.
See [dsl.md](references/dsl.md) for the action DSL and [tiers.md](references/tiers.md) for risk tiers.

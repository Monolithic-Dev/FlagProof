# Flagproof Risk Tiers Reference

Human sign-off is required for every tier (`T0`..`T3`). Tiers measure review risk, never whether a human approves:

- **T0 (`NO_CHANGE`):** Behaviour is provably unchanged (`behaviour_equal` UNSAT), all invariants & keeps `PROVED`. One-click review.
- **T1 (`CONTRACTING`):** All invariants & keeps `PROVED`; exposure to risky feature states shrinks (`lost=true`, `gained=false`). Standard reviewer approval.
- **T2 (`EXPANDING` / `MIXED`):** All invariants & keeps `PROVED`, but at least one feature gains risky exposure (or an exposure check timed out). Requires code-owner attention + cohort check (and `flagproof ramp` for split ramps).
- **T3 (`BLOCKED`):** Invariant or keep `VIOLATED` or `UNKNOWN`. Cannot be approved; revise the change using witness + `alternatives`.

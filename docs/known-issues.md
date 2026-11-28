# Known Issues & Scope Bounds

1. **Unsupported Operators Downgrade to `UNKNOWN` (`NFR-04`):** Rules using `REGEX` or unsupported JSONPath properties (other than `$.environment.name` / opt-in `$.identity.identifier`) are modeled as unconstrained Booleans and reported in `coverage.unsupported`; any invariant whose dependency cone touches an unsupported rule is downgraded from `PROVED` to `UNKNOWN` (`reason: unsupported_rule`, exit code `2`).
2. **Identity Overrides Excluded from Universal Proofs (`E-27`):** Per-user `identity_overrides` are counted and surfaced in coverage notes, not eliminated by general trait proofs, while still replayed accurately by `flagproof explain`.
3. **v2 Environment Feature Versioning (`E-44`):** `HttpWriter` targets Flagsmith v1 environment feature states (`v2_feature_versioning` environments raise explicit `UsageError` exit code `3`).
4. **Deferred Optional/Could Features (`FR-22` .. `FR-26`):** Experiment segment coverage, `CONTAINS`/`NOT_CONTAINS`/SemVer operators, prerequisite dependencies, roster population shares beyond match counts, and a non-Z3 finite-abstraction fallback engine were outside the MVP Tier 0/1/2 freeze.
5. **Optional Playwright A11y Check:** `tests/e2e/test_report_a11y.py` skips automatically when Playwright / Chromium is not installed in the environment (`1 skipped` in local offline suite).
6. **Live Anthropic Agent Runs:** Agent evals (`docs/eval-results.md`) were measured offline against deterministic recorded fixtures because `ANTHROPIC_API_KEY` was unset in the offline build environment.

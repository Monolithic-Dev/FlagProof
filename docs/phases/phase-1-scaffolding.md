# Phase 1 — Scaffolding and Day 0

## Plan at a glance (all 9 phases)

Hackathon: Flagsmith x WeMakeDevs "Toggle Wars", Track 02. Window Nov 26 08:00 IST to Nov 29 20:00 IST (84 h). Submit Nov 29 17:00 IST. Sponsor tech: Flagsmith (mandatory). Team size is unknown; the plan uses the four workstreams in `roadmap.md` section 1 (A solver, B product surface, C integrations, D agents/demo/video). Fewer people: merge A+B and C+D; the phase order does not change.

| # | Phase | One-line goal | Calendar window (IST) | Effort share | Gate |
|---|---|---|---|---|---|
| 1 | Scaffolding and Day 0 | Repo, tooling, CI, `ConfigModel` classes, constants, Day 0 answers | Nov 26 08:00 to 09:30 | 3% | G0 |
| 2 | Config layer and demo data | Load the environment document (live/file), frozen demo snapshot, roster | Nov 26 09:30 to 11:30 | 5% | |
| 3 | Solver encoder and parity | Flagsmith rules to Z3, matching the real engine | Nov 26 10:00 to 12:00 | 12% | **G1 (12:00)** |
| 4 | Verify, witness and replay | Invariants, queries, witness, replay, `flagproof verify` | Nov 26 12:00 to 22:00 | 18% | **G2 (22:00)** |
| 5 | Change checks, fixes and lint | Actions, diff, keeps, proved fixes, lint | Nov 27 08:00 to 16:00 | 14% | |
| 6 | Surfaces | Report, CLI, MCP server | Nov 27 12:00 to 24:00 | 12% | **G3 (Nov 27 end)** |
| 7 | Agents | Guard, Policy Writer, Fixer, Explainer | Nov 27 14:00 to Nov 28 10:00 | 10% | |
| 8 | Integrations and sign-off | Action, applier and rollback, watcher, security checks | Nov 28 08:00 to 18:00 | 14% | |
| 9 | Hardening, demo and submission | Full suite, README, video, submit | Nov 28 18:00 to Nov 29 17:00 | 12% | **G4 (Nov 29 12:00)** |

**How to read the budget:** "effort share" is the relative weight of each phase in the total build effort across all streams. It is **not** elapsed time: the calendar windows are the real schedule, and they overlap on purpose (parallel streams). The "about N h" figures inside each phase file apply that share to a nominal 84 units of focused work and are only for comparing phases; with fewer people, merge streams but keep the windows and gates. Effort shares sum to 100%. Phases 2 and 3 start together: phase 3 uses the `ConfigModel` classes from this phase and a hand-built fixture until phase 2's adapter lands.

**Tags:** `phase-1-complete` ... `phase-8-complete`, then `v0.1.0` at the end of phase 9.

**Plan-level names.** Spec files fix module paths, constants, enums, IDs and exit codes (`architecture.md` section 7). Function names below are this plan's choices inside those modules; they are consistent across all nine phase files. If you rename one, rename it in every phase file.

---

## Header

- **Goal (done means):** `pip install -e .[dev,watch]` works on a clean clone; `make day0` runs and every Day 0 question in `roadmap.md` section 2 has a written answer; CI is green on an empty-but-importable package; the `ConfigModel` classes, constants and error types exist with tests.
- **Preconditions:** none. Python 3.11+, git, a GitHub account, a Flagsmith account (Experimentation enabled).
- **Implements:** `project-structure.md` sections 1 to 5; `architecture.md` sections 6 to 8; `data-model.md` section 2; `roadmap.md` section 2 (Day 0).
- **Streams:** all four start here. C owns Day 0 items 1 to 5; D owns items 6 to 8; A and B own scaffolding.

## Task breakdown

### 1. Repository and tooling (A)

- [ ] Create GitHub repo `flagproof` (public, MIT). Check the name first: `pip index versions flagproof` and `https://pypi.org/project/flagproof/`. If taken, use `flagproof-cli` (PyPI) and keep the import name `flagproof`; record the decision in `README.md` (assumption A4).
- [ ] `git init`; create the tree from `project-structure.md` section 1 with empty `__init__.py` files and the `tests/` subfolders. Create `src/flagproof/__init__.py` with `__version__ = "0.1.0"`.
- [ ] `pyproject.toml`: `[project]` name, version, `requires-python = ">=3.11"`; dependencies `z3-solver`, `flagsmith-flag-engine`, `pydantic>=2`, `typer`, `httpx`, `jinja2`, `pyyaml`, `mcp`, `anthropic`; extras `watch = ["fastapi","uvicorn"]`, `dev = ["pytest","hypothesis","ruff","mypy","respx","pytest-timeout","pip-audit","types-PyYAML"]`; `[project.scripts] flagproof = "flagproof.cli:app"`; `[tool.pytest.ini_options] timeout = 60`; `[tool.ruff]` line length 100; `[tool.mypy]` strict for `flagproof.solver` and `flagproof.config`.
- [ ] After Day 0 item 2, replace unpinned deps with exact versions (`pip freeze | grep -i -E "z3|flag|pydantic|mcp|anthropic"`).
- [ ] `Makefile` with targets exactly as in `project-structure.md` section 4: `install`, `day0`, `demo`, `gate-parity`, `gate-scene1`, `gate-product`, `gate-freeze`, `lint`. Targets whose code does not exist yet print `not implemented yet (phase N)` and exit 1 so a gate cannot pass by accident.
- [ ] `.gitignore`: `.venv/`, `out/`, `.flagproof/`, `__pycache__/`, `*.egg-info/`, `.hypothesis/`.
- [ ] `git submodule add https://github.com/Flagsmith/engine-test-data vendor/engine-test-data` (confirm URL on Day 0 item 2; if the repo layout differs, make the path configurable, see phase 3).
- [ ] CI skeleton `.github/workflows/ci.yml`: Python 3.11 and 3.12 matrix; steps `pip install -e .[dev,watch]`, `ruff check .`, `mypy --strict src/flagproof/solver src/flagproof/config`, `pytest -q -x`. `.github/CODEOWNERS`: `flagproof.yaml @<human-team>` and `fixes/ @<human-team>` (replace placeholder with the real handle). Enable branch protection on `main` (PR required, code-owner review) after the first commit.

### 2. Constants, errors, audit stub (A)

- [ ] `src/flagproof/constants.py`: every constant in `architecture.md` section 7 as module-level names with the exact values, plus enum classes `Verdict`, `FindingStatus`, `Severity`, `CandidateStatus`, `ActionKind` (as `str`-valued `Enum`s) and `EXIT_OK=0 ... EXIT_ROLLED_BACK=5`.
- [ ] `src/flagproof/errors.py`: `class FlagproofError(Exception): exit_code: int`; subclasses `UsageError` (3), `FetchError` (4), `RolledBackError` (5), `VerificationError` (1, used by `apply` when re-proof fails). The CLI maps any uncaught `FlagproofError` to its `exit_code` and prints `str(error)` only (no traceback unless `-v`).
- [ ] `src/flagproof/audit.py`: `append_audit(actor, command, environment, config_sha256, result, finding_ids, exit_code, write=False, detail=None)` appends one JSON line (`data-model.md` section 7) to `.flagproof/audit.jsonl`, creating the directory with mode 0700. Validation: refuse (raise `UsageError`) if any value in `detail` is a string longer than 200 chars or matches `^ser\.` or `Api-Key` (S-08 guard).

### 3. `ConfigModel` classes (A, needed by phases 2 and 3)

- [ ] `src/flagproof/config/model.py`: pydantic v2 classes exactly as in `data-model.md` section 2: `Condition`, `Rule`, `Segment`, `FeatureValue`, `SegmentOverride`, `IdentityOverride`, `Prerequisite`, `Feature`, `ConfigModel`. `ConfigModel.raw` uses `Field(exclude=True)`. Add `Rule.model_rebuild()` for the recursive type. Add helpers `ConfigModel.segment_by_name(name) -> Segment` and `feature_by_name(name) -> Feature`, raising `UsageError` on unknown or duplicate names (E-07).
- [ ] Validators: `Condition.operator` must be an upper-case string; `FeatureValue.allocations` values in `[0, 100]` and sum at most 100 (E-17, raise `FetchError` from the adapter, not here); `SegmentOverride.priority` is an int.

### 4. Day 0 execution (C and D), results written to `docs/day0-notes.md`

For each item write: what was run, what came back, what changes in the spec. Items and fallbacks are in `roadmap.md` section 2.

- [ ] **Item 1 (C):** create project and environment `demo` in Flagsmith (v2 feature versioning off). Create a server-side key. Run: `curl -s -H "X-Environment-Key: $FLAGSMITH_SERVER_KEY" "$FLAGSMITH_API_URL/api/v1/environment-document/" -o demo/raw-document-day0.json`. Inspect with `python -m json.tool`. Record: top-level keys; how segments, rules, conditions (`operator`, `property`/`property_`, `value`), segment overrides (`feature_segment.priority`), multivariate options and allocations, identity overrides and project segments appear; whether experiment system segments appear (decides FR-22).
- [ ] **Item 2 (A):** `python -c "import flag_engine, z3; print(z3.get_version_string())"`. Find and record: the evaluation entry point (expected `flag_engine.engine.get_identity_feature_states` or similar), the hashing function (`flag_engine.utils.hashing.get_hashed_percentage_for_object_ids`), the identity composite key rule, model class names (`EnvironmentModel`, `IdentityModel`, `TraitModel`). Run three identities through the raw document. Read the `engine-test-data` layout: record the case file format and the version/commit.
- [ ] **Item 3 (C):** check whether dependency (prerequisite) data is in the document and the API routes (list, add, remove). Decision: FR-25 on or off.
- [ ] **Item 4 (C):** with an Organisation API key: confirm one real request for each write path in `api-spec.md` section 6 (read states, create override, delete override, update priorities, update segment rule); confirm webhook signature header and scheme by configuring an environment webhook to a request-catcher; confirm identities and traits endpoints. Correct `api-spec.md` section 6 in place.
- [ ] **Item 5 (C):** hand-run one experiment cycle on a toy flag; note routes. Decision: FR-22 on or off (default off).
- [ ] **Item 6 (D):** `claude mcp add hello -- python hello_mcp.py` (a 10-line FastMCP server) and call it; repeat over HTTP; note the HTTP path. Decision: stdio only or stdio + HTTP.
- [ ] **Item 7 (D):** read the hackathon FAQ; record video length limit, submission form fields, AI disclosure rule, repo rules, start-early rules. Update `distribution.md` section 6 accordingly.
- [ ] **Item 8 (D):** confirm Experimentation is enabled; confirm GitHub Environment `flagsmith-prod` can be created with required reviewers on the repo plan; create it.
- [ ] `scripts/day0_checks.py`: automates items 2, 6 (import check), 8 (name availability via `httpx.get("https://pypi.org/pypi/flagproof/json")` 404 means free) and prints a table `item | status | note`. It must exit 1 if the engine or z3 import fails. `make day0` calls it.

### 5. Unit tests for this phase

- `tests/unit/test_constants.py::test_values_match_architecture` (parse `architecture.md` section 7 table and compare numbers),
- `tests/unit/test_errors.py::test_exit_codes` (each error class maps to its code),
- `tests/unit/test_audit.py::test_append_creates_dir_0700`, `::test_rejects_key_like_values`, `::test_one_json_object_per_line`,
- `tests/unit/test_config_model.py::test_recursive_rules_parse`, `::test_duplicate_segment_name_raises`, `::test_unknown_feature_raises`, `::test_raw_excluded_from_dump`,
- `tests/unit/test_import_rules.py::test_package_imports_cleanly` (import every module; the full rules table is added in phase 8).

## Real-world engineering concerns

- Secrets: `.env` files are never committed; `scripts/day0_checks.py` reads keys from the environment and prints only the first 4 characters.
- Reproducibility: pinned versions and a committed lockfile (`pip freeze > requirements.lock`) used by CI and by the Action.
- Fail-closed Makefile gates (above) so an unimplemented gate cannot pass.

## Definition of done

- [ ] `make install && make lint && pytest -q` pass on a clean clone in CI (both Python versions).
- [ ] `make day0` prints all eight items with a status; items not completed list a fallback from `roadmap.md`.
- [ ] `docs/day0-notes.md` exists with real values for: document top-level keys, hash function name, evaluation function name, `engine-test-data` layout and commit, FR-22/FR-25 decisions, write-route confirmations, webhook signature scheme, MCP transport decision, hackathon FAQ facts.
- [ ] `src/flagproof/config/model.py` round-trips the demo shape (checked fully in phase 2).
- [ ] `git tag phase-1-complete` pushed.

## Risks and blockers

| Risk | Mitigation |
|---|---|
| Real document shape differs from `data-model.md` | Only the adapter (phase 2) changes; write the differences into `docs/day0-notes.md` today |
| `flagsmith-flag-engine` API differs from assumed names | Wrap behind `engine/replay.py` and `config/hashing.py` only (phases 2 and 4) |
| Flagsmith write routes differ | They live behind `FlagsmithWriter`; phase 8 uses the corrected table |
| Name taken on PyPI | Fallback names in A4; decide now, not at release |
| Day 0 items slip past 09:30 | Items 5 to 8 may finish during phase 3; items 1 and 2 must finish before phase 3 encoder work depends on them |

## Time budget

3% of effort (about 2.5 h of the 84 h, three streams in parallel, so 1.5 h elapsed). **Cut first:** item 5 (experiment cycle), then the mypy strictness config (keep ruff), then the second Python version in CI.

## Handoff

Phase 2 and 3 can assume: installable package, constants, errors, audit, `ConfigModel` classes, `docs/day0-notes.md` with the real document shape and engine names, CI green. Commit message `phase 1: scaffolding, constants, config model, day 0 notes`; tag `phase-1-complete`.

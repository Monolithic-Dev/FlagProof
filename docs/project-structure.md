# Flagproof — Project Structure

Repository layout, module ownership, dependencies and build commands. Names match `architecture.md` section 7.

## 1. Tree

```
flagproof/
├─ pyproject.toml                  # package metadata, deps, entry points, pinned versions
├─ Makefile                        # day0, demo, gate-*, test, lint
├─ README.md
├─ LICENSE                         # MIT
├─ flagproof.yaml                  # demo invariants I-001..I-003, keeps K-001..K-002
├─ action.yml                      # composite GitHub Action (check)
├─ .github/
│  ├─ CODEOWNERS                   # protects flagproof.yaml and fixes/
│  └─ workflows/
│     ├─ ci.yml                    # lint, tests, gates
│     ├─ flagproof-check.yml       # required check on PRs
│     └─ flagproof-apply.yml       # apply job, the only place FLAGSMITH_ADMIN_KEY is used
├─ src/flagproof/
│  ├─ __init__.py                  # __version__
│  ├─ constants.py                 # all constants from architecture.md section 7
│  ├─ cli.py                       # typer app, command wiring, exit codes
│  ├─ audit.py                     # append-only JSONL audit log
│  ├─ errors.py                    # FlagproofError hierarchy mapped to exit codes
│  ├─ config/
│  │  ├─ model.py                  # ConfigModel and friends (pydantic)
│  │  ├─ loader.py                 # live fetch, file load, sha256
│  │  └─ hashing.py                # thin wrapper over the engine's percentage hash
│  ├─ engine/
│  │  ├─ replay.py                 # evaluate user through flagsmith-flag-engine
│  │  └─ parity.py                 # engine-test-data runner
│  ├─ solver/
│  │  ├─ domains.py                # trait variables, enum domains, bucket variables
│  │  ├─ encode.py                 # ConfigModel -> Z3 served-state terms
│  │  ├─ unsupported.py            # operator support table and coverage bookkeeping
│  │  ├─ queries.py                # check_invariant, reachable_states, lint queries, preserve_check
│  │  ├─ witness.py                # model -> concrete user + identifier search
│  │  └─ fallback.py               # finite-abstraction engine (Tier 3)
│  ├─ invariants/
│  │  ├─ schema.py                 # pydantic models for flagproof.yaml
│  │  ├─ parser.py                 # YAML -> Invariant/Keep, validation errors
│  │  └─ compile.py                # atoms -> Z3 over an Encoding
│  ├─ actions/
│  │  ├─ model.py                  # Action union (action DSL)
│  │  ├─ apply_memory.py           # apply actions to a ConfigModel (pure)
│  │  └─ templates.py              # deterministic fix candidate generator
│  ├─ checks/
│  │  ├─ verify.py                 # verify all invariants -> Findings
│  │  ├─ diff.py                   # change check
│  │  ├─ lint.py                   # dead-rule lint
│  │  ├─ fixprove.py               # candidate proving + keeps
│  │  └─ states.py                 # reachable-state delta
│  ├─ agents/
│  │  ├─ llm.py                    # Anthropic client wrapper, schema-validated calls
│  │  ├─ guard.py                  # sanitise structural summary, injection handling
│  │  ├─ policy_writer.py
│  │  ├─ fixer.py
│  │  ├─ explainer.py              # witness explanation + deterministic template fallback
│  │  └─ prompts/
│  │     ├─ policy_writer.system.md
│  │     ├─ fixer.system.md
│  │     └─ explainer.system.md
│  ├─ flagsmith/
│  │  ├─ client.py                 # read client (environment document)
│  │  ├─ writer.py                 # write client, imported ONLY by apply/
│  │  └─ webhook.py                # signature check, payload parse
│  ├─ apply/
│  │  ├─ applier.py                # re-prove, write, verify
│  │  └─ rollback.py
│  ├─ watch/
│  │  ├─ watcher.py                # poll loop + webhook receiver
│  │  └─ state.py                  # .flagproof/state.json
│  ├─ mcp/
│  │  ├─ server.py                 # FastMCP app, transports
│  │  └─ tools.py                  # 5 tool functions
│  └─ report/
│     ├─ card.py                   # witness card + proof report renderer
│     ├─ pr_comment.py
│     ├─ text.py                   # terminal output
│     └─ templates/
│        ├─ report.html.j2
│        └─ witness_card.html.j2
├─ tests/
│  ├─ unit/                        # loader, model, parser, actions, hashing
│  ├─ property/                    # hypothesis differential tests (encoder vs engine, fallback vs z3)
│  ├─ parity/                      # engine-test-data runner tests
│  ├─ e2e/                         # CLI, MCP stdio, watcher, apply with mock Flagsmith
│  ├─ agents/                      # schema, injection and recorded-response tests
│  └─ fixtures/                    # small documents, invalid YAML, recorded LLM responses
├─ demo/
│  ├─ environment-document.json    # frozen demo snapshot (offline demo)
│  ├─ environment-document.after-dashboard-edit.json   # for the watcher scene
│  ├─ roster.json                  # 2,000 synthetic users (sample-check illustration)
│  ├─ sample_check.py              # roster check using the real engine
│  ├─ seed_demo.py                 # creates the demo environment in a Flagsmith project
│  ├─ agent_rollout_change.json    # the change the agent proposes in scene 5
│  └─ record.md                    # shot list for the video
├─ vendor/
│  └─ engine-test-data/            # git submodule (pinned commit)
├─ scripts/
│  ├─ day0_checks.py               # Day 0 checklist automation
│  └─ quickstart_check.sh          # clean-venv install + `make demo` smoke test (G4)
├─ proposals/                      # agent drafts (unprotected on purpose)
├─ fixes/                          # approved fix plans (protected)
└─ docs/                           # copy of these spec files for the repo
```

## 2. Module dependency rules (enforced by `tests/unit/test_import_rules.py`)

| Module | May import | Must not import |
|---|---|---|
| `config` | stdlib, pydantic, httpx | `solver`, `agents`, `flagsmith.writer` |
| `solver` | `config`, `invariants`, z3 | `agents`, `flagsmith`, `report` |
| `engine` | `config`, flag engine | `solver` (except `parity.py`) |
| `checks` | `config`, `solver`, `engine`, `actions`, `invariants` | `agents`, `flagsmith.writer` |
| `agents` | `checks`, `actions`, `invariants`, `anthropic` | `flagsmith.writer`, raw keys |
| `mcp` | `checks`, `agents`, `report` | `flagsmith.writer`, `apply` |
| `watch` | `config`, `checks`, `report`, `flagsmith.client` | `flagsmith.writer`, `apply` |
| `apply` | everything above, `flagsmith.writer` | nothing prohibited |
| `flagsmith.writer` | httpx, `config` | imported only from `apply` |

The write-client rule is the code-level half of security check S-02.

## 3. Entry points (`pyproject.toml`)

```toml
[project.scripts]
flagproof = "flagproof.cli:app"

[project.optional-dependencies]
watch = ["fastapi", "uvicorn"]
dev = ["pytest", "hypothesis", "ruff", "mypy", "respx"]
```

Core dependencies: `z3-solver`, `flagsmith-flag-engine`, `pydantic>=2`, `typer`, `httpx`, `jinja2`, `pyyaml`, `mcp`, `anthropic`. Pin exact versions after Day 0 item 2.

## 4. Make targets

| Target | What it does |
|---|---|
| `make install` | create venv, `pip install -e .[dev,watch]`, init submodule |
| `make day0` | runs `scripts/day0_checks.py`: env doc fetch, engine import, z3 import, parity data present, name availability, MCP hello |
| `make demo` | `flagproof verify --document demo/environment-document.json --invariants flagproof.yaml --out out/` and opens `out/report.html` |
| `make gate-parity` | `pytest tests/parity -q` and prints the supported/unsupported case table (G1) |
| `make gate-scene1` | `pytest tests/e2e/test_scene1.py -q` (G2) |
| `make gate-product` | `pytest tests/e2e -q -k "not watcher"` (G3) |
| `make gate-freeze` | full suite + `scripts/quickstart_check.sh` in a clean temp venv (G4) |
| `make lint` | `ruff check` and `mypy --strict src/flagproof/solver src/flagproof/config` |

## 5. Branching and commits

- `main` protected; PRs required for `flagproof.yaml` and `fixes/` (CODEOWNERS).
- Work branches `feat/<module>`; squash merge.
- Commits end with the attribution lines the harness supplies.
- Tag `v0.1.0` at submission.

## 6. Assumptions and open items

- `vendor/engine-test-data` as a submodule assumes the repository layout seen on Day 0 item 2; the parity runner reads from a configurable path (`--engine-test-data`).

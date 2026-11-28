# Flagproof

> *Don't sample your flags. Prove them.*

Flagproof reads a live or exported Flagsmith environment document, encodes every segment rule, percentage split, override priority, and multivariate allocation into Z3 logic, and proves whether any possible user can hit a forbidden flag combination defined in `flagproof.yaml`. Whenever a violation is possible, Flagproof produces a concrete witness user, confirms it against Flagsmith's own `flagsmith-flag-engine`, and re-proves candidate fixes against your invariants and `keeps` constraints before a human signs off by pull request.

![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg) ![Python: 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)

---

## 1. The Problem

Feature-flag tools show which flags exist, not which **combinations** targeting rules make reachable. A sampled preview over 2,000 test users only checks those 2,000 rows (`demo/sample_check.py` reports 0 violations on the demo config). One user in ten thousand—such as an EU pro user who signed up in 2021 on build 420 landing in the right percentage split—can still receive `new_pricing=B` with `legacy_tax_rules=false`.

---

## 2. 60-Second Quickstart (Offline — No Flagsmith Account or LLM Needed)

```bash
git clone --recurse-submodules https://github.com/Monolithic-Dev/FlagProof.git
cd FlagProof
make install            # uv sync --all-extras && git submodule update --init --recursive

# Or install released package: pip install flagproof

# Run the offline demo verification & inspect the single-file HTML report
NO_BROWSER=1 make demo
```

Or run the CLI commands directly:

```bash
uv run python demo/sample_check.py   # 2,000 roster users: finds nothing
uv run flagproof verify --document demo/environment-document.json --invariants flagproof.yaml --out out --no-llm --roster demo/roster.json
uv run flagproof lint   --document demo/environment-document.json
uv run flagproof diff   --document demo/environment-document.json --change demo/agent_rollout_change.json --alternatives
uv run flagproof fix    --document demo/environment-document.json --finding F-0001 --no-llm
uv run flagproof explain --document demo/environment-document.json --traits '{"region":"EU","plan":"pro","signup_year":2021,"app_build":420}' --identifier fp-witness-000004
```

Expected demo result: `I-001` **VIOLATED** with witness `{region=EU, plan=pro, signup_year=2021, app_build=420, id=fp-witness-000004}` (confirmed by Flagsmith engine, 0 of 2,000 roster users), `I-002` and `I-003` **PROVED**, coverage `14 / 14` supported rules. Static sample output is committed at [`docs/sample-report.html`](docs/sample-report.html).

Live mode against a Flagsmith API (`ser.*` read key only):

```bash
export FLAGSMITH_SERVER_KEY=ser.xxxxx
export FLAGSMITH_API_URL=https://api.flagsmith.com
uv run flagproof verify --environment demo
```

---

## 3. How It Works

```mermaid
flowchart LR
    Doc["Flagsmith Environment Document\n(live API or JSON)"] --> Enc["Z3 Logic Encoder\n(operators, nesting, priorities, buckets)"]
    Yaml["flagproof.yaml\n(never / implies / keeps)"] --> Enc
    Enc --> Solver["Z3 Solver\n(bounded deterministic queries)"]
    Solver -->|UNSAT + 100% cone coverage| Proved["PROVED for every possible user"]
    Solver -->|UNSAT + unsupported rule in cone| Unknown["UNKNOWN (unsupported_rule)"]
    Solver -->|SAT| Witness["Concrete Witness Builder\n(traits + hashed identifier)"]
    Witness --> Oracle["flagsmith-flag-engine Replay"]
    Oracle -->|Confirmed| Violated["VIOLATED + Re-Proved Fix Candidates"]
    Oracle -->|Mismatch| Unconfirmed["UNCONFIRMED -> parity_bugs.jsonl"]
```

---

## 4. Trust Story

**Core rule:** *The LLM proposes, the solver disposes, the human signs.*

- **Real Engine Confirmation (`FR-07`):** Every witness returned by Z3 is replayed through `flagsmith-flag-engine`; unconfirmed witnesses never surface as confirmed violations.
- **Parity & Mutation Verified (`tests/parity/`, `scripts/mutation_check.py`):** `102 / 102` cases in Flagsmith's `engine-test-data` agree with `0` disagreements, and `5 / 5` targeted encoder mutants are killed.
- **Explicit Coverage & Honest Uncertainty (`NFR-04`):** Every output reports `rules_supported / rules_total`. Any invariant whose dependency cone touches an unsupported operator (`REGEX`, unsupported JSONPath) is downgraded to `UNKNOWN`, never claimed `PROVED`.
- **Deterministic Core (`NFR-03`):** Identical documents and invariants produce identical verdicts and witnesses (`scripts/determinism_check.sh`).

---

## 5. Agent & Human Sign-Off Boundary

| Capability | Autonomous Agent (MCP / CLI) | CI Check (`flagproof-check`) | Human via PR (`CODEOWNERS`) | CI Apply Job (`flagproof-apply`) |
|---|---|---|---|---|
| Verify, diff, explain, lint | Allowed (read-only `ser.*` key) | Runs on PR | Reviews output | Re-proves live env before write |
| Propose invariant (`propose-invariant`) | Draft only | Validated + author-guarded (`scripts/author_guard.py`) | Approves `flagproof.yaml` | Never writes invariants |
| Suggest / prove fix plan (`fixes/*.yaml`) | Proposes candidates; solver filters | Proves against live/doc state | Approves `fixes/**` | Re-proves, writes, re-verifies |
| Hold `FLAGSMITH_ADMIN_KEY` & mutate flags | **Never** | **Never** | Never needed locally | Only job with admin key; auto-rollbacks on failure |

---

## 6. Interfaces: CLI, MCP, GitHub Action & Watcher

### CLI Commands
`verify`, `diff`, `fix`, `prove`, `lint`, `explain`, `report`, `parity`, `propose-invariant`, `watch`, `apply`, `mcp`.

### MCP Server (Claude Code / Agents)
Connect over stdio (or HTTP via `flagproof mcp --http --port 8765`):

```bash
claude mcp add flagproof \
  --env FLAGSMITH_SERVER_KEY=ser.xxxxx \
  --env FLAGSMITH_API_URL=https://api.flagsmith.com \
  -- uvx flagproof mcp
```

Project `.mcp.json`:

```json
{
  "mcpServers": {
    "flagproof": {
      "command": "uvx",
      "args": ["flagproof", "mcp"],
      "env": {
        "FLAGSMITH_SERVER_KEY": "${FLAGSMITH_SERVER_KEY}",
        "FLAGSMITH_API_URL": "https://api.flagsmith.com"
      }
    }
  }
}
```

Recommended `CLAUDE.md` rule snippet:

```text
Before changing any Flagsmith flag, segment override or rollout, call flagproof_verify_change.
Never apply a change whose verdict is VIOLATED. If VIOLATED, read the witness and revise.
You cannot approve invariants; propose them with flagproof_propose_invariant and open a PR.
```

### GitHub Action (`.github/workflows/flagproof-check.yml`)

```yaml
name: flagproof
on:
  pull_request:
    paths: ["flagproof.yaml", "fixes/**"]
jobs:
  check:
    runs-on: ubuntu-latest
    permissions: {contents: read, pull-requests: write}
    steps:
      - uses: actions/checkout@v4
        with: {fetch-depth: 0}
      - uses: Monolithic-Dev/FlagProof@v0.1.0
        with:
          environment: demo
          server-key: ${{ secrets.FLAGSMITH_SERVER_KEY }}
```

### Continuous Watcher (`flagproof watch`)
Polls live Flagsmith environment documents (`WATCH_POLL_SECONDS`), validates optional HMAC-SHA256 webhooks (`flagproof/flagsmith/webhook.py`), deduplicates alerts by canonical SHA-256, and opens **draft** fix PRs without ever merging or writing rules directly.

---

## 7. Flagsmith Features Used

- Environment Document (`GET /api/v1/environment-document/` with `ser.*` key)
- Segments with nested `ALL` / `ANY` / `NONE` rule trees
- Segment feature overrides and integer priority resolution
- Multivariate feature options and percentage allocations
- `PERCENTAGE_SPLIT`, `MODULO`, `IN`, `IS_SET`, `IS_NOT_SET`, numeric/string comparisons
- Identity overrides tracking and exclusion notes
- `flagsmith-flag-engine` as the live replay oracle and parity suite (`vendor/engine-test-data`)
- Flagsmith Management API (`PATCH`/`PUT`/`POST` segment conditions & feature states in CI apply with rollback)
- Flagsmith webhooks (constant-time signature verification + rate limiting)
- MCP server (`flagproof mcp`) wrapping verification for AI agents

---

## 8. Limits & Known Issues

See [`docs/known-issues.md`](docs/known-issues.md) for full details:
- Unsupported operators (`REGEX`, unsupported JSONPath) downgrade affected invariants to `UNKNOWN`.
- Identity overrides are counted in coverage notes rather than eliminated by trait-level proofs.
- Environments with v2 feature versioning are rejected safely (`UsageError`) rather than mis-applied.

---

## 9. Related Work

Sample-based flag previews and runtime MCP approval gateways solve complementary halves of the safety problem (checking known test users or blocking unauthorized tool calls). Flagproof statically and exhaustively proves **all possible trait combinations and percentage buckets** against Flagsmith's targeting semantics before changes reach production.

---

## 10. Project Info, AI Use Disclosure & License

- **Hackathon Track:** Flagsmith x WeMakeDevs "Toggle Wars" — Track 02 (AI Agents and Feature Flags)
- **Repository:** https://github.com/Monolithic-Dev/FlagProof
- **AI Use:** Built with AI coding assistant support under human architecture, specification, parity testing, and code review; optional runtime LLM features (`Policy Writer`, `Fixer`, `Explainer`) use alias-isolated prompts and never bypass solver verification or PR sign-off.
- **License:** [MIT](LICENSE)

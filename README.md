# Flagproof

> *Don't sample your flags. Prove them.*

[![Status](docs/sample-badge.svg)](docs/sample-report.html) ![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg) ![Python: 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)

Everyone else makes AI agents better at **asking**. Flagproof makes the agent unable to be **wrong silently**.  
**Core principle:** *The LLM proposes, the solver disposes, the human signs.*

Start with [`JUDGES.md`](JUDGES.md) for the 60-second offline walkthrough, or open static outputs directly: [`docs/sample-report.html`](docs/sample-report.html) · [`docs/sample-atlas.html`](docs/sample-atlas.html).

---

## 1. The Problem

Feature-flag tools show which flags exist, not which **combinations** targeting rules make reachable. A sampled preview over 2,000 test users only sees those 2,000 rows (`demo/sample_check.py` finds **0 violations** on the demo config). Yet one user landing where four segments overlap (`beta_pro`, `eu_legacy_retired`, `eu_users`, `mobile_modern`) receives `new_pricing=B` with `legacy_tax_rules=false` (`I-001 VIOLATED`).

---

## 2. 60-Second Quickstart (Offline — No Keys or LLM Needed)

> 🌐 **Live Web Demo & Visual Showcase**: [https://monolithic-dev.github.io/FlagProof/](https://monolithic-dev.github.io/FlagProof/) — Explore the interactive proof simulator, embedded HTML reports, and Claude Code Interlock visualizer directly in your browser.

```bash
git clone --recurse-submodules https://github.com/Monolithic-Dev/FlagProof.git
cd FlagProof
make install            # uv sync --all-extras && git submodule update --init --recursive

# Run offline verification & open static witness report
NO_BROWSER=1 make demo

# Launch interactive web UI locally
make ui
```

Try the flagship commands offline against `demo/environment-document.json`:

```bash
uv run python demo/sample_check.py                         # 2,000 roster users: finds nothing
uv run flagproof verify --document demo/environment-document.json --invariants flagproof.yaml --no-llm --roster demo/roster.json
uv run flagproof atlas  --document demo/environment-document.json --format text
uv run flagproof diff   --document demo/environment-document.json --change demo/agent_rollout_change.json --alternatives
uv run flagproof fix    --document demo/environment-document.json --finding F-0001 --no-llm
uv run flagproof preflight --experiment demo/experiment-checkout-cta.yaml --document demo/environment-document.json
uv run flagproof ramp   --plan demo/ramp-beta-pro.yaml --document demo/environment-document.json
uv run flagproof ask    "Can an EU free user ever get bulk_discount?" --document demo/environment-document.json --no-llm
uv run flagproof why-not --feature recs_v2 --state enabled --traits '{"region":"US","plan":"free","app_build":399,"is_internal":false}' --document demo/environment-document.json
uv run flagproof collide demo/changes/X.json demo/changes/Y.json --document demo/environment-document.json
uv run flagproof bundle --document demo/environment-document.json --out out/bundle
uv run flagproof bundle verify out/bundle
uv run python scripts/demo_interlock.py                     # Demo Claude Code Interlock safety gate without Claude Code
uv run flagproof verify --document demo/unsupported-operator.json --invariants flagproof.yaml --no-llm  # Honest UNKNOWN
```

### Try Bug-Class Examples (`examples/`)
```bash
uv run flagproof verify --document examples/01-shadowed-override/env.json --invariants examples/01-shadowed-override/flagproof.yaml --no-llm
uv run flagproof verify --document examples/02-priority-order-bug/env.json --invariants examples/02-priority-order-bug/flagproof.yaml --no-llm
uv run flagproof verify --document examples/03-percentage-split-overlap/env.json --invariants examples/03-percentage-split-overlap/flagproof.yaml --no-llm
```

---

## 3. How Flagproof Uses Flagsmith

| Flagsmith Surface | How Flagproof Uses It |
|---|---|
| Environment Document (`ser.*` read key) | Source of truth fetched live or loaded from offline snapshots |
| `flagsmith-flag-engine` (`11.1.2`) & `engine-test-data` | Oracle: every witness & counterfactual is replayed; `102/102` parity cases agree |
| Segments, `ALL`/`ANY`/`NONE` rule trees & operators | Encoded into Z3 logic; unsupported operators downgrade `PROVED` to `UNKNOWN` |
| Segment Overrides & Priorities | First-match semantics, shadowed overrides, collision merge orders, culprit bisect |
| Multivariate & `PERCENTAGE_SPLIT` | Bucket intervals, symbolic single-query ramp pre-proof, experiment arm intervals |
| Identities & Traits | Witness generation, `explain`, and minimal `why-not` counterfactuals (identifiers hashed) |
| Management API | CI-only `flagproof apply` (`FLAGSMITH_ADMIN_KEY`) with pre-reproof, post-verify, and auto-rollback |
| Webhooks | `flagproof watch` receiver with constant-time HMAC-SHA256 verification and rate limiting |
| **Official Flagsmith MCP** | **Interlock** (`PreToolUse` hook) intercepts write tools, denies unsafe writes with witnesses, and asks humans with receipts |
| **Experiments** | **Experiment Pre-flight** (`E1`..`E4`) proves arm invariants, reachability, and override-pinned cohorts before launch |

---

## 4. Architecture & Trust Story

```mermaid
flowchart LR
    Agent["AI Agent / PR / CLI"] --> Hook["Interlock Hook (never emits allow)"]
    Doc["Flagsmith Env Doc + flagproof.yaml"] --> Enc["Z3 Encoder (rule coverage tracked)"]
    Hook --> Enc
    Enc --> Solver["Z3 + cvc5 Second-Solver Recheck"]
    Solver -->|SAT| Oracle["flagsmith-flag-engine Replay"]
    Oracle -->|Confirmed| Deny["VIOLATED / Deny + Witness + Safe Fix Candidates"]
    Solver -->|UNSAT + 100% cone| Ask["PROVED -> Receipt + Tier T0..T3 -> Human Sign-Off"]
    Solver -->|Unsupported in cone| Unk["UNKNOWN (unsupported_rule)"]
```

- **Witness Replay & Parity:** Every violation witness and `why-not` suggestion is replayed through `flagsmith-flag-engine`. `102/102` cases in `vendor/engine-test-data` agree with `0` disagreements, and `5/5` targeted encoder mutants are killed (`scripts/mutation_check.py`).
- **Second-Solver Recheck (`cvc5==1.4.2`):** `flagproof bundle` exports standard SMT-LIB 2.6 queries and re-verifies every query independently with **cvc5** (`5/5` demo queries agree). Solver agreement does not replace engine parity, which is why we run both.
- **Reachable-State Atlas:** On the demo config (`5` features), only **16 of 32** combinations are reachable; the `I-001` violation sits at **overlap depth 4** (missed by per-segment tests), and fix `C1` removes that exact state (`15` remaining).
- **Bench-lite (16 Realistic Agent Proposals):** On the fixed demo environment (`S1`), Flagproof cleanly blocks **7/7** unsafe proposals (`5` invariant violations, `2` keep regressions: `B04`, `B07`, `B08`, `B09`, `B13`, `B14`, `B15`) and classifies safe changes across tiers **T0** (`2`), **T1** (`1`), and **T2** (`6`). Running static single-snapshot invariant evaluation against the `2,000`-user demo roster fails to catch the `2` preservation regressions (`B14`, `B15`) as well as missing the unfixed base `I-001` bug (`0` of `2,000`).

---

## 5. Agent Interlock, Risk Tiers (`T0`..`T3`), & Sign-Off Boundary

Opening this repo in Claude Code loads [`.claude/settings.json`](.claude/settings.json) (`PreToolUse` hook running `flagproof interlock`) and [`.claude/skills/flagproof/SKILL.md`](.claude/skills/flagproof/SKILL.md).

| Capability | Autonomous Agent (MCP / Interlock) | CI Check (`flagproof-check`) | Human via PR (`CODEOWNERS`) | CI Apply Job (`flagproof-apply`) |
|---|---|---|---|---|
| Read / verify / ask / atlas / preflight / ramp / collide | Allowed (read-only `ser.*`) | Runs on PR + SARIF bundle | Reviews findings & receipts | Re-proves live env before write |
| Write through Flagsmith MCP | **Denied** if `VIOLATED`; **Asks human** with `receipt_id` & tier if `PROVED` (never emits `allow`) | Validates changed plans | Approves `fixes/**` | Re-proves live env |
| Approve `flagproof.yaml` or `fixes/` | **Blocked** (`scripts/author_guard.py`) | Enforces bot guard | Approves via PR | Never edits policy |
| Hold `FLAGSMITH_ADMIN_KEY` & mutate flags | **Never** | **Never** | Never needed locally | Only job with admin key; auto-rollbacks on failure |

**Tiers:** **T0** provable no-op (`NO_CHANGE`), **T1** shrinking risky exposure (`CONTRACTING`), **T2** expanding/mixed exposure (`EXPANDING` — code-owner review), **T3** blocked (`VIOLATED`/`UNKNOWN` — cannot be approved).

---

## 6. MCP Setup (9 Read-Only Tools)

```bash
claude mcp add flagproof \
  --env FLAGSMITH_SERVER_KEY=ser.xxxxx \
  --env FLAGSMITH_API_URL=https://api.flagsmith.com \
  -- uvx flagproof mcp
```

Tools: `flagproof_list_invariants`, `flagproof_verify_change`, `flagproof_explain_user`, `flagproof_suggest_fix`, `flagproof_propose_invariant`, `flagproof_preflight_experiment`, `flagproof_ramp_check`, `flagproof_ask`, `flagproof_collide`.

---

## 7. Honest Limits & Pinned Versions

- **Pinned Versions:** Python `>=3.11`, `z3-solver==5.4.1.0`, `cvc5==1.4.2`, `flagsmith-flag-engine==11.1.2`, `mcp==2.3.0`, `anthropic==2.14.0`, `pydantic==2.14.4`.
- **What Is Not Covered:** Operators marked unsupported (`REGEX`, unsupported JSONPath) downgrade affected proofs to `UNKNOWN`; identity overrides are listed in coverage notes rather than eliminated by general trait proofs; Claude Code Interlock covers Flagsmith MCP writes inside Claude Code sessions (other channels are covered by `flagproof watch` + apply-time re-proof); proof bundle `attestation.json` and `flagproof.receipt/1` are hash-bound (unsigned). Experiment pre-flight reports *"who can ever be served each arm"* within modelled override semantics. See [`docs/known-issues.md`](docs/known-issues.md) and [`docs/edge-case-status.md`](docs/edge-case-status.md).

---

## 8. Related Work & Hackathon Info

Sample-based flag previews and generic MCP approval gateways address runtime traffic visibility or workflow gating. Flagproof statically proves Flagsmith rule state across all reachable combinations before changes ship.

- **Track:** Flagsmith x WeMakeDevs "Toggle Wars" — Track 02 (AI Agents and Feature Flags)
- **Module Walkthrough (Rule 7):** [`docs/modules.md`](docs/modules.md)
- **AI Use Disclosure:** Built with AI coding assistant support under human architecture, parity gates, and code review; optional runtime LLM features use structural alias isolation and never bypass solver verification or PR sign-off.
- **License:** [MIT](LICENSE)

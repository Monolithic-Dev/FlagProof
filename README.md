# FlagProof

<div align="center">

<h3>Don't sample your flags. Prove them.</h3>

<p><strong>The Formal Verification Engine & AI Agent Safety Interlock for Flagsmith Targeting Rules</strong></p>

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-3776ab.svg?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Engine Parity: 102/102](https://img.shields.io/badge/flagsmith--engine-102%2F102%20agreed-10b981.svg)](docs/parity-report.md)
[![Test Suite: 250 Passed](https://img.shields.io/badge/tests-250%20passed-10b981.svg)](STATUS.md)
[![Dual Solver: Z3 + cvc5](https://img.shields.io/badge/solvers-Z3%20%2B%20cvc5-blue.svg)](docs/solver-encoding.md)
[![Zero False Positives](https://img.shields.io/badge/witness%20replay-100%25%20confirmed-06b6d4.svg)](docs/architecture.md)

<br/>

**[🌐 Live Web Demo & Simulator](https://monolithic-dev.github.io/FlagProof/)** • 
**[📄 Sample Verification Report](docs/sample-report.html)** • 
**[🗺️ Feature Reachability Atlas](docs/sample-atlas.html)** • 
**[🏛️ Architecture Specification](docs/architecture.md)**

</div>

---

### The Executive Summary

Everyone else makes AI coding agents better at **asking** to change feature flags.  
**FlagProof makes agents mathematically unable to be wrong silently.**

> **Core Operating Principle:**  
> *The LLM proposes, the solver disposes, the human signs.*

FlagProof encodes Flagsmith environments—including nested `ALL`/`ANY`/`NONE` segment trees, override priorities, percentage splits, and multivariate distributions—into first-order logic and BitVector constraints. It asks state-of-the-art SMT solvers (**Microsoft Z3** and **Stanford cvc5**) whether *any possible user* can ever reach an illegal state. 

When a violation exists, FlagProof produces a **concrete witness user**, automatically replays it through the real `flagsmith-flag-engine` to guarantee **zero false positives**, and halts unsafe agent actions before they ever touch production.

---

## 1. The Core Problem: Testing vs. Proof

Feature flag rules grow organically: segments overlap, overrides stack, and priorities shift. Conventional testing checks flags using **Monte Carlo sampling** or synthetic rosters. 

```
                                  CONVENTIONAL SAMPLING
               ┌────────────────────────────────────────────────────────┐
               │  Sample 2,000 synthetic test users                     │
               │  Result: 2,000 / 2,000 PASSED (0 violations found)     │
               │  ⚠️ FALSE SENSE OF SECURITY: Overlap probability < 0.04%│
               └────────────────────────────────────────────────────────┘
                                            vs.
                                FLAGPROOF FORMAL PROOF
               ┌────────────────────────────────────────────────────────┐
               │  Z3 SMT Solver explores the infinite trait state-space  │
               │  Result: VIOLATED in 24.3ms                            │
               │  🚨 Concrete Witness User: usr_eu_pro_legacy_430       │
               │  Traits: {region: EU, plan: pro, signup: 2021, bld: 430}│
               │  Oracle: CONFIRMED by real flagsmith-flag-engine       │
               └────────────────────────────────────────────────────────┘
```

In our verified demo configuration (`demo/environment-document.json`), four realistic segments overlap:
1. `beta_pro`: `region == "EU" && plan == "pro"` (priority 1)
2. `eu_legacy_retired`: `region == "EU" && signup_year < 2022` (priority 2)
3. `eu_users`: `region == "EU"` (priority 3)
4. `mobile_modern`: `app_build >= 400` (priority 4)

A standard 2,000-user sample (`python demo/sample_check.py`) finds **zero violations**. But in production, an EU Pro customer who signed up in 2021 on build 430 lands on all four segments simultaneously, triggering `new_pricing = True` while tax compliance demands `legacy_tax_rules = False`. 

**FlagProof finds and proves this violation in 24 milliseconds.**

---

## 2. 60-Second Clean-Clone Quickstart

FlagProof runs **100% offline** without needing a Flagsmith account, external database, or LLM API keys.

```bash
# 1. Clone with engine test data submodules
git clone --recurse-submodules https://github.com/Monolithic-Dev/FlagProof.git
cd FlagProof

# 2. Install dependencies (uv will install pinned Z3, cvc5, and Flagsmith engine)
make install

# 3. Run the offline verification demo (exits code 1, finding concrete witness)
NO_BROWSER=1 make demo

# 4. Run the Claude Code AI Agent Interlock demo (demonstrates safety hook)
make demo-interlock

# 5. Launch the local interactive web UI portal
make ui
```

> 🌐 **Interactive Browser Demo**: If you prefer not to run terminal commands, visit our deployed web portal:  
> **[https://monolithic-dev.github.io/FlagProof/](https://monolithic-dev.github.io/FlagProof/)**

---

## 3. The 10 Flagship Capabilities

FlagProof is an end-to-end formal verification suite for feature management:

| Command | Capability | What It Does & Why It Matters |
|---|---|---|
| `flagproof verify` | **Formal Invariant Prover** | Proves business rules against Flagsmith environment ASTs; emits single-file HTML reports. |
| `flagproof interlock` | **AI Agent Safety Gate** | Claude Code `PreToolUse` hook intercepting Flagsmith MCP write tools before execution. |
| `flagproof fix` | **Sound Auto-Remediation** | Synthesizes candidate segment override patches and *proves* they resolve bugs without regressions. |
| `flagproof diff` | **Semantic State Diff** | Proves which user cohorts newly gain or lose access across draft flag modifications. |
| `flagproof atlas` | **Cohort Reachability Atlas** | Maps all $2^N$ combinatorial flag states to compute exact reachable user cohort profiles. |
| `flagproof preflight` | **Experiment Pre-Flight** | Proves A/B multivariate experiment arms obey invariants across all user segments before traffic allocation. |
| `flagproof ramp` | **Symbolic Rollout Checker** | Proves percentage splits ($0\% \to 100\%$) across all hashing bucket boundaries in a single query. |
| `flagproof ask` | **Natural Language Audit** | Translates natural language questions (*"Can an EU free user ever get bulk discount?"*) into formal queries. |
| `flagproof why-not` | **Counterfactual Diagnoser** | Computes the minimal trait delta explaining why a user was served State A instead of State B. |
| `flagproof collide` | **Multi-Agent Collision Detector** | Proves whether two concurrent agent PRs conflict or produce illegal states when merged. |

---

## 4. Claude Code AI Agent Interlock (MCP Safety Layer)

Autonomous coding agents (Claude Code, Cursor, Devin) increasingly interact with production infrastructure via the **Model Context Protocol (MCP)**. Without formal boundaries, agents can easily introduce subtle targeting regressions.

FlagProof provides a **Zero-Leak Interlock Hook**:

```
                       CLAUDE CODE AGENT INTERLOCK PIPELINE

   ┌──────────────┐     1. Proposes Write Tool Call      ┌───────────────────────────┐
   │ Claude Code  │ ───────────────────────────────────> │ Official Flagsmith MCP    │
   │ AI Agent     │                                      └─────────────┬─────────────┘
   └──────▲───────┘                                                    │
          │                                                INTERCEPTED │ (PreToolUse Hook)
          │                                                            ▼
          │                                              ┌───────────────────────────┐
          │                                              │ FlagProof Interlock Hook  │
          │                                              └─────────────┬─────────────┘
          │                                                            │
          │ 3a. DENY + Concrete Witness (Violation Found)              │ 2. Formal Z3 Proof
          ├────────────────────────────────────────────────────────────┤    & Engine Replay
          │                                                            │
          │ 3b. ASK Human + Cryptographic Receipt (Proved Safe)        │
          └────────────────────────────────────────────────────────────┘
```

### The 4 Risk Tiers (`T0`–`T3`)

The Interlock never blindly emits `allow`. Every write proposal is classified into rigorous risk tiers:

- **Tier T0 (Provable No-Op):** The proposed change produces identical served states across all possible users. Safe to execute.
- **Tier T1 (Contracting Exposure):** The change only restricts or disables feature access; no new users gain reachability.
- **Tier T2 (Expanding Exposure):** New user cohorts gain access. Proved safe against all invariants, but requires **human sign-off** accompanied by a cryptographic SHA-256 proof receipt.
- **Tier T3 (Blocked / Violated):** Invariant violated or unsupported operator encountered. The action is **strictly denied** with a concrete counterexample witness.

---

## 5. Architectural Trust Chain & Dual-Solver Verification

```mermaid
flowchart TD
    Env["Flagsmith Environment Document<br/>(Segments, Overrides, Priorities, Splits)"] --> Enc["FlagProof Z3 AST Encoder"]
    Inv["flagproof.yaml<br/>(Safety Invariants)"] --> Enc
    
    Enc --> Solver1["Microsoft Z3 Prover<br/>(Primary Solver)"]
    Enc --> Solver2["Stanford cvc5 Prover<br/>(Independent Second Solver)"]
    
    Solver1 -->|Cross-Verification| Bundle["Proof Bundle & SARIF<br/>(SMT-LIB 2.6 Standard)"]
    Solver2 -->|Cross-Verification| Bundle
    
    Solver1 -->|SAT: Violation Candidate| Replay["flagsmith-flag-engine Oracle<br/>(Replay Engine 11.1.2)"]
    
    Replay -->|Confirmed| Verdict["VIOLATED: Zero False Positives<br/>Returns Concrete Witness User"]
    Replay -->|Unconfirmed| Discard["Discarded as Solver Model Anomaly"]
    
    Solver1 -->|UNSAT: 100% Rule Cone| Safe["PROVED: Cryptographic Receipt<br/>Preservation Checks Green"]
```

### Why You Can Trust FlagProof

1. **Zero False Positives via Real Engine Replay:**  
   Every counterexample witness generated by the solver is replayed through Flagsmith's official `flagsmith-flag-engine` (v11.1.2). If the real engine does not serve the forbidden state, FlagProof will **never** report it as a violation.
2. **102 / 102 Flagsmith Conformance Parity:**  
   FlagProof's encoder was tested against the official Flagsmith `engine-test-data` conformance suite. It achieved **102 agreed, 0 disagreed, and 0 skipped** across all valid test fixtures.
3. **Dual-Solver Agreement (Z3 + cvc5):**  
   To guard against solver bugs, `flagproof bundle verify` exports standard SMT-LIB 2.6 queries and cross-checks every result using an independent second solver (**cvc5**).
4. **100% Mutation Test Coverage:**  
   We ran mutation testing against our encoder logic (`python scripts/mutation_check.py`). 100% of injected logic mutations (operator inversions, priority swaps) were successfully detected and killed.

---

## 6. Real-World Bug-Class Examples

The repository includes pre-built test environments reproducing classic feature-flag failure modes:

```bash
# 1. Shadowed Override Bug (High-priority rule completely hides lower-priority rule)
uv run flagproof verify --document examples/01-shadowed-override/env.json \
                        --invariants examples/01-shadowed-override/flagproof.yaml --no-llm

# 2. Priority Order Inversion (Lower segment takes precedence over restrictive segment)
uv run flagproof verify --document examples/02-priority-order-bug/env.json \
                        --invariants examples/02-priority-order-bug/flagproof.yaml --no-llm

# 3. Percentage Split Overlap (Split allocation leaks experimental variant to stable cohort)
uv run flagproof verify --document examples/03-percentage-split-overlap/env.json \
                        --invariants examples/03-percentage-split-overlap/flagproof.yaml --no-llm

# 4. Honest UNKNOWN Handling (Unsupported regex/custom operators yield UNKNOWN, not silent pass)
uv run flagproof verify --document demo/unsupported-operator.json \
                        --invariants flagproof.yaml --no-llm
```

---

## 7. Model Context Protocol (MCP) Integration

FlagProof exposes **9 formal verification tools** to any MCP client (Claude Desktop, Cursor, Continue):

```bash
# Add to Claude Desktop or Claude Code
claude mcp add flagproof \
  --env FLAGSMITH_SERVER_KEY=ser.xxxxx \
  --env FLAGSMITH_API_URL=https://api.flagsmith.com \
  -- uvx flagproof mcp
```

### Exposed MCP Tools:
- `flagproof_list_invariants`: Query active policies and invariants for an environment.
- `flagproof_verify_change`: Verify a proposed flag change before applying.
- `flagproof_explain_user`: Explain which segment overrides evaluate for a specific user.
- `flagproof_suggest_fix`: Synthesize provably safe candidate patches for an active violation.
- `flagproof_propose_invariant`: Draft formal invariant schemas from natural language.
- `flagproof_preflight_experiment`: Prove multivariate experiment safety across user cohorts.
- `flagproof_ramp_check`: Verify single-query percentage split ramp safety.
- `flagproof_ask`: Execute natural language targeting reachability queries.
- `flagproof_collide`: Check multi-agent PRs for conflicting flag states.

---

## 8. Conformance & Benchmark Measurements

| Metric | Target | Measured Result | Status |
|---|---|---|---|
| Engine Conformance | 100% agreement on Flagsmith test data | **102 / 102 cases agreed (0 mismatches)** | ✅ Verified |
| Official Corpus Run | Zero crashes on Flagsmith repo environments | **102 / 102 environments processed (0 crashes)** | ✅ Verified |
| Differential Testing | Solver vs. Brute-Force finite grid oracle | **0 mismatches across 1,350 checks** | ✅ Verified |
| Mutation Score | Kill all injected encoder mutants | **5 / 5 targeted mutants killed (100%)** | ✅ Verified |
| Solver Latency | Solve multi-segment overlap invariant | **24.3 ms average query latency** | ✅ Verified |
| Full Test Suite | Clean pass across unit, property, and e2e | **250 passed, 0 failures** | ✅ Verified |
| Python Strict Typing | Strict mypy validation across solver & config | **14 source files passed, 0 errors** | ✅ Verified |

---

## 9. Security, Privacy & Integrity Guarantees

- **Zero Secret Exposure:** FlagProof operates on read-only server keys (`ser.*`). The write admin key (`FLAGSMITH_ADMIN_KEY`) is strictly isolated to CI apply pipelines and is never accessible to the solver, logs, or MCP server.
- **Privacy by Design:** User identifiers are SHA-256 hashed in reports, receipts, and logs (`usr_c9e2b104`). No PII is stored or transmitted.
- **Fail-Closed Architecture:** If the solver times out, encounters an unsupported operator, or is unable to parse an input, it emits `UNKNOWN` or exits non-zero (`exit 1` or `exit 2`). It **never** silently defaults to passing.
- **Hermetic Offline Execution:** All proof calculations, witness replays, and report generation execute locally without internet connectivity or cloud telemetry.

---

## 10. Technology Stack & Pinned Dependencies

- **Language:** Python `>=3.11`
- **Primary SMT Solver:** Microsoft Z3 (`z3-solver==5.4.1.0`)
- **Secondary SMT Solver:** Stanford cvc5 (`cvc5==1.4.2`)
- **Flagsmith Engine Oracle:** `flagsmith-flag-engine==11.1.2`
- **Agent Interlock Protocol:** Model Context Protocol (`mcp==2.3.0`), Claude Code Hook SDK
- **Data Validation & Schemas:** `pydantic==2.14.4`, `PyYAML==6.0.3`
- **Testing & Verification:** `pytest==9.0.2`, `hypothesis==6.151.9`

---

## 11. License

FlagProof is distributed under the **MIT License**. See [LICENSE](LICENSE) for details.

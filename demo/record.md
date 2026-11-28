# Flagproof 3-Minute Demo Storyboard (`demo/record.md`)

**Target duration:** ~2:50 – 3:00  
**Tagline:** *Don't sample your flags. Prove them.*

## Act 1 — The Sampling Blind Spot (0:00 – 0:45)

- **Show:** `demo/sample_check.py` running against the 2,000-user demo roster (`demo/roster.json`).
- **Command:**
  ```bash
  uv run python demo/sample_check.py
  ```
- **Say:** "A 2,000-user preview checks every user in our test roster against Flagsmith's engine and finds **zero violations** — everything looks green."

## Act 2 — Exhaustive Proof, Witness & Real-Engine Replay (0:45 – 1:40)

- **Show:** Run `make demo` (or `flagproof verify --document demo/environment-document.json --invariants flagproof.yaml --out out --no-llm --roster demo/roster.json`) and open `out/report.html` (copy committed at `docs/sample-report.html`).
- **Point out:**
  - **I-001 VIOLATED** (`confirmed by the Flagsmith engine`) with concrete witness (`region=EU`, `plan=pro`, `signup_year=2021`, `app_build=420`, deterministic `id=fp-witness-000004` hitting exact hash buckets) — missed by all 2,000 roster users.
  - **I-002** & **I-003** **PROVED for every possible user**, with explicit coverage (`14 of 14 rules supported`).

## Act 3 — Proved Fixes & Keep Constraints (1:40 – 2:20)

- **Show:** `flagproof fix` and `flagproof diff` on an AI agent rollout change.
- **Commands:**
  ```bash
  uv run flagproof fix --document demo/environment-document.json --finding F-0001 --no-llm
  uv run flagproof diff --document demo/environment-document.json --change demo/agent_rollout_change.json --alternatives
  ```
- **Point out:** Fix `C1` (`eu_legacy_retired` -> `control`) is **ACCEPTED** (proves I-001..I-003 AND preserves K-001/K-002), while `C3` is **REJECTED** with concrete keep witness (`K-002`). Show the MCP loop (`flagproof mcp`) checking `demo/agent_rollout_change.json` -> `VIOLATED` -> `agent_rollout_change.corrected.json` -> `PROVED`.

## Act 4 — Human Sign-Off Boundary & Safe Apply (2:20 – 3:00)

- **Show:** `.github/CODEOWNERS`, `scripts/author_guard.py`, `.github/workflows/flagproof-apply.yml`, and `demo/watch_demo.sh`.
- **Say:** "Agents can propose invariants (`flagproof_propose_invariant`) and verify changes via MCP, but **only humans approve `flagproof.yaml` and `fixes/` via pull request**, and **only CI's gated apply job holds `FLAGSMITH_ADMIN_KEY`** with automatic rollback on stale state or post-apply failure."
- **Take note:** Record clean 1080p audio take + local backup before Hackathon submission deadline (Nov 29 17:00 IST).

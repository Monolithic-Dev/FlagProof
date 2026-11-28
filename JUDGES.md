# For Judges: 60 Seconds

## 1. Run It Offline (No API Keys or LLM Needed)

```bash
git clone --recurse-submodules https://github.com/Monolithic-Dev/FlagProof.git
cd FlagProof
make install
NO_BROWSER=1 make demo
```

## 2. Try Core Commands

```bash
uv run python demo/sample_check.py                         # 2,000 roster users: finds 0 bugs
uv run flagproof verify --document demo/environment-document.json --invariants flagproof.yaml --no-llm
uv run flagproof atlas  --document demo/environment-document.json --format text
uv run flagproof ask "Can an EU free user ever get bulk_discount?" --document demo/environment-document.json --no-llm
uv run flagproof preflight --experiment demo/experiment-checkout-cta.yaml --document demo/environment-document.json
uv run flagproof ramp --plan demo/ramp-beta-pro.yaml --document demo/environment-document.json
uv run flagproof bundle --document demo/environment-document.json --out out/bundle
uv run flagproof bundle verify out/bundle
uv run flagproof verify --document demo/unsupported-operator.json --invariants flagproof.yaml --no-llm  # honest UNKNOWN (13/14)
uv run python scripts/demo_interlock.py                     # X3: Interlock deny/ask/read without Claude Code
```

Or open the pre-generated single-file HTML report directly in any browser: [`docs/sample-report.html`](docs/sample-report.html).

## 3. Agent Interlock Safety Gate

Opening this repo in Claude Code activates [`.claude/settings.json`](.claude/settings.json), which installs `flagproof interlock` as a fail-closed `PreToolUse` hook on Flagsmith MCP writes (`mcp__flagsmith__.*`) and direct `Bash` Management API mutations, alongside the project workflow skill [`.claude/skills/flagproof/SKILL.md`](.claude/skills/flagproof/SKILL.md).

## 4. What Is Proved vs. Trusted

- **Proved:** All invariants over modelled Flagsmith operators for every possible trait vector & percentage bucket (`14 / 14` demo rules covered); queries are also independently re-checked by **cvc5** (`flagproof bundle verify`).
- **Trusted:** Flagsmith's own engine (`flagsmith-flag-engine`) acts as the oracle confirming every witness and passing `102 / 102` `engine-test-data` parity checks.
- **Honest Limits:** Operators marked unsupported downgrade `PROVED` to `UNKNOWN`; dashboard edits outside hooks are caught by `flagproof watch` + structural/culprit `bisect`; receipts are hash-bound (unsigned). See [`docs/modules.md`](docs/modules.md) and [`docs/known-issues.md`](docs/known-issues.md).

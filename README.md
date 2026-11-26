# FlagProof

> *Don't sample your flags. Prove them.*

Formal verification for Flagsmith feature flags: encodes targeting rules as Z3 logic, proves invariants for every possible user, confirms witnesses with Flagsmith's real engine, and enforces human sign-off.

## Quick Setup (with `uv`)

Requires Python 3.11+ and [`uv`](https://docs.astral.sh/uv/).

```bash
git clone --recurse-submodules https://github.com/Monolithic-Dev/FlagProof.git
cd FlagProof
uv sync --all-extras
```

## Verify Setup

```bash
uv run flagproof --version
uv run python scripts/day0_checks.py
uv run ruff check .
uv run mypy --strict src/flagproof/solver src/flagproof/config
uv run pytest -q
```

## Specifications

Full architecture, solver encoding, invariant grammar, and phase build plans live under [`docs/`](docs/readme.md).

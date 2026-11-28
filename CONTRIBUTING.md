# Contributing to Flagproof

1. Install dependencies and submodules: `make install` (`uv sync --all-extras && git submodule update --init --recursive`).
2. Run formatting, lint, strict type-checking, and tests before opening a PR:
   ```bash
   uv run ruff format --check src tests scripts
   uv run ruff check .
   uv run mypy --strict src/flagproof/solver src/flagproof/config
   uv run pytest -q
   ```
3. Keep `FLAGSMITH_ADMIN_KEY` isolated to `src/flagproof/apply/` and `src/flagproof/flagsmith/writer.py` (enforced by `test_import_rules.py` and `test_key_separation.py`).
4. Never downgrade an unsupported operator to `PROVED`; invariants touching unsupported rules must return `UNKNOWN`.

.PHONY: install day0 demo gate-parity gate-scene1 gate-product gate-freeze lint

install:
	uv sync --all-extras
	git submodule update --init --recursive

day0:
	uv run python scripts/day0_checks.py

demo:
	@echo "not implemented yet (phase 6)" && exit 1

gate-parity:
	uv run pytest tests/parity -q
	uv run flagproof parity

gate-scene1:
	@echo "not implemented yet (phase 4)" && exit 1

gate-product:
	@echo "not implemented yet (phase 6)" && exit 1

gate-freeze:
	@echo "not implemented yet (phase 9)" && exit 1

lint:
	uv run ruff check .
	uv run mypy --strict src/flagproof/solver src/flagproof/config

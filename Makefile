.PHONY: install day0 demo gate-parity gate-scene1 gate-product gate-freeze lint

PYTHON ?= python3

install:
	$(PYTHON) -m venv .venv
	.venv/bin/pip install -e ".[dev,watch]"
	git submodule update --init --recursive

day0:
	python scripts/day0_checks.py

demo:
	@echo "not implemented yet (phase 6)" && exit 1

gate-parity:
	@echo "not implemented yet (phase 3)" && exit 1

gate-scene1:
	@echo "not implemented yet (phase 4)" && exit 1

gate-product:
	@echo "not implemented yet (phase 6)" && exit 1

gate-freeze:
	@echo "not implemented yet (phase 9)" && exit 1

lint:
	ruff check .
	mypy --strict src/flagproof/solver src/flagproof/config

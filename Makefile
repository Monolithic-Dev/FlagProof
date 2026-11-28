.PHONY: install day0 demo gate-parity gate-scene1 gate-product gate-freeze lint

install:
	uv sync --all-extras
	git submodule update --init --recursive

day0:
	uv run python scripts/day0_checks.py

demo:
	-uv run flagproof verify --document demo/environment-document.json --invariants flagproof.yaml --out out --no-llm --roster demo/roster.json
	uv run python -c "import os, pathlib, webbrowser; p = pathlib.Path('out/report.html').resolve(); print('Report:', p); os.getenv('NO_BROWSER') == '1' or webbrowser.open(p.as_uri())"

gate-parity:
	uv run pytest tests/parity -q
	uv run flagproof parity

gate-scene1:
	uv run pytest tests/e2e/test_scene1.py -q

gate-product:
	uv run pytest tests/e2e -q -k "not watcher"

gate-freeze:
	uv run ruff format --check src tests scripts
	uv run ruff check .
	uv run mypy --strict src/flagproof/solver src/flagproof/config
	uv run pytest tests/unit tests/e2e tests/parity tests/agents tests/perf -q
	HYPOTHESIS_PROFILE=gate uv run pytest tests/property -q
	uv run python scripts/mutation_check.py

lint:
	uv run ruff check .
	uv run mypy --strict src/flagproof/solver src/flagproof/config

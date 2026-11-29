.PHONY: install day0 demo demo-interlock corpus gate-parity gate-scene1 gate-product gate-upgrades-a gate-upgrades-b bench bundle gate-freeze lint ui

ui:
	uv run python -c "import os, webbrowser; os.getenv('NO_BROWSER') == '1' or webbrowser.open('http://localhost:8000'); import http.server, socketserver; socketserver.TCPServer.allow_reuse_address = True; http.server.test(HandlerClass=http.server.SimpleHTTPRequestHandler, port=8000, bind='127.0.0.1')" --directory docs

install:
	uv sync --all-extras
	git submodule update --init --recursive

day0:
	uv run python scripts/day0_checks.py

demo:
	-uv run flagproof verify --document demo/environment-document.json --invariants flagproof.yaml --out out --no-llm --roster demo/roster.json
	uv run python -c "import os, pathlib, webbrowser; p = pathlib.Path('out/report.html').resolve(); print('Report:', p); os.getenv('NO_BROWSER') == '1' or webbrowser.open(p.as_uri())"

demo-interlock:
	uv run python scripts/demo_interlock.py

corpus:
	uv run python scripts/corpus_check.py

gate-parity:
	uv run pytest tests/parity -q
	uv run flagproof parity

gate-scene1:
	uv run pytest tests/e2e/test_scene1.py -q

gate-product:
	uv run pytest tests/e2e -q -k "not watcher"

bench:
	uv run pytest tests/e2e/test_bench.py -q

bundle:
	-uv run flagproof bundle --document demo/environment-document.json --invariants flagproof.yaml --out out/bundle
	uv run flagproof bundle verify out/bundle

gate-upgrades-a:
	uv run pytest tests/unit/test_exposure.py tests/unit/test_receipt.py tests/unit/test_interlock_adapter.py tests/unit/test_interlock_decide.py tests/e2e/test_interlock_hook.py tests/e2e/test_interlock_fail_closed.py tests/unit/test_ramp.py tests/unit/test_whynot.py tests/unit/test_ask_ir.py tests/e2e/test_ask_cli.py tests/e2e/test_bench.py -q

gate-upgrades-b:
	uv run pytest tests/unit/test_preflight.py tests/property/test_preflight_vs_engine.py tests/e2e/test_interlock_experiment.py tests/unit/test_atlas.py tests/unit/test_collide.py tests/unit/test_structdiff.py tests/unit/test_bisect.py tests/unit/test_overlap.py tests/unit/test_simplify.py tests/unit/test_recheck.py tests/unit/test_sarif.py tests/unit/test_badge.py tests/e2e/test_bundle_verify.py tests/unit/test_skill_lint.py tests/e2e/test_examples.py tests/property/test_solver_vs_bruteforce.py -q

gate-freeze:
	uv run ruff format --check src tests scripts
	uv run ruff check .
	uv run mypy --strict src/flagproof/solver src/flagproof/config
	uv run pytest tests/unit tests/e2e tests/parity tests/agents tests/perf -q
	HYPOTHESIS_PROFILE=gate uv run pytest tests/property -q
	uv run python scripts/mutation_check.py
	$(MAKE) bundle

lint:
	uv run ruff check .
	uv run mypy --strict src/flagproof/solver src/flagproof/config

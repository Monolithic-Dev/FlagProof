"""Performance benchmarks (NFR-01): demo latency, large config latency, witness search."""

from __future__ import annotations

import statistics
import time
from pathlib import Path

import z3

from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.invariants.parser import load_invariants
from flagproof.solver.encode import encode_config
from flagproof.solver.witness import build_witness
from tests.perf.make_large import build_large_benchmark

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


def test_demo_verify_under_3s() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)

    t0 = time.perf_counter()
    doc = verify(cfg, inv_file)
    elapsed = time.perf_counter() - t0

    assert doc.summary.violated == 1
    assert doc.summary.proved == 2
    assert elapsed < 3.0, f"Demo verification took {elapsed:.3f}s (target < 3.0s)"


def test_large_config_under_60s() -> None:
    cfg, inv_file = build_large_benchmark()
    total_rules = sum(
        sum(len(r.conditions) + sum(len(sr.conditions) for sr in r.rules) for r in seg.rules)
        for seg in cfg.segments.values()
    )
    assert len(cfg.features) == 50
    assert len(cfg.segments) == 100
    assert total_rules == 400
    assert len(inv_file.invariants) == 20

    t0 = time.perf_counter()
    doc = verify(cfg, inv_file)
    elapsed = time.perf_counter() - t0

    assert len(doc.findings) == 20
    assert elapsed < 60.0, f"Large verification took {elapsed:.3f}s (target < 60.0s)"


def test_witness_search_median_under_100ms() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    enc = encode_config(cfg)
    solver = z3.Solver()
    solver.set("random_seed", 42)
    # Trigger new_pricing == B and legacy_tax_rules == False simultaneously
    np_st = enc.served("new_pricing")
    np_b = np_st.value_const("B")
    assert np_b is not None
    lt_en = enc.served("legacy_tax_rules").enabled
    solver.add(np_st.value == np_b, z3.Not(lt_en))
    assert solver.check() == z3.sat
    model = solver.model()

    timings: list[float] = []
    for _ in range(7):
        t0 = time.perf_counter()
        w = build_witness(enc, model, ["new_pricing", "legacy_tax_rules"])
        timings.append(time.perf_counter() - t0)
        assert w.identifier is not None

    med = statistics.median(timings)
    assert med < 0.1, f"Witness search median {med * 1000:.2f}ms exceeded 100ms"

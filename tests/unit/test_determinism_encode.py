"""Determinism tests for Z3 encoding."""

from __future__ import annotations

import re
from pathlib import Path

from flagproof.config.loader import load_config
from flagproof.solver.encode import encode_config

DEMO_DOC = Path(__file__).resolve().parents[2] / "demo" / "environment-document.json"


def _normalize_sort_ids(sexpr: str) -> str:
    sexpr = re.sub(r"m_\d+_", "m_N_", sexpr)
    sexpr = re.sub(r"m_other_\d+", "m_other_N", sexpr)
    sexpr = re.sub(r"fv_\d+_", "fv_N_", sexpr)
    return sexpr


def test_same_config_same_terms_repr() -> None:
    cfg1, _ = load_config(document=DEMO_DOC)
    cfg2, _ = load_config(document=DEMO_DOC)
    enc1 = encode_config(cfg1)
    enc2 = encode_config(cfg2)
    for fname in sorted(cfg1.features):
        t1 = enc1.served(fname)
        t2 = enc2.served(fname)
        assert _normalize_sort_ids(t1.enabled.sexpr()) == _normalize_sort_ids(t2.enabled.sexpr())
        assert _normalize_sort_ids(t1.value.sexpr()) == _normalize_sort_ids(t2.value.sexpr())
        assert len(t1.by_key) == len(t2.by_key)

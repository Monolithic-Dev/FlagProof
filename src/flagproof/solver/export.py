"""SMT-LIB 2.6 query export helpers for proof bundles and external solver recheck."""

from __future__ import annotations

import re

import z3

from flagproof.constants import SOLVER_TIMEOUT_MS

_Z3_INDEXED_CTOR_RE = re.compile(r"\(_\s+(\w+)\s+\1\)")


def query_to_smt2(
    formulas: list[z3.BoolRef],
    *,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> str:
    """Serialize a list of Z3 assertions into standalone SMT-LIB 2.6 text."""
    ctx = z3.Context()
    solver = z3.Solver(ctx=ctx)
    solver.set("random_seed", 0)
    solver.set("timeout", timeout_ms)
    for formula in formulas:
        solver.add(formula.translate(ctx))
    body = _Z3_INDEXED_CTOR_RE.sub(r"\1", str(solver.to_smt2()).strip())
    if not body.startswith("(set-logic"):
        body = f"(set-logic ALL)\n{body}"
    if "(check-sat)" not in body:
        body = f"{body}\n(check-sat)"
    return body + "\n"

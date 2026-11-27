"""Z3 solver package with deterministic seed configuration."""

from __future__ import annotations

import z3

z3.set_param("smt.random_seed", 0)
z3.set_param("sat.random_seed", 0)

"""Inject 5 realistic encoder mutants into a temporary copy and verify parity/P1 kill all."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
ENCODE_REL = Path("flagproof/solver/encode.py")


@dataclass(frozen=True)
class Mutant:
    id: str
    description: str
    target: str
    replacement: str


MUTANTS: list[Mutant] = [
    Mutant(
        id="M1",
        description="PERCENTAGE_SPLIT <= mutated to strict <",
        target="return cast(z3.BoolRef, b <= z3.RealVal(repr(threshold)))",
        replacement="return cast(z3.BoolRef, b < z3.RealVal(repr(threshold)))",
    ),
    Mutant(
        id="M2",
        description="IS_NOT_SET mutated to isset_var (positive instead of negated)",
        target=(
            '        if op == "IS_NOT_SET":\n'
            "            self.tracker.record_supported(cond)\n"
            "            return cast(z3.BoolRef, z3.Not(isset_var))"
        ),
        replacement=(
            '        if op == "IS_NOT_SET":\n'
            "            self.tracker.record_supported(cond)\n"
            "            return isset_var"
        ),
    ),
    Mutant(
        id="M3",
        description="GREATER_THAN (>) mutated to GREATER_THAN_INCLUSIVE (>=)",
        target='            if op == "GREATER_THAN":\n                cmp_expr = arith > rhs',
        replacement='            if op == "GREATER_THAN":\n                cmp_expr = arith >= rhs',
    ),
    Mutant(
        id="M4",
        description="Rule group ANY (Or) mutated to And",
        target=(
            '        if rule_type == "ANY":\n'
            "            return cast(z3.BoolRef, items[0] if len(items) == 1 else z3.Or(*items))"
        ),
        replacement=(
            '        if rule_type == "ANY":\n'
            "            return cast(z3.BoolRef, items[0] if len(items) == 1 else z3.And(*items))"
        ),
    ),
    Mutant(
        id="M5",
        description="MODULO == remainder mutated to != remainder",
        target="return cast(z3.BoolRef, z3.And(isset_var, (int_var % divisor) == remainder))",
        replacement="return cast(z3.BoolRef, z3.And(isset_var, (int_var % divisor) != remainder))",
    ),
]


def run_mutations() -> int:
    original_text = (SRC_DIR / ENCODE_REL).read_text(encoding="utf-8")
    killed = 0
    for m in MUTANTS:
        assert m.target in original_text, f"Mutant {m.id} target not found in encode.py"

    with tempfile.TemporaryDirectory(prefix="fp-mutants-") as tmp:
        tmp_src = Path(tmp) / "src"
        shutil.copytree(SRC_DIR, tmp_src)
        env = os.environ.copy()
        env["PYTHONPATH"] = str(tmp_src)
        env["HYPOTHESIS_PROFILE"] = "ci"

        for mutant in MUTANTS:
            mutated = original_text.replace(mutant.target, mutant.replacement, 1)
            (tmp_src / ENCODE_REL).write_text(mutated, encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "tests/parity/test_parity.py",
                    "tests/unit/test_encode.py",
                    "tests/property/test_encoder_vs_engine.py",
                    "-x",
                    "-q",
                ],
                cwd=REPO_ROOT,
                env=env,
                capture_output=True,
                text=True,
            )
            status = "KILLED" if proc.returncode != 0 else "SURVIVED"
            print(f"{mutant.id}: {status} ({mutant.description})")
            if proc.returncode != 0:
                killed += 1

    print(f"Mutation summary: {killed}/{len(MUTANTS)} mutants killed.")
    return 0 if killed == len(MUTANTS) else 1


if __name__ == "__main__":
    raise SystemExit(run_mutations())

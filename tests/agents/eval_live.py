"""Manual live evaluation runner for Policy Writer & Fixer (not collected by pytest)."""

from __future__ import annotations

from pathlib import Path

import yaml

from flagproof.agents.fixer import fix
from flagproof.agents.policy_writer import propose
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.invariants.compile import compile_invariant_violation, equivalent
from flagproof.invariants.parser import load_invariants
from flagproof.invariants.schema import Invariant
from flagproof.solver.domains import Domains
from flagproof.solver.encode import encode_config


def main() -> None:
    repo = Path(__file__).resolve().parents[2]
    cfg, _ = load_config(document=repo / "demo" / "environment-document.json")
    inv_file = load_invariants(repo / "flagproof.yaml", cfg)
    rules_doc = yaml.safe_load((Path(__file__).parent / "rules.yaml").read_text(encoding="utf-8"))

    domains = Domains.from_config(cfg, declared=inv_file.traits)
    enc = encode_config(cfg, domains=domains)

    print("=== Policy Writer Eval ===")
    eq_ok = 0
    for idx, row in enumerate(rules_doc["rules"], start=1):
        prop = propose(row["text"], cfg, inv_file, proposals_dir=repo / "out" / "eval_proposals")
        exp = Invariant.model_validate(row["expected"])
        same = False
        if prop.status == "ok" and prop.invariant is not None:
            v1 = compile_invariant_violation(enc, prop.invariant)
            v2 = compile_invariant_violation(enc, exp)
            _ = equivalent
            import z3

            s = z3.Solver()
            s.add(enc.domains.bucket_constraints())
            s.add(v1 != v2)
            same = s.check() == z3.unsat
        eq_ok += int(same)
        print(f"  {idx:02d}. status={prop.status} equiv={same} :: {row['text']}")
    print(f"Equivalence pass: {eq_ok}/{len(rules_doc['rules'])}")

    print("=== Fixer Eval (10 runs on F-0001) ===")
    f1 = verify(cfg, inv_file).findings[0]
    llm_wins = 0
    for run in range(1, 11):
        fres = fix(cfg, inv_file, f1, use_llm=True)
        has_llm = any((c.rationale or "").startswith("AI-written") for c in fres.accepted)
        llm_wins += int(has_llm)
        print(f"  run {run:02d}: accepted={len(fres.accepted)} llm_originated={has_llm}")
    print(f"LLM Fixer runs with accepted LLM candidate: {llm_wins}/10")


if __name__ == "__main__":
    main()

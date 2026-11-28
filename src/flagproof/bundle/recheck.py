"""Optional second-solver (cvc5) independent recheck of SMT-LIB 2.6 queries (U10 / FR-36)."""

from __future__ import annotations

from flagproof.constants import RECHECK_TIMEOUT_MS


def cvc5_available() -> bool:
    """Return True if optional cvc5 dependency is importable."""
    try:
        import cvc5  # type: ignore[import-untyped]  # noqa: F401

        return True
    except ImportError:
        return False


def recheck_smt2(smt2: str, *, timeout_ms: int = RECHECK_TIMEOUT_MS) -> str:
    """Recheck standalone SMT-LIB 2.6 query with cvc5 -> 'unsat' | 'sat' | 'unknown'."""
    try:
        import cvc5
    except ImportError:
        return "not_run"

    tm = cvc5.TermManager()
    slv = cvc5.Solver(tm)
    slv.setOption("produce-models", "true")
    slv.setOption("tlimit-per", str(int(timeout_ms)))
    sm = cvc5.SymbolManager(tm)
    parser = cvc5.InputParser(slv, sm)
    script = smt2 if smt2.lstrip().startswith("(set-logic") else f"(set-logic ALL)\n{smt2}"
    parser.setStringInput(cvc5.InputLanguage.SMT_LIB_2_6, script, "flagproof")
    while True:
        cmd = parser.nextCommand()
        if cmd.isNull():
            break
        if cmd.getCommandName() == "check-sat":
            continue
        cmd.invoke(slv, sm)
    r = slv.checkSat()
    if r.isUnsat():
        return "unsat"
    if r.isSat():
        return "sat"
    return "unknown"

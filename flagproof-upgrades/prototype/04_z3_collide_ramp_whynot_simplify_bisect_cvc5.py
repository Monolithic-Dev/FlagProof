import itertools, time
from fp_z3 import *
import cvc5

C1 = op_set_override(BASE, "new_pricing", "eu_legacy_retired", (ON, "control"), "top")
X = lambda c: op_set_override(c, "new_pricing", "kr_beta", (ON, "B"), "top")
Y = lambda c: op_set_override(c, "legacy_tax_rules", "free_tier", (OFF, None), "top")

print("== collision v2 (X: new_pricing kr_beta->B ; Y: legacy_tax_rules free_tier->off) on S1 ==")
for name, cfg in [("S1", C1), ("X alone", X(C1)), ("Y alone", Y(C1)), ("X+Y", Y(X(C1))), ("Y+X", X(Y(C1)))]:
    print(f"{name:8s} I-001 ->", prove("I-001", cfg))
print("grid cross-check X+Y:", check(Y(X(C1)), ref=C1), " X:", check(X(C1), ref=C1), " Y:", check(Y(C1), ref=C1))
print("order-dependent final configs equal?", Y(X(C1))["features"] == X(Y(C1))["features"] or [f for f in C1["features"] if Y(X(C1))["features"][f] != X(Y(C1))["features"][f]])

print("\n== ramp pre-proof with symbolic split T in [0,100] ==")
def ramp(cfg, lo=0, hi=100, inv="I-001"):
    c = op_set_condition_value(cfg, "beta_pro", "SPLIT", "T")
    o = Optimize(); u = U()
    o.add(u.domain(), RAMP_T >= lo, RAMP_T <= hi, zbad(inv, c, u))
    h = o.minimize(RAMP_T)
    r = o.check()
    if r == sat:
        m = o.model()
        return "VIOLATED", str(m.eval(RAMP_T)), model_witness(u, m)
    return "PROVED", None, None
print("base, T in [30,100]:", ramp(BASE, 30, 100))
print("S1  , T in [0,100] :", ramp(C1, 0, 100))

print("\n== why-not (Optimize): nearest user who gets recs_v2 ON ==")
def why_not(cfg, u0, bucket0, feat, want):
    u = U(); o = Optimize()
    o.add(u.domain(), u.bucket == RealVal(bucket0), zserve(cfg, feat, u) == sid(want))
    changes = []
    for t, z in [("region", u.region), ("plan", u.plan), ("year", u.year), ("build", u.build), ("internal", u.internal), ("seats", u.seats)]:
        c = If(z != zval(t, u0[t]), 1, 0)
        changes.append(c)
    cost = Sum(changes)
    o.minimize(cost)
    assert o.check() == sat
    m = o.model()
    diffs = {}
    for t, z in [("region", u.region), ("plan", u.plan), ("year", u.year), ("build", u.build), ("internal", u.internal), ("seats", u.seats)]:
        v = str(m.eval(z, model_completion=True))
        if v != str(u0[t]) and not (t == "internal" and v.lower() == str(u0[t]).lower()):
            diffs[t] = f"{u0[t]} -> {v}"
    return diffs
sid((ON, None))
u0 = dict(region="US", plan="free", year=2024, build=399, internal=False, seats=10)
print("US free build 399, recs_v2 on? ->", serve(BASE, "recs_v2", dict(u0, bucket=10)), " nearest change:", why_not(BASE, u0, 10, "recs_v2", (ON, None)))
u1 = dict(region="EU", plan="pro", year=2021, build=430, internal=False, seats=10)
print("EU pro 2021 build430: new_pricing =", serve(BASE, "new_pricing", dict(u1, bucket=10)), "| lt =", serve(BASE, "legacy_tax_rules", dict(u1, bucket=10)))
print("   why-not B for EU pro 2021 build 430 on S1 (bucket 10):", why_not(C1, u1, 10, "new_pricing", (ON, "B")))
u2 = dict(region="US", plan="free", year=2025, build=430, internal=False, seats=10)
print("   why-not bulk_discount on for US free 2025 on base:", serve(BASE, "bulk_discount", dict(u2, bucket=10)))

print("\n== simplify: provable removals (Z3 equivalence, per override) ==")
def equivalent(a, b):
    o = Solver(); u = U(); o.add(u.domain())
    o.add(Or(*[zserve(a, f, u) != zserve(b, f, u) for f in a["features"]]))
    return o.check() == unsat
for f, spec in BASE["features"].items():
    for seg, st in spec["ov"]:
        cand = op_remove_override(BASE, f, seg)
        print(f"  remove {f}/{seg}: equivalent = {equivalent(BASE, cand)}")
# unreachable variant: urgency has weight 0 -> removing it from options changes nothing served (modelled as no state)
print("  (checkout_cta/urgency is a zero-weight variant, no override serves it: removal changes nothing)")
# redundant default? setting legacy_tax_rules default etc. skip

print("\n== behavioural diff + bisect over 8 snapshots ==")
edits = [
 ("e1 recs_v2: remove shadowed override", lambda c: op_remove_override(c, "recs_v2", "eu_legacy_retired")),
 ("e2 checkout_cta: free_tier -> default variant", lambda c: op_set_override(c, "checkout_cta", "free_tier", (ON, "default"), "top")),
 ("e3 recs_v2: employee -> top", lambda c: op_set_priority(c, "recs_v2", "employee", "top")),
 ("e4 bulk_discount: new_signups -> top (dashboard edit)", lambda c: op_set_priority(c, "bulk_discount", "new_signups", "top")),
 ("e5 new_pricing: split 30->40", lambda c: op_set_condition_value(c, "beta_pro", "SPLIT", 40)),
 ("e6 recs_v2: kr_beta -> disabled", lambda c: op_set_override(c, "recs_v2", "kr_beta", (OFF, None), "top")),
 ("e7 checkout_cta: default stays", lambda c: c),
 ("e8 new_pricing: split 40->45", lambda c: op_set_condition_value(c, "beta_pro", "SPLIT", 45)),
]
snaps = [C1]
for n, e in edits:
    snaps.append(e(snaps[-1]))
def good(c): return all(prove(i, c)[0] == "PROVED" for i in ["I-001", "I-002", "I-003"])
checks = 0
lo, hi = 0, len(snaps) - 1       # snaps[lo] good, snaps[hi] bad
assert good(snaps[lo]) and not good(snaps[hi])
while hi - lo > 1:
    mid = (lo + hi) // 2; checks += 1
    if good(snaps[mid]): lo = mid
    else: hi = mid
print("snapshots:", len(snaps), "-> bisect solver checks:", checks, "-> first bad snapshot index:", hi, "=", edits[hi - 1][0])
# behavioural diff old vs new for the culprit
so, sn = evaluate_all(snaps[hi - 1]), evaluate_all(snaps[hi])
chg = {}
for c, a, b in zip(ALL_CELLS, so, sn):
    for f in a:
        if a[f] != b[f]: chg[f] = chg.get(f, 0) + 1
print("behaviour delta of culprit edit (grid cells changed per feature):", chg)
# naive baseline: audit-log style diff = number of text edits between first and last snapshot
print("edits between snapshot 0 and last:", len(edits))

print("\n== cvc5 second-solver recheck of PROVED/VIOLATED queries ==")
def to_smt2_query(cfg, inv):
    s = Solver(); u = U(); s.add(u.domain(), zbad(inv, cfg, u))
    return s.to_smt2()
def cvc5_check(smt2):
    tm = cvc5.TermManager(); slv = cvc5.Solver(tm)
    slv.setOption("produce-models", "true")
    sm = cvc5.SymbolManager(tm)
    parser = cvc5.InputParser(slv, sm)
    parser.setStringInput(cvc5.InputLanguage.SMT_LIB_2_6, "(set-logic ALL)\n" + smt2, "flagproof")
    n = 0
    while True:
        cmd = parser.nextCommand()
        if cmd.isNull(): break
        if cmd.getCommandName() == "check-sat": continue
        cmd.invoke(slv, sm); n += 1
    r = slv.checkSat()
    return ("unsat" if r.isUnsat() else "sat" if r.isSat() else "unknown"), n
for name, cfg, inv in [("base I-001", BASE, "I-001"), ("S1 I-001", C1, "I-001"), ("base I-002", BASE, "I-002"),
                       ("watcher I-002", op_set_priority(BASE, "bulk_discount", "new_signups", "top"), "I-002"),
                       ("base I-003", BASE, "I-003")]:
    z3r = prove(inv, cfg)[0]
    smt = to_smt2_query(cfg, inv)
    cr, n = cvc5_check(smt)
    print(f"  {name:14s} z3={z3r:9s} cvc5={cr:6s} agree={(z3r=='PROVED')==(cr=='unsat')}  smt2 bytes={len(smt)} cmds={n}")

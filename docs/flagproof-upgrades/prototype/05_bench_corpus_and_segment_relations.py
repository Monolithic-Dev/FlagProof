import itertools, sys
from fp_z3 import *
from fp_model import *
import importlib
t3 = {}
C1 = op_set_override(BASE, "new_pricing", "eu_legacy_retired", (ON, "control"), "top")
RISKY = {"new_pricing": lambda s: s == (ON, "B"), "bulk_discount": lambda s: s[0] == ON,
         "checkout_cta": lambda s: s == (ON, "urgency"), "recs_v2": lambda s: s[0] == ON,
         "legacy_tax_rules": lambda s: s[0] == OFF}
def tier(old, new, inv, kp):
    if inv or kp: return "T3-blocked"
    so, sn = evaluate_all(old), evaluate_all(new)
    g = l = 0; ch = 0
    for a, b in zip(so, sn):
        if a != b: ch += 1
        for f in RISKY:
            ra, rb = RISKY[f](a[f]), RISKY[f](b[f])
            g += rb and not ra; l += ra and not rb
    if ch == 0: return "T0-no-behaviour-change"
    return "T1-contracting" if g == 0 else "T2-expanding"
bench = [
 ("B01 ramp beta_pro split 30->50", lambda c: op_set_condition_value(c, "beta_pro", "SPLIT", 50)),
 ("B02 ramp beta_pro split 30->100", lambda c: op_set_condition_value(c, "beta_pro", "SPLIT", 100)),
 ("B03 new_pricing: kr_beta -> B (top)", lambda c: op_set_override(c, "new_pricing", "kr_beta", (ON, "B"), "top")),
 ("B04 new_pricing: mobile_modern -> B (top)", lambda c: op_set_override(c, "new_pricing", "mobile_modern", (ON, "B"), "top")),
 ("B05 new_pricing: mobile_modern -> B (bottom)", lambda c: op_set_override(c, "new_pricing", "mobile_modern", (ON, "B"), "bottom")),
 ("B06 legacy_tax_rules: free_tier -> off", lambda c: op_set_override(c, "legacy_tax_rules", "free_tier", (OFF, None), "top")),
 ("B07 legacy_tax_rules: default -> off", lambda c: op_set_default(c, "legacy_tax_rules", (OFF, None))),
 ("B08 bulk_discount: new_signups -> priority 1", lambda c: op_set_priority(c, "bulk_discount", "new_signups", "top")),
 ("B09 bulk_discount: remove eu_users override", lambda c: op_remove_override(c, "bulk_discount", "eu_users")),
 ("B10 bulk_discount: default -> on", lambda c: op_set_default(c, "bulk_discount", (ON, None))),
 ("B11 recs_v2: remove shadowed eu_legacy_retired", lambda c: op_remove_override(c, "recs_v2", "eu_legacy_retired")),
 ("B12 recs_v2: employee -> disabled (top)", lambda c: op_set_override(c, "recs_v2", "employee", (OFF, None), "top")),
 ("B13 checkout_cta: employee -> urgency (top)", lambda c: op_set_override(c, "checkout_cta", "employee", (ON, "urgency"), "top")),
 ("B14 new_pricing: beta_pro + region != EU", lambda c: op_add_condition(c, "beta_pro", ("region", "NEQ", "EU"))),
 ("B15 new_pricing: remove beta_pro override", lambda c: op_remove_override(c, "new_pricing", "beta_pro")),
 ("B16 recs_v2: add kr_beta -> on at top (already on)", lambda c: op_set_override(c, "recs_v2", "kr_beta", (ON, None), "top")),
]
print(f"{'proposal':52s} {'Z3 verdict (S1)':34s} {'grid inv/keeps':24s} tier")
n_bad = 0
for name, fn in bench:
    new = fn(C1)
    zv = [i for i in ["I-001", "I-002", "I-003"] if prove(i, new)[0] == "VIOLATED"]
    inv, kp = check(new, ref=C1)
    assert sorted(zv) == inv, (name, zv, inv)
    t = tier(C1, new, inv, kp)
    n_bad += bool(inv or kp)
    print(f"{name:52s} {str(zv or 'PROVED'):34s} {str((inv, kp)):24s} {t}")
print("blocked:", n_bad, "of", len(bench))

print("\n== segment relations (Z3): subset / disjoint / overlap ==")
segs = list(BASE["segments"])
def sat_(*es):
    s = Solver(); u = U(); s.add(u.domain())
    for e in es: s.add(e(u))
    return s.check() == sat
sub, dis, ovl = [], [], []
for a, b in itertools.permutations(segs, 2):
    if not sat_(lambda u: zseg(BASE, a, u), lambda u: Not(zseg(BASE, b, u))): sub.append((a, b))
for a, b in itertools.combinations(segs, 2):
    if not sat_(lambda u: zseg(BASE, a, u), lambda u: zseg(BASE, b, u)): dis.append((a, b))
    else: ovl.append((a, b))
print("subset (a implies b):", sub)
print("disjoint pairs:", dis)
print("overlap pairs:", len(ovl), "of", len(list(itertools.combinations(segs, 2))))

print("\n== why-not: ALL minimal single-trait changes ==")
def all_min_changes(cfg, u0, bk, feat, want, maxn=8):
    u = U(); o = Solver()
    traits = [("region", u.region), ("plan", u.plan), ("year", u.year), ("build", u.build), ("internal", u.internal), ("seats", u.seats)]
    res = []
    for t, z in traits:
        s = Solver(); s.add(u.domain(), u.bucket == RealVal(bk), zserve(cfg, feat, u) == sid(want))
        for t2, z2 in traits:
            if t2 != t: s.add(z2 == zval(t2, u0[t2]))
        s.add(z != zval(t, u0[t]))
        if s.check() == sat:
            m = s.model(); res.append((t, str(m.eval(z, model_completion=True))))
    return res
sid((ON, None))
u0 = dict(region="US", plan="free", year=2024, build=399, internal=False, seats=10)
print("US free 2024 build399 -> recs_v2 ON via one trait:", all_min_changes(BASE, u0, 10, "recs_v2", (ON, None)))
u1 = dict(region="EU", plan="pro", year=2021, build=430, internal=False, seats=10)
print("EU pro 2021 build430 on S1 -> new_pricing B via one trait:", all_min_changes(C1, u1, 10, "new_pricing", (ON, "B")))

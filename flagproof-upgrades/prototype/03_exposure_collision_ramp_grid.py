from fp_model import *
import itertools
C1 = op_set_override(BASE, "new_pricing", "eu_legacy_retired", (ON, "control"), "top")

# risky-state definitions per feature (polarity)
RISKY = {"new_pricing": lambda s: s == (ON, "B"), "bulk_discount": lambda s: s[0] == ON,
         "checkout_cta": lambda s: s == (ON, "urgency"), "recs_v2": lambda s: s[0] == ON,
         "legacy_tax_rules": lambda s: s[0] == OFF}

def exposure(old, new, feats=None):
    so, sn = evaluate_all(old), evaluate_all(new)
    out = {}
    for f in (feats or RISKY):
        g = l = 0
        for a, b in zip(so, sn):
            ra, rb = RISKY[f](a[f]), RISKY[f](b[f])
            if rb and not ra: g += 1
            if ra and not rb: l += 1
        if g or l:
            out[f] = (g, l, "expanding" if g and not l else "contracting" if l and not g else "mixed")
    return out

print("== exposure classification (gained cells, lost cells, class) ==")
props = {
 "C1 fix (eu_legacy_retired->control at top)": (BASE, C1),
 "C3 (beta_pro + region!=EU)": (BASE, op_add_condition(BASE, "beta_pro", ("region", "NEQ", "EU"))),
 "agent ramp split 30->50 (on S1)": (C1, op_set_condition_value(C1, "beta_pro", "SPLIT", 50)),
 "agent ramp split 30->100 (on S1)": (C1, op_set_condition_value(C1, "beta_pro", "SPLIT", 100)),
 "ramp split 30->10 (on S1)": (C1, op_set_condition_value(C1, "beta_pro", "SPLIT", 10)),
 "watcher edit new_signups->top (bulk_discount)": (BASE, op_set_priority(BASE, "bulk_discount", "new_signups", "top")),
 "remove shadowed recs_v2/eu_legacy_retired": (BASE, op_remove_override(BASE, "recs_v2", "eu_legacy_retired")),
}
for k, (o, n) in props.items():
    print(f"{k:55s}", exposure(o, n))

print("\n== collision: two changes on S1 ==")
X = lambda c: op_set_override(c, "new_pricing", "kr_beta", (ON, "B"), "top")
Y = lambda c: op_set_override(c, "legacy_tax_rules", "kr_beta", (OFF, None), "top")
print("S1            :", check(C1, ref=C1))
print("X alone       :", check(X(C1), ref=C1), " (new_pricing -> B for kr_beta)")
print("Y alone       :", check(Y(C1), ref=C1), " (legacy_tax_rules -> off for kr_beta)")
print("X then Y      :", check(Y(X(C1)), ref=C1))
print("Y then X      :", check(X(Y(C1)), ref=C1))
bad = [c for c, s in zip(ALL_CELLS, evaluate_all(Y(X(C1)))) if i001_bad(s, c)]
print("joint violators (cells):", len(bad), " regions:", sorted({c['region'] for c in bad}), " plans:", sorted({c['plan'] for c in bad}))

print("\n== order dependence: recs_v2 priority moves ==")
P1 = lambda c: op_set_priority(c, "recs_v2", "eu_legacy_retired", "top")
P2 = lambda c: op_set_priority(c, "recs_v2", "employee", "top")
a, b = P2(P1(C1)), P1(P2(C1))
print("P1 then P2 order:", [s for s, _ in a["features"]["recs_v2"]["ov"]])
print("P2 then P1 order:", [s for s, _ in b["features"]["recs_v2"]["ov"]])
sa, sb = evaluate_all(a), evaluate_all(b)
diff = [c for c, x, y in zip(ALL_CELLS, sa, sb) if x != y]
print("cells where the two merge orders behave differently:", len(diff), "of", len(ALL_CELLS))
print("diff users:", sorted({(c['region'], c['year'], c['build'], c['internal']) for c in diff})[:6])
print("alone checks: P1", check(P1(C1), ref=C1), " P2", check(P2(C1), ref=C1), " both-orders", check(a, ref=C1), check(b, ref=C1))

print("\n== ramp (grid): split t on base vs S1 ==")
for t in [0, 10, 30, 50, 100]:
    cb = op_set_condition_value(BASE, "beta_pro", "SPLIT", t)
    cs = op_set_condition_value(C1, "beta_pro", "SPLIT", t)
    print(f" t={t:3d}  base violators(I-001) cells:", sum(1 for c, s in zip(ALL_CELLS, evaluate_all(cb)) if i001_bad(s, c)),
          " S1:", sum(1 for c, s in zip(ALL_CELLS, evaluate_all(cs)) if i001_bad(s, c)))

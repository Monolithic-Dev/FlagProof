import itertools, time
from fp_z3 import *

def atlas(cfg):
    feats = list(cfg["features"])
    tables = {f: candidate_states(cfg, f) for f in feats}
    theoretical = 1
    for f in feats: theoretical *= len(tables[f])
    rows = []
    segs = list(cfg["segments"])
    for combo in itertools.product(*[tables[f] for f in feats]):
        u = U()
        o = Optimize()
        o.add(u.domain())
        for f, st in zip(feats, combo):
            o.add(zserve(cfg, f, u) == sid(st))
        depth_expr = Sum([If(zseg(cfg, s, u), 1, 0) for s in segs])
        h = o.minimize(depth_expr)
        if o.check() == sat:
            m = o.model()
            d = m.eval(depth_expr).as_long()
            rows.append((dict(zip(feats, combo)), d, model_witness(u, m)))
    return theoretical, rows

t0 = time.time()
theo, rows = atlas(BASE)
print("theoretical combos:", theo, " reachable:", len(rows), " seconds: %.2f" % (time.time() - t0))
from collections import Counter
print("overlap depth histogram (min #segments that must match):", sorted(Counter(d for _, d, _ in rows).items()))
single = [r for r in rows if r[1] <= 1]
print("reachable by a user matching <=1 segment:", len(single), " ; need >=2 segments:", len(rows) - len(single))
for st, d, w in sorted(rows, key=lambda r: -r[1])[:4]:
    short = {f: (s[1] if s[1] else s[0]) for f, s in st.items()}
    print(" depth", d, short)
# which reachable states violate invariants
def bad(st):
    out = []
    if st["new_pricing"] == (ON, "B") and st["legacy_tax_rules"][0] == OFF: out.append("I-001")
    if st["checkout_cta"] == (ON, "urgency"): out.append("I-003")
    return out
viol = [(st, d) for st, d, w in rows if bad(st)]
print("reachable states that violate I-001/I-003 (I-002 needs traits):", [(bad(s), d) for s, d in viol])
# cross-check with the brute-force grid
grid_states = {tuple(sorted(s.items())) for s in evaluate_all(BASE)}
z3_states = {tuple(sorted(st.items())) for st, d, w in rows}
print("grid reachable:", len(grid_states), " z3 reachable:", len(z3_states), " equal:", grid_states == z3_states)
# atlas after fix C1
C1 = op_set_override(BASE, "new_pricing", "eu_legacy_retired", (ON, "control"), "top")
theo1, rows1 = atlas(C1)
print("after C1 reachable:", len(rows1), "; states violating I-001:", sum(1 for st, d, w in rows1 if bad(st)))
print("states removed by C1:", [tuple(sorted((f, s[1] or s[0]) for f, s in st.items())) for st in [r[0] for r in rows] if tuple(sorted(st.items())) not in {tuple(sorted(r2[0].items())) for r2 in rows1}])

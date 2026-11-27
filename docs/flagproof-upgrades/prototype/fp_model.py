"""Prototype model of the Flagproof demo config. Data-driven so a concrete evaluator and a Z3 evaluator share one definition.
Prototype only: all traits are assumed set (no isset), bucket is one Real for beta_pro."""
import copy, itertools
from z3 import (EnumSort, Const, Int, Real, Bool, BoolVal, IntVal, RealVal, If, And, Or, Not, Sum, Solver, Optimize, sat, unsat)

SEGMENTS = {
    "beta_pro": ("ALL", [("plan", "EQ", "pro"), ("bucket", "SPLIT", 30)]),
    "eu_legacy_retired": ("ALL", [("region", "EQ", "EU"), ("year", "LT", 2022), ("build", "GTE", 420)]),
    "eu_users": ("ALL", [("region", "EQ", "EU")]),
    "mobile_modern": ("ALL", [("build", "GTE", 400)]),
    "free_tier": ("ALL", [("plan", "IN", ["free", "trial"])]),
    "employee": ("ALL", [("internal", "EQ", True)]),
    "high_value": ("ALL", [("plan", "EQ", "enterprise"), ("seats", "GTE", 50)]),
    "new_signups": ("ALL", [("year", "GTE", 2025)]),
    "kr_beta": ("ANY", [("region", "EQ", "KR"), ("region", "EQ", "JP")]),
}
ON, OFF = "on", "off"
FEATURES = {
    "new_pricing": {"default": (ON, "control"), "ov": [("beta_pro", (ON, "B"))]},
    "legacy_tax_rules": {"default": (ON, None), "ov": [("eu_legacy_retired", (OFF, None))]},
    "bulk_discount": {"default": (OFF, None), "ov": [("high_value", (ON, None)), ("eu_users", (OFF, None)), ("new_signups", (ON, None))]},
    "recs_v2": {"default": (OFF, None), "ov": [("mobile_modern", (ON, None)), ("eu_legacy_retired", (OFF, None)), ("kr_beta", (ON, None)), ("employee", (ON, None))]},
    "checkout_cta": {"default": (ON, "default"), "ov": [("free_tier", (ON, "upgrade"))]},
}
BASE = {"segments": SEGMENTS, "features": FEATURES}

REGIONS = ["EU", "KR", "JP", "US", "other"]
PLANS = ["free", "trial", "pro", "enterprise"]
YEARS = [2020, 2021, 2022, 2024, 2025, 2026]
BUILDS = [300, 399, 400, 419, 420, 430]
SEATS = [10, 49, 50, 100]
BUCKETS = [0, 10, 30, 31, 50, 51, 60, 99]


# ---------- change operations (mirror the action DSL) ----------
def clone(cfg):
    return copy.deepcopy(cfg)


def op_set_override(cfg, feature, segment, state, priority="top"):
    c = clone(cfg)
    ov = [(s, st) for s, st in c["features"][feature]["ov"] if s != segment]
    if priority == "top":
        ov.insert(0, (segment, state))
    elif priority == "bottom":
        ov.append((segment, state))
    else:
        ov.insert(priority - 1, (segment, state))
    c["features"][feature]["ov"] = ov
    return c


def op_remove_override(cfg, feature, segment):
    c = clone(cfg)
    c["features"][feature]["ov"] = [(s, st) for s, st in c["features"][feature]["ov"] if s != segment]
    return c


def op_set_priority(cfg, feature, segment, priority):
    c = clone(cfg)
    ov = c["features"][feature]["ov"]
    item = [x for x in ov if x[0] == segment][0]
    ov = [x for x in ov if x[0] != segment]
    if priority == "top":
        ov.insert(0, item)
    elif priority == "bottom":
        ov.append(item)
    else:
        ov.insert(priority - 1, item)
    c["features"][feature]["ov"] = ov
    return c


def op_add_condition(cfg, segment, cond):
    c = clone(cfg)
    mode, conds = c["segments"][segment]
    c["segments"][segment] = (mode, conds + [cond])
    return c


def op_set_condition_value(cfg, segment, op, value):
    c = clone(cfg)
    mode, conds = c["segments"][segment]
    c["segments"][segment] = (mode, [(t, o, value if o == op else v) for t, o, v in conds])
    return c


def op_set_default(cfg, feature, state):
    c = clone(cfg)
    c["features"][feature]["default"] = state
    return c


# ---------- concrete evaluator ----------
def cond_true(cond, u):
    t, o, v = cond
    x = u[t]
    if o == "EQ":
        return x == v
    if o == "NEQ":
        return x != v
    if o == "IN":
        return x in v
    if o == "LT":
        return x < v
    if o == "GTE":
        return x >= v
    if o == "SPLIT":
        return x <= v
    raise ValueError(o)


def seg_true(cfg, name, u):
    mode, conds = cfg["segments"][name]
    r = [cond_true(c, u) for c in conds]
    return all(r) if mode == "ALL" else any(r)


def serve(cfg, feat, u):
    f = cfg["features"][feat]
    for s, st in f["ov"]:
        if seg_true(cfg, s, u):
            return st
    return f["default"]


def state_of(cfg, u):
    return {f: serve(cfg, f, u) for f in cfg["features"]}


def users():
    for r, p, y, b, i, s in itertools.product(REGIONS, PLANS, YEARS, BUILDS, [True, False], SEATS):
        yield dict(region=r, plan=p, year=y, build=b, internal=i, seats=s)


def cells():
    for u in users():
        for bk in BUCKETS:
            v = dict(u)
            v["bucket"] = bk
            yield v


ALL_CELLS = list(cells())


def evaluate_all(cfg):
    return [state_of(cfg, c) for c in ALL_CELLS]


# ---------- invariants and keeps (concrete) ----------
def i001_bad(s, u):
    return s["new_pricing"] == (ON, "B") and s["legacy_tax_rules"][0] == OFF


def i002_bad(s, u):
    return u["region"] == "EU" and u["plan"] == "free" and s["bulk_discount"][0] == ON


def i003_bad(s, u):
    return s["checkout_cta"] == (ON, "urgency")


INVARIANTS = {"I-001": i001_bad, "I-002": i002_bad, "I-003": i003_bad}


def k001_scope(u):  # preserve B for pro non-EU users
    return u["plan"] == "pro" and u["region"] != "EU"


def k002_scope(u):  # preserve B for pro EU users who signed up 2022+
    return u["plan"] == "pro" and u["region"] == "EU" and u["year"] >= 2022


KEEPS = {"K-001": k001_scope, "K-002": k002_scope}


def check(cfg, ref=None):
    """Returns (violated invariant ids, broken keep ids) over the grid. Keeps are relative to ref (default: BASE)."""
    ref = ref or BASE
    st_new = evaluate_all(cfg)
    st_ref = evaluate_all(ref)
    inv = sorted({k for k, fn in INVARIANTS.items() for c, s in zip(ALL_CELLS, st_new) if fn(s, c)})
    kp = sorted({k for k, sc in KEEPS.items() for c, so, sn in zip(ALL_CELLS, st_ref, st_new)
                 if sc(c) and so["new_pricing"] == (ON, "B") and sn["new_pricing"] != (ON, "B")})
    return inv, kp

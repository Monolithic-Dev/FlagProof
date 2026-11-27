"""Prototype of experiment pre-flight on the demo config (checkout_cta).
Model: an experiment replaces the *environment-default* multivariate allocation of one feature.
Users decided by a segment override are pinned to that override's state (assumption to confirm on Day 0 item 5)."""
from fp_z3 import *
from fp_model import *

MV = Real("mv_bucket_checkout_cta")

def experiment_cfg(base, feature, arms):
    """arms: ordered list of (variant, percent). Returns (cfg, zserve-function) using a bucket over cumulative percent."""
    return base, feature, arms

def zserve_exp(cfg, feature, arms, u):
    f = cfg["features"][feature]
    # default branch = allocation by MV bucket
    cum, e = 0, None
    parts = []
    for v, pct in arms:
        cum += pct
        parts.append((cum, sid((ON, v))))
    e = IntVal(parts[-1][1])
    for cum, s in reversed(parts[:-1]):
        e = If(MV < cum, IntVal(s), e)
    for seg, st in reversed(f["ov"]):
        e = If(zseg(cfg, seg, u), IntVal(sid(st)), e)
    return e

def preflight(cfg, feature, arms, audience=None):
    out = {"arms": {}, "pinned": [], "invariants": {}}
    for v, pct in arms:
        # E3 reachability by allocation (not pinned): exists user in audience, no override match, bucket inside arm interval
        s = Solver(); u = U(); s.add(u.domain(), MV >= 0, MV < 100)
        if audience: s.add(audience(u))
        for seg, _ in cfg["features"][feature]["ov"]:
            s.add(Not(zseg(cfg, seg, u)))
        cum = 0
        for vv, p in arms:
            if vv == v: s.add(MV >= cum, MV < cum + p)
            cum += p
        out["arms"][v] = "reachable" if s.check() == sat else "UNREACHABLE"
    for seg, st in cfg["features"][feature]["ov"]:
        s = Solver(); u = U(); s.add(u.domain())
        if audience: s.add(audience(u))
        s.add(zseg(cfg, seg, u))
        if s.check() == sat:
            m = s.model(); out["pinned"].append((seg, st, model_witness(u, m)["plan"]))
    # E1: arm-invariant. I-003 forbids urgency
    s = Solver(); u = U(); s.add(u.domain(), MV >= 0, MV < 100)
    if audience: s.add(audience(u))
    s.add(zserve_exp(cfg, feature, arms, u) == sid((ON, "urgency")))
    out["invariants"]["I-003"] = "VIOLATED" if s.check() == sat else "PROVED"
    return out

print("A) arms default34/upgrade33/urgency33, audience=all")
print("  ", preflight(BASE, "checkout_cta", [("default", 34), ("upgrade", 33), ("urgency", 33)]))
print("B) arms default50/upgrade50, audience=all")
print("  ", preflight(BASE, "checkout_cta", [("default", 50), ("upgrade", 50)]))
notfree = lambda u: Not(zseg(BASE, "free_tier", u))
print("C) arms default50/upgrade50, audience = NOT free_tier")
print("  ", preflight(BASE, "checkout_cta", [("default", 50), ("upgrade", 50)], notfree))

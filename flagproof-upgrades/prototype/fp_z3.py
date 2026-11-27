from fp_model import *
from z3 import EnumSort, Const, Int, Real, Bool, BoolVal, IntVal, RealVal, If, And, Or, Not, Sum, Solver, Optimize, sat, unsat, Distinct

Region, region_consts = EnumSort("Region", REGIONS)
Plan, plan_consts = EnumSort("Plan", PLANS)
REG = dict(zip(REGIONS, region_consts))
PLN = dict(zip(PLANS, plan_consts))


class U:
    """Symbolic user."""
    def __init__(self, tag=""):
        self.region = Const("region" + tag, Region)
        self.plan = Const("plan" + tag, Plan)
        self.year = Int("signup_year" + tag)
        self.build = Int("app_build" + tag)
        self.internal = Bool("is_internal" + tag)
        self.seats = Int("seats" + tag)
        self.bucket = Real("bucket_beta_pro" + tag)

    def domain(self):
        return And(self.year >= 1990, self.year <= 2035, self.build >= 0, self.build <= 100000,
                   self.seats >= 0, self.seats <= 10**7, self.bucket >= 0, self.bucket < 100)

    def get(self, t):
        return {"region": self.region, "plan": self.plan, "year": self.year, "build": self.build,
                "internal": self.internal, "seats": self.seats, "bucket": self.bucket}[t]


RAMP_T = Real("ramp_t")


def zval(t, v):
    if v == "T":
        return RAMP_T
    if t == "region":
        return REG[v]
    if t == "plan":
        return PLN[v]
    if t == "bucket":
        return RealVal(v)
    if t == "internal":
        return BoolVal(v)
    return IntVal(v)


def zcond(cond, u):
    t, o, v = cond
    x = u.get(t)
    if o == "EQ":
        return x == zval(t, v)
    if o == "NEQ":
        return x != zval(t, v)
    if o == "IN":
        return Or(*[x == zval(t, e) for e in v])
    if o == "LT":
        return x < zval(t, v)
    if o == "GTE":
        return x >= zval(t, v)
    if o == "SPLIT":
        return x <= zval(t, v)
    raise ValueError(o)


def zseg(cfg, name, u):
    mode, conds = cfg["segments"][name]
    parts = [zcond(c, u) for c in conds]
    return And(*parts) if mode == "ALL" else Or(*parts)


SID = {}


def sid(state):
    if state not in SID:
        SID[state] = len(SID)
    return SID[state]


def zserve(cfg, feat, u):
    f = cfg["features"][feat]
    e = IntVal(sid(f["default"]))
    for s, st in reversed(f["ov"]):
        e = If(zseg(cfg, s, u), IntVal(sid(st)), e)
    return e


def candidate_states(cfg, feat):
    f = cfg["features"][feat]
    out = [f["default"]] + [st for _, st in f["ov"]]
    seen = []
    for s in out:
        if s not in seen:
            seen.append(s)
    return seen


def zbad(name, cfg, u):
    """Z3 violation predicate for invariants (same definitions as the concrete ones)."""
    if name == "I-001":
        return And(zserve(cfg, "new_pricing", u) == sid((ON, "B")), zserve(cfg, "legacy_tax_rules", u) == sid((OFF, None)))
    if name == "I-002":
        return And(u.region == REG["EU"], u.plan == PLN["free"], zserve(cfg, "bulk_discount", u) == sid((ON, None)))
    if name == "I-003":
        return zserve(cfg, "checkout_cta", u) == sid((ON, "urgency"))
    raise ValueError(name)


def prove(name, cfg):
    """Returns ('PROVED', None) or ('VIOLATED', model dict)."""
    s = Solver()
    u = U()
    s.add(u.domain(), zbad(name, cfg, u))
    r = s.check()
    if r == unsat:
        return "PROVED", None
    m = s.model()
    return "VIOLATED", {k: str(m.eval(getattr(u, k), model_completion=True)) for k in ["region", "plan", "year", "build", "internal", "seats", "bucket"]}


def model_witness(u, m):
    return {"region": str(m.eval(u.region, model_completion=True)), "plan": str(m.eval(u.plan, model_completion=True)),
            "signup_year": str(m.eval(u.year, model_completion=True)), "app_build": str(m.eval(u.build, model_completion=True)),
            "is_internal": str(m.eval(u.internal, model_completion=True)), "seats": str(m.eval(u.seats, model_completion=True)),
            "bucket": str(m.eval(u.bucket, model_completion=True))}

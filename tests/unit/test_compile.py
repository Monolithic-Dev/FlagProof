"""Unit tests for flagproof.invariants.compile."""

from __future__ import annotations

import random
from pathlib import Path

import z3

from flagproof.config.loader import load_config
from flagproof.config.model import Feature, ServeState
from flagproof.engine.replay import replay_user
from flagproof.invariants.compile import (
    compile_expr,
    compile_invariant_violation,
    equivalent,
    eval_concrete,
)
from flagproof.invariants.schema import (
    AllExpr,
    AnyExpr,
    FeatureAtom,
    Invariant,
    NotExpr,
    UserAtom,
)
from flagproof.solver.domains import Domains, TraitSpec
from flagproof.solver.encode import encode_config

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"


def test_serves_requires_enabled() -> None:
    config = load_config(document=DEMO_DOC)[0]
    # Disabled feature still holding value="B" must NOT satisfy {serves: B}
    served = {"new_pricing": ServeState(enabled=False, value="B")}
    atom = FeatureAtom(feature="new_pricing", serves="B")
    assert eval_concrete(atom, {}, served) is False

    # Check Z3 compilation matches: enabled == False implies serves("B") is False
    enc = encode_config(config)
    term = enc.served("new_pricing")
    s = z3.Solver()
    s.add(z3.Not(term.enabled))
    s.add(compile_expr(enc, atom))
    assert s.check() == z3.unsat


def test_serves_not() -> None:
    config = load_config(document=DEMO_DOC)[0]
    atom = FeatureAtom(feature="new_pricing", serves_not="B")

    # enabled=True, value="A" -> True
    assert eval_concrete(atom, {}, {"new_pricing": ServeState(enabled=True, value="A")}) is True
    # enabled=True, value="B" -> False
    assert eval_concrete(atom, {}, {"new_pricing": ServeState(enabled=True, value="B")}) is False
    # enabled=False, value="A" -> False (disabled flag cannot serve anything)
    assert eval_concrete(atom, {}, {"new_pricing": ServeState(enabled=False, value="A")}) is False

    # Same in Z3
    enc = encode_config(config)
    term = enc.served("new_pricing")
    s = z3.Solver()
    s.add(z3.Not(term.enabled))
    s.add(compile_expr(enc, atom))
    assert s.check() == z3.unsat


def test_user_atoms_match_segment_semantics() -> None:
    config = load_config(document=DEMO_DOC)[0]
    enc = encode_config(config)
    specs = {
        "plan": TraitSpec(name="plan", type="string", literals=["free", "pro"]),
        "app_build": TraitSpec(name="app_build", type="int"),
        "signup_year": TraitSpec(name="signup_year", type="int"),
    }
    expr = AllExpr(
        all=[
            UserAtom(user={"plan": {"in": ["pro", "enterprise"]}}),
            UserAtom(user={"app_build": {"gte": 400}, "signup_year": {"modulo": [2, 1]}}),
        ]
    )
    z3_pred = compile_expr(enc, expr)

    cases = [
        {"plan": "pro", "app_build": 430, "signup_year": 2021},  # True
        {"plan": "free", "app_build": 430, "signup_year": 2021},  # False
        {"plan": "pro", "app_build": 430, "signup_year": 2022},  # False
        {"app_build": 430, "signup_year": 2021},  # missing plan -> False
    ]
    for traits in cases:
        s = z3.Solver()
        for tname in ("plan", "app_build", "signup_year"):
            isset = enc.domains.isset[tname]
            val = enc.domains.val[tname]
            if tname not in traits:
                s.add(z3.Not(isset))
            else:
                s.add(isset)
                v = traits[tname]
                if isinstance(v, str):
                    s.add(val == enc.domains.string_const(tname, v))
                else:
                    s.add(val == v)
        s.add(z3_pred)
        z3_match = s.check() == z3.sat
        py_match = eval_concrete(expr, traits, {}, specs)
        assert z3_match == py_match


def test_eval_concrete_matches_z3_on_random_users() -> None:
    config = load_config(document=DEMO_DOC)[0]
    enc = encode_config(config)
    expr = AnyExpr(
        any=[
            AllExpr(
                all=[
                    FeatureAtom(feature="new_pricing", serves="B"),
                    FeatureAtom(feature="legacy_tax_rules", enabled=False),
                ]
            ),
            NotExpr(not_=UserAtom(user={"region": {"equals": "EU"}})),
        ]
    )
    compiled = compile_expr(enc, expr)
    rng = random.Random(42)

    for i in range(50):
        traits: dict[str, str | int] = {}
        if rng.random() < 0.8:
            traits["region"] = rng.choice(["EU", "US", "KR", "JP"])
        if rng.random() < 0.8:
            traits["plan"] = rng.choice(["free", "pro", "trial", "enterprise"])
        if rng.random() < 0.8:
            traits["signup_year"] = rng.choice([2019, 2020, 2021, 2022, 2024])
        if rng.random() < 0.8:
            traits["app_build"] = rng.choice([300, 400, 430, 500])

        ident = f"rand-{i}"
        served = replay_user(config, traits, ident)
        py_res = eval_concrete(expr, traits, served, enc.domains.trait_specs)

        s = z3.Solver()
        for tname in ("region", "plan", "signup_year", "app_build"):
            isset = enc.domains.isset[tname]
            val = enc.domains.val[tname]
            if tname not in traits:
                s.add(z3.Not(isset))
            else:
                s.add(isset)
                tv = traits[tname]
                if isinstance(tv, str):
                    s.add(val == enc.domains.string_const(tname, tv))
                else:
                    s.add(val == tv)
        for fname in ("new_pricing", "legacy_tax_rules"):
            term = enc.served(fname)
            st = served[fname]
            s.add(term.enabled == z3.BoolVal(st.enabled))
            c = term.value_const(st.value)
            assert c is not None
            s.add(term.value == c)
        s.add(compiled)
        assert (s.check() == z3.sat) == py_res


def test_equivalent_true_and_false() -> None:
    config = load_config(document=DEMO_DOC)[0]
    domains = Domains.from_config(config)
    # Build two minimal features to avoid unused-import warnings and verify equivalence cleanly
    assert isinstance(config.features["new_pricing"], Feature)
    enc = encode_config(config, domains=domains)

    a = AllExpr(
        all=[
            FeatureAtom(feature="new_pricing", serves="B"),
            FeatureAtom(feature="legacy_tax_rules", enabled=False),
        ]
    )
    b = NotExpr(
        not_=AnyExpr(
            any=[
                NotExpr(not_=FeatureAtom(feature="new_pricing", serves="B")),
                FeatureAtom(feature="legacy_tax_rules", enabled=True),
            ]
        )
    )
    c = FeatureAtom(feature="new_pricing", serves="A")

    assert equivalent(enc, a, b) is True
    assert equivalent(enc, a, c) is False

    # Sanity check compile_invariant_violation on NotExpr(never) vs implies
    inv_never = Invariant(id="I-001", description="never test", severity="critical", never=a)
    inv_implies = Invariant(
        id="I-002",
        description="implies test",
        severity="critical",
        implies={
            "if": FeatureAtom(feature="new_pricing", serves="B"),
            "then": FeatureAtom(feature="legacy_tax_rules", enabled=True),
        },
    )
    s = z3.Solver()
    s.add(
        compile_invariant_violation(enc, inv_never) != compile_invariant_violation(enc, inv_implies)
    )
    assert s.check() == z3.unsat

"""Compile flagproof.yaml invariant expressions to Z3 and pure Python."""

from __future__ import annotations

from typing import Any, cast

import z3

from flagproof.config.model import Condition, ConfigModel, ServeState
from flagproof.constants import SOLVER_TIMEOUT_MS
from flagproof.invariants.schema import (
    AllExpr,
    AnyExpr,
    Expr,
    FeatureAtom,
    Invariant,
    NotExpr,
    UserAtom,
)
from flagproof.solver.domains import TraitSpec, _parse_in_items, coerce_constant
from flagproof.solver.encode import Encoding

_USER_OP_TO_FLAGSMITH = {
    "equals": "EQUAL",
    "not_equals": "NOT_EQUAL",
    "gt": "GREATER_THAN",
    "gte": "GREATER_THAN_INCLUSIVE",
    "lt": "LESS_THAN",
    "lte": "LESS_THAN_INCLUSIVE",
    "in": "IN",
    "is_set": "IS_SET",
    "modulo": "MODULO",
}


def _user_op_to_condition(trait: str, op: str, val: Any, idx: int) -> Condition:
    if op == "is_set":
        fs_op = "IS_SET" if bool(val) else "IS_NOT_SET"
        fs_val = ""
    elif op == "modulo":
        fs_op = "MODULO"
        fs_val = f"{val[0]}|{val[1]}"
    elif op == "in":
        fs_op = "IN"
        import json

        fs_val = json.dumps([str(x) for x in val])
    elif op == "equals" and isinstance(val, bool):
        fs_op = "EQUAL"
        fs_val = "true" if val else "false"
    elif op == "not_equals" and isinstance(val, bool):
        fs_op = "NOT_EQUAL"
        fs_val = "true" if val else "false"
    else:
        fs_op = _USER_OP_TO_FLAGSMITH[op]
        fs_val = str(val)
    return Condition(id=f"inv.{idx}", operator=fs_op, property=trait, value=fs_val)


def user_atom_term(enc: Encoding, atom: UserAtom) -> z3.BoolRef:
    """Compile a UserAtom into a Z3 BoolRef using segment-identical semantics."""
    parts: list[z3.BoolRef] = []
    idx = 0
    for trait_name, ops in sorted(atom.user.items()):
        for op, val in sorted(ops.items()):
            cond = _user_op_to_condition(trait_name, op, val, idx)
            idx += 1
            # Encode directly without touching segment CoverageTracker
            parts.append(_encode_inv_user_cond(enc, cond))
    if not parts:
        return cast(z3.BoolRef, z3.BoolVal(True))
    return cast(z3.BoolRef, parts[0] if len(parts) == 1 else z3.And(*parts))


def _encode_inv_user_cond(enc: Encoding, cond: Condition) -> z3.BoolRef:
    """Encode an invariant user condition without mutating config coverage counts."""
    op = cond.operator
    prop = cond.property or ""
    enc.domains.ensure_trait(prop)
    spec = enc.domains.trait_specs[prop]
    isset_var = enc.domains.isset[prop]
    val_var = enc.domains.val[prop]

    if op == "IS_SET":
        return isset_var
    if op == "IS_NOT_SET":
        return cast(z3.BoolRef, z3.Not(isset_var))
    if op == "MODULO":
        if spec.type != "int":
            return cast(z3.BoolRef, z3.BoolVal(False))
        div_raw, rem_raw = cond.value.split("|", 1)
        divisor, remainder = int(div_raw), int(rem_raw)
        if divisor == 0 or (divisor > 0 and (remainder < 0 or remainder >= divisor)):
            return cast(z3.BoolRef, z3.BoolVal(False))
        int_var = cast(z3.ArithRef, val_var)
        return cast(z3.BoolRef, z3.And(isset_var, (int_var % divisor) == remainder))
    if op == "IN":
        items = _parse_in_items(cond.value)
        if spec.type == "string":
            clauses = [val_var == enc.domains.string_const(prop, item) for item in items]
            return cast(
                z3.BoolRef,
                z3.And(isset_var, z3.Or(*clauses) if clauses else z3.BoolVal(False)),
            )
        if spec.type == "int":
            int_clauses: list[z3.BoolRef] = []
            for item in items:
                coerced = coerce_constant(spec, item)
                if isinstance(coerced, int) and not isinstance(coerced, bool):
                    int_clauses.append(cast(z3.BoolRef, val_var == coerced))
            return cast(
                z3.BoolRef,
                z3.And(isset_var, z3.Or(*int_clauses) if int_clauses else z3.BoolVal(False)),
            )
        return cast(z3.BoolRef, z3.BoolVal(False))

    if op in ("GREATER_THAN", "GREATER_THAN_INCLUSIVE", "LESS_THAN", "LESS_THAN_INCLUSIVE"):
        if spec.type not in ("int", "float"):
            return cast(z3.BoolRef, z3.BoolVal(False))
        coerced = coerce_constant(spec, cond.value)
        if coerced is None or isinstance(coerced, bool):
            return cast(z3.BoolRef, z3.BoolVal(False))
        rhs = (
            z3.IntVal(coerced)
            if spec.type == "int" and isinstance(coerced, int)
            else z3.RealVal(repr(float(coerced)))
        )
        arith = cast(z3.ArithRef, val_var)
        cmp = (
            arith > rhs
            if op == "GREATER_THAN"
            else arith >= rhs
            if op == "GREATER_THAN_INCLUSIVE"
            else arith < rhs
            if op == "LESS_THAN"
            else arith <= rhs
        )
        return cast(z3.BoolRef, z3.And(isset_var, cmp))

    # EQUAL / NOT_EQUAL
    if spec.type == "bool":
        bval = cond.value not in ("False", "false")
        expr = val_var == z3.BoolVal(bval) if op == "EQUAL" else val_var != z3.BoolVal(bval)
        return cast(z3.BoolRef, z3.And(isset_var, expr))

    coerced = coerce_constant(spec, cond.value)
    if coerced is None:
        return cast(z3.BoolRef, z3.BoolVal(False))
    if spec.type == "string":
        target = enc.domains.string_const(prop, str(coerced))
    elif spec.type == "int" and isinstance(coerced, int):
        target = z3.IntVal(coerced)
    elif spec.type == "float" and isinstance(coerced, (int, float)):
        target = z3.RealVal(repr(float(coerced)))
    else:
        return cast(z3.BoolRef, z3.BoolVal(False))

    cmp_eq = val_var == target if op == "EQUAL" else val_var != target
    return cast(z3.BoolRef, z3.And(isset_var, cmp_eq))


def compile_expr(enc: Encoding, expr: Expr) -> z3.BoolRef:
    """Compile an invariant expression into a Z3 BoolRef over enc."""
    if isinstance(expr, FeatureAtom):
        term = enc.served(expr.feature)
        if expr.enabled is True:
            return term.enabled
        if expr.enabled is False:
            return cast(z3.BoolRef, z3.Not(term.enabled))
        if expr.serves is not None:
            const = term.value_const(expr.serves)
            if const is None:
                return cast(z3.BoolRef, z3.BoolVal(False))
            return cast(z3.BoolRef, z3.And(term.enabled, term.value == const))
        # serves_not
        assert expr.serves_not is not None
        const = term.value_const(expr.serves_not)
        if const is None:
            return term.enabled
        return cast(z3.BoolRef, z3.And(term.enabled, term.value != const))

    if isinstance(expr, UserAtom):
        return user_atom_term(enc, expr)

    if isinstance(expr, AllExpr):
        if not expr.all:
            return cast(z3.BoolRef, z3.BoolVal(True))
        items = [compile_expr(enc, sub) for sub in expr.all]
        return cast(z3.BoolRef, items[0] if len(items) == 1 else z3.And(*items))

    if isinstance(expr, AnyExpr):
        if not expr.any:
            return cast(z3.BoolRef, z3.BoolVal(False))
        items = [compile_expr(enc, sub) for sub in expr.any]
        return cast(z3.BoolRef, items[0] if len(items) == 1 else z3.Or(*items))

    assert isinstance(expr, NotExpr)
    return cast(z3.BoolRef, z3.Not(compile_expr(enc, expr.not_)))


def compile_invariant_violation(enc: Encoding, inv: Invariant) -> z3.BoolRef:
    """Compile the violation condition (SAT iff a user violates inv)."""
    if inv.never is not None:
        return compile_expr(enc, inv.never)
    assert inv.implies is not None
    return cast(
        z3.BoolRef,
        z3.And(
            compile_expr(enc, inv.implies.if_),
            z3.Not(compile_expr(enc, inv.implies.then)),
        ),
    )


def expr_features(expr: Expr) -> list[str]:
    """Return sorted unique feature names referenced in expr."""
    found: set[str] = set()

    def walk(node: Expr) -> None:
        if isinstance(node, FeatureAtom):
            found.add(node.feature)
        elif isinstance(node, AllExpr):
            for s in node.all:
                walk(s)
        elif isinstance(node, AnyExpr):
            for s in node.any:
                walk(s)
        elif isinstance(node, NotExpr):
            walk(node.not_)

    walk(expr)
    return sorted(found)


def invariant_features(inv: Invariant) -> list[str]:
    """Return sorted unique feature names referenced in an invariant."""
    if inv.never is not None:
        return expr_features(inv.never)
    assert inv.implies is not None
    return sorted(set(expr_features(inv.implies.if_)) | set(expr_features(inv.implies.then)))


def _eval_user_op(raw_val: Any, op: str, target: Any, spec: TraitSpec | None) -> bool:
    if op == "is_set":
        return (raw_val is not None) if bool(target) else (raw_val is None)
    if raw_val is None:
        return False

    if op == "in":
        items = [str(x) for x in target]
        if isinstance(raw_val, bool):
            return False
        if isinstance(raw_val, int):
            return str(raw_val) in items
        if isinstance(raw_val, str):
            return raw_val in items
        return False

    if op == "modulo":
        if isinstance(raw_val, bool) or not isinstance(raw_val, int):
            return False
        divisor, rem = int(target[0]), int(target[1])
        if divisor == 0:
            return False
        return (raw_val % divisor) == rem

    if op in ("gt", "gte", "lt", "lte"):
        if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)):
            return False
        if spec is not None and spec.type not in ("int", "float"):
            return False
        rhs = float(target) if isinstance(raw_val, float) else int(target)
        if op == "gt":
            return raw_val > rhs
        if op == "gte":
            return raw_val >= rhs
        if op == "lt":
            return raw_val < rhs
        return raw_val <= rhs

    # equals / not_equals
    if isinstance(raw_val, bool):
        if not isinstance(target, bool):
            btarget = str(target).lower() not in ("false", "0")
        else:
            btarget = target
        return (raw_val == btarget) if op == "equals" else (raw_val != btarget)
    if isinstance(raw_val, int):
        try:
            itarget = int(target)
        except (TypeError, ValueError):
            return False
        return (raw_val == itarget) if op == "equals" else (raw_val != itarget)
    if isinstance(raw_val, float):
        try:
            ftarget = float(target)
        except (TypeError, ValueError):
            return False
        return (raw_val == ftarget) if op == "equals" else (raw_val != ftarget)
    starget = str(target)
    return (str(raw_val) == starget) if op == "equals" else (str(raw_val) != starget)


def eval_concrete(
    expr: Expr,
    traits: dict[str, Any],
    served: dict[str, ServeState],
    trait_specs: dict[str, TraitSpec] | None = None,
) -> bool:
    """Evaluate an invariant expression concretely against traits and engine ServeStates."""
    if isinstance(expr, FeatureAtom):
        state = served.get(expr.feature)
        if state is None:
            return False
        if expr.enabled is not None:
            return state.enabled == expr.enabled
        if expr.serves is not None:
            return state.enabled and state.value == expr.serves
        assert expr.serves_not is not None
        return state.enabled and state.value != expr.serves_not

    if isinstance(expr, UserAtom):
        for tname, ops in expr.user.items():
            raw_v = traits.get(tname)
            spec = trait_specs.get(tname) if trait_specs else None
            for op, val in ops.items():
                if not _eval_user_op(raw_v, op, val, spec):
                    return False
        return True

    if isinstance(expr, AllExpr):
        return all(eval_concrete(s, traits, served, trait_specs) for s in expr.all)
    if isinstance(expr, AnyExpr):
        return any(eval_concrete(s, traits, served, trait_specs) for s in expr.any)
    assert isinstance(expr, NotExpr)
    return not eval_concrete(expr.not_, traits, served, trait_specs)


def eval_invariant_violation_concrete(
    inv: Invariant,
    traits: dict[str, Any],
    served: dict[str, ServeState],
    trait_specs: dict[str, TraitSpec] | None = None,
) -> bool:
    """Return True if the concrete user violates inv."""
    if inv.never is not None:
        return eval_concrete(inv.never, traits, served, trait_specs)
    assert inv.implies is not None
    return eval_concrete(inv.implies.if_, traits, served, trait_specs) and not eval_concrete(
        inv.implies.then, traits, served, trait_specs
    )


def equivalent(
    enc: Encoding,
    a: Expr,
    b: Expr,
    *,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> bool:
    """Return True iff expressions a and b are logically equivalent under enc."""
    za = compile_expr(enc, a)
    zb = compile_expr(enc, b)
    s = z3.Solver()
    s.set("timeout", timeout_ms)
    s.add(enc.domains.bucket_constraints())
    s.add(za != zb)
    return bool(s.check() == z3.unsat)


def config_trait_specs(config: ConfigModel) -> dict[str, TraitSpec]:
    """Helper for callers without InvariantFile trait declarations."""
    from flagproof.solver.domains import infer_trait_specs

    return infer_trait_specs(config)

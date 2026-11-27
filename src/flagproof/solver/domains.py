"""Trait domain inference, constant coercion, and Z3 variable management."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from itertools import count
from typing import Literal, cast

import z3
from pydantic import BaseModel

from flagproof.config.model import Condition, ConfigModel, Rule
from flagproof.errors import UsageError

_SORT_SEQ = count(1)
_STRING_ENUM_CACHE: dict[tuple[str, int, bool], tuple[z3.SortRef, list[z3.ExprRef]]] = {}

TraitType = Literal["string", "int", "float", "bool"]

_INT_RE = re.compile(r"^-?\d+$")
_NUMERIC_OPS = frozenset(
    {
        "GREATER_THAN",
        "GREATER_THAN_INCLUSIVE",
        "LESS_THAN",
        "LESS_THAN_INCLUSIVE",
        "MODULO",
    }
)
_TYPED_OPS = frozenset(
    {
        "EQUAL",
        "NOT_EQUAL",
        "GREATER_THAN",
        "GREATER_THAN_INCLUSIVE",
        "LESS_THAN",
        "LESS_THAN_INCLUSIVE",
        "IN",
        "MODULO",
    }
)


class TraitSpec(BaseModel):
    """Declared or inferred trait specification."""

    name: str
    type: TraitType
    allowed_values: list[str] | None = None


def _classify_scalar_literal(raw: str) -> TraitType:
    low = raw.lower()
    if low in ("true", "false"):
        return "bool"
    if _INT_RE.match(raw):
        return "int"
    try:
        num = float(raw)
        if math.isfinite(num):
            return "float"
    except ValueError:
        pass
    return "string"


def _infer_condition_type(cond: Condition) -> TraitType | None:
    op = cond.operator
    if op not in _TYPED_OPS:
        return None
    if op == "MODULO":
        if "|" in cond.value:
            div_part, rem_part = cond.value.split("|", 1)
            if _INT_RE.match(div_part.strip()) and _INT_RE.match(rem_part.strip()):
                return "int"
            return "float"
        return "int"
    if op in _NUMERIC_OPS:
        if _INT_RE.match(cond.value.strip()):
            return "int"
        try:
            num = float(cond.value.strip())
            if math.isfinite(num):
                return "float"
        except ValueError:
            pass
        return "string"
    if op == "IN":
        items = [x for x in cond.value.split(",") if x != ""]
        if not items:
            return "string"
        kinds = {_classify_scalar_literal(item) for item in items}
        if kinds <= {"int"}:
            return "int"
        if kinds <= {"int", "float"}:
            return "float"
        if kinds <= {"bool"}:
            return "bool"
        return "string"
    return _classify_scalar_literal(cond.value)


def _merge_types(
    trait_name: str,
    first_kind: TraitType,
    first_rule_id: str,
    new_kind: TraitType,
    new_rule_id: str,
) -> TraitType:
    if first_kind == new_kind:
        return first_kind
    if {first_kind, new_kind} == {"int", "float"}:
        return "float"
    raise UsageError(
        f"Conflicting inferred types for trait {trait_name!r}: "
        f"{first_kind} (rule {first_rule_id}) vs {new_kind} (rule {new_rule_id})"
    )


def infer_trait_specs(
    config: ConfigModel,
    declared: dict[str, TraitSpec] | None = None,
) -> dict[str, TraitSpec]:
    """Infer trait types from config rules, with declared types taking precedence (E-14)."""
    specs: dict[str, TraitSpec] = dict(declared) if declared else {}
    inferred: dict[str, tuple[TraitType, str]] = {}

    def walk_rule(rule: Rule) -> None:
        for cond in rule.conditions:
            prop = cond.property
            if not prop or prop.startswith("$.") or prop in specs:
                continue
            cand = _infer_condition_type(cond)
            if prop not in inferred:
                inferred[prop] = (cand or "string", cond.id)
            elif cand is not None:
                prev_kind, prev_id = inferred[prop]
                merged = _merge_types(prop, prev_kind, prev_id, cand, cond.id)
                inferred[prop] = (merged, prev_id if merged == prev_kind else cond.id)
        for child in rule.rules:
            walk_rule(child)

    for seg_id in sorted(config.segments):
        for rule in config.segments[seg_id].rules:
            walk_rule(rule)

    for prop, (kind, _) in sorted(inferred.items()):
        specs[prop] = TraitSpec(name=prop, type=kind)
    return specs


def coerce_constant(trait: TraitSpec, raw: str) -> str | int | float | bool | None:
    """Coerce a raw rule string constant to the trait's type, or None if invalid (E-11)."""
    if trait.type == "string":
        return raw
    if trait.type == "bool":
        low = raw.strip().lower()
        if low == "true":
            return True
        if low == "false":
            return False
        return None
    if trait.type == "int":
        s = raw.strip()
        if not _INT_RE.match(s):
            return None
        try:
            return int(s)
        except ValueError:
            return None
    if trait.type == "float":
        try:
            val = float(raw.strip())
        except ValueError:
            return None
        if not math.isfinite(val):
            return None
        return val
    return None


def _collect_string_constants(
    config: ConfigModel, specs: dict[str, TraitSpec]
) -> dict[str, list[str]]:
    """Collect distinct string constants per string trait in deterministic sorted order."""
    consts: dict[str, set[str]] = {
        name: set(spec.allowed_values or [])
        for name, spec in specs.items()
        if spec.type == "string"
    }

    def walk_rule(rule: Rule) -> None:
        for cond in rule.conditions:
            prop = cond.property
            if not prop or prop not in consts:
                continue
            if cond.operator in ("EQUAL", "NOT_EQUAL"):
                consts[prop].add(cond.value)
            elif cond.operator == "IN":
                for item in _parse_in_items(cond.value):
                    consts[prop].add(item)
        for child in rule.rules:
            walk_rule(child)

    for seg_id in sorted(config.segments):
        for rule in config.segments[seg_id].rules:
            walk_rule(rule)

    return {name: sorted(vals) for name, vals in consts.items()}


def _parse_in_items(raw_value: str) -> list[str]:
    """Parse Flagsmith IN value (JSON list or comma-separated) identically to flag_engine."""
    import json

    if raw_value.startswith("["):
        try:
            parsed = json.loads(raw_value)
            if isinstance(parsed, list):
                return [v if type(v) is str else str(v) for v in parsed]
        except ValueError:
            pass
    return raw_value.split(",")


@dataclass
class StringEnumSort:
    """Finite Z3 enum sort for a string trait with __other__ sentinel."""

    sort: z3.SortRef
    by_literal: dict[str, z3.ExprRef]
    to_literal: dict[str, str]
    other: z3.ExprRef


@dataclass
class Domains:
    """Shared Z3 variables for user traits and hashing buckets."""

    trait_specs: dict[str, TraitSpec]
    extra_strings: dict[str, list[str]] = field(default_factory=dict)
    isset: dict[str, z3.BoolRef] = field(default_factory=dict)
    val: dict[str, z3.ExprRef] = field(default_factory=dict)
    string_sorts: dict[str, StringEnumSort] = field(default_factory=dict)
    buckets: dict[int | str, z3.ArithRef] = field(default_factory=dict)
    _sort_counter: int = 0

    @classmethod
    def from_config(
        cls,
        config: ConfigModel,
        *,
        declared: dict[str, TraitSpec] | None = None,
        extra_strings: Mapping[str, Iterable[str]] | None = None,
    ) -> Domains:
        specs = infer_trait_specs(config, declared)
        collected = _collect_string_constants(config, specs)
        if extra_strings:
            for trait_name, vals in extra_strings.items():
                existing = set(collected.get(trait_name, []))
                existing.update(vals)
                collected[trait_name] = sorted(existing)
        domains = cls(trait_specs=specs, extra_strings=collected)
        for name in sorted(specs):
            domains.ensure_trait(name)
        return domains

    def ensure_trait(self, name: str) -> None:
        """Create Z3 isset/val variables for a trait if not already created."""
        if name in self.val:
            return
        spec = self.trait_specs.get(name)
        if spec is None:
            spec = TraitSpec(name=name, type="string")
            self.trait_specs[name] = spec

        self.isset[name] = cast(z3.BoolRef, z3.Bool(f"isset_{name}"))
        if spec.type == "int":
            self.val[name] = z3.Int(f"val_{name}")
        elif spec.type == "float":
            self.val[name] = z3.Real(f"val_{name}")
        elif spec.type == "bool":
            self.val[name] = z3.Bool(f"val_{name}")
        else:
            literals = sorted(set(self.extra_strings.get(name, [])))
            include_other = spec.allowed_values is None
            cache_key = (name, len(literals), include_other)
            if cache_key in _STRING_ENUM_CACHE:
                enum_sort, enum_consts = _STRING_ENUM_CACHE[cache_key]
            else:
                sort_id = next(_SORT_SEQ)
                sort_name = f"StrSort_{sort_id}"
                member_names = [f"m_{sort_id}_{i}" for i in range(len(literals))]
                other_sym = f"m_other_{sort_id}"
                if include_other:
                    all_syms = [*member_names, other_sym]
                else:
                    all_syms = member_names if member_names else [other_sym]
                enum_sort, enum_consts = z3.EnumSort(sort_name, all_syms)
                _STRING_ENUM_CACHE[cache_key] = (enum_sort, enum_consts)
            by_lit: dict[str, z3.ExprRef] = {}
            to_lit: dict[str, str] = {}
            for idx, lit in enumerate(literals):
                const = enum_consts[idx]
                by_lit[lit] = const
                to_lit[str(const)] = lit
            other_const = (
                enum_consts[-1] if spec.allowed_values is None or not literals else enum_consts[0]
            )
            to_lit[str(other_const)] = (
                "__other__"
                if spec.allowed_values is None
                else to_lit.get(str(other_const), "__other__")
            )
            self.string_sorts[name] = StringEnumSort(
                sort=enum_sort,
                by_literal=by_lit,
                to_literal=to_lit,
                other=other_const,
            )
            self.val[name] = z3.Const(f"val_{name}", enum_sort)

    def string_const(self, trait_name: str, literal: str) -> z3.ExprRef:
        """Return the Z3 enum constant for a string trait literal (or __other__)."""
        sort_info = self.string_sorts[trait_name]
        return sort_info.by_literal.get(literal, sort_info.other)

    def bucket(self, key: int | str) -> z3.ArithRef:
        """Return the memoised bucket Real variable in [0, 100) for a hash key."""
        if key not in self.buckets:
            self.buckets[key] = cast(z3.ArithRef, z3.Real(f"bucket_{key}"))
        return self.buckets[key]

    def bucket_constraints(self) -> list[z3.BoolRef]:
        """Return 0 <= bucket < 100 bounds for all created bucket variables."""
        constraints: list[z3.BoolRef] = []
        for key in sorted(self.buckets, key=str):
            b = self.buckets[key]
            constraints.append(cast(z3.BoolRef, b >= 0))
            constraints.append(cast(z3.BoolRef, b < 100))
        return constraints

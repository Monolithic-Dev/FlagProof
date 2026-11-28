"""Encode ConfigModel targeting rules and served feature states into Z3."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import count
from typing import Any, cast

import z3

from flagproof.config.model import (
    Condition,
    ConfigModel,
    Coverage,
    Feature,
    FeatureValue,
    Rule,
    ServeState,
)
from flagproof.errors import UsageError
from flagproof.solver.domains import Domains, TraitSpec, _parse_in_items, coerce_constant
from flagproof.solver.unsupported import SUPPORTED_OPERATORS, CoverageTracker

_COMPARISON_OPS = frozenset(
    {
        "GREATER_THAN",
        "GREATER_THAN_INCLUSIVE",
        "LESS_THAN",
        "LESS_THAN_INCLUSIVE",
    }
)
_FEAT_SORT_SEQ = count(1)
_FEAT_ENUM_CACHE: dict[tuple[int, int], tuple[z3.SortRef, list[z3.ExprRef]]] = {}


def _is_semver_value(raw: str) -> bool:
    return raw.endswith(":semver")


_SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


def _parse_semver(raw: str) -> tuple[int, int, int] | None:
    match = _SEMVER_RE.fullmatch(raw.removesuffix(":semver"))
    return (int(match.group(1)), int(match.group(2)), int(match.group(3))) if match else None


def _val_key(v: str | int | bool | None) -> tuple[str, str | int | bool | None]:
    if v is None:
        return ("none", None)
    if isinstance(v, bool):
        return ("bool", v)
    if isinstance(v, int):
        return ("int", v)
    return ("str", v)


@dataclass
class ServedTerm:
    """Z3 representation of a feature's served (enabled, value) state."""

    enabled: z3.BoolRef
    value: z3.ExprRef
    value_sort: z3.SortRef
    by_key: dict[tuple[str, str | int | bool | None], z3.ExprRef]
    to_python: dict[str, str | int | bool | None]

    def value_const(self, raw: str | int | bool | None) -> z3.ExprRef | None:
        """Return the Z3 enum constant corresponding to a Python feature value."""
        return self.by_key.get(_val_key(raw))


@dataclass
class Encoding:
    """Memoised Z3 encoding of a ConfigModel over shared user Domains."""

    config: ConfigModel
    domains: Domains
    tracker: CoverageTracker = field(default_factory=CoverageTracker)
    unsupported_bools: dict[str, z3.BoolRef] = field(default_factory=dict)
    identity_override_counts: dict[str, int] = field(default_factory=dict)
    bucket_thresholds: dict[int | str, set[float]] = field(default_factory=dict)
    bucket_modes: dict[int | str, str] = field(default_factory=dict)
    allow_identity_jsonpath: bool = False
    split_symbols: dict[int, z3.ArithRef] = field(default_factory=dict)
    override_defaults: dict[str, FeatureValue] = field(default_factory=dict)
    _segment_terms: dict[int, z3.BoolRef] = field(default_factory=dict)
    _segment_unsupported: dict[int, list[str]] = field(default_factory=dict)
    _served_terms: dict[str, ServedTerm] = field(default_factory=dict)
    _serving: set[str] = field(default_factory=set)
    _feat_sort_counter: int = 0

    def _record_threshold(self, key: int | str, threshold: float, mode: str = "split") -> None:
        if 0.0 <= threshold <= 100.0:
            self.bucket_thresholds.setdefault(key, set()).add(threshold)
            self.bucket_modes.setdefault(key, mode)

    def _unsupported_var(
        self, cond: Condition, segment_id: int, segment_name: str, reason: str
    ) -> z3.BoolRef:
        if cond.id not in self.unsupported_bools:
            self.unsupported_bools[cond.id] = cast(z3.BoolRef, z3.Bool(f"u_{cond.id}"))
        self.tracker.record_unsupported(cond, segment_name, reason)
        sink = self._segment_unsupported.setdefault(segment_id, [])
        if cond.id not in sink:
            sink.append(cond.id)
        return self.unsupported_bools[cond.id]

    def condition_match(self, cond: Condition, segment_id: int, segment_name: str) -> z3.BoolRef:
        """Encode one leaf Condition into a Z3 BoolRef."""
        op = cond.operator
        if op not in SUPPORTED_OPERATORS:
            return self._unsupported_var(
                cond, segment_id, segment_name, f"unsupported_operator:{op}"
            )

        if op == "PERCENTAGE_SPLIT":
            if segment_id in self.split_symbols:
                b = self.domains.bucket(segment_id)
                self.tracker.record_supported(cond)
                return cast(z3.BoolRef, b <= self.split_symbols[segment_id])
            try:
                threshold = float(cond.value)
            except ValueError:
                self.tracker.record_supported(cond)
                return cast(z3.BoolRef, z3.BoolVal(False))
            b = self.domains.bucket(segment_id)
            self._record_threshold(segment_id, threshold)
            self.tracker.record_supported(cond)
            return cast(z3.BoolRef, b <= z3.RealVal(repr(threshold)))

        prop = cond.property
        if not prop:
            self.tracker.record_supported(cond)
            return cast(z3.BoolRef, z3.BoolVal(False))

        # Handle JSONPath properties
        if prop.startswith("$."):
            if prop == "$.environment.name":
                return self._encode_constant_string_cond(cond, self.config.environment)
            if prop == "$.identity.identifier" and self.allow_identity_jsonpath:
                prop = "__identity_identifier__"
                if prop not in self.domains.val:
                    self.domains.trait_specs[prop] = TraitSpec(name=prop, type="string")
                    self.domains.ensure_trait(prop)
            else:
                return self._unsupported_var(cond, segment_id, segment_name, "jsonpath_property")

        self.domains.ensure_trait(prop)
        spec = self.domains.trait_specs[prop]
        isset_var = self.domains.isset[prop]
        val_var = self.domains.val[prop]

        if _is_semver_value(cond.value) and op in ({"EQUAL", "NOT_EQUAL"} | _COMPARISON_OPS):
            if spec.type != "string" or spec.allowed_values is None:
                return self._unsupported_var(
                    cond, segment_id, segment_name, "closed_semver_domain_required"
                )
            target = _parse_semver(cond.value)
            parsed_values = {
                literal: _parse_semver(literal) for literal in spec.allowed_values
            }
            if target is None or any(value is None for value in parsed_values.values()):
                return self._unsupported_var(cond, segment_id, segment_name, "invalid_semver")
            self.tracker.record_supported(cond)
            matches = []
            for literal, parsed in parsed_values.items():
                assert parsed is not None
                is_match = {
                    "EQUAL": parsed == target,
                    "NOT_EQUAL": parsed != target,
                    "GREATER_THAN": parsed > target,
                    "GREATER_THAN_INCLUSIVE": parsed >= target,
                    "LESS_THAN": parsed < target,
                    "LESS_THAN_INCLUSIVE": parsed <= target,
                }[op]
                if is_match:
                    matches.append(val_var == self.domains.string_const(prop, literal))
            body = (
                cast(z3.BoolRef, z3.Or(*matches))
                if matches
                else cast(z3.BoolRef, z3.BoolVal(False))
            )
            return cast(z3.BoolRef, z3.And(isset_var, body))

        if op == "IS_SET":
            self.tracker.record_supported(cond)
            return isset_var
        if op == "IS_NOT_SET":
            self.tracker.record_supported(cond)
            return cast(z3.BoolRef, z3.Not(isset_var))

        if op == "MODULO":
            return self._encode_modulo(cond, segment_id, segment_name, spec, isset_var, val_var)

        if op == "IN":
            self.tracker.record_supported(cond)
            items = _parse_in_items(cond.value)
            if spec.type == "string":
                clauses = [val_var == self.domains.string_const(prop, item) for item in items]
                body = (
                    cast(z3.BoolRef, z3.Or(*clauses))
                    if clauses
                    else cast(z3.BoolRef, z3.BoolVal(False))
                )
                return cast(z3.BoolRef, z3.And(isset_var, body))
            if spec.type == "int":
                int_clauses: list[z3.BoolRef] = []
                for item in items:
                    coerced = coerce_constant(spec, item)
                    if isinstance(coerced, int) and not isinstance(coerced, bool):
                        int_clauses.append(cast(z3.BoolRef, val_var == coerced))
                body = (
                    cast(z3.BoolRef, z3.Or(*int_clauses))
                    if int_clauses
                    else cast(z3.BoolRef, z3.BoolVal(False))
                )
                return cast(z3.BoolRef, z3.And(isset_var, body))
            # Flagsmith IN casts only int (not float or bool) against string set
            return cast(z3.BoolRef, z3.BoolVal(False))

        if op in ("CONTAINS", "NOT_CONTAINS"):
            if spec.type != "string" or spec.allowed_values is None:
                return self._unsupported_var(
                    cond,
                    segment_id,
                    segment_name,
                    "closed_string_domain_required",
                )
            self.tracker.record_supported(cond)
            matches = [
                val_var == self.domains.string_const(prop, literal)
                for literal in spec.allowed_values
                if (cond.value in literal) == (op == "CONTAINS")
            ]
            body = (
                cast(z3.BoolRef, z3.Or(*matches))
                if matches
                else cast(z3.BoolRef, z3.BoolVal(False))
            )
            return cast(z3.BoolRef, z3.And(isset_var, body))

        if op in _COMPARISON_OPS:
            self.tracker.record_supported(cond)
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
            if op == "GREATER_THAN":
                cmp_expr = arith > rhs
            elif op == "GREATER_THAN_INCLUSIVE":
                cmp_expr = arith >= rhs
            elif op == "LESS_THAN":
                cmp_expr = arith < rhs
            else:
                cmp_expr = arith <= rhs
            return cast(z3.BoolRef, z3.And(isset_var, cmp_expr))

        # EQUAL / NOT_EQUAL
        self.tracker.record_supported(cond)
        if spec.type == "bool":
            # flag_engine casts with `v not in ("False", "false")`
            bool_val = cond.value not in ("False", "false")
            eq_expr = (
                cast(z3.BoolRef, val_var == z3.BoolVal(bool_val))
                if op == "EQUAL"
                else cast(z3.BoolRef, val_var != z3.BoolVal(bool_val))
            )
            return cast(z3.BoolRef, z3.And(isset_var, eq_expr))

        coerced = coerce_constant(spec, cond.value)
        if coerced is None:
            return cast(z3.BoolRef, z3.BoolVal(False))

        if spec.type == "string":
            target = self.domains.string_const(prop, str(coerced))
        elif spec.type == "int" and isinstance(coerced, int):
            target = z3.IntVal(coerced)
        elif spec.type == "float" and isinstance(coerced, (int, float)):
            target = z3.RealVal(repr(float(coerced)))
        else:
            return cast(z3.BoolRef, z3.BoolVal(False))

        cmp_eq = val_var == target if op == "EQUAL" else val_var != target
        return cast(z3.BoolRef, z3.And(isset_var, cmp_eq))

    def _encode_constant_string_cond(self, cond: Condition, actual: str) -> z3.BoolRef:
        self.tracker.record_supported(cond)
        op = cond.operator
        if op == "IS_SET":
            return cast(z3.BoolRef, z3.BoolVal(True))
        if op == "IS_NOT_SET":
            return cast(z3.BoolRef, z3.BoolVal(False))
        if op == "EQUAL":
            return cast(z3.BoolRef, z3.BoolVal(actual == cond.value))
        if op == "NOT_EQUAL":
            return cast(z3.BoolRef, z3.BoolVal(actual != cond.value))
        if op == "IN":
            return cast(z3.BoolRef, z3.BoolVal(actual in _parse_in_items(cond.value)))
        return cast(z3.BoolRef, z3.BoolVal(False))

    def _encode_modulo(
        self,
        cond: Condition,
        segment_id: int,
        segment_name: str,
        spec: TraitSpec,
        isset_var: z3.BoolRef,
        val_var: z3.ExprRef,
    ) -> z3.BoolRef:
        if spec.type == "float":
            return self._unsupported_var(cond, segment_id, segment_name, "float_modulo_unsupported")
        if spec.type != "int":
            self.tracker.record_supported(cond)
            return cast(z3.BoolRef, z3.BoolVal(False))
        if "|" not in cond.value:
            self.tracker.record_supported(cond)
            return cast(z3.BoolRef, z3.BoolVal(False))
        div_raw, rem_raw = cond.value.split("|", 1)
        try:
            divisor_f = float(div_raw)
            rem_f = float(rem_raw)
        except ValueError:
            self.tracker.record_supported(cond)
            return cast(z3.BoolRef, z3.BoolVal(False))
        if not divisor_f.is_integer() or not rem_f.is_integer():
            return self._unsupported_var(cond, segment_id, segment_name, "float_modulo_unsupported")
        divisor = int(divisor_f)
        remainder = int(rem_f)
        self.tracker.record_supported(cond)
        if divisor == 0:
            return cast(z3.BoolRef, z3.BoolVal(False))
        if divisor > 0 and (remainder < 0 or remainder >= divisor):
            return cast(z3.BoolRef, z3.BoolVal(False))
        if divisor < 0 and (remainder > 0 or remainder <= divisor):
            return cast(z3.BoolRef, z3.BoolVal(False))
        int_var = cast(z3.ArithRef, val_var)
        return cast(z3.BoolRef, z3.And(isset_var, (int_var % divisor) == remainder))

    @staticmethod
    def _combine_group(rule_type: str, items: list[z3.BoolRef]) -> z3.BoolRef:
        if not items:
            # Matches flag_engine context_matches_rule: empty conditions or empty rules -> True
            return cast(z3.BoolRef, z3.BoolVal(True))
        if rule_type == "ALL":
            return cast(z3.BoolRef, items[0] if len(items) == 1 else z3.And(*items))
        if rule_type == "ANY":
            return cast(z3.BoolRef, items[0] if len(items) == 1 else z3.Or(*items))
        # NONE
        inner = items[0] if len(items) == 1 else z3.Or(*items)
        return cast(z3.BoolRef, z3.Not(inner))

    def rule_match(self, rule: Rule, segment_id: int, segment_name: str) -> z3.BoolRef:
        """Encode a recursive ALL/ANY/NONE rule tree identically to flag_engine."""
        cond_terms = [self.condition_match(c, segment_id, segment_name) for c in rule.conditions]
        sub_terms = [self.rule_match(child, segment_id, segment_name) for child in rule.rules]
        c_match = self._combine_group(rule.type, cond_terms)
        r_match = self._combine_group(rule.type, sub_terms)
        if not cond_terms:
            return r_match
        if not sub_terms:
            return c_match
        return cast(z3.BoolRef, z3.And(c_match, r_match))

    def segment_match(self, segment_id: int) -> z3.BoolRef:
        """Encode a segment's top-level rules (memoised)."""
        if segment_id in self._segment_terms:
            return self._segment_terms[segment_id]
        seg = self.config.segments[segment_id]
        if not seg.rules:
            term = cast(z3.BoolRef, z3.BoolVal(False))
        else:
            parts = [self.rule_match(r, segment_id, seg.name) for r in seg.rules]
            term = cast(z3.BoolRef, parts[0] if len(parts) == 1 else z3.And(*parts))
        self._segment_terms[segment_id] = term
        return term

    def _build_value_sort(
        self, feature: Feature
    ) -> tuple[
        z3.SortRef,
        dict[tuple[str, str | int | bool | None], z3.ExprRef],
        dict[str, str | int | bool | None],
    ]:
        possible: list[str | int | bool | None] = []
        seen: set[tuple[str, str | int | bool | None]] = set()

        def add_val(v: str | int | bool | None) -> None:
            k = _val_key(v)
            if k not in seen:
                seen.add(k)
                possible.append(v)

        eff_default = self.override_defaults.get(feature.name, feature.default)
        add_val(eff_default.value)
        if eff_default.allocations:
            for variant_val in eff_default.allocations:
                add_val(variant_val)
        for v in feature.values:
            add_val(v)
        for ov in feature.overrides:
            add_val(ov.state.value)
            if ov.state.allocations:
                for variant_val in ov.state.allocations:
                    add_val(variant_val)

        if not possible:
            add_val(None)

        feat_cache_key = (feature.id, len(possible))
        if feat_cache_key in _FEAT_ENUM_CACHE:
            enum_sort, enum_consts = _FEAT_ENUM_CACHE[feat_cache_key]
        else:
            sort_id = next(_FEAT_SORT_SEQ)
            sort_name = f"FeatVal_{feature.id}_{sort_id}"
            syms = [f"fv_{sort_id}_{i}" for i in range(len(possible))]
            enum_sort, enum_consts = z3.EnumSort(sort_name, syms)
            _FEAT_ENUM_CACHE[feat_cache_key] = (enum_sort, enum_consts)
        by_key: dict[tuple[str, str | int | bool | None], z3.ExprRef] = {}
        to_python: dict[str, str | int | bool | None] = {}
        for idx, py_val in enumerate(possible):
            c = enum_consts[idx]
            by_key[_val_key(py_val)] = c
            to_python[str(c)] = py_val
        return enum_sort, by_key, to_python

    def _encode_feature_value(
        self,
        fv: FeatureValue,
        bucket_key: int | str,
        by_key: dict[tuple[str, str | int | bool | None], z3.ExprRef],
    ) -> tuple[z3.BoolRef, z3.ExprRef]:
        enabled_term = cast(z3.BoolRef, z3.BoolVal(fv.enabled))
        default_const = by_key[_val_key(fv.value)]

        if not fv.allocations:
            return enabled_term, default_const

        active = [(var, pct) for var, pct in fv.allocations.items() if pct > 0.0]
        if not active:
            return enabled_term, default_const
        if len(active) == 1 and active[0][1] >= 100.0 - 1e-9:
            return enabled_term, by_key[_val_key(active[0][0])]

        b = self.domains.bucket(bucket_key)
        start = 0.0
        expr: z3.ExprRef = default_const
        intervals: list[tuple[z3.BoolRef, z3.ExprRef]] = []
        for variant, pct in active:
            end = start + pct
            self._record_threshold(bucket_key, start, mode="mv")
            self._record_threshold(bucket_key, end, mode="mv")
            cond = cast(
                z3.BoolRef,
                z3.And(b >= z3.RealVal(repr(start)), b < z3.RealVal(repr(end))),
            )
            intervals.append((cond, by_key[_val_key(variant)]))
            start = end

        for cond, target_const in reversed(intervals):
            expr = cast(z3.ExprRef, z3.If(cond, target_const, expr))
        return enabled_term, expr

    def served(self, feature_name: str) -> ServedTerm:
        """Encode and memoise a feature's served (enabled, value) terms."""
        if feature_name in self._served_terms:
            return self._served_terms[feature_name]
        if feature_name in self._serving:
            raise UsageError(f"Cyclic feature prerequisite involving {feature_name!r}")
        self._serving.add(feature_name)

        try:
            feature = self.config.features[feature_name]
            self.identity_override_counts[feature_name] = len(feature.identity_overrides)
            val_sort, by_key, to_python = self._build_value_sort(feature)

            eff_default = self.override_defaults.get(feature_name, feature.default)
            en_expr, val_expr = self._encode_feature_value(eff_default, feature.state_id, by_key)

            # Build nested If chain from lowest priority (last) to highest priority (first)
            for ov in reversed(feature.overrides):
                seg_cond = self.segment_match(ov.segment_id)
                ov_key: int | str = ov.state_id if ov.state_id is not None else feature.state_id
                ov_en, ov_val = self._encode_feature_value(ov.state, ov_key, by_key)
                en_expr = cast(z3.BoolRef, z3.If(seg_cond, ov_en, en_expr))
                val_expr = cast(z3.ExprRef, z3.If(seg_cond, ov_val, val_expr))

            for prerequisite in feature.prerequisites:
                if prerequisite.feature not in self.config.features:
                    raise UsageError(
                        f"Feature {feature_name!r} has unknown prerequisite "
                        f"{prerequisite.feature!r}"
                    )
                dep = self.served(prerequisite.feature)
                requirement = dep.enabled if prerequisite.must_be_enabled else z3.Not(dep.enabled)
                if prerequisite.must_serve is not None:
                    target = dep.value_const(prerequisite.must_serve)
                    if target is None:
                        requirement = cast(z3.BoolRef, z3.BoolVal(False))
                    else:
                        requirement = cast(z3.BoolRef, z3.And(requirement, dep.value == target))
                en_expr = cast(z3.BoolRef, z3.And(en_expr, requirement))

            term = ServedTerm(
                enabled=en_expr,
                value=val_expr,
                value_sort=val_sort,
                by_key=by_key,
                to_python=to_python,
            )
            self._served_terms[feature_name] = term
            return term
        finally:
            self._serving.discard(feature_name)

    def feature_dependency_cone(self, feature_name: str) -> set[int]:
        """Return segments referenced by a feature and its prerequisite dependencies."""
        feature = self.config.features[feature_name]
        out = {ov.segment_id for ov in feature.overrides}
        for prerequisite in feature.prerequisites:
            if prerequisite.feature in self.config.features:
                out.update(self.feature_dependency_cone(prerequisite.feature))
        return out

    def cone_unsupported(self, feature_names: list[str]) -> list[str]:
        """Return unsupported condition IDs inside the dependency cone of feature_names."""
        seg_ids: set[int] = set()
        for fname in feature_names:
            if fname in self.config.features:
                seg_ids.update(self.feature_dependency_cone(fname))
        out: list[str] = []
        for sid in sorted(seg_ids):
            out.extend(self._segment_unsupported.get(sid, []))
        return out

    def coverage(self) -> Coverage:
        """Return encoder coverage summary."""
        return self.tracker.coverage()


def encode_config(
    config: ConfigModel,
    domains: Domains | None = None,
    *,
    all_segments: bool = False,
    allow_identity_jsonpath: bool = False,
    split_symbols: dict[int, z3.ArithRef] | None = None,
    override_defaults: dict[str, FeatureValue] | None = None,
) -> Encoding:
    """Create an Encoding and encode segments + features deterministically."""
    extra_strings: dict[str, set[str]] = {}
    if allow_identity_jsonpath:
        id_vals: set[str] = set()
        for seg_id in sorted(config.segments):
            for rule in config.segments[seg_id].rules:
                _collect_jsonpath_id_strings(rule, id_vals)
        if id_vals:
            extra_strings["__identity_identifier__"] = id_vals

    if domains is None:
        domains = Domains.from_config(config, extra_strings=extra_strings)
    elif allow_identity_jsonpath and "__identity_identifier__" in extra_strings:
        domains.extra_strings["__identity_identifier__"] = sorted(
            extra_strings["__identity_identifier__"]
        )
        domains.trait_specs["__identity_identifier__"] = TraitSpec(
            name="__identity_identifier__", type="string"
        )
        domains.ensure_trait("__identity_identifier__")

    enc = Encoding(
        config=config,
        domains=domains,
        allow_identity_jsonpath=allow_identity_jsonpath,
        split_symbols=dict(split_symbols or {}),
        override_defaults=dict(override_defaults or {}),
    )

    referenced_segments = {
        ov.segment_id for feat in config.features.values() for ov in feat.overrides
    }
    seg_ids = sorted(config.segments) if all_segments else sorted(referenced_segments)
    for seg_id in seg_ids:
        enc.segment_match(seg_id)

    for fname in sorted(config.features):
        enc.served(fname)

    return enc


def _collect_jsonpath_id_strings(rule: Rule, sink: set[str]) -> None:
    for cond in rule.conditions:
        if cond.property == "$.identity.identifier":
            if cond.operator in ("EQUAL", "NOT_EQUAL"):
                sink.add(cond.value)
            elif cond.operator == "IN":
                sink.update(_parse_in_items(cond.value))
    for child in rule.rules:
        _collect_jsonpath_id_strings(child, sink)


def _runtime_trait_matches_spec(value: Any, spec_type: str) -> bool:
    if spec_type == "bool":
        return isinstance(value, bool)
    if spec_type == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if spec_type == "float":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, str)


def evaluate_concrete(
    enc: Encoding,
    traits: dict[str, Any],
    buckets: dict[int | str, float],
    *,
    identity_identifier: str | None = None,
) -> dict[str, ServeState]:
    """Evaluate all features in an Encoding for concrete trait & bucket values."""
    subst: list[tuple[z3.ExprRef, z3.ExprRef]] = []

    effective_traits = dict(traits)
    if enc.allow_identity_jsonpath and identity_identifier is not None:
        effective_traits["__identity_identifier__"] = identity_identifier

    for name in sorted(enc.domains.val):
        isset_var = enc.domains.isset[name]
        val_var = enc.domains.val[name]
        spec = enc.domains.trait_specs[name]
        raw_v = effective_traits.get(name)
        if raw_v is None or not _runtime_trait_matches_spec(raw_v, spec.type):
            subst.append((isset_var, z3.BoolVal(False)))
            if spec.type == "int":
                subst.append((val_var, z3.IntVal(0)))
            elif spec.type == "float":
                subst.append((val_var, z3.RealVal("0")))
            elif spec.type == "bool":
                subst.append((val_var, z3.BoolVal(False)))
            else:
                subst.append((val_var, enc.domains.string_sorts[name].other))
            continue

        subst.append((isset_var, z3.BoolVal(True)))
        if spec.type == "int":
            subst.append((val_var, z3.IntVal(int(raw_v))))
        elif spec.type == "float":
            subst.append((val_var, z3.RealVal(repr(float(raw_v)))))
        elif spec.type == "bool":
            subst.append((val_var, z3.BoolVal(bool(raw_v))))
        else:
            subst.append((val_var, enc.domains.string_const(name, str(raw_v))))

    for key, b_var in enc.domains.buckets.items():
        b_val = buckets.get(key, 0.0)
        subst.append((b_var, z3.RealVal(repr(float(b_val)))))

    out: dict[str, ServeState] = {}
    for fname in sorted(enc.config.features):
        term = enc.served(fname)
        en_eval = z3.simplify(z3.substitute(term.enabled, *subst))
        val_eval = z3.simplify(z3.substitute(term.value, *subst))
        enabled = z3.is_true(en_eval)
        py_val = term.to_python[str(val_eval)]
        out[fname] = ServeState(enabled=enabled, value=py_val)
    return out

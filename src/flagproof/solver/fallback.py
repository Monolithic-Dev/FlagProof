"""Finite boundary-abstraction fallback evaluator that does not import Z3."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from typing import Any

from flagproof.config.model import ConfigModel, Rule
from flagproof.constants import Verdict
from flagproof.engine.replay import replay_user
from flagproof.invariants.compile import eval_invariant_violation_concrete
from flagproof.invariants.schema import InvariantFile
from flagproof.solver.domains import TraitSpec, infer_trait_specs

_SUPPORTED = frozenset(
    {
        "EQUAL",
        "NOT_EQUAL",
        "GREATER_THAN",
        "GREATER_THAN_INCLUSIVE",
        "LESS_THAN",
        "LESS_THAN_INCLUSIVE",
        "IN",
        "IS_SET",
        "IS_NOT_SET",
    }
)


@dataclass(frozen=True)
class FallbackFinding:
    """Fallback result for one invariant."""

    invariant_id: str
    verdict: Verdict
    reason: str | None = None
    traits: dict[str, Any] | None = None


def _walk_rules(rules: list[Rule], out: list[tuple[str, str, str]]) -> None:
    for rule in rules:
        for cond in rule.conditions:
            out.append((cond.property or "", cond.operator, cond.value))
        _walk_rules(rule.rules, out)


def _boundary_values(
    config: ConfigModel,
    specs: dict[str, TraitSpec],
) -> dict[str, list[Any]]:
    conditions: list[tuple[str, str, str]] = []
    for segment in config.segments.values():
        _walk_rules(segment.rules, conditions)
    values: dict[str, set[Any]] = {name: set() for name in specs}
    for prop, op, raw in conditions:
        if prop not in values or op in {"IS_SET", "IS_NOT_SET", "PERCENTAGE_SPLIT"}:
            continue
        if specs[prop].type == "string":
            values[prop].update(item for item in raw.split(",") if item)
        elif specs[prop].type == "int":
            try:
                number = int(raw)
            except ValueError:
                continue
            values[prop].update({number - 1, number, number + 1})
        elif specs[prop].type == "float":
            try:
                flt_number = float(raw)
            except ValueError:
                continue
            values[prop].update({flt_number - 1.0, flt_number, flt_number + 1.0})
    result: dict[str, list[Any]] = {}
    for name, spec in sorted(specs.items()):
        if spec.type == "bool":
            candidates: set[Any] = {False, True}
        elif spec.type == "string":
            candidates = set(spec.allowed_values or []) | values[name] | {"__other__"}
        elif spec.type == "int":
            candidates = values[name] or {0}
        else:
            candidates = values[name] or {0.0}
        result[name] = sorted(candidates, key=str)
    return result


def run_fallback(
    config: ConfigModel,
    inv_file: InvariantFile,
    *,
    max_cases: int = 100_000,
) -> list[FallbackFinding]:
    """Evaluate invariants over an exact finite abstraction for the Tier-3 fragment.

    The fallback intentionally refuses percentage splits and unknown operators because
    a bounded sample cannot prove a universal claim. It enumerates every boundary value
    for supported trait conditions and replays each representative through Flagsmith's
    engine, without constructing a Z3 solver.
    """
    conditions: list[tuple[str, str, str]] = []
    for segment in config.segments.values():
        _walk_rules(segment.rules, conditions)
    unsupported = next(
        (op for _, op, _ in conditions if op not in _SUPPORTED),
        None,
    )
    if unsupported is not None:
        return [
            FallbackFinding(inv.id, Verdict.UNKNOWN, f"unsupported_operator:{unsupported}")
            for inv in inv_file.invariants
        ]

    specs = dict(inv_file.traits) or infer_trait_specs(config)
    domains = _boundary_values(config, specs)
    names = sorted(domains)
    cases = list(product(*(domains[name] for name in names)))
    if len(cases) > max_cases:
        return [
            FallbackFinding(inv.id, Verdict.UNKNOWN, "finite_grid_too_large")
            for inv in inv_file.invariants
        ]

    findings: list[FallbackFinding] = []
    for inv in sorted(inv_file.invariants, key=lambda item: item.id):
        witness: dict[str, Any] | None = None
        for values in cases:
            traits = dict(zip(names, values, strict=True))
            served = replay_user(config, traits, "fp-fallback-000001")
            if eval_invariant_violation_concrete(inv, traits, served, specs):
                witness = traits
                break
        findings.append(
            FallbackFinding(
                inv.id,
                Verdict.VIOLATED if witness is not None else Verdict.PROVED,
                traits=witness,
            )
        )
    return findings

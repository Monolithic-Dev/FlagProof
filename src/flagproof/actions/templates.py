"""Deterministic template fix candidate generator (no LLM)."""

from __future__ import annotations

from flagproof.actions.model import (
    Action,
    AddPrerequisite,
    AddSegmentCondition,
    SetSegmentOverride,
)
from flagproof.config.model import ConfigModel, FeatureValue, Rule, ServeState
from flagproof.engine.replay import explain_decided_by
from flagproof.invariants.schema import (
    AllExpr,
    AnyExpr,
    Expr,
    FeatureAtom,
    Invariant,
    InvariantFile,
    NotExpr,
)

MAX_TEMPLATE_CANDIDATES = 6


def _feature_atoms_in_expr(expr: Expr) -> list[FeatureAtom]:
    atoms: list[FeatureAtom] = []

    def walk(node: Expr) -> None:
        if isinstance(node, FeatureAtom):
            atoms.append(node)
        elif isinstance(node, AllExpr):
            for s in node.all:
                walk(s)
        elif isinstance(node, AnyExpr):
            for s in node.any:
                walk(s)
        elif isinstance(node, NotExpr):
            walk(node.not_)

    walk(expr)
    return atoms


def _fv_to_serve(fv: FeatureValue) -> ServeState:
    if fv.allocations:
        for variant, pct in fv.allocations.items():
            if pct >= 100.0 - 1e-9:
                return ServeState(enabled=fv.enabled, value=variant)
    return ServeState(enabled=fv.enabled, value=fv.value)


def _segment_rule_traits(config: ConfigModel, seg_name: str) -> tuple[list[str], list[str]]:
    """Return (equal_props, all_props) referenced in segment rules in rule order."""
    seg = config.segment_by_name(seg_name)
    eq_props: list[str] = []
    all_props: list[str] = []

    def walk(rule: Rule) -> None:
        for cond in rule.conditions:
            if not cond.property:
                continue
            if cond.property not in all_props:
                all_props.append(cond.property)
            if cond.operator in ("EQUAL", "IN") and cond.property not in eq_props:
                eq_props.append(cond.property)
        for child in rule.rules:
            walk(child)

    for rule in seg.rules:
        walk(rule)
    return eq_props, all_props


def _dedup_candidates(candidates: list[list[Action]]) -> list[list[Action]]:
    seen: set[str] = set()
    unique: list[list[Action]] = []
    for actions in candidates:
        key = "|".join(a.model_dump_json() for a in actions)
        if key not in seen:
            seen.add(key)
            unique.append(actions)
    return unique


def template_candidates(
    config: ConfigModel,
    inv_file: InvariantFile,
    finding: object,
    *,
    fr25_enabled: bool = False,
) -> list[list[Action]]:
    """Generate up to 6 deterministic fix candidates for a violated Finding."""
    inv_id = getattr(finding, "invariant_id", None)
    witness = getattr(finding, "witness", None)
    if not inv_id or witness is None:
        return []

    inv: Invariant | None = next((i for i in inv_file.invariants if i.id == inv_id), None)
    if inv is None or inv.never is None:
        return []

    atoms = _feature_atoms_in_expr(inv.never)
    seen_feats: list[str] = []
    for atom in atoms:
        if atom.feature not in seen_feats and atom.feature in config.features:
            seen_feats.append(atom.feature)
    if len(seen_feats) < 2:
        return []

    decided = explain_decided_by(config, witness)
    candidates: list[list[Action]] = []

    feat_a_name, feat_b_name = seen_feats[0], seen_feats[1]
    dec_a = decided.get(feat_a_name)
    dec_b = decided.get(feat_b_name)

    # Template 1: override-to-safe (A overridden safely on the segment causing B)
    if dec_a is not None and dec_b is not None and dec_b.segment and dec_a.segment != dec_b.segment:
        feat_a = config.features[feat_a_name]
        safe_serve = _fv_to_serve(feat_a.default)
        candidates.append(
            [
                SetSegmentOverride(
                    kind="set_segment_override",
                    feature=feat_a_name,
                    segment=dec_b.segment,
                    serve=safe_serve,
                    priority="top",
                )
            ]
        )

    # Template 2: narrow-segment (exclude witness traits matching seg_b from seg_a)
    if dec_a is not None and dec_b is not None and dec_a.segment and dec_b.segment:
        eq_props, all_props = _segment_rule_traits(config, dec_b.segment)
        target_props = eq_props if eq_props else all_props
        for prop in target_props:
            if prop in witness.traits:
                tval = witness.traits[prop]
                str_val = str(tval).lower() if isinstance(tval, bool) else str(tval)
                candidates.append(
                    [
                        AddSegmentCondition(
                            kind="add_segment_condition",
                            segment=dec_a.segment,
                            operator="NOT_EQUAL",
                            property=prop,
                            value=str_val,
                        )
                    ]
                )

    # Template 3: prerequisite (only if FR-25 is enabled)
    if fr25_enabled:
        candidates.append(
            [
                AddPrerequisite(
                    kind="add_prerequisite",
                    feature=feat_a_name,
                    requires=feat_b_name,
                )
            ]
        )

    return _dedup_candidates(candidates)[:MAX_TEMPLATE_CANDIDATES]

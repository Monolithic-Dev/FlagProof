"""Pairwise segment containment and disjointness analysis (U5 / FR-31)."""

from __future__ import annotations

from typing import Literal, cast

import z3
from pydantic import BaseModel

from flagproof.config.model import ConfigModel, Witness
from flagproof.constants import SOLVER_TIMEOUT_MS
from flagproof.solver.domains import Domains, TraitSpec
from flagproof.solver.encode import encode_config
from flagproof.solver.queries import run_query
from flagproof.solver.witness import build_witness


class SegmentPairRelation(BaseModel):
    segment_a: str
    segment_b: str
    relation: Literal["disjoint", "equal", "a_subset_b", "b_subset_a", "overlap", "unknown"]
    example: Witness | None = None


def analyze_segment_pair(
    config: ConfigModel,
    seg_a_name: str,
    seg_b_name: str,
    *,
    declared_traits: dict[str, TraitSpec] | None = None,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> SegmentPairRelation:
    """Classify relationship between two segments (disjoint, subset, equal, overlap)."""
    sa = config.segment_by_name(seg_a_name)
    sb = config.segment_by_name(seg_b_name)
    domains = Domains.from_config(config, declared=declared_traits)
    enc = encode_config(config, domains=domains, all_segments=True)
    buckets = domains.bucket_constraints()
    ma = enc.segment_match(sa.id)
    mb = enc.segment_match(sb.id)

    both = run_query([*buckets, ma, mb], timeout_ms=timeout_ms)
    if both.status == "unknown":
        return SegmentPairRelation(segment_a=sa.name, segment_b=sb.name, relation="unknown")
    if both.status == "unsat":
        return SegmentPairRelation(segment_a=sa.name, segment_b=sb.name, relation="disjoint")

    example = build_witness(enc, both.model, []) if both.model is not None else None
    a_not_b = run_query([*buckets, ma, cast(z3.BoolRef, z3.Not(mb))], timeout_ms=timeout_ms)
    b_not_a = run_query([*buckets, mb, cast(z3.BoolRef, z3.Not(ma))], timeout_ms=timeout_ms)

    a_sub_b = a_not_b.status == "unsat"
    b_sub_a = b_not_a.status == "unsat"
    if a_sub_b and b_sub_a:
        rel: Literal["disjoint", "equal", "a_subset_b", "b_subset_a", "overlap", "unknown"] = (
            "equal"
        )
    elif a_sub_b:
        rel = "a_subset_b"
    elif b_sub_a:
        rel = "b_subset_a"
    else:
        rel = "overlap"
    return SegmentPairRelation(segment_a=sa.name, segment_b=sb.name, relation=rel, example=example)


def all_segment_relations(
    config: ConfigModel,
    *,
    declared_traits: dict[str, TraitSpec] | None = None,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> list[SegmentPairRelation]:
    """Compute pairwise relations over all segments ordered deterministically by name."""
    ordered = sorted(config.segments.values(), key=lambda s: s.name)
    results: list[SegmentPairRelation] = []
    for i, sa in enumerate(ordered):
        for sb in ordered[i + 1 :]:
            results.append(
                analyze_segment_pair(
                    config,
                    sa.name,
                    sb.name,
                    declared_traits=declared_traits,
                    timeout_ms=timeout_ms,
                )
            )
    return results

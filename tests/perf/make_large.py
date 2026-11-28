"""Synthetic 50-feature, 100-segment, 400-rule, 20-invariant benchmark config generator."""

from __future__ import annotations

from flagproof.config.model import (
    Condition,
    ConfigModel,
    Feature,
    FeatureValue,
    Rule,
    Segment,
    SegmentOverride,
)
from flagproof.constants import Severity
from flagproof.invariants.schema import (
    AllExpr,
    FeatureAtom,
    ImpliesExpr,
    Invariant,
    InvariantFile,
    NotExpr,
)
from flagproof.solver.domains import TraitSpec


def build_large_benchmark(
    *,
    num_features: int = 50,
    num_segments: int = 100,
    rules_per_segment: int = 4,
    num_invariants: int = 20,
) -> tuple[ConfigModel, InvariantFile]:
    """Generate a deterministic synthetic config (50 features, 100 segments, 400 rules)."""
    segments: dict[int, Segment] = {}
    plans = ("free", "starter", "pro", "enterprise")
    regions = ("EU", "US", "UK", "JP")

    for s_idx in range(1, num_segments + 1):
        sub_conds: list[Condition] = []
        plan_choice = plans[s_idx % len(plans)]
        region_choice = regions[(s_idx * 3) % len(regions)]
        min_build = 100 + (s_idx % 5) * 50

        conds_pool = [
            Condition(id=f"s{s_idx}.r0", operator="EQUAL", property="region", value=region_choice),
            Condition(
                id=f"s{s_idx}.r1",
                operator="IN",
                property="plan",
                value=f"{plan_choice},enterprise",
            ),
            Condition(
                id=f"s{s_idx}.r2",
                operator="GREATER_THAN_INCLUSIVE",
                property="app_build",
                value=str(min_build),
            ),
            Condition(
                id=f"s{s_idx}.r3",
                operator="PERCENTAGE_SPLIT",
                property=None,
                value=str(20 + (s_idx % 4) * 15),
            ),
        ]
        for r_i in range(rules_per_segment):
            sub_conds.append(conds_pool[r_i % len(conds_pool)])

        rule_tree = Rule(
            type="ALL",
            conditions=sub_conds[:2],
            rules=[
                Rule(
                    type="ANY" if s_idx % 2 == 0 else "ALL",
                    conditions=sub_conds[2:],
                    rules=[],
                )
            ],
        )
        segments[s_idx] = Segment(
            id=s_idx,
            name=f"seg_{s_idx:03d}",
            rules=[rule_tree],
        )

    features: dict[str, Feature] = {}
    for f_idx in range(num_features):
        fname = f"feat_{f_idx:02d}"
        s1 = (f_idx * 2) % num_segments + 1
        s2 = (f_idx * 2 + 1) % num_segments + 1
        if f_idx % 5 == 0:
            default_fv = FeatureValue(
                enabled=True,
                value="A",
                allocations={"A": 70.0, "B": 30.0},
            )
            ov1 = SegmentOverride(
                segment_id=s1,
                priority=0,
                state=FeatureValue(enabled=True, value="B", allocations={"B": 100.0}),
                state_id=f_idx * 10 + 1,
            )
            ov2 = SegmentOverride(
                segment_id=s2,
                priority=1,
                state=FeatureValue(enabled=False, value="A", allocations={"A": 100.0}),
                state_id=f_idx * 10 + 2,
            )
            features[fname] = Feature(
                id=f_idx + 1,
                name=fname,
                kind="multivariate",
                default=default_fv,
                state_id=f_idx + 1,
                values=("A", "B"),
                overrides=(ov1, ov2),
            )
        else:
            default_fv = FeatureValue(enabled=False, value=None)
            ov1 = SegmentOverride(
                segment_id=s1,
                priority=0,
                state=FeatureValue(enabled=True, value=None),
                state_id=f_idx * 10 + 1,
            )
            ov2 = SegmentOverride(
                segment_id=s2,
                priority=1,
                state=FeatureValue(enabled=False, value=None),
                state_id=f_idx * 10 + 2,
            )
            features[fname] = Feature(
                id=f_idx + 1,
                name=fname,
                kind="boolean",
                default=default_fv,
                state_id=f_idx + 1,
                overrides=(ov1, ov2),
            )

    cfg = ConfigModel(
        environment="bench-large",
        environment_key_hash="sha256:bench",
        config_sha256="sha256:bench-large-50-100-400",
        features=features,
        segments=segments,
    )

    invariants: list[Invariant] = []
    for i in range(num_invariants):
        f_a = f"feat_{(i * 2) % num_features:02d}"
        f_b = f"feat_{(i * 2 + 1) % num_features:02d}"
        atom_a = (
            FeatureAtom(feature=f_a, serves="B")
            if (i * 2) % 5 == 0
            else FeatureAtom(feature=f_a, enabled=True)
        )
        atom_b = (
            FeatureAtom(feature=f_b, serves="A")
            if (i * 2 + 1) % 5 == 0
            else FeatureAtom(feature=f_b, enabled=True)
        )
        if i % 2 == 0:
            invariants.append(
                Invariant(
                    id=f"I-{i + 1:03d}",
                    description=f"Never {f_a} active with not-{f_b}",
                    severity=Severity.CRITICAL,
                    never=AllExpr(all=[atom_a, NotExpr(not_=atom_b)]),
                )
            )
        else:
            invariants.append(
                Invariant(
                    id=f"I-{i + 1:03d}",
                    description=f"{f_a} implies {f_b}",
                    severity=Severity.HIGH,
                    implies=ImpliesExpr(if_=atom_a, then=atom_b),
                )
            )

    inv_file = InvariantFile(
        version=1,
        environment="bench-large",
        traits={
            "region": TraitSpec(name="region", type="string"),
            "plan": TraitSpec(name="plan", type="string"),
            "app_build": TraitSpec(name="app_build", type="int"),
        },
        invariants=invariants,
    )
    return cfg, inv_file

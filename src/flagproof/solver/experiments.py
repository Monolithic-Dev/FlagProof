"""Z3 solver primitives for Experiment Pre-flight (U3 / FR-29)."""

from __future__ import annotations

from typing import cast

import z3

from flagproof.config.model import ConfigModel, FeatureValue
from flagproof.errors import UsageError
from flagproof.invariants.compile import compile_expr
from flagproof.invariants.schema import AllExpr, FeatureAtom, UserAtom
from flagproof.solver.domains import Domains
from flagproof.solver.encode import Encoding, encode_config


def compile_audience_formula(enc: Encoding, audience: dict[str, object]) -> z3.BoolRef:
    """Compile experiment audience selector (all, segment, not_segment, where) to Z3."""
    if audience.get("all") is True and len(audience) == 1:
        return cast(z3.BoolRef, z3.BoolVal(True))

    terms: list[z3.BoolRef] = []
    if "segment" in audience and audience["segment"] is not None:
        seg = enc.config.segment_by_name(str(audience["segment"]))
        terms.append(enc.segment_match(seg.id))
    if "not_segment" in audience and audience["not_segment"] is not None:
        seg = enc.config.segment_by_name(str(audience["not_segment"]))
        terms.append(cast(z3.BoolRef, z3.Not(enc.segment_match(seg.id))))
    if "where" in audience and audience["where"] is not None:
        raw_where = audience["where"]
        if not isinstance(raw_where, list):
            raise UsageError(
                "audience.where must be a list of trait conditions", path="audience.where"
            )
        for idx, cond_item in enumerate(raw_where):
            if not isinstance(cond_item, dict):
                raise UsageError(
                    "audience.where entry must be an object", path=f"audience.where[{idx}]"
                )
            if "user" in cond_item:
                terms.append(compile_expr(enc, UserAtom.model_validate(cond_item)))
            else:
                terms.append(compile_expr(enc, UserAtom.model_validate({"user": cond_item})))

    if not terms:
        raise UsageError(
            "Experiment audience must specify all: true, segment, not_segment, or where",
            path="audience",
        )
    return cast(z3.BoolRef, terms[0] if len(terms) == 1 else z3.And(*terms))


def encode_experiment_config(
    config: ConfigModel,
    *,
    feature_name: str,
    arms: dict[str, float],
    domains: Domains,
) -> tuple[Encoding, ConfigModel]:
    """Build an Encoding whose feature default branch uses the experiment's arm allocations."""
    if feature_name not in config.features:
        raise UsageError(f"Unknown experiment feature {feature_name!r}", path="feature")
    feat = config.features[feature_name]
    default_val = feat.default.value
    if default_val is not None and str(default_val) in arms:
        allocs = {k: v for k, v in arms.items() if k != str(default_val)}
        exp_default = FeatureValue(enabled=True, value=default_val, allocations=allocs)
    else:
        first_arm = next(iter(arms))
        allocs = {k: v for k, v in arms.items() if k != first_arm}
        exp_default = FeatureValue(enabled=True, value=first_arm, allocations=allocs)

    # Also build an updated ConfigModel copy for authentic Flagsmith engine replay
    new_feat = feat.model_copy(
        update={
            "default": exp_default,
            "values": tuple(sorted({*feat.values, *arms.keys()}, key=str)),
        }
    )
    new_features = dict(config.features)
    new_features[feature_name] = new_feat
    safe_raw = (
        {"api_key": config.raw["api_key"]} if config.raw and "api_key" in config.raw else None
    )
    exp_config = config.model_copy(update={"features": new_features, "raw": safe_raw})
    enc = encode_config(exp_config, domains=domains)
    return enc, exp_config


def arm_state_formula(enc: Encoding, feature_name: str, variant: str) -> z3.BoolRef:
    """Return Z3 formula true iff feature_name serves enabled=True with variant."""
    atom = FeatureAtom(feature=feature_name, serves=variant)
    return compile_expr(enc, AllExpr(all=[FeatureAtom(feature=feature_name, enabled=True), atom]))

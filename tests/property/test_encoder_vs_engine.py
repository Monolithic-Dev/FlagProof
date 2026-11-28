"""Differential property tests (P1, P2, P3): Z3 encoder vs Flagsmith engine."""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from flagproof.config.hashing import identity_key, percentage_bucket
from flagproof.config.model import (
    Condition,
    ConfigModel,
    Feature,
    FeatureValue,
    Rule,
    Segment,
    SegmentOverride,
)
from flagproof.constants import Verdict
from flagproof.engine.replay import confirm_violation, explain_decided_by, replay_user
from flagproof.invariants.compile import eval_invariant_violation_concrete, invariant_features
from flagproof.invariants.schema import AllExpr, FeatureAtom, Invariant
from flagproof.solver.domains import Domains, TraitSpec
from flagproof.solver.encode import encode_config, evaluate_concrete
from flagproof.solver.queries import (
    check_invariant,
    shadowed_overrides,
    unreachable_variants,
)
from flagproof.solver.witness import build_witness

FIXED_SPECS: dict[str, TraitSpec] = {
    "plan": TraitSpec(name="plan", type="string"),
    "region": TraitSpec(name="region", type="string"),
    "age": TraitSpec(name="age", type="int"),
    "score": TraitSpec(name="score", type="float"),
    "vip": TraitSpec(name="vip", type="bool"),
}


@st.composite
def st_condition(draw: st.DrawFn, cid: str) -> Condition:
    kind = draw(st.sampled_from(["str", "int", "float", "bool", "split"]))
    if kind == "split":
        pct = draw(st.sampled_from(["0", "10", "30", "50", "100"]))
        return Condition(id=cid, operator="PERCENTAGE_SPLIT", property=None, value=pct)
    if kind == "str":
        prop = draw(st.sampled_from(["plan", "region"]))
        op = draw(st.sampled_from(["EQUAL", "NOT_EQUAL", "IN", "IS_SET", "IS_NOT_SET"]))
        if op in ("IS_SET", "IS_NOT_SET"):
            val = ""
        elif op == "IN":
            pool = ["free", "pro", "trial"] if prop == "plan" else ["EU", "US", "JP"]
            val = ",".join(draw(st.lists(st.sampled_from(pool), min_size=1, max_size=3)))
        else:
            pool = ["free", "pro", "enterprise"] if prop == "plan" else ["EU", "US", "KR"]
            val = draw(st.sampled_from(pool))
        return Condition(id=cid, operator=op, property=prop, value=val)
    if kind == "int":
        op = draw(
            st.sampled_from(
                [
                    "EQUAL",
                    "NOT_EQUAL",
                    "GREATER_THAN",
                    "GREATER_THAN_INCLUSIVE",
                    "LESS_THAN",
                    "LESS_THAN_INCLUSIVE",
                    "MODULO",
                    "IN",
                ]
            )
        )
        if op == "MODULO":
            val = draw(st.sampled_from(["2|0", "2|1", "3|1", "5|2"]))
        elif op == "IN":
            val = ",".join(
                draw(st.lists(st.sampled_from(["18", "21", "42"]), min_size=1, max_size=2))
            )
        else:
            val = draw(st.sampled_from(["18", "21", "30", "42", "-5"]))
        return Condition(id=cid, operator=op, property="age", value=val)
    if kind == "float":
        op = draw(
            st.sampled_from(
                [
                    "EQUAL",
                    "NOT_EQUAL",
                    "GREATER_THAN",
                    "GREATER_THAN_INCLUSIVE",
                    "LESS_THAN",
                    "LESS_THAN_INCLUSIVE",
                ]
            )
        )
        val = draw(st.sampled_from(["0.5", "1.5", "10.0", "25.25"]))
        return Condition(id=cid, operator=op, property="score", value=val)

    op = draw(st.sampled_from(["EQUAL", "NOT_EQUAL", "IS_SET", "IS_NOT_SET"]))
    val = "" if op in ("IS_SET", "IS_NOT_SET") else draw(st.sampled_from(["true", "false"]))
    return Condition(id=cid, operator=op, property="vip", value=val)


@st.composite
def st_rule(draw: st.DrawFn, seg_id: int, path: str, depth: int) -> Rule:
    rtype = draw(st.sampled_from(["ALL", "ANY", "NONE"]))
    n_conds = draw(st.integers(min_value=0, max_value=3))
    conds = [draw(st_condition(f"{seg_id}.{path}.{i}")) for i in range(n_conds)]
    sub: list[Rule] = []
    if depth < 2 and draw(st.booleans()):
        n_sub = draw(st.integers(min_value=1, max_value=2))
        sub = [draw(st_rule(seg_id, f"{path}.{i}", depth + 1)) for i in range(n_sub)]
    if not conds and not sub:
        conds = [draw(st_condition(f"{seg_id}.{path}.0"))]
    return Rule(type=rtype, conditions=conds, rules=sub)  # type: ignore[arg-type]


@st.composite
def st_config(draw: st.DrawFn) -> ConfigModel:
    n_segs = draw(st.integers(min_value=1, max_value=6))
    segments: dict[int, Segment] = {}
    for sid in range(1, n_segs + 1):
        n_rules = draw(st.integers(min_value=1, max_value=2))
        rules = [draw(st_rule(sid, str(i), 0)) for i in range(n_rules)]
        segments[sid] = Segment(id=sid, name=f"seg_{sid}", rules=rules)

    n_feats = draw(st.integers(min_value=1, max_value=4))
    features: dict[str, Feature] = {}
    next_state_id = 100
    for fid in range(1, n_feats + 1):
        fname = f"feat_{fid}"
        is_mv = draw(st.booleans())
        if is_mv:
            w_a = draw(st.sampled_from([0.0, 20.0, 50.0]))
            w_b = draw(st.sampled_from([0.0, 30.0, 50.0]))
            default = FeatureValue(
                enabled=draw(st.booleans()),
                value="control",
                allocations={"A": w_a, "B": w_b},
            )
            values = ["control", "A", "B"]
            kind = "multivariate"
        else:
            default = FeatureValue(enabled=draw(st.booleans()), value=None)
            values = []
            kind = "boolean"

        feat_state_id = next_state_id
        next_state_id += 1

        seg_ids = draw(
            st.lists(
                st.integers(min_value=1, max_value=n_segs),
                min_size=0,
                max_size=min(3, n_segs),
                unique=True,
            )
        )
        overrides: list[SegmentOverride] = []
        for prio_idx, sid in enumerate(seg_ids):
            ov_state_id = next_state_id
            next_state_id += 1
            if is_mv:
                ov_val = draw(st.sampled_from(["control", "A", "B"]))
                ov_alloc = (
                    {"A": 100.0} if ov_val == "A" else ({"B": 100.0} if ov_val == "B" else None)
                )
                st_fv = FeatureValue(
                    enabled=draw(st.booleans()),
                    value="control" if ov_alloc else ov_val,
                    allocations=ov_alloc,
                )
            else:
                st_fv = FeatureValue(enabled=draw(st.booleans()), value=None)
            overrides.append(
                SegmentOverride(
                    segment_id=sid,
                    priority=prio_idx + 1,
                    state=st_fv,
                    state_id=ov_state_id,
                )
            )

        features[fname] = Feature(
            id=fid,
            name=fname,
            kind=kind,  # type: ignore[arg-type]
            values=values,
            default=default,
            state_id=feat_state_id,
            overrides=overrides,
        )

    return ConfigModel(
        environment="prop-test",
        environment_key_hash="sha256:prop",
        config_sha256="sha256:prop",
        features=features,
        segments=segments,
        raw={},
    )


@st.composite
def st_user(draw: st.DrawFn) -> tuple[dict[str, Any], str]:
    traits: dict[str, Any] = {}
    if draw(st.booleans()):
        traits["plan"] = draw(st.sampled_from(["free", "pro", "trial", "enterprise", "other"]))
    if draw(st.booleans()):
        traits["region"] = draw(st.sampled_from(["EU", "US", "KR", "JP", "IN"]))
    if draw(st.booleans()):
        traits["age"] = draw(st.integers(min_value=-10, max_value=80))
    if draw(st.booleans()):
        traits["score"] = draw(st.sampled_from([0.0, 0.5, 1.5, 10.0, 25.25, 99.9]))
    if draw(st.booleans()):
        traits["vip"] = draw(st.booleans())
    ident = f"prop-user-{draw(st.integers(min_value=1, max_value=5000))}"
    return traits, ident


@pytest.mark.timeout(300)
@given(config=st_config(), user=st_user())
def test_p1_encoder_equals_engine(config: ConfigModel, user: tuple[dict[str, Any], str]) -> None:
    traits, ident = user
    domains = Domains.from_config(config, declared=FIXED_SPECS)
    enc = encode_config(config, domains=domains)
    assert enc.coverage().unsupported == []

    ik = identity_key("fp-demo-env", ident)
    buckets = {k: percentage_bucket(k, ik) for k in enc.domains.buckets}
    expected = replay_user(config, traits, ident)
    got = evaluate_concrete(enc, traits, buckets)
    assert got == expected


def _inv_for_config(draw: st.DrawFn, config: ConfigModel) -> Invariant:
    fnames = sorted(config.features)
    f1 = config.features[fnames[0]]
    atom1 = (
        FeatureAtom(feature=f1.name, serves=draw(st.sampled_from(["A", "B", "control"])))
        if f1.kind == "multivariate"
        else FeatureAtom(feature=f1.name, enabled=draw(st.booleans()))
    )
    if len(fnames) >= 2 and draw(st.booleans()):
        f2 = config.features[fnames[1]]
        atom2 = (
            FeatureAtom(feature=f2.name, serves=draw(st.sampled_from(["A", "B", "control"])))
            if f2.kind == "multivariate"
            else FeatureAtom(feature=f2.name, enabled=draw(st.booleans()))
        )
        return Invariant(
            id="I-001",
            description="prop 2-feature invariant",
            severity="high",
            never=AllExpr(all=[atom1, atom2]),
        )
    return Invariant(
        id="I-001",
        description="prop 1-feature invariant",
        severity="high",
        never=atom1,
    )


@pytest.mark.timeout(300)
@given(config=st_config(), data=st.data())
def test_p2_witness_replays_violated(config: ConfigModel, data: st.DataObject) -> None:
    """P2: Every VIOLATED invariant with a realised identifier replays identically."""
    inv = _inv_for_config(data.draw, config)
    domains = Domains.from_config(config, declared=FIXED_SPECS)
    enc = encode_config(config, domains=domains)
    res = check_invariant(enc, inv)
    if res.verdict != Verdict.VIOLATED or res.model is None:
        return

    witness = build_witness(enc, res.model, invariant_features(inv))
    if witness.identifier is None:
        return

    confirmed = confirm_violation(config, inv, witness)
    assert confirmed.confirmed is True


@pytest.mark.timeout(300)
@given(config=st_config(), data=st.data(), user=st_user())
def test_p3_proved_has_no_counterexample(
    config: ConfigModel,
    data: st.DataObject,
    user: tuple[dict[str, Any], str],
) -> None:
    """P3: When an invariant is PROVED, no concrete user in the real engine violates it."""
    inv = _inv_for_config(data.draw, config)
    domains = Domains.from_config(config, declared=FIXED_SPECS)
    enc = encode_config(config, domains=domains)
    res = check_invariant(enc, inv)
    if res.verdict != Verdict.PROVED:
        return

    traits, ident = user
    served = replay_user(config, traits, ident)
    assert eval_invariant_violation_concrete(inv, traits, served, enc.domains.trait_specs) is False


@pytest.mark.timeout(300)
@given(config=st_config(), user=st_user())
def test_p6_lint_soundness(config: ConfigModel, user: tuple[dict[str, Any], str]) -> None:
    """P6: Reported shadowed overrides never decide any user; unreachable variants never served."""
    domains = Domains.from_config(config, declared=FIXED_SPECS)
    enc = encode_config(config, domains=domains, all_segments=True)
    traits, ident = user
    decided = explain_decided_by(config, traits, ident)
    served = replay_user(config, traits, ident)

    for fname in sorted(config.features):
        shadowed, _ = shadowed_overrides(enc, fname)
        shadowed_segs = {s.segment for s in shadowed}
        if fname in decided and decided[fname].segment is not None:
            assert decided[fname].segment not in shadowed_segs

        unreach, _ = unreachable_variants(enc, fname)
        if fname in served and served[fname].enabled and served[fname].value is not None:
            assert str(served[fname].value) not in unreach

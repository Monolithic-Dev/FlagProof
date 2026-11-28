"""Differential parity runner comparing Flagproof's Z3 encoder against Flagsmith's engine."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from flagproof.config.hashing import identity_key, percentage_bucket
from flagproof.config.model import (
    Condition,
    ConfigModel,
    Feature,
    FeatureValue,
    Rule,
    Segment,
    SegmentOverride,
    ServeState,
)
from flagproof.engine.replay import replay_user
from flagproof.errors import UsageError
from flagproof.solver.domains import Domains, TraitSpec
from flagproof.solver.encode import encode_config, evaluate_concrete

DEFAULT_ENGINE_TEST_DATA = Path("vendor/engine-test-data")


@dataclass
class ParityReport:
    """Summary of parity verification across engine-test-data cases."""

    total_cases: int
    agree: int
    disagree: list[tuple[str, str, ServeState, ServeState]] = field(default_factory=list)
    skipped_unsupported: list[tuple[str, list[str]]] = field(default_factory=list)


def _strip_json5_comments(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("//"))


def _rule_from_case(raw_rule: dict[str, Any], seg_id: int, path: str) -> Rule:
    conds: list[Condition] = []
    for idx, rc in enumerate(raw_rule.get("conditions") or []):
        op = str(rc["operator"]).upper()
        prop_raw = rc.get("property")
        if op == "PERCENTAGE_SPLIT" and not prop_raw:
            prop = None
        else:
            prop = str(prop_raw) if prop_raw is not None else None
        raw_val = rc.get("value")
        val_str = (
            json.dumps(raw_val)
            if isinstance(raw_val, list)
            else ("" if raw_val is None else str(raw_val))
        )
        conds.append(
            Condition(
                id=f"{seg_id}.{path}.{idx}",
                operator=op,
                property=prop,
                value=val_str,
            )
        )
    sub = [
        _rule_from_case(sr, seg_id, f"{path}.{i}")
        for i, sr in enumerate(raw_rule.get("rules") or [])
    ]
    return Rule(type=raw_rule["type"], conditions=conds, rules=sub)


def _fv_from_case(raw_feat: dict[str, Any]) -> FeatureValue:
    variants = raw_feat.get("variants") or []
    allocs: dict[str, float] | None = None
    if variants:
        allocs = {}
        for var in sorted(variants, key=lambda v: int(v.get("priority", 0))):
            v_key = str(var["value"])
            allocs[v_key] = allocs.get(v_key, 0.0) + float(var["weight"])
    return FeatureValue(
        enabled=bool(raw_feat["enabled"]),
        value=raw_feat.get("value"),
        allocations=allocs,
    )


def _config_from_case(case_data: dict[str, Any]) -> ConfigModel:
    ctx = case_data["context"]
    env = ctx["environment"]
    features: dict[str, Feature] = {}
    for idx, (fname, rf) in enumerate(sorted((ctx.get("features") or {}).items())):
        fv = _fv_from_case(rf)
        kind = (
            "multivariate"
            if rf.get("variants")
            else (
                "int"
                if isinstance(rf.get("value"), int) and not isinstance(rf.get("value"), bool)
                else "string"
                if isinstance(rf.get("value"), str)
                else "boolean"
            )
        )
        raw_key = rf.get("key") or str(idx)
        state_id = int(raw_key) if str(raw_key).isdigit() else idx
        features[fname] = Feature(
            id=int((rf.get("metadata") or {}).get("id") or idx),
            name=fname,
            kind=kind,  # type: ignore[arg-type]
            values=[str(v["value"]) for v in (rf.get("variants") or [])],
            default=fv,
            state_id=state_id,
        )

    segments: dict[int, Segment] = {}
    # Track insertion index to mirror flag_engine tie-breaking when priority is omitted (inf)
    for seg_order, (seg_key, rs) in enumerate((ctx.get("segments") or {}).items()):
        seg_id = int(seg_key) if str(seg_key).isdigit() else seg_order
        rules = [_rule_from_case(r, seg_id, str(i)) for i, r in enumerate(rs.get("rules") or [])]
        segments[seg_id] = Segment(id=seg_id, name=rs["name"], rules=rules)
        for ov in rs.get("overrides") or []:
            fname = ov["name"]
            if fname not in features:
                continue
            raw_prio = ov.get("priority")
            prio = (
                int(raw_prio)
                if raw_prio is not None and not math.isinf(raw_prio)
                else (10**9 + seg_order)
            )
            features[fname].overrides.append(
                SegmentOverride(segment_id=seg_id, priority=prio, state=_fv_from_case(ov))
            )

    for feat in features.values():
        feat.overrides.sort(key=lambda o: o.priority)

    return ConfigModel(
        environment=str(env.get("name") or "test"),
        environment_key_hash="sha256:test",
        config_sha256="sha256:case",
        features=features,
        segments=segments,
        raw=case_data,
    )


def _declared_specs_from_case(case_data: dict[str, Any]) -> dict[str, TraitSpec] | None:
    traits = (case_data.get("context") or {}).get("identity", {}).get("traits") or {}
    specs: dict[str, TraitSpec] = {}
    for k, v in traits.items():
        if isinstance(v, bool):
            specs[k] = TraitSpec(name=k, type="bool")
        elif isinstance(v, int):
            specs[k] = TraitSpec(name=k, type="int")
        elif isinstance(v, float):
            specs[k] = TraitSpec(name=k, type="float")
        elif isinstance(v, str):
            specs[k] = TraitSpec(name=k, type="string")
    return specs or None


def run_parity(engine_test_data: Path = DEFAULT_ENGINE_TEST_DATA) -> ParityReport:
    """Run engine-test-data cases through both flag_engine and Flagproof's Z3 encoder."""
    cases_dir = engine_test_data / "test_cases"
    if not cases_dir.is_dir():
        raise UsageError(f"engine-test-data test_cases directory not found: {cases_dir}")

    case_files = sorted(cases_dir.glob("*.json"))
    if not case_files:
        raise UsageError(f"No JSON test cases found in {cases_dir}")

    agree = 0
    disagree: list[tuple[str, str, ServeState, ServeState]] = []
    skipped_unsupported: list[tuple[str, list[str]]] = []

    for case_path in case_files:
        case_data = json.loads(_strip_json5_comments(case_path.read_text(encoding="utf-8")))
        config = _config_from_case(case_data)
        ctx = case_data["context"]
        ident = ctx["identity"]
        identifier = str(ident["identifier"])
        traits = dict(ident.get("traits") or {})
        id_key = str(ident.get("key") or identity_key(ctx["environment"]["key"], identifier))

        declared = _declared_specs_from_case(case_data)
        domains = Domains.from_config(config, declared=declared)
        enc = encode_config(
            config, domains=domains, all_segments=True, allow_identity_jsonpath=True
        )

        cov = enc.coverage()
        if cov.unsupported:
            reasons = [f"{u.segment}:{u.operator}({u.reason})" for u in cov.unsupported]
            skipped_unsupported.append((case_path.name, reasons))
            continue

        # Compute exact buckets using the engine's hash function for every bucket variable created
        buckets: dict[int | str, float] = {}
        for key in enc.domains.buckets:
            if isinstance(key, int):
                seg_ctx = (ctx.get("segments") or {}).get(str(key), {})
                obj_id: int | str = seg_ctx.get("key", key)
            else:
                obj_id = key
            buckets[key] = percentage_bucket(obj_id, id_key)
        for fname, feat in config.features.items():
            raw_f = (ctx.get("features") or {}).get(fname, {})
            if feat.state_id in enc.domains.buckets:
                buckets[feat.state_id] = percentage_bucket(raw_f.get("key", feat.state_id), id_key)

        expected = replay_user(config, traits, identifier)
        got = evaluate_concrete(enc, traits, buckets, identity_identifier=identifier)

        case_ok = True
        for fname, exp_state in expected.items():
            got_state = got.get(fname)
            if got_state != exp_state:
                disagree.append(
                    (case_path.name, fname, exp_state, got_state or ServeState(enabled=False))
                )
                case_ok = False
                break
        if case_ok:
            agree += 1

    total = len(case_files)
    if agree + len(disagree) + len(skipped_unsupported) != total:
        raise AssertionError(
            f"Parity totals mismatch: "
            f"{agree} + {len(disagree)} + {len(skipped_unsupported)} != {total}"
        )

    return ParityReport(
        total_cases=total,
        agree=agree,
        disagree=disagree,
        skipped_unsupported=skipped_unsupported,
    )

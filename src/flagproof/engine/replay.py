"""Replay identities through Flagsmith's real evaluation engine (the oracle)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from flag_engine.engine import get_evaluation_result

from flagproof.config.hashing import DEMO_ENVIRONMENT_KEY, identity_key
from flagproof.config.model import ConfigModel, ServeState, Witness
from flagproof.invariants.compile import eval_invariant_violation_concrete
from flagproof.invariants.schema import Invariant


@dataclass
class ConfirmResult:
    """Result of replaying a candidate violation witness through Flagsmith's engine."""

    confirmed: bool
    served: dict[str, ServeState]


@dataclass
class DecidedByEntry:
    """Served feature outcome plus the rule/override that decided it."""

    enabled: bool
    value: str | int | bool | None
    decided_by: str
    segment: str | None = None
    priority: int | None = None


def _raw_rules_to_engine(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r in rules:
        conds = []
        for c in r.get("conditions") or []:
            prop = c.get("property_") if "property_" in c else c.get("property")
            conds.append(
                {
                    "operator": c["operator"],
                    "property": "" if prop is None else str(prop),
                    "value": "" if c.get("value") is None else str(c["value"]),
                }
            )
        out.append(
            {
                "type": r["type"],
                "conditions": conds,
                "rules": _raw_rules_to_engine(r.get("rules") or []),
            }
        )
    return out


def _build_variants(fs: dict[str, Any]) -> list[dict[str, Any]]:
    mv_vals = fs.get("multivariate_feature_state_values") or []
    variants: list[dict[str, Any]] = []
    for idx, entry in enumerate(mv_vals):
        opt = entry.get("multivariate_feature_option") or {}
        variants.append(
            {
                "value": opt.get("value"),
                "weight": float(entry.get("percentage_allocation") or 0.0),
                "priority": int(entry.get("id") or idx),
            }
        )
    return variants


def _config_to_evaluation_context(
    config: ConfigModel,
    traits: dict[str, Any],
    identifier: str,
) -> dict[str, Any]:
    """Convert ConfigModel (and its raw document) to a flag_engine v11 EvaluationContext."""
    raw = config.raw
    if raw and "context" in raw:
        # engine-test-data native context shape
        ctx = dict(raw["context"])
        env_key = ctx["environment"]["key"]
        existing_ident = ctx.get("identity") or {}
        preserved_key = (
            existing_ident.get("key")
            if existing_ident.get("identifier") == identifier and existing_ident.get("key")
            else identity_key(env_key, identifier)
        )
        ctx["identity"] = {
            "identifier": identifier,
            "key": preserved_key,
            "traits": dict(traits),
        }
        return ctx

    env_api_key = str((raw.get("api_key") if raw else None) or DEMO_ENVIRONMENT_KEY)
    if env_api_key == "REDACTED_ENV_KEY":
        env_api_key = DEMO_ENVIRONMENT_KEY

    features_ctx: dict[str, Any] = {}
    if raw and "feature_states" in raw:
        for fs in raw["feature_states"]:
            fmeta = fs["feature"]
            fname = fmeta["name"]
            f_ctx: dict[str, Any] = {
                "key": str(fs.get("django_id") or fs.get("id") or fmeta["id"]),
                "name": fname,
                "enabled": bool(fs["enabled"]),
                "value": fs.get("feature_state_value"),
            }
            variants = _build_variants(fs)
            if variants:
                f_ctx["variants"] = variants
            features_ctx[fname] = f_ctx
    else:
        for fname, feat in config.features.items():
            f_ctx = {
                "key": str(feat.state_id),
                "name": fname,
                "enabled": feat.default.enabled,
                "value": feat.default.value,
            }
            if feat.default.allocations:
                f_ctx["variants"] = [
                    {"value": v, "weight": pct, "priority": idx}
                    for idx, (v, pct) in enumerate(feat.default.allocations.items())
                ]
            features_ctx[fname] = f_ctx

    # Apply identity overrides from raw document if matching identifier
    if raw and raw.get("identity_overrides"):
        for ident_ov in raw["identity_overrides"]:
            if ident_ov.get("identifier") == identifier:
                for ifs in ident_ov.get("identity_features") or []:
                    fname = ifs["feature"]["name"]
                    f_ctx = {
                        "key": str(ifs.get("django_id") or ifs.get("id") or ifs["feature"]["id"]),
                        "name": fname,
                        "enabled": bool(ifs["enabled"]),
                        "value": ifs.get("feature_state_value"),
                    }
                    variants = _build_variants(ifs)
                    if variants:
                        f_ctx["variants"] = variants
                    features_ctx[fname] = f_ctx

    segments_ctx: dict[str, Any] = {}
    if raw and "project" in raw and "segments" in raw["project"]:
        for seg in raw["project"]["segments"]:
            seg_id = seg["id"]
            overrides_ctx: list[dict[str, Any]] = []
            for ov in seg.get("feature_states") or []:
                fmeta = ov["feature"]
                ov_ctx: dict[str, Any] = {
                    "key": str(ov.get("django_id") or ov.get("id") or fmeta["id"]),
                    "name": fmeta["name"],
                    "enabled": bool(ov["enabled"]),
                    "value": ov.get("feature_state_value"),
                    "priority": int(ov["feature_segment"]["priority"]),
                }
                variants = _build_variants(ov)
                if variants:
                    ov_ctx["variants"] = variants
                overrides_ctx.append(ov_ctx)
            segments_ctx[str(seg_id)] = {
                "key": str(seg_id),
                "name": seg["name"],
                "rules": _raw_rules_to_engine(seg.get("rules") or []),
                "overrides": overrides_ctx,
            }
    else:
        for seg_id, seg in config.segments.items():
            overrides_ctx = []
            for fname, feat in config.features.items():
                for ov in feat.overrides:
                    if ov.segment_id == seg_id:
                        ov_ctx = {
                            "key": str(ov.state_id if ov.state_id is not None else feat.state_id),
                            "name": fname,
                            "enabled": ov.state.enabled,
                            "value": ov.state.value,
                            "priority": ov.priority,
                        }
                        if ov.state.allocations:
                            ov_ctx["variants"] = [
                                {"value": v, "weight": pct, "priority": idx}
                                for idx, (v, pct) in enumerate(ov.state.allocations.items())
                            ]
                        overrides_ctx.append(ov_ctx)
            segments_ctx[str(seg_id)] = {
                "key": str(seg_id),
                "name": seg.name,
                "rules": [r.model_dump() for r in seg.rules],
                "overrides": overrides_ctx,
            }

    return {
        "environment": {"key": env_api_key, "name": config.environment},
        "identity": {
            "identifier": identifier,
            "key": identity_key(env_api_key, identifier),
            "traits": dict(traits),
        },
        "features": features_ctx,
        "segments": segments_ctx,
    }


def replay_user(
    config: ConfigModel,
    traits: dict[str, Any],
    identifier: str,
) -> dict[str, ServeState]:
    """Evaluate all feature states for a user through Flagsmith's real flag engine."""
    ctx = _config_to_evaluation_context(config, traits, identifier)
    result = get_evaluation_result(ctx)  # type: ignore[arg-type]
    flags = result.get("flags") or {}
    return {
        fname: ServeState(
            enabled=bool(flag["enabled"]),
            value=flag.get("value"),
        )
        for fname, flag in sorted(flags.items())
    }


def _record_parity_bug(
    parity_bugs_path: Path,
    invariant_id: str,
    config_sha256: str,
    witness: Witness,
    solver_served: dict[str, ServeState],
    engine_served: dict[str, ServeState],
) -> None:
    parity_bugs_path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "invariant_id": invariant_id,
        "config_sha256": config_sha256,
        "witness": witness.model_dump(),
        "solver_served": {k: v.model_dump() for k, v in solver_served.items()},
        "engine_served": {k: v.model_dump() for k, v in engine_served.items()},
    }
    with parity_bugs_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, separators=(",", ":")) + "\n")


def confirm_violation(
    config: ConfigModel,
    inv: Invariant,
    witness: Witness,
    *,
    solver_served: dict[str, ServeState] | None = None,
    parity_bugs_path: Path = Path("out/parity_bugs.jsonl"),
) -> ConfirmResult:
    """Confirm a solver-generated violation witness using Flagsmith's real engine."""
    if witness.identifier is None:
        return ConfirmResult(confirmed=False, served={})

    served = replay_user(config, witness.traits, witness.identifier)
    violated = eval_invariant_violation_concrete(inv, witness.traits, served)
    if not violated:
        _record_parity_bug(
            parity_bugs_path,
            inv.id,
            config.config_sha256,
            witness,
            solver_served or {},
            served,
        )
        return ConfirmResult(confirmed=False, served=served)

    return ConfirmResult(confirmed=True, served=served)


def _match_condition_concrete(
    cond_op: str,
    prop: str | None,
    raw_val: str,
    traits: dict[str, Any],
    ik: str,
    bucket_key: int | str,
) -> bool:
    from flagproof.config.hashing import percentage_bucket

    if cond_op == "PERCENTAGE_SPLIT":
        try:
            threshold = float(raw_val)
        except ValueError:
            return False
        return percentage_bucket(bucket_key, ik) <= threshold

    if not prop:
        return False

    tval = traits.get(prop)
    if cond_op == "IS_SET":
        return tval is not None
    if cond_op == "IS_NOT_SET":
        return tval is None
    if tval is None:
        return False

    if cond_op == "IN":
        from flagproof.config.model import parse_in_items

        items = parse_in_items(raw_val)
        if isinstance(tval, bool):
            return False
        return str(tval) in items

    if cond_op == "MODULO":
        if isinstance(tval, bool) or not isinstance(tval, int) or "|" not in raw_val:
            return False
        d_raw, r_raw = raw_val.split("|", 1)
        try:
            divisor, rem = int(float(d_raw)), int(float(r_raw))
        except ValueError:
            return False
        if divisor == 0:
            return False
        return (tval % divisor) == rem

    if cond_op in ("GREATER_THAN", "GREATER_THAN_INCLUSIVE", "LESS_THAN", "LESS_THAN_INCLUSIVE"):
        if isinstance(tval, bool) or not isinstance(tval, (int, float)):
            return False
        try:
            rhs = float(raw_val)
        except ValueError:
            return False
        lhs = float(tval)
        if cond_op == "GREATER_THAN":
            return lhs > rhs
        if cond_op == "GREATER_THAN_INCLUSIVE":
            return lhs >= rhs
        if cond_op == "LESS_THAN":
            return lhs < rhs
        return lhs <= rhs

    if isinstance(tval, bool):
        low = raw_val.strip().lower()
        if low not in ("true", "false"):
            return False
        target_b = low == "true"
        return (tval == target_b) if cond_op == "EQUAL" else (tval != target_b)

    if isinstance(tval, int):
        try:
            target_i = int(raw_val.strip())
        except ValueError:
            return False
        return (tval == target_i) if cond_op == "EQUAL" else (tval != target_i)

    if isinstance(tval, float):
        try:
            target_f = float(raw_val.strip())
        except ValueError:
            return False
        return (tval == target_f) if cond_op == "EQUAL" else (tval != target_f)

    if cond_op == "EQUAL":
        return str(tval) == raw_val
    if cond_op == "NOT_EQUAL":
        return str(tval) != raw_val
    return False


def _match_rule_concrete(
    rule: Any,
    traits: dict[str, Any],
    ik: str,
    seg_id: int,
) -> bool:
    cond_results = [
        _match_condition_concrete(c.operator, c.property, c.value, traits, ik, seg_id)
        for c in rule.conditions
    ]
    child_results = [_match_rule_concrete(child, traits, ik, seg_id) for child in rule.rules]

    if rule.type == "ALL":
        conds_ok = all(cond_results) if cond_results else True
        rules_ok = all(child_results) if child_results else True
        return conds_ok and rules_ok
    if rule.type == "ANY":
        conds_ok = any(cond_results) if cond_results else True
        rules_ok = any(child_results) if child_results else True
        return conds_ok and rules_ok
    # NONE
    conds_ok = (not any(cond_results)) if cond_results else True
    rules_ok = (not any(child_results)) if child_results else True
    return conds_ok and rules_ok


def _resolve_feature_value_concrete(
    fv: Any,
    ik: str,
    bucket_key: int | str,
) -> ServeState:
    from flagproof.config.hashing import percentage_bucket

    if not fv.allocations:
        return ServeState(enabled=fv.enabled, value=fv.value)
    active = [(var, pct) for var, pct in fv.allocations.items() if pct > 0.0]
    if not active:
        return ServeState(enabled=fv.enabled, value=fv.value)
    if len(active) == 1 and active[0][1] >= 100.0 - 1e-9:
        return ServeState(enabled=fv.enabled, value=active[0][0])

    b = percentage_bucket(bucket_key, ik)
    start = 0.0
    for variant, pct in active:
        end = start + pct
        if start <= b < end:
            return ServeState(enabled=fv.enabled, value=variant)
        start = end
    return ServeState(enabled=fv.enabled, value=fv.value)


def explain_decided_by(
    config: ConfigModel,
    witness_or_traits: Witness | dict[str, Any],
    identifier: str | None = None,
) -> dict[str, DecidedByEntry]:
    """Evaluate per-feature outcome and which segment override or default decided it."""
    from flagproof.config.hashing import DEMO_ENVIRONMENT_KEY, identity_key

    if isinstance(witness_or_traits, Witness):
        traits = dict(witness_or_traits.traits)
        ident = identifier or witness_or_traits.identifier or "fp-witness-000001"
    else:
        traits = dict(witness_or_traits)
        ident = identifier or "fp-explain-000001"

    raw_api_key: Any = config.raw.get("api_key") if config.raw else None
    env_key = str(raw_api_key) if raw_api_key else DEMO_ENVIRONMENT_KEY
    if env_key == "REDACTED_ENV_KEY":
        env_key = DEMO_ENVIRONMENT_KEY
    ik = identity_key(env_key, ident)

    out: dict[str, DecidedByEntry] = {}
    for fname in sorted(config.features):
        feat = config.features[fname]
        decided: DecidedByEntry | None = None
        for ov in feat.overrides:
            seg = config.segments.get(ov.segment_id)
            if seg is None:
                continue
            if all(_match_rule_concrete(r, traits, ik, seg.id) for r in seg.rules):
                ov_key: int | str = ov.state_id if ov.state_id is not None else feat.state_id
                served = _resolve_feature_value_concrete(ov.state, ik, ov_key)
                decided = DecidedByEntry(
                    enabled=served.enabled,
                    value=served.value,
                    decided_by=f"segment_override:{seg.name} (priority {ov.priority})",
                    segment=seg.name,
                    priority=ov.priority,
                )
                break
        if decided is None:
            served = _resolve_feature_value_concrete(feat.default, ik, feat.state_id)
            decided = DecidedByEntry(
                enabled=served.enabled,
                value=served.value,
                decided_by="environment_default",
                segment=None,
                priority=None,
            )
        out[fname] = decided
    return out

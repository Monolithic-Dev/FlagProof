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
    result = get_evaluation_result(ctx)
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

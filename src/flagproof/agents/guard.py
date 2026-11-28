"""Injection guard: strict aliasing, structural summary, and alias restoration."""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel

from flagproof.agents.llm import LLMInvalidOutput
from flagproof.config.model import ConfigModel, FeatureValue, Rule
from flagproof.engine.replay import explain_decided_by
from flagproof.errors import UsageError
from flagproof.invariants.compile import expr_features, invariant_features
from flagproof.invariants.schema import (
    AllExpr,
    AnyExpr,
    Expr,
    FeatureAtom,
    Invariant,
    InvariantFile,
    NotExpr,
    UserAtom,
)

AliasKind = Literal["feature", "segment", "trait", "value"]
MAX_CONSTANT_LEN = 64
MAX_RULE_TEXT_LEN = 500
_CLEAN_VALUE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,32}$")
_ALIAS_TOKEN_RE = re.compile(r"\b(?:feature|segment|trait|value)_\d+\b")


class AliasMap:
    """Bidirectional deterministic mapping between Flagsmith identifiers and neutral aliases."""

    def __init__(self) -> None:
        self._to_alias: dict[tuple[AliasKind, str], str] = {}
        self._to_real: dict[str, tuple[AliasKind, str]] = {}
        self._counters: dict[AliasKind, int] = {
            "feature": 0,
            "segment": 0,
            "trait": 0,
            "value": 0,
        }

    def register(self, kind: AliasKind, name: str) -> str:
        key = (kind, name)
        if key in self._to_alias:
            return self._to_alias[key]
        self._counters[kind] += 1
        alias = f"{kind}_{self._counters[kind]}"
        self._to_alias[key] = alias
        self._to_real[alias] = key
        return alias

    def alias(self, kind: AliasKind, name: str) -> str:
        key = (kind, name)
        if key not in self._to_alias:
            raise KeyError(f"Unknown {kind} name: {name!r}")
        return self._to_alias[key]

    def real(self, alias: str) -> str:
        if alias not in self._to_real:
            raise KeyError(f"Unknown alias: {alias!r}")
        return self._to_real[alias][1]

    def real_kind(self, alias: str) -> tuple[AliasKind, str]:
        if alias not in self._to_real:
            raise KeyError(f"Unknown alias: {alias!r}")
        return self._to_real[alias]

    def maybe_alias_value(self, raw_val: str | int | bool | None) -> str | int | bool | None:
        if raw_val is None or isinstance(raw_val, (bool, int)):
            return raw_val
        if _CLEAN_VALUE_RE.match(raw_val) and not _ALIAS_TOKEN_RE.match(raw_val):
            return raw_val
        return self.register("value", raw_val)

    def all_aliases(self) -> dict[str, str]:
        return {a: name for a, (_, name) in self._to_real.items()}


def _trunc_const(text: str) -> str:
    return text[:MAX_CONSTANT_LEN]


def _sanitise_rule_text(text: str) -> str:
    if len(text) > MAX_RULE_TEXT_LEN:
        raise UsageError(
            f"Rule text exceeds {MAX_RULE_TEXT_LEN} characters ({len(text)} given).",
            path="text",
        )
    return "".join(ch for ch in text if ord(ch) >= 32 or ch in "\n\t").strip()


def _alias_expr(expr: Expr, amap: AliasMap) -> dict[str, Any]:
    if isinstance(expr, FeatureAtom):
        out: dict[str, Any] = {"feature": amap.register("feature", expr.feature)}
        if expr.enabled is not None:
            out["enabled"] = expr.enabled
        if expr.serves is not None:
            out["serves"] = amap.maybe_alias_value(expr.serves)
        if expr.serves_not is not None:
            out["serves_not"] = amap.maybe_alias_value(expr.serves_not)
        return out
    if isinstance(expr, UserAtom):
        return {
            "user": {
                amap.register("trait", tname): dict(ops) for tname, ops in sorted(expr.user.items())
            }
        }
    if isinstance(expr, AllExpr):
        return {"all": [_alias_expr(sub, amap) for sub in expr.all]}
    if isinstance(expr, AnyExpr):
        return {"any": [_alias_expr(sub, amap) for sub in expr.any]}
    assert isinstance(expr, NotExpr)
    return {"not": _alias_expr(expr.not_, amap)}


def _alias_rule(rule: Rule, amap: AliasMap) -> dict[str, Any]:
    conds = []
    for c in rule.conditions:
        cond_d: dict[str, Any] = {
            "operator": c.operator,
            "value": _trunc_const(c.value),
        }
        if c.property is not None:
            cond_d["property"] = amap.register("trait", c.property)
        conds.append(cond_d)
    return {
        "type": rule.type,
        "conditions": conds,
        "rules": [_alias_rule(ch, amap) for ch in rule.rules],
    }


def _alias_fv(fv: FeatureValue, amap: AliasMap) -> dict[str, Any]:
    out: dict[str, Any] = {
        "enabled": fv.enabled,
        "value": amap.maybe_alias_value(fv.value),
    }
    if fv.allocations:
        out["allocations"] = {
            str(amap.maybe_alias_value(k)): pct for k, pct in fv.allocations.items()
        }
    return out


def _collect_traits(config: ConfigModel, inv_file: InvariantFile) -> dict[str, str]:
    from flagproof.solver.domains import infer_trait_specs

    inferred = infer_trait_specs(config)
    traits: dict[str, str] = {k: v.type for k, v in inferred.items()}
    for k, spec in inv_file.traits.items():
        traits[k] = spec.type
    return traits


def _build_alias_map(config: ConfigModel, inv_file: InvariantFile) -> AliasMap:
    amap = AliasMap()
    for fname in sorted(config.features):
        amap.register("feature", fname)
    for sid in sorted(config.segments):
        amap.register("segment", config.segments[sid].name)
    for tname in sorted(_collect_traits(config, inv_file)):
        amap.register("trait", tname)
    # Register non-clean feature values deterministically
    for fname in sorted(config.features):
        feat = config.features[fname]
        amap.maybe_alias_value(feat.default.value)
        for v in feat.values:
            amap.maybe_alias_value(v)
        for ov in feat.overrides:
            amap.maybe_alias_value(ov.state.value)
    return amap


def _summary_payload(
    config: ConfigModel,
    inv_file: InvariantFile,
    amap: AliasMap,
    *,
    feature_filter: set[str] | None,
    segment_filter: set[int] | None,
    finding: Any | None,
    rejected: list[Any] | None,
    rule_text: str | None,
) -> dict[str, Any]:
    seg_by_id = {s.id: s for s in config.segments.values()}
    features_out: list[dict[str, Any]] = []
    for fname in sorted(config.features):
        if feature_filter is not None and fname not in feature_filter:
            continue
        feat = config.features[fname]
        ovs = []
        for idx, ov in enumerate(feat.overrides, start=1):
            if segment_filter is not None and ov.segment_id not in segment_filter:
                continue
            seg = seg_by_id.get(ov.segment_id)
            if seg is None:
                continue
            ovs.append(
                {
                    "priority": idx,
                    "segment": amap.alias("segment", seg.name),
                    "serve": _alias_fv(ov.state, amap),
                }
            )
        features_out.append(
            {
                "alias": amap.alias("feature", fname),
                "kind": feat.kind,
                "values": [amap.maybe_alias_value(v) for v in feat.values],
                "default": _alias_fv(feat.default, amap),
                "overrides": ovs,
            }
        )

    segments_out: list[dict[str, Any]] = []
    for sid in sorted(config.segments):
        if segment_filter is not None and sid not in segment_filter:
            continue
        seg = config.segments[sid]
        segments_out.append(
            {
                "alias": amap.alias("segment", seg.name),
                "rules": [_alias_rule(r, amap) for r in seg.rules],
            }
        )

    trait_types = _collect_traits(config, inv_file)
    traits_out = {amap.alias("trait", tname): trait_types[tname] for tname in sorted(trait_types)}

    invs_out = []
    for inv in inv_file.invariants:
        d: dict[str, Any] = {"id": inv.id, "severity": inv.severity.value}
        if inv.never is not None:
            d["never"] = _alias_expr(inv.never, amap)
        elif inv.implies is not None:
            d["implies"] = {
                "if": _alias_expr(inv.implies.if_, amap),
                "then": _alias_expr(inv.implies.then, amap),
            }
        invs_out.append(d)

    keeps_out = [
        {
            "id": k.id,
            "mode": k.mode,
            "population": _alias_expr(k.population, amap),
            "expect": _alias_expr(k.expect, amap),
        }
        for k in inv_file.keeps
    ]

    summary: dict[str, Any] = {
        "features": features_out,
        "segments": segments_out,
        "traits": traits_out,
        "invariants": invs_out,
        "keeps": keeps_out,
    }

    if finding is not None:
        w = getattr(finding, "witness", None)
        decided = explain_decided_by(config, w) if w is not None else {}
        finding_d: dict[str, Any] = {
            "id": finding.id,
            "invariant_id": getattr(finding, "invariant_id", None),
        }
        if w is not None:
            finding_d["witness"] = {
                "traits": {
                    amap.register("trait", k): (_trunc_const(str(v)) if isinstance(v, str) else v)
                    for k, v in sorted(w.traits.items())
                },
                "served": {
                    amap.register("feature", fname): {
                        "enabled": st.enabled,
                        "value": amap.maybe_alias_value(st.value),
                    }
                    for fname, st in sorted(w.served.items())
                },
                "decided_by": {
                    amap.register("feature", fname): (
                        amap.alias("segment", dec.segment) if dec.segment else "environment_default"
                    )
                    for fname, dec in sorted(decided.items())
                    if fname in w.served
                },
            }
        summary["finding"] = finding_d

    if rejected:
        rej_out: list[dict[str, Any]] = []
        for item in rejected:
            r_obj = getattr(item, "rejected_by", None)
            r_dict: dict[str, Any] = {
                "actions": [
                    _restore_or_alias_raw_dict(a.model_dump(mode="json"), amap, reverse=False)
                    for a in getattr(item, "actions", [])
                ],
                "reason": r_obj.reason if r_obj else "rejected",
            }
            if r_obj and r_obj.keep:
                r_dict["keep"] = r_obj.keep
            if r_obj and r_obj.invariant_id:
                r_dict["invariant_id"] = r_obj.invariant_id
            if r_obj and r_obj.witness:
                r_dict["witness_traits"] = {
                    amap.register("trait", k): v for k, v in sorted(r_obj.witness.traits.items())
                }
            rej_out.append(r_dict)
        summary["rejected"] = rej_out

    if rule_text is not None:
        summary["rule_text"] = rule_text

    return summary


def build_summary(
    config: ConfigModel,
    inv_file: InvariantFile,
    finding: Any | None = None,
    *,
    rejected: list[Any] | None = None,
    max_tokens: int = 8000,
    rule_text: str | None = None,
) -> tuple[dict[str, Any], AliasMap]:
    """Build an injection-hardened, aliased structural summary capped by max_tokens."""
    sanitized_text = _sanitise_rule_text(rule_text) if rule_text is not None else None
    amap = _build_alias_map(config, inv_file)
    summary = _summary_payload(
        config,
        inv_file,
        amap,
        feature_filter=None,
        segment_filter=None,
        finding=finding,
        rejected=rejected,
        rule_text=sanitized_text,
    )
    est_tokens = len(json.dumps(summary)) / 4.0
    if est_tokens > max_tokens:
        cone_feats: set[str] = set()
        if finding is not None and getattr(finding, "invariant_id", None):
            inv: Invariant | None = next(
                (i for i in inv_file.invariants if i.id == finding.invariant_id), None
            )
            if inv is not None:
                cone_feats.update(invariant_features(inv))
        for k in inv_file.keeps:
            cone_feats.update(expr_features(k.expect))
        if not cone_feats:
            cone_feats = set(list(sorted(config.features))[:3])
        cone_segs = {
            ov.segment_id
            for fname in cone_feats
            if fname in config.features
            for ov in config.features[fname].overrides
        }
        summary = _summary_payload(
            config,
            inv_file,
            amap,
            feature_filter=cone_feats,
            segment_filter=cone_segs,
            finding=finding,
            rejected=rejected,
            rule_text=sanitized_text,
        )
        summary["truncated"] = True

    return summary, amap


def _restore_or_alias_raw_dict(
    data: Any,
    amap: AliasMap,
    *,
    reverse: bool = True,
) -> Any:
    if isinstance(data, BaseModel):
        dump = data.model_dump(mode="json", by_alias=True)
        restored = _restore_or_alias_raw_dict(dump, amap, reverse=reverse)
        return type(data).model_validate(restored)

    if isinstance(data, list):
        return [_restore_or_alias_raw_dict(item, amap, reverse=reverse) for item in data]

    if isinstance(data, dict):
        out: dict[str, Any] = {}
        for k, v in data.items():
            new_k = k
            if k in ("feature", "requires", "segment", "property"):
                if isinstance(v, str):
                    if reverse:
                        if _ALIAS_TOKEN_RE.fullmatch(v):
                            try:
                                out[new_k] = amap.real(v)
                            except KeyError as exc:
                                raise LLMInvalidOutput(f"unknown alias {v!r}") from exc
                        elif k in ("feature", "requires", "segment", "property"):
                            # Reject unknown aliases or unaliased unknown names
                            expected_kind: AliasKind = (
                                "feature"
                                if k in ("feature", "requires")
                                else ("segment" if k == "segment" else "trait")
                            )
                            try:
                                amap.alias(expected_kind, v)
                                out[new_k] = v
                            except KeyError as exc:
                                raise LLMInvalidOutput(f"unknown alias {v!r}") from exc
                    else:
                        kind: AliasKind = (
                            "feature"
                            if k in ("feature", "requires")
                            else ("segment" if k == "segment" else "trait")
                        )
                        out[new_k] = amap.register(kind, v)
                    continue
            if k == "user" and isinstance(v, dict):
                user_out: dict[str, Any] = {}
                for tkey, ops in v.items():
                    if reverse:
                        if _ALIAS_TOKEN_RE.fullmatch(tkey):
                            try:
                                user_out[amap.real(tkey)] = ops
                            except KeyError as exc:
                                raise LLMInvalidOutput(f"unknown alias {tkey!r}") from exc
                        else:
                            try:
                                amap.alias("trait", tkey)
                                user_out[tkey] = ops
                            except KeyError as exc:
                                raise LLMInvalidOutput(f"unknown alias {tkey!r}") from exc
                    else:
                        user_out[amap.register("trait", tkey)] = ops
                out[k] = user_out
                continue
            out[new_k] = _restore_or_alias_raw_dict(v, amap, reverse=reverse)
        return out

    if isinstance(data, str) and reverse:

        def _repl(match: re.Match[str]) -> str:
            tok = match.group(0)
            try:
                return amap.real(tok)
            except KeyError as exc:
                raise LLMInvalidOutput(f"unknown alias {tok!r}") from exc

        return _ALIAS_TOKEN_RE.sub(_repl, data)

    return data


def restore_names(obj: Any, alias_map: AliasMap) -> Any:
    """Restore real Flagsmith names on validated LLM output; reject any unknown alias."""
    return _restore_or_alias_raw_dict(obj, alias_map, reverse=True)

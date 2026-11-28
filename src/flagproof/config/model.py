"""Normalised typed view of a Flagsmith environment document."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from flagproof.errors import FetchError, UsageError

# Single mapping of logical document fields to raw Flagsmith environment-document keys.
RAW: dict[str, str] = {
    "env_name": "name",
    "env_api_key": "api_key",
    "project": "project",
    "segments": "segments",
    "feature_states": "feature_states",
    "identity_overrides": "identity_overrides",
    "feature": "feature",
    "feature_id": "id",
    "feature_name": "name",
    "feature_type": "type",
    "enabled": "enabled",
    "value": "feature_state_value",
    "state_id": "django_id",
    "mv_values": "multivariate_feature_state_values",
    "mv_option": "multivariate_feature_option",
    "mv_option_value": "value",
    "mv_pct": "percentage_allocation",
    "feature_segment": "feature_segment",
    "priority": "priority",
    "segment_id": "id",
    "segment_name": "name",
    "segment_rules": "rules",
    "segment_feature_states": "feature_states",
    "rule_type": "type",
    "rule_conditions": "conditions",
    "rule_rules": "rules",
    "cond_operator": "operator",
    "cond_property": "property_",
    "cond_property_fallback": "property",
    "cond_value": "value",
    "ident_id": "identifier",
    "ident_features": "identity_features",
}


class Condition(BaseModel):
    """Single leaf condition inside a Flagsmith segment rule."""

    id: str
    operator: str
    property: str | None = None
    value: str

    @field_validator("operator")
    @classmethod
    def _operator_must_be_uppercase(cls, v: str) -> str:
        if not v or v != v.upper():
            raise ValueError(f"Condition operator must be non-empty uppercase, got {v!r}")
        return v


class Rule(BaseModel):
    """Recursive ALL/ANY/NONE rule tree in a Flagsmith segment."""

    type: Literal["ALL", "ANY", "NONE"]
    conditions: list[Condition] = Field(default_factory=list)
    rules: list[Rule] = Field(default_factory=list)


Rule.model_rebuild()


class Segment(BaseModel):
    """Flagsmith segment whose top-level rules are implicitly ANDed."""

    id: int
    name: str
    rules: list[Rule] = Field(default_factory=list)


class FeatureValue(BaseModel):
    """Served state (boolean/value/multivariate allocations) for a feature or override."""

    enabled: bool
    value: str | int | bool | None = None
    allocations: dict[str, float] | None = None

    @field_validator("allocations")
    @classmethod
    def _validate_allocations(cls, v: dict[str, float] | None) -> dict[str, float] | None:
        if v is None:
            return None
        total = 0.0
        for variant, pct in v.items():
            if pct < 0.0 or pct > 100.0:
                raise ValueError(f"Allocation for {variant!r} must be in [0, 100], got {pct}")
            total += pct
        if total > 100.0 + 1e-9:
            raise ValueError(f"Multivariate allocations sum to {total}, exceeding 100")
        return v


class SegmentOverride(BaseModel):
    """Segment override attached to a feature with an integer priority (lower wins)."""

    segment_id: int
    priority: int
    state: FeatureValue
    state_id: int | None = None

    @field_validator("priority", mode="before")
    @classmethod
    def _strict_int_priority(cls, v: object) -> int:
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError(f"SegmentOverride priority must be an int, got {v!r}")
        return v


class IdentityOverride(BaseModel):
    """Hashed representation of an identity-level feature override."""

    identifier_hash: str
    state: FeatureValue


class Prerequisite(BaseModel):
    """Feature dependency prerequisite (conditional FR-25)."""

    feature: str
    must_be_enabled: bool = True
    must_serve: str | None = None


class ServeState(BaseModel):
    """Concrete or expected served state for a single feature."""

    enabled: bool
    value: str | int | bool | None = None


class UnsupportedRule(BaseModel):
    """Record of a rule condition that the solver could not encode exactly."""

    rule_id: str
    segment: str
    operator: str
    reason: str


class Coverage(BaseModel):
    """Rule coverage accounting for an encoding or verification result."""

    rules_total: int
    rules_supported: int
    unsupported: list[UnsupportedRule] = Field(default_factory=list)


class BucketNote(BaseModel):
    """Realised bucket value and interval note for a witness."""

    value: float
    cell: tuple[float, float]
    rule: str


class Witness(BaseModel):
    """Concrete synthetic user demonstrating an invariant violation."""

    traits: dict[str, str | int | float | bool] = Field(default_factory=dict)
    identifier: str | None = None
    buckets: dict[str, BucketNote] = Field(default_factory=dict)
    served: dict[str, ServeState] = Field(default_factory=dict)
    roster_matches: tuple[int, int] | None = None
    roster_weighted_share: float | None = None


class Feature(BaseModel):
    """Normalised feature configuration within an environment."""

    id: int
    name: str
    kind: Literal["boolean", "multivariate", "string", "int"]
    values: list[str] = Field(default_factory=list)
    default: FeatureValue
    state_id: int
    overrides: list[SegmentOverride] = Field(default_factory=list)
    identity_overrides: list[IdentityOverride] = Field(default_factory=list)
    prerequisites: list[Prerequisite] = Field(default_factory=list)


class ConfigModel(BaseModel):
    """Normalised, typed view of the Flagsmith environment document."""

    environment: str
    environment_key_hash: str
    config_sha256: str
    features: dict[str, Feature] = Field(default_factory=dict)
    segments: dict[int, Segment] = Field(default_factory=dict)
    raw: dict[str, Any] = Field(default_factory=dict, exclude=True)

    def segment_by_name(self, name: str) -> Segment:
        """Resolve a segment by unique name or raise UsageError (E-07)."""
        matches = [seg for seg in self.segments.values() if seg.name == name]
        if not matches:
            raise UsageError(f"Unknown segment {name!r}")
        if len(matches) > 1:
            raise UsageError(f"Duplicate segment name {name!r}; cannot address unambiguously")
        return matches[0]

    def feature_by_name(self, name: str) -> Feature:
        """Resolve a feature by unique name or raise UsageError (E-07)."""
        matches = [feat for feat in self.features.values() if feat.name == name]
        if len(matches) > 1:
            raise UsageError(f"Duplicate feature name {name!r}; cannot address unambiguously")
        feat = self.features.get(name)
        if feat is None:
            if matches:
                return matches[0]
            raise UsageError(f"Unknown feature {name!r}")
        return feat


def _sha256_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _parse_rule(raw_rule: dict[str, Any], segment_id: int, path: str) -> Rule:
    raw_type = raw_rule.get(RAW["rule_type"])
    if raw_type not in ("ALL", "ANY", "NONE"):
        raise FetchError(f"Invalid rule type {raw_type!r} in segment {segment_id} at {path}")

    conditions: list[Condition] = []
    for idx, raw_cond in enumerate(raw_rule.get(RAW["rule_conditions"]) or []):
        if not isinstance(raw_cond, dict):
            raise FetchError(f"Invalid condition in segment {segment_id} at {path}.{idx}")
        op_raw = raw_cond.get(RAW["cond_operator"])
        if not isinstance(op_raw, str) or not op_raw:
            raise FetchError(f"Missing condition operator in segment {segment_id} at {path}.{idx}")
        op = op_raw.upper()
        if op == "PERCENTAGE_SPLIT":
            prop: str | None = None
        elif RAW["cond_property"] in raw_cond:
            prop_val = raw_cond[RAW["cond_property"]]
            prop = str(prop_val) if prop_val is not None else None
        else:
            prop_val = raw_cond.get(RAW["cond_property_fallback"])
            prop = str(prop_val) if prop_val is not None else None
        val_raw = raw_cond.get(RAW["cond_value"], "")
        conditions.append(
            Condition(
                id=f"{segment_id}.{path}.{idx}",
                operator=op,
                property=prop,
                value="" if val_raw is None else str(val_raw),
            )
        )

    nested: list[Rule] = []
    for r_idx, child in enumerate(raw_rule.get(RAW["rule_rules"]) or []):
        if not isinstance(child, dict):
            raise FetchError(f"Invalid nested rule in segment {segment_id} at {path}.{r_idx}")
        nested.append(_parse_rule(child, segment_id, f"{path}.{r_idx}"))

    return Rule(type=raw_type, conditions=conditions, rules=nested)


def _parse_feature_value(fs: dict[str, Any], path: str) -> tuple[FeatureValue, list[str]]:
    if RAW["enabled"] not in fs:
        raise FetchError(f"document missing {path}.{RAW['enabled']}")
    enabled = bool(fs[RAW["enabled"]])
    raw_val = fs.get(RAW["value"])
    val: str | int | bool | None
    if raw_val is None or isinstance(raw_val, (str, int, bool)):
        val = raw_val
    else:
        val = str(raw_val)

    mv_entries = fs.get(RAW["mv_values"]) or []
    allocations: dict[str, float] | None = None
    variants: list[str] = []
    if mv_entries:
        allocations = {}
        for idx, entry in enumerate(mv_entries):
            if not isinstance(entry, dict):
                raise FetchError(f"Invalid multivariate entry at {path}.{RAW['mv_values']}[{idx}]")
            opt = entry.get(RAW["mv_option"]) or {}
            opt_val = opt.get(RAW["mv_option_value"])
            if opt_val is None:
                raise FetchError(
                    f"document missing {path}.{RAW['mv_values']}[{idx}].{RAW['mv_option']}.value"
                )
            opt_key = str(opt_val)
            pct = float(entry.get(RAW["mv_pct"], 0.0))
            allocations[opt_key] = allocations.get(opt_key, 0.0) + pct
            if opt_key not in variants:
                variants.append(opt_key)

    try:
        fv = FeatureValue(enabled=enabled, value=val, allocations=allocations)
    except ValidationError as exc:
        raise FetchError(f"Invalid feature value at {path}: {exc}") from exc
    return fv, variants


def from_environment_document(
    doc: dict[str, Any],
    *,
    environment_name: str | None = None,
) -> ConfigModel:
    """Normalise a raw Flagsmith environment document into ConfigModel.

    This is the only function that knows raw Flagsmith field names (via RAW).
    """
    if not isinstance(doc, dict):
        raise FetchError("document must be a JSON object")

    project = doc.get(RAW["project"])
    if not isinstance(project, dict):
        raise FetchError(f"document missing {RAW['project']}")
    if RAW["segments"] not in project or not isinstance(project[RAW["segments"]], list):
        raise FetchError(f"document missing {RAW['project']}.{RAW['segments']}")
    if RAW["feature_states"] not in doc or not isinstance(doc[RAW["feature_states"]], list):
        raise FetchError(f"document missing {RAW['feature_states']}")

    env_name = environment_name or str(
        doc.get(RAW["env_name"]) or doc.get(RAW["env_api_key"]) or "default"
    )
    api_key = str(doc.get(RAW["env_api_key"]) or "")
    canonical = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    config_sha = _sha256_text(canonical)

    features: dict[str, Feature] = {}
    for idx, fs in enumerate(doc[RAW["feature_states"]]):
        path = f"{RAW['feature_states']}[{idx}]"
        if not isinstance(fs, dict):
            raise FetchError(f"Invalid feature state at {path}")
        feat_meta = fs.get(RAW["feature"])
        if not isinstance(feat_meta, dict) or RAW["feature_name"] not in feat_meta:
            raise FetchError(f"document missing {path}.{RAW['feature']}.{RAW['feature_name']}")
        feat_id = int(feat_meta[RAW["feature_id"]])
        feat_name = str(feat_meta[RAW["feature_name"]])
        raw_feat_type = str(feat_meta.get(RAW["feature_type"]) or "").upper()
        default_fv, mv_variants = _parse_feature_value(fs, path)

        if raw_feat_type == "MULTIVARIATE" or mv_variants:
            kind: Literal["boolean", "multivariate", "string", "int"] = "multivariate"
        elif default_fv.value is None or isinstance(default_fv.value, bool):
            kind = "boolean"
        elif isinstance(default_fv.value, int):
            kind = "int"
        else:
            kind = "string"

        values: list[str] = []
        if kind == "multivariate":
            if default_fv.value is not None:
                values.append(str(default_fv.value))
            for v in mv_variants:
                if v not in values:
                    values.append(v)
        elif kind in ("string", "int") and default_fv.value is not None:
            values.append(str(default_fv.value))

        raw_state_id = fs.get(RAW["state_id"])
        state_id = int(raw_state_id) if raw_state_id is not None else feat_id

        features[feat_name] = Feature(
            id=feat_id,
            name=feat_name,
            kind=kind,
            values=values,
            default=default_fv,
            state_id=state_id,
            overrides=[],
            identity_overrides=[],
            prerequisites=[],
        )

    segments: dict[int, Segment] = {}
    for s_idx, raw_seg in enumerate(project[RAW["segments"]]):
        seg_path = f"{RAW['project']}.{RAW['segments']}[{s_idx}]"
        if not isinstance(raw_seg, dict) or RAW["segment_id"] not in raw_seg:
            raise FetchError(f"document missing {seg_path}.{RAW['segment_id']}")
        seg_id = int(raw_seg[RAW["segment_id"]])
        seg_name = str(raw_seg.get(RAW["segment_name"]) or f"segment_{seg_id}")
        rules: list[Rule] = []
        for r_idx, raw_rule in enumerate(raw_seg.get(RAW["segment_rules"]) or []):
            if not isinstance(raw_rule, dict):
                raise FetchError(f"Invalid rule at {seg_path}.{RAW['segment_rules']}[{r_idx}]")
            rules.append(_parse_rule(raw_rule, seg_id, str(r_idx)))
        segments[seg_id] = Segment(id=seg_id, name=seg_name, rules=rules)

        for ov_idx, raw_ov in enumerate(raw_seg.get(RAW["segment_feature_states"]) or []):
            ov_path = f"{seg_path}.{RAW['segment_feature_states']}[{ov_idx}]"
            if not isinstance(raw_ov, dict):
                raise FetchError(f"Invalid segment override at {ov_path}")
            ov_feat_meta = raw_ov.get(RAW["feature"])
            if not isinstance(ov_feat_meta, dict) or RAW["feature_name"] not in ov_feat_meta:
                raise FetchError(
                    f"document missing {ov_path}.{RAW['feature']}.{RAW['feature_name']}"
                )
            ov_feat_name = str(ov_feat_meta[RAW["feature_name"]])
            if ov_feat_name not in features:
                continue
            fseg = raw_ov.get(RAW["feature_segment"])
            if not isinstance(fseg, dict) or RAW["priority"] not in fseg:
                raise FetchError(
                    f"document missing {ov_path}.{RAW['feature_segment']}.{RAW['priority']}"
                )
            priority_raw = fseg[RAW["priority"]]
            if isinstance(priority_raw, bool) or not isinstance(priority_raw, int):
                raise FetchError(f"Invalid override priority at {ov_path}: {priority_raw!r}")
            ov_fv, ov_variants = _parse_feature_value(raw_ov, ov_path)
            target_feat = features[ov_feat_name]
            if target_feat.kind == "multivariate":
                if ov_fv.value is not None and str(ov_fv.value) not in target_feat.values:
                    target_feat.values.append(str(ov_fv.value))
                for v in ov_variants:
                    if v not in target_feat.values:
                        target_feat.values.append(v)
            ov_state_id_raw = raw_ov.get(RAW["state_id"])
            ov_state_id = int(ov_state_id_raw) if ov_state_id_raw is not None else None
            target_feat.overrides.append(
                SegmentOverride(
                    segment_id=seg_id,
                    priority=priority_raw,
                    state=ov_fv,
                    state_id=ov_state_id,
                )
            )

    for feat in features.values():
        feat.overrides.sort(key=lambda o: (o.priority, o.segment_id))

    for i_idx, raw_ident in enumerate(doc.get(RAW["identity_overrides"]) or []):
        ident_path = f"{RAW['identity_overrides']}[{i_idx}]"
        if not isinstance(raw_ident, dict) or RAW["ident_id"] not in raw_ident:
            raise FetchError(f"document missing {ident_path}.{RAW['ident_id']}")
        ident_hash = _sha256_text(str(raw_ident[RAW["ident_id"]]))
        for f_idx, raw_ifs in enumerate(raw_ident.get(RAW["ident_features"]) or []):
            ifs_path = f"{ident_path}.{RAW['ident_features']}[{f_idx}]"
            if not isinstance(raw_ifs, dict):
                raise FetchError(f"Invalid identity feature state at {ifs_path}")
            ifs_feat_meta = raw_ifs.get(RAW["feature"])
            if not isinstance(ifs_feat_meta, dict) or RAW["feature_name"] not in ifs_feat_meta:
                continue
            fname = str(ifs_feat_meta[RAW["feature_name"]])
            if fname not in features:
                continue
            ident_fv, _ = _parse_feature_value(raw_ifs, ifs_path)
            features[fname].identity_overrides.append(
                IdentityOverride(identifier_hash=ident_hash, state=ident_fv)
            )

    return ConfigModel(
        environment=env_name,
        environment_key_hash=_sha256_text(api_key),
        config_sha256=config_sha,
        features=features,
        segments=segments,
        raw=doc,
    )


def parse_in_items(raw_value: str) -> list[str]:
    """Parse Flagsmith IN condition value (JSON list or comma-separated)."""
    if raw_value.startswith("["):
        try:
            parsed = json.loads(raw_value)
            if isinstance(parsed, list):
                return [v if type(v) is str else str(v) for v in parsed]
        except ValueError:
            pass
    return raw_value.split(",")

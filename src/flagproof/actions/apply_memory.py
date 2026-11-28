"""Pure in-memory application and inversion of Flagproof actions."""

from __future__ import annotations

import copy
from typing import Any

from flagproof.actions.model import (
    Action,
    AddPrerequisite,
    AddSegmentCondition,
    RemoveSegmentOverride,
    SetConditionValue,
    SetEnvironmentDefault,
    SetOverridePriority,
    SetSegmentOverride,
)
from flagproof.config.loader import canonical_sha256
from flagproof.config.model import (
    RAW,
    Condition,
    ConfigModel,
    Feature,
    FeatureValue,
    Rule,
    SegmentOverride,
    ServeState,
)
from flagproof.errors import UsageError


def affected_features_for_segment(config: ConfigModel, segment_name: str) -> list[str]:
    """Return sorted feature names that have an override referencing segment_name."""
    seg = config.segment_by_name(segment_name)
    names = [
        fname
        for fname, feat in config.features.items()
        if any(ov.segment_id == seg.id for ov in feat.overrides)
    ]
    return sorted(names)


def _serve_to_feature_value(feat: Feature, serve: ServeState) -> FeatureValue:
    if feat.kind != "multivariate":
        return FeatureValue(enabled=serve.enabled, value=serve.value, allocations=None)

    variant_vals = [v for v in feat.values if v is not None and v != feat.default.value]
    if feat.default.allocations:
        for k in feat.default.allocations:
            if k not in variant_vals:
                variant_vals.append(k)
    for ov in feat.overrides:
        if ov.state.allocations:
            for k in ov.state.allocations:
                if k not in variant_vals:
                    variant_vals.append(k)

    target_val = str(serve.value) if serve.value is not None else str(feat.default.value or "")
    if target_val != str(feat.default.value) and target_val in variant_vals:
        allocs = {k: (100.0 if k == target_val else 0.0) for k in variant_vals}
        return FeatureValue(
            enabled=serve.enabled,
            value=feat.default.value,
            allocations=allocs,
        )
    allocs_opt = {k: 0.0 for k in variant_vals} if variant_vals else None
    return FeatureValue(enabled=serve.enabled, value=serve.value, allocations=allocs_opt)


def _place_override(
    overrides: list[SegmentOverride],
    entry: SegmentOverride,
    priority: int | str,
) -> list[SegmentOverride]:
    remaining = sorted(
        [o for o in overrides if o.segment_id != entry.segment_id],
        key=lambda o: (o.priority, o.segment_id),
    )
    if priority == "top":
        ordered = [entry, *remaining]
        for idx, ov in enumerate(ordered, start=1):
            ov.priority = idx
        return ordered
    if priority == "bottom":
        max_p = max((o.priority for o in remaining), default=0)
        entry.priority = max_p + 1
        return [*remaining, entry]

    assert isinstance(priority, int)
    if priority < 0:
        raise UsageError(f"Priority must be >= 0, got {priority}")
    base = 0 if remaining and min(o.priority for o in remaining) == 0 else 1
    if priority < base:
        base = priority
    insert_pos = max(0, min(len(remaining), priority - base))
    ordered = [*remaining[:insert_pos], entry, *remaining[insert_pos:]]
    for offset, ov in enumerate(ordered):
        ov.priority = base + offset
    return ordered


def _find_matching_conditions(
    rules: list[Rule],
    operator: str,
    prop: str | None,
) -> list[Condition]:
    matches: list[Condition] = []

    def walk(rule: Rule) -> None:
        for cond in rule.conditions:
            if cond.operator == operator and (prop is None or cond.property == prop):
                matches.append(cond)
        for child in rule.rules:
            walk(child)

    for rule in rules:
        walk(rule)
    return matches


def _raw_find_matching_conditions(
    raw_rules: list[dict[str, Any]],
    operator: str,
    prop: str | None,
) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []

    def walk(rule: dict[str, Any]) -> None:
        for cond in rule.get(RAW["rule_conditions"]) or []:
            c_op = str(cond.get(RAW["cond_operator"], "")).upper()
            c_prop = (
                cond.get(RAW["cond_property"])
                if RAW["cond_property"] in cond
                else cond.get(RAW["cond_property_fallback"])
            )
            if c_op == operator and (prop is None or c_prop == prop):
                matches.append(cond)
        for child in rule.get(RAW["rule_rules"]) or []:
            walk(child)

    for r in raw_rules:
        walk(r)
    return matches


def _patch_raw_feature_state(raw_fs: dict[str, Any], feat: Feature, serve: ServeState) -> None:
    raw_fs[RAW["enabled"]] = serve.enabled
    fv = _serve_to_feature_value(feat, serve)
    raw_fs[RAW["value"]] = fv.value
    mv_entries = raw_fs.get(RAW["mv_values"]) or []
    for entry in mv_entries:
        opt = entry.get(RAW["mv_option"]) or {}
        opt_val = opt.get(RAW["mv_option_value"])
        pct = 0.0
        if fv.allocations and opt_val in fv.allocations:
            pct = float(fv.allocations[str(opt_val)])
        entry[RAW["mv_pct"]] = pct


def _sync_raw_segment_priorities(
    raw: dict[str, Any],
    feat: Feature,
) -> None:
    proj = raw.get(RAW["project"])
    if not isinstance(proj, dict):
        return
    prio_by_seg = {ov.segment_id: ov.priority for ov in feat.overrides}
    for raw_seg in proj.get(RAW["segments"]) or []:
        seg_id = int(raw_seg[RAW["segment_id"]])
        fstates = raw_seg.get(RAW["segment_feature_states"]) or []
        kept: list[dict[str, Any]] = []
        matched_fs: dict[str, Any] | None = None
        for fs in fstates:
            fname = (fs.get(RAW["feature"]) or {}).get(RAW["feature_name"])
            if fname == feat.name:
                if seg_id in prio_by_seg:
                    fs.setdefault(RAW["feature_segment"], {})[RAW["priority"]] = prio_by_seg[seg_id]
                    matched_fs = fs
                    kept.append(fs)
            else:
                kept.append(fs)
        if seg_id in prio_by_seg and matched_fs is None:
            # Synthesize raw feature state entry from the ConfigModel override
            ov = next(o for o in feat.overrides if o.segment_id == seg_id)
            env_fs_template = next(
                (
                    fs
                    for fs in (raw.get(RAW["feature_states"]) or [])
                    if (fs.get(RAW["feature"]) or {}).get(RAW["feature_name"]) == feat.name
                ),
                None,
            )
            new_fs: dict[str, Any] = (
                copy.deepcopy(env_fs_template)
                if env_fs_template is not None
                else {
                    RAW["feature"]: {RAW["feature_id"]: feat.id, RAW["feature_name"]: feat.name},
                    RAW["mv_values"]: [],
                }
            )
            new_fs[RAW["state_id"]] = ov.state_id or (feat.state_id * 1000 + seg_id)
            new_fs[RAW["feature_segment"]] = {RAW["priority"]: ov.priority}
            new_fs[RAW["enabled"]] = ov.state.enabled
            new_fs[RAW["value"]] = ov.state.value
            for entry in new_fs.get(RAW["mv_values"]) or []:
                opt = (entry.get(RAW["mv_option"]) or {}).get(RAW["mv_option_value"])
                pct = float((ov.state.allocations or {}).get(str(opt), 0.0))
                entry[RAW["mv_pct"]] = pct
            kept.append(new_fs)
        raw_seg[RAW["segment_feature_states"]] = kept


def _patch_raw(
    raw: dict[str, Any],
    action: Action,
    cfg: ConfigModel,
) -> None:
    if not raw or RAW["feature_states"] not in raw:
        return

    if isinstance(action, SetEnvironmentDefault):
        feat = cfg.feature_by_name(action.feature)
        for fs in raw.get(RAW["feature_states"]) or []:
            if (fs.get(RAW["feature"]) or {}).get(RAW["feature_name"]) == feat.name:
                _patch_raw_feature_state(fs, feat, action.serve)
                break
        return

    if isinstance(action, (SetSegmentOverride, RemoveSegmentOverride, SetOverridePriority)):
        feat = cfg.feature_by_name(action.feature)
        seg = cfg.segment_by_name(action.segment)
        _sync_raw_segment_priorities(raw, feat)
        if isinstance(action, SetSegmentOverride):
            proj = raw.get(RAW["project"]) or {}
            for raw_seg in proj.get(RAW["segments"]) or []:
                if int(raw_seg[RAW["segment_id"]]) == seg.id:
                    for fs in raw_seg.get(RAW["segment_feature_states"]) or []:
                        if (fs.get(RAW["feature"]) or {}).get(RAW["feature_name"]) == feat.name:
                            _patch_raw_feature_state(fs, feat, action.serve)
                            break
        return

    if isinstance(action, SetConditionValue):
        seg = cfg.segment_by_name(action.segment)
        proj = raw.get(RAW["project"]) or {}
        for raw_seg in proj.get(RAW["segments"]) or []:
            if int(raw_seg[RAW["segment_id"]]) == seg.id:
                matches = _raw_find_matching_conditions(
                    raw_seg.get(RAW["segment_rules"]) or [],
                    action.operator.upper(),
                    action.property,
                )
                if len(matches) == 1:
                    matches[0][RAW["cond_value"]] = action.value
                break
        return

    if isinstance(action, AddSegmentCondition):
        seg = cfg.segment_by_name(action.segment)
        proj = raw.get(RAW["project"]) or {}
        for raw_seg in proj.get(RAW["segments"]) or []:
            if int(raw_seg[RAW["segment_id"]]) == seg.id:
                cond_obj = {
                    RAW["cond_operator"]: action.operator.upper(),
                    RAW["cond_property"]: action.property,
                    RAW["cond_value"]: action.value,
                }
                rules_list = raw_seg.setdefault(RAW["segment_rules"], [])
                if rules_list and rules_list[0].get(RAW["rule_type"]) == "ALL":
                    rules_list[0].setdefault(RAW["rule_conditions"], []).append(cond_obj)
                else:
                    existing = list(rules_list)
                    raw_seg[RAW["segment_rules"]] = [
                        {
                            RAW["rule_type"]: "ALL",
                            RAW["rule_conditions"]: [cond_obj],
                            RAW["rule_rules"]: existing,
                        }
                    ]
                break


def apply_actions(
    config: ConfigModel,
    actions: list[Action],
    *,
    fr25_enabled: bool = False,
) -> ConfigModel:
    """Return a deep-copied ConfigModel with actions applied purely in memory."""
    cfg = config.model_copy(deep=True)
    cfg.raw = copy.deepcopy(config.raw)

    for idx, action in enumerate(actions):
        try:
            if isinstance(action, SetEnvironmentDefault):
                feat = cfg.feature_by_name(action.feature)
                feat.default = _serve_to_feature_value(feat, action.serve)

            elif isinstance(action, SetSegmentOverride):
                feat = cfg.feature_by_name(action.feature)
                seg = cfg.segment_by_name(action.segment)
                fv = _serve_to_feature_value(feat, action.serve)
                existing = next((o for o in feat.overrides if o.segment_id == seg.id), None)
                state_id = (
                    existing.state_id
                    if existing and existing.state_id is not None
                    else (feat.state_id * 1000 + seg.id)
                )
                entry = SegmentOverride(
                    segment_id=seg.id,
                    priority=existing.priority if existing else 0,
                    state=fv,
                    state_id=state_id,
                )
                feat.overrides = _place_override(feat.overrides, entry, action.priority)

            elif isinstance(action, RemoveSegmentOverride):
                feat = cfg.feature_by_name(action.feature)
                seg = cfg.segment_by_name(action.segment)
                if not any(o.segment_id == seg.id for o in feat.overrides):
                    raise UsageError(
                        f"Feature {feat.name!r} has no override for segment {seg.name!r}",
                        path=f"actions[{idx}].segment",
                    )
                feat.overrides = [o for o in feat.overrides if o.segment_id != seg.id]

            elif isinstance(action, SetOverridePriority):
                feat = cfg.feature_by_name(action.feature)
                seg = cfg.segment_by_name(action.segment)
                existing = next((o for o in feat.overrides if o.segment_id == seg.id), None)
                if existing is None:
                    raise UsageError(
                        f"Feature {feat.name!r} has no override for segment {seg.name!r}",
                        path=f"actions[{idx}].segment",
                    )
                feat.overrides = _place_override(feat.overrides, existing, action.priority)

            elif isinstance(action, SetConditionValue):
                seg = cfg.segment_by_name(action.segment)
                op = action.operator.upper()
                matches = _find_matching_conditions(seg.rules, op, action.property)
                if len(matches) != 1:
                    raise UsageError(
                        f"Expected 1 condition in segment {seg.name!r} matching operator {op!r}"
                        + (f" property {action.property!r}" if action.property else "")
                        + f", found {len(matches)}",
                        path=f"actions[{idx}]",
                    )
                matches[0].value = action.value

            elif isinstance(action, AddSegmentCondition):
                seg = cfg.segment_by_name(action.segment)
                op = action.operator.upper()
                n_existing = sum(len(r.conditions) + len(r.rules) for r in seg.rules)
                cond = Condition(
                    id=f"{seg.id}.add.{n_existing}",
                    operator=op,
                    property=action.property,
                    value=action.value,
                )
                if seg.rules and seg.rules[0].type == "ALL":
                    seg.rules[0].conditions.append(cond)
                else:
                    existing_rules = list(seg.rules)
                    seg.rules = [Rule(type="ALL", conditions=[cond], rules=existing_rules)]

            elif isinstance(action, AddPrerequisite):
                if not fr25_enabled:
                    raise UsageError(
                        "add_prerequisite is disabled (FR-25 is off)",
                        path=f"actions[{idx}].kind",
                    )
                feat = cfg.feature_by_name(action.feature)
                cfg.feature_by_name(action.requires)
                from flagproof.config.model import Prerequisite

                feat.prerequisites.append(
                    Prerequisite(
                        feature=action.requires,
                        must_be_enabled=True,
                        must_serve=action.must_serve,
                    )
                )
        except UsageError as exc:
            if exc.path is None:
                field = (
                    "segment"
                    if "segment" in str(exc).lower()
                    else ("feature" if "feature" in str(exc).lower() else "")
                )
                jpath = f"actions[{idx}].{field}" if field else f"actions[{idx}]"
                raise UsageError(f"{jpath}: {exc}", path=jpath) from exc
            raise

        _patch_raw(cfg.raw, action, cfg)

    if cfg.raw:
        cfg.config_sha256 = canonical_sha256(cfg.raw)
    else:
        cfg.config_sha256 = canonical_sha256(cfg.model_dump(mode="json", exclude={"config_sha256"}))
    return cfg


def _feature_value_to_serve(feat: Feature, fv: FeatureValue) -> ServeState:
    if feat.kind == "multivariate" and fv.allocations:
        for var, pct in fv.allocations.items():
            if pct >= 100.0 - 1e-9:
                return ServeState(enabled=fv.enabled, value=var)
    return ServeState(enabled=fv.enabled, value=fv.value)


def inverse(actions: list[Action], before: ConfigModel) -> list[Action]:
    """Compute rollback actions restoring before when applied to post-change config."""
    # Track intermediate states so sequential actions invert accurately in reverse order
    states: list[ConfigModel] = [before]
    cur = before
    for action in actions[:-1]:
        cur = apply_actions(cur, [action])
        states.append(cur)

    rollback: list[Action] = []
    for pre, action in reversed(list(zip(states, actions, strict=True))):
        if isinstance(action, SetEnvironmentDefault):
            feat = pre.feature_by_name(action.feature)
            rollback.append(
                SetEnvironmentDefault(
                    kind="set_environment_default",
                    feature=feat.name,
                    serve=_feature_value_to_serve(feat, feat.default),
                )
            )

        elif isinstance(action, SetSegmentOverride):
            feat = pre.feature_by_name(action.feature)
            seg = pre.segment_by_name(action.segment)
            seg_by_id = {s.id: s.name for s in pre.segments.values()}
            existing = next((o for o in feat.overrides if o.segment_id == seg.id), None)
            if existing is None:
                rollback.append(
                    RemoveSegmentOverride(
                        kind="remove_segment_override",
                        feature=feat.name,
                        segment=seg.name,
                    )
                )
            else:
                rollback.append(
                    SetSegmentOverride(
                        kind="set_segment_override",
                        feature=feat.name,
                        segment=seg.name,
                        serve=_feature_value_to_serve(feat, existing.state),
                        priority=existing.priority,
                    )
                )
            # Restore relative priorities of untouched overrides if renumbering occurred
            for other in feat.overrides:
                if other.segment_id != seg.id:
                    rollback.append(
                        SetOverridePriority(
                            kind="set_override_priority",
                            feature=feat.name,
                            segment=seg_by_id[other.segment_id],
                            priority=other.priority,
                        )
                    )

        elif isinstance(action, RemoveSegmentOverride):
            feat = pre.feature_by_name(action.feature)
            seg = pre.segment_by_name(action.segment)
            existing = next(o for o in feat.overrides if o.segment_id == seg.id)
            rollback.append(
                SetSegmentOverride(
                    kind="set_segment_override",
                    feature=feat.name,
                    segment=seg.name,
                    serve=_feature_value_to_serve(feat, existing.state),
                    priority=existing.priority,
                )
            )

        elif isinstance(action, SetOverridePriority):
            feat = pre.feature_by_name(action.feature)
            seg_by_id = {s.id: s.name for s in pre.segments.values()}
            for ov in sorted(feat.overrides, key=lambda o: (o.priority, o.segment_id)):
                rollback.append(
                    SetOverridePriority(
                        kind="set_override_priority",
                        feature=feat.name,
                        segment=seg_by_id[ov.segment_id],
                        priority=ov.priority,
                    )
                )

        elif isinstance(action, SetConditionValue):
            seg = pre.segment_by_name(action.segment)
            old_cond = _find_matching_conditions(
                seg.rules, action.operator.upper(), action.property
            )[0]
            rollback.append(
                SetConditionValue(
                    kind="set_condition_value",
                    segment=seg.name,
                    operator=action.operator,
                    property=action.property,
                    value=old_cond.value,
                )
            )

    return rollback

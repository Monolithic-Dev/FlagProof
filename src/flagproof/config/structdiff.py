"""Structural diff between two ConfigModel snapshots expressed as Flagproof actions (U8)."""

from __future__ import annotations

from flagproof.actions.model import (
    Action,
    AddSegmentCondition,
    RemoveSegmentOverride,
    SetConditionValue,
    SetEnvironmentDefault,
    SetOverridePriority,
    SetSegmentOverride,
)
from flagproof.config.model import Condition, ConfigModel, Rule, ServeState


def _flatten_conditions(rules: list[Rule]) -> list[Condition]:
    out: list[Condition] = []

    def walk(r: Rule) -> None:
        out.extend(r.conditions)
        for c in r.rules:
            walk(c)

    for rule in rules:
        walk(rule)
    return out


def diff_configs(old: ConfigModel, new: ConfigModel) -> list[Action]:
    """Derive atomic DSL actions capturing structural differences between old and new configs."""
    actions: list[Action] = []

    for fname in sorted(set(old.features) & set(new.features)):
        f_old = old.features[fname]
        f_new = new.features[fname]

        if f_old.default != f_new.default:
            actions.append(
                SetEnvironmentDefault(
                    kind="set_environment_default",
                    feature=fname,
                    serve=ServeState(enabled=f_new.default.enabled, value=f_new.default.value),
                )
            )

        old_by_seg = {ov.segment_id: ov for ov in f_old.overrides}
        new_by_seg = {ov.segment_id: ov for ov in f_new.overrides}
        old_rank = {ov.segment_id: idx for idx, ov in enumerate(f_old.overrides)}
        new_rank = {ov.segment_id: idx for idx, ov in enumerate(f_new.overrides)}

        for sid in sorted(set(old_by_seg) - set(new_by_seg)):
            seg_name = old.segments[sid].name if sid in old.segments else f"seg_{sid}"
            actions.append(
                RemoveSegmentOverride(
                    kind="remove_segment_override",
                    feature=fname,
                    segment=seg_name,
                )
            )

        for sid in sorted(set(new_by_seg) - set(old_by_seg)):
            ov = new_by_seg[sid]
            seg_name = new.segments[sid].name if sid in new.segments else f"seg_{sid}"
            actions.append(
                SetSegmentOverride(
                    kind="set_segment_override",
                    feature=fname,
                    segment=seg_name,
                    serve=ServeState(enabled=ov.state.enabled, value=ov.state.value),
                    priority=ov.priority,
                )
            )

        common_sids = sorted(
            set(old_by_seg) & set(new_by_seg),
            key=lambda sid: (0 if new_rank[sid] < old_rank[sid] else 1, new_rank[sid], sid),
        )
        for sid in common_sids:
            o_old = old_by_seg[sid]
            o_new = new_by_seg[sid]
            seg_name = new.segments[sid].name if sid in new.segments else f"seg_{sid}"
            if o_old.state != o_new.state:
                actions.append(
                    SetSegmentOverride(
                        kind="set_segment_override",
                        feature=fname,
                        segment=seg_name,
                        serve=ServeState(enabled=o_new.state.enabled, value=o_new.state.value),
                        priority=o_new.priority,
                    )
                )
            elif o_old.priority != o_new.priority or old_rank[sid] != new_rank[sid]:
                actions.append(
                    SetOverridePriority(
                        kind="set_override_priority",
                        feature=fname,
                        segment=seg_name,
                        priority=o_new.priority,
                    )
                )

    for sid in sorted(set(old.segments) & set(new.segments)):
        s_old = old.segments[sid]
        s_new = new.segments[sid]
        old_conds = _flatten_conditions(s_old.rules)
        new_conds = _flatten_conditions(s_new.rules)

        old_by_key = {(c.operator, c.property): c for c in old_conds}
        new_by_key = {(c.operator, c.property): c for c in new_conds}

        for key in sorted(new_by_key, key=lambda k: (k[0], k[1] or "")):
            nc = new_by_key[key]
            oc = old_by_key.get(key)
            if oc is None:
                actions.append(
                    AddSegmentCondition(
                        kind="add_segment_condition",
                        segment=s_new.name,
                        operator=nc.operator,
                        property=nc.property,
                        value=nc.value,
                    )
                )
            elif oc.value != nc.value:
                actions.append(
                    SetConditionValue(
                        kind="set_condition_value",
                        segment=s_new.name,
                        operator=nc.operator,
                        property=nc.property,
                        value=nc.value,
                    )
                )

    return actions

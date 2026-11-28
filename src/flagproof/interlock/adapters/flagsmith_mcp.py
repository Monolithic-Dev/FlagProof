"""Pure adapter mapping official Flagsmith MCP tools into Flagproof Change / ExperimentSpec."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from flagproof.actions.model import (
    Action,
    AddSegmentCondition,
    Change,
    RemoveSegmentOverride,
    SetConditionValue,
    SetEnvironmentDefault,
    SetSegmentOverride,
)
from flagproof.checks.preflight import ExperimentSpec
from flagproof.config.model import ConfigModel, ServeState
from flagproof.errors import UsageError

READ_PREFIXES = ("get_", "list_", "fetch_", "search_", "describe_", "read_")
WRITE_PREFIXES = ("create_", "update_", "delete_", "set_", "add_", "remove_", "patch_")

_DIRECT_WRITE_BASH_RE = re.compile(
    r"(api\.flagsmith\.com|FLAGSMITH_ADMIN_KEY|-X\s*(POST|PUT|PATCH|DELETE))",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ReadOnlyCall:
    tool: str


@dataclass(frozen=True)
class MappedChangeCall:
    tool: str
    change: Change


@dataclass(frozen=True)
class MappedExperimentCall:
    tool: str
    spec: ExperimentSpec


@dataclass(frozen=True)
class UnmappedWrite:
    tool: str
    reason: str


@dataclass(frozen=True)
class BashWriteBlocked:
    command: str
    reason: str


TranslatedCall = (
    ReadOnlyCall | MappedChangeCall | MappedExperimentCall | UnmappedWrite | BashWriteBlocked
)


def _short_mcp_tool(tool_name: str) -> str:
    if tool_name.startswith("mcp__"):
        parts = tool_name.split("__", 2)
        if len(parts) == 3:
            return parts[2]
    return tool_name


def _resolve_feature_name(raw_input: dict[str, Any], config: ConfigModel) -> str | None:
    fname = raw_input.get("feature") or raw_input.get("feature_name")
    if isinstance(fname, str) and fname in config.features:
        return fname
    fid = raw_input.get("feature_id")
    if isinstance(fid, int) and not isinstance(fid, bool):
        for name, feat in config.features.items():
            if feat.id == fid:
                return name
    return None


def _resolve_segment_name(raw_input: dict[str, Any], config: ConfigModel) -> str | None:
    sname = raw_input.get("segment") or raw_input.get("segment_name")
    if isinstance(sname, str):
        try:
            config.segment_by_name(sname)
            return sname
        except UsageError:
            return None
    sid = raw_input.get("segment_id")
    if isinstance(sid, int) and not isinstance(sid, bool) and sid in config.segments:
        return config.segments[sid].name
    return None


def _extract_serve(raw_input: dict[str, Any]) -> ServeState:
    enabled = bool(raw_input.get("enabled", True))
    if "value" in raw_input:
        val = raw_input.get("value")
    elif "feature_state_value" in raw_input:
        fsv = raw_input.get("feature_state_value")
        if isinstance(fsv, dict):
            val = (
                fsv.get("string_value")
                if fsv.get("string_value") is not None
                else fsv.get("integer_value", fsv.get("boolean_value"))
            )
        else:
            val = fsv
    else:
        val = None
    return ServeState(enabled=enabled, value=val)


def translate_tool_call(
    tool_name: str,
    tool_input: dict[str, Any],
    config: ConfigModel,
) -> TranslatedCall:
    """Translate an incoming Claude Code PreToolUse tool call into a typed Flagproof action."""
    if tool_name == "Bash":
        cmd = str(tool_input.get("command") or "")
        if _DIRECT_WRITE_BASH_RE.search(cmd) and any(
            v in cmd.upper() for v in ("POST", "PUT", "PATCH", "DELETE", "FLAGSMITH_ADMIN_KEY")
        ):
            return BashWriteBlocked(
                command=cmd,
                reason="Use the Flagsmith MCP tools so Flagproof Interlock can verify writes.",
            )
        return ReadOnlyCall(tool=tool_name)

    short = _short_mcp_tool(tool_name)
    if short.startswith("flagproof_"):
        return ReadOnlyCall(tool=short)
    if short.startswith(READ_PREFIXES):
        return ReadOnlyCall(tool=short)

    if short == "create_segment_override":
        feat = _resolve_feature_name(tool_input, config)
        seg = _resolve_segment_name(tool_input, config)
        if not feat or not seg:
            return UnmappedWrite(short, "Could not resolve feature or segment from tool input.")
        prio = tool_input.get("priority", "top")
        action: Action = SetSegmentOverride(
            kind="set_segment_override",
            feature=feat,
            segment=seg,
            serve=_extract_serve(tool_input),
            priority=prio if isinstance(prio, int) or prio in ("top", "bottom") else "top",
        )
        return MappedChangeCall(short, Change(environment=config.environment, actions=[action]))

    if short == "update_environment_feature_state":
        feat = _resolve_feature_name(tool_input, config)
        if not feat:
            return UnmappedWrite(short, "Could not resolve feature from tool input.")
        act = SetEnvironmentDefault(
            kind="set_environment_default",
            feature=feat,
            serve=_extract_serve(tool_input),
        )
        return MappedChangeCall(short, Change(environment=config.environment, actions=[act]))

    if short == "update_feature_state":
        feat = _resolve_feature_name(tool_input, config)
        if not feat:
            return UnmappedWrite(short, "Could not resolve feature from tool input.")
        seg = _resolve_segment_name(tool_input, config)
        if seg is not None:
            prio = tool_input.get("priority", "top")
            act_ov = SetSegmentOverride(
                kind="set_segment_override",
                feature=feat,
                segment=seg,
                serve=_extract_serve(tool_input),
                priority=prio if isinstance(prio, int) or prio in ("top", "bottom") else "top",
            )
            return MappedChangeCall(short, Change(environment=config.environment, actions=[act_ov]))
        if tool_input.get("segment") or tool_input.get("segment_id"):
            return UnmappedWrite(short, "Could not resolve target segment from tool input.")
        act_def = SetEnvironmentDefault(
            kind="set_environment_default",
            feature=feat,
            serve=_extract_serve(tool_input),
        )
        return MappedChangeCall(short, Change(environment=config.environment, actions=[act_def]))

    if short == "delete_feature_segment":
        feat = _resolve_feature_name(tool_input, config)
        seg = _resolve_segment_name(tool_input, config)
        if not feat or not seg:
            return UnmappedWrite(short, "Could not resolve feature or segment to remove.")
        act_rm = RemoveSegmentOverride(
            kind="remove_segment_override",
            feature=feat,
            segment=seg,
        )
        return MappedChangeCall(short, Change(environment=config.environment, actions=[act_rm]))

    if short in ("update_segment_condition", "set_condition_value", "add_segment_condition"):
        seg = _resolve_segment_name(tool_input, config)
        op = tool_input.get("operator")
        val = tool_input.get("value")
        prop = tool_input.get("property") or tool_input.get("property_")
        if not seg or not isinstance(op, str) or val is None:
            return UnmappedWrite(short, "Missing segment, operator, or value in condition call.")
        if short == "add_segment_condition":
            if not isinstance(prop, str) and op != "PERCENTAGE_SPLIT":
                return UnmappedWrite(short, "Missing property for add_segment_condition.")
            cond_act: Action = AddSegmentCondition(
                kind="add_segment_condition",
                segment=seg,
                operator=op.upper(),
                property=prop if isinstance(prop, str) else None,
                value=str(val),
            )
        else:
            cond_act = SetConditionValue(
                kind="set_condition_value",
                segment=seg,
                operator=op.upper(),
                property=prop if isinstance(prop, str) else None,
                value=str(val),
            )
        return MappedChangeCall(short, Change(environment=config.environment, actions=[cond_act]))

    if short == "create_experiment":
        feat = _resolve_feature_name(tool_input, config)
        arms_raw = tool_input.get("arms")
        exp_name = str(tool_input.get("experiment") or tool_input.get("name") or "experiment")
        audience = tool_input.get("audience") or {"all": True}
        if not feat or not isinstance(arms_raw, dict) or not isinstance(audience, dict):
            return UnmappedWrite(
                short, "Could not translate create_experiment into ExperimentSpec."
            )
        try:
            spec = ExperimentSpec(
                experiment=exp_name,
                feature=feat,
                arms={str(k): float(v) for k, v in arms_raw.items()},
                audience=audience,
            )
        except Exception as exc:  # noqa: BLE001
            return UnmappedWrite(short, f"Invalid experiment parameters: {exc}")
        return MappedExperimentCall(short, spec)

    if short.startswith(WRITE_PREFIXES):
        return UnmappedWrite(short, f"UNVERIFIED WRITE: Flagproof cannot translate '{short}'.")

    return UnmappedWrite(short, f"UNVERIFIED WRITE: unrecognized tool '{short}'.")

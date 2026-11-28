"""Action DSL models and JSON/YAML loader for Flagproof changes and plans."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from flagproof.config.model import ServeState
from flagproof.errors import UsageError


class SetEnvironmentDefault(BaseModel):
    """Replace a feature's environment-level default state."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["set_environment_default"]
    feature: str
    serve: ServeState


class SetSegmentOverride(BaseModel):
    """Insert or replace a segment override on a feature."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["set_segment_override"]
    feature: str
    segment: str
    serve: ServeState
    priority: int | Literal["top", "bottom"] = "top"


class RemoveSegmentOverride(BaseModel):
    """Remove an existing segment override from a feature."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["remove_segment_override"]
    feature: str
    segment: str


class SetOverridePriority(BaseModel):
    """Reorder an existing segment override without changing its served value."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["set_override_priority"]
    feature: str
    segment: str
    priority: int | Literal["top", "bottom"]


class AddSegmentCondition(BaseModel):
    """Append a leaf condition to a segment's top-level ALL rule."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["add_segment_condition"]
    segment: str
    operator: str
    property: str | None = None
    value: str


class SetConditionValue(BaseModel):
    """Update the target value of an existing condition inside a segment."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["set_condition_value"]
    segment: str
    operator: str
    property: str | None = None
    value: str


class AddPrerequisite(BaseModel):
    """Feature dependency prerequisite (rejected unless FR-25 is enabled)."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["add_prerequisite"]
    feature: str
    requires: str
    must_serve: str | None = None


Action = Annotated[
    SetEnvironmentDefault
    | SetSegmentOverride
    | RemoveSegmentOverride
    | SetOverridePriority
    | AddSegmentCondition
    | SetConditionValue
    | AddPrerequisite,
    Field(discriminator="kind"),
]


class Change(BaseModel):
    """Top-level change request parsed from JSON/YAML or MCP tool arguments."""

    model_config = ConfigDict(extra="forbid")

    environment: str
    actions: list[Action]


def _format_loc(loc: tuple[Any, ...]) -> str:
    out = ""
    for part in loc:
        if isinstance(part, int):
            out += f"[{part}]"
        elif out:
            out += f".{part}"
        else:
            out = str(part)
    return out


def load_change(path: Path, *, fr25_enabled: bool = False) -> Change:
    """Parse and validate a change file (JSON or YAML by extension)."""
    if not path.is_file():
        raise UsageError(f"Change file not found: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise UsageError(f"Could not read change file {path}: {exc}") from exc

    suffix = path.suffix.lower()
    try:
        if suffix in (".yaml", ".yml"):
            raw = yaml.safe_load(text)
        else:
            raw = json.loads(text)
    except (yaml.YAMLError, json.JSONDecodeError) as exc:
        raise UsageError(f"{path.name}: invalid syntax: {exc}") from exc

    if not isinstance(raw, dict):
        raise UsageError(f"{path.name}: top-level change document must be an object")

    try:
        change = Change.model_validate(raw)
    except ValidationError as exc:
        err = exc.errors()[0]
        jpath = _format_loc(tuple(err.get("loc") or ()))
        raise UsageError(f"{jpath}: {err['msg']}", path=jpath) from exc

    if not fr25_enabled:
        for idx, action in enumerate(change.actions):
            if isinstance(action, AddPrerequisite):
                jpath = f"actions[{idx}].kind"
                raise UsageError(
                    f"{jpath}: add_prerequisite is disabled (FR-25 is off)",
                    path=jpath,
                )

    return change

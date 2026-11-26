"""Normalised typed view of a Flagsmith environment document."""

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from flagproof.errors import UsageError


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
    rules: list["Rule"] = Field(default_factory=list)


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
                raise ValueError(
                    f"Allocation for {variant!r} must be in [0, 100], got {pct}"
                )
            total += pct
        if total > 100.0 + 1e-9:
            raise ValueError(f"Multivariate allocations sum to {total}, exceeding 100")
        return v


class SegmentOverride(BaseModel):
    """Segment override attached to a feature with an integer priority (lower wins)."""

    segment_id: int
    priority: int
    state: FeatureValue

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
            raise UsageError(
                f"Duplicate segment name {name!r}; cannot address unambiguously"
            )
        return matches[0]

    def feature_by_name(self, name: str) -> Feature:
        """Resolve a feature by unique name or raise UsageError (E-07)."""
        matches = [feat for feat in self.features.values() if feat.name == name]
        if len(matches) > 1:
            raise UsageError(
                f"Duplicate feature name {name!r}; cannot address unambiguously"
            )
        feat = self.features.get(name)
        if feat is None:
            if matches:
                return matches[0]
            raise UsageError(f"Unknown feature {name!r}")
        return feat

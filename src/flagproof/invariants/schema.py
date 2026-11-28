"""Pydantic schemas for the human-owned flagproof.yaml invariant language."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from flagproof.constants import Severity
from flagproof.solver.domains import TraitSpec

MAX_INVARIANTS = 200
MAX_KEEPS = 200
MAX_EXPR_DEPTH = 6

_INV_ID_RE = re.compile(r"^I-\d{3}$")
_KEEP_ID_RE = re.compile(r"^K-\d{3}$")
SUPPORTED_USER_OPS = frozenset(
    {"equals", "not_equals", "gt", "gte", "lt", "lte", "in", "is_set", "modulo"}
)


class FeatureAtom(BaseModel):
    """Atomic predicate on a Flagsmith feature's served state."""

    model_config = ConfigDict(extra="forbid")

    feature: str
    enabled: bool | None = None
    serves: str | int | bool | None = None
    serves_not: str | int | bool | None = None

    @model_validator(mode="after")
    def _check_fields(self) -> FeatureAtom:
        set_count = sum(x is not None for x in (self.enabled, self.serves, self.serves_not))
        if set_count != 1:
            raise ValueError(
                "FeatureAtom must specify exactly one of enabled, serves, or serves_not"
            )
        return self


class UserAtom(BaseModel):
    """Atomic predicate on one or more user traits (ANDed if multiple traits in map)."""

    model_config = ConfigDict(extra="forbid")

    user: dict[str, dict[str, Any]]

    @model_validator(mode="after")
    def _check_ops(self) -> UserAtom:
        if not self.user:
            raise ValueError("UserAtom 'user' map cannot be empty")
        for trait_name, ops in self.user.items():
            if not ops:
                raise ValueError(f"UserAtom for trait {trait_name!r} cannot be empty")
            for op, val in ops.items():
                if op not in SUPPORTED_USER_OPS:
                    raise ValueError(f"Unsupported user operator {op!r} on trait {trait_name!r}")
                if op == "in" and not isinstance(val, list):
                    raise ValueError(f"Operator 'in' on {trait_name!r} requires a list")
                if op == "is_set" and not isinstance(val, bool):
                    raise ValueError(f"Operator 'is_set' on {trait_name!r} requires a bool")
                if op == "modulo" and (
                    not isinstance(val, list)
                    or len(val) != 2
                    or not all(isinstance(x, int) and not isinstance(x, bool) for x in val)
                ):
                    raise ValueError(
                        f"Operator 'modulo' on {trait_name!r} requires [divisor, remainder] ints"
                    )
        return self


class AllExpr(BaseModel):
    """Logical conjunction of expressions."""

    model_config = ConfigDict(extra="forbid")

    all: list[Expr]


class AnyExpr(BaseModel):
    """Logical disjunction of expressions."""

    model_config = ConfigDict(extra="forbid")

    any: list[Expr]


class NotExpr(BaseModel):
    """Logical negation of an expression."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    not_: Expr = Field(alias="not")


Expr = FeatureAtom | UserAtom | AllExpr | AnyExpr | NotExpr

AllExpr.model_rebuild()
AnyExpr.model_rebuild()
NotExpr.model_rebuild()


class ImpliesExpr(BaseModel):
    """Implication rule: if -> then."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    if_: Expr = Field(alias="if")
    then: Expr


def expr_depth(expr: Expr) -> int:
    """Compute maximum nesting depth of an expression."""
    if isinstance(expr, (FeatureAtom, UserAtom)):
        return 1
    if isinstance(expr, AllExpr):
        return 1 + max((expr_depth(e) for e in expr.all), default=0)
    if isinstance(expr, AnyExpr):
        return 1 + max((expr_depth(e) for e in expr.any), default=0)
    return 1 + expr_depth(expr.not_)


def has_atoms(expr: Expr) -> bool:
    """Return True if expr contains at least one FeatureAtom or UserAtom."""
    if isinstance(expr, (FeatureAtom, UserAtom)):
        return True
    if isinstance(expr, AllExpr):
        return any(has_atoms(e) for e in expr.all)
    if isinstance(expr, AnyExpr):
        return any(has_atoms(e) for e in expr.any)
    return has_atoms(expr.not_)


def has_feature_atoms(expr: Expr) -> bool:
    """Return True if expr contains any FeatureAtom."""
    if isinstance(expr, FeatureAtom):
        return True
    if isinstance(expr, UserAtom):
        return False
    if isinstance(expr, AllExpr):
        return any(has_feature_atoms(e) for e in expr.all)
    if isinstance(expr, AnyExpr):
        return any(has_feature_atoms(e) for e in expr.any)
    return has_feature_atoms(expr.not_)


class Invariant(BaseModel):
    """Safety invariant expressed as 'never' or 'implies'."""

    model_config = ConfigDict(extra="forbid")

    id: str
    description: str
    severity: Severity
    never: Expr | None = None
    implies: ImpliesExpr | None = None

    @field_validator("id")
    @classmethod
    def _valid_id(cls, v: str) -> str:
        if not _INV_ID_RE.match(v):
            raise ValueError(f"Invariant id must match I-NNN, got {v!r}")
        return v

    @field_validator("description")
    @classmethod
    def _valid_desc(cls, v: str) -> str:
        if len(v) > 200:
            raise ValueError("Invariant description must be <= 200 characters")
        return v

    @model_validator(mode="after")
    def _check_one_of_never_implies(self) -> Invariant:
        if (self.never is None) == (self.implies is None):
            raise ValueError("Invariant must define exactly one of 'never' or 'implies'")
        if self.never is not None and expr_depth(self.never) > MAX_EXPR_DEPTH:
            raise ValueError(f"Invariant expression exceeds max depth {MAX_EXPR_DEPTH}")
        if self.implies is not None:
            if (
                expr_depth(self.implies.if_) > MAX_EXPR_DEPTH
                or expr_depth(self.implies.then) > MAX_EXPR_DEPTH
            ):
                raise ValueError(f"Invariant expression exceeds max depth {MAX_EXPR_DEPTH}")
        return self


class Keep(BaseModel):
    """Preservation or absolute invariant over a target user population."""

    model_config = ConfigDict(extra="forbid")

    id: str
    description: str
    mode: Literal["preserve", "absolute"] = "preserve"
    population: Expr
    expect: Expr

    @field_validator("id")
    @classmethod
    def _valid_id(cls, v: str) -> str:
        if not _KEEP_ID_RE.match(v):
            raise ValueError(f"Keep id must match K-NNN, got {v!r}")
        return v

    @field_validator("description")
    @classmethod
    def _valid_desc(cls, v: str) -> str:
        if len(v) > 200:
            raise ValueError("Keep description must be <= 200 characters")
        return v

    @model_validator(mode="after")
    def _check_population_and_depth(self) -> Keep:
        if has_feature_atoms(self.population):
            raise ValueError("Keep population may contain user atoms only")
        if expr_depth(self.population) > MAX_EXPR_DEPTH:
            raise ValueError(f"Keep population exceeds max depth {MAX_EXPR_DEPTH}")
        if expr_depth(self.expect) > MAX_EXPR_DEPTH:
            raise ValueError(f"Keep expect exceeds max depth {MAX_EXPR_DEPTH}")
        return self


class RiskEntry(BaseModel):
    """Human-owned risk polarity specification for a feature in flagproof.yaml."""

    model_config = ConfigDict(extra="forbid")

    risky: str

    @field_validator("risky")
    @classmethod
    def _valid_risky(cls, v: str) -> str:
        if v in ("enabled", "disabled"):
            return v
        if v.startswith("variant:") and len(v) > len("variant:"):
            return v
        if v.startswith("value:") and len(v) > len("value:"):
            return v
        raise ValueError(
            "risky must be 'enabled', 'disabled', 'variant:<name>', or 'value:<literal>'"
        )


class InvariantFile(BaseModel):
    """Top-level structure of flagproof.yaml."""

    model_config = ConfigDict(extra="forbid")

    version: Literal[1]
    environment: str
    traits: dict[str, TraitSpec] = Field(default_factory=dict)
    risk: dict[str, RiskEntry] = Field(default_factory=dict)
    invariants: list[Invariant] = Field(default_factory=list)
    keeps: list[Keep] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list, exclude=True)

    @model_validator(mode="after")
    def _check_counts_and_unique_ids(self) -> InvariantFile:
        if len(self.invariants) > MAX_INVARIANTS:
            raise ValueError(f"At most {MAX_INVARIANTS} invariants allowed")
        if len(self.keeps) > MAX_KEEPS:
            raise ValueError(f"At most {MAX_KEEPS} keeps allowed")
        seen_inv: set[str] = set()
        for inv in self.invariants:
            if inv.id in seen_inv:
                raise ValueError(f"Duplicate invariant id {inv.id!r}")
            seen_inv.add(inv.id)
        seen_keep: set[str] = set()
        for keep in self.keeps:
            if keep.id in seen_keep:
                raise ValueError(f"Duplicate keep id {keep.id!r}")
            seen_keep.add(keep.id)
        return self

"""Closed 8-kind typed query IR and Answer response schema for flagproof ask."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from flagproof.config.model import Coverage, Witness
from flagproof.constants import QueryKind, Verdict


class CanEverQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal[QueryKind.CAN_EVER] = QueryKind.CAN_EVER
    feature: str
    state: str
    where: dict[str, Any] = Field(default_factory=dict)


class WhoGetsQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal[QueryKind.WHO_GETS] = QueryKind.WHO_GETS
    feature: str
    state: str


class WhyQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal[QueryKind.WHY] = QueryKind.WHY
    feature: str
    traits: dict[str, Any] = Field(default_factory=dict)
    identifier: str | None = None


class WhyNotQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal[QueryKind.WHY_NOT] = QueryKind.WHY_NOT
    feature: str
    state: str
    traits: dict[str, Any] = Field(default_factory=dict)
    identifier: str | None = None


class OverlapQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal[QueryKind.OVERLAP] = QueryKind.OVERLAP
    segment_a: str | None = None
    segment_b: str | None = None
    mode: Literal["pair", "subsets", "disjoint", "all"] = "pair"


class WhatIfQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal[QueryKind.WHAT_IF] = QueryKind.WHAT_IF
    change: dict[str, Any]


class DeadQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal[QueryKind.DEAD] = QueryKind.DEAD


class ListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal[QueryKind.LIST] = QueryKind.LIST
    feature: str | None = None
    target: Literal["features", "segments", "overrides"] = "overrides"


Query = Annotated[
    CanEverQuery
    | WhoGetsQuery
    | WhyQuery
    | WhyNotQuery
    | OverlapQuery
    | WhatIfQuery
    | DeadQuery
    | ListQuery,
    Field(discriminator="kind"),
]


class Answer(BaseModel):
    """Structured answer schema flagproof.answer/1 returned by CLI and flagproof_ask MCP."""

    schema_id: str = Field(default="flagproof.answer/1", alias="schema")
    query: dict[str, Any]
    verdict: Verdict
    answer: str
    witness: Witness | None = None
    because: list[str] = Field(default_factory=list)
    coverage: Coverage
    truncated: bool = False
    details: dict[str, Any] = Field(default_factory=dict)

    model_config = {"populate_by_name": True}

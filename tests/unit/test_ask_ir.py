"""Unit tests for Ask Query IR schema validation (U5 / FR-31)."""

from __future__ import annotations

import pytest
from pydantic import TypeAdapter, ValidationError

from flagproof.ask.ir import Query

ADAPTER: TypeAdapter[Query] = TypeAdapter(Query)


def test_ask_ir_accepts_eight_kinds_and_rejects_invalid() -> None:
    valid = [
        {
            "kind": "can_ever",
            "feature": "bulk_discount",
            "state": "enabled",
            "where": {"region": "EU"},
        },
        {"kind": "who_gets", "feature": "new_pricing", "state": "B"},
        {"kind": "why", "feature": "recs_v2", "traits": {"region": "KR"}},
        {"kind": "why_not", "feature": "recs_v2", "state": "enabled", "traits": {"region": "US"}},
        {"kind": "overlap", "mode": "disjoint"},
        {"kind": "what_if", "change": {"environment": "demo", "actions": []}},
        {"kind": "dead"},
        {"kind": "list", "target": "overrides"},
    ]
    for item in valid:
        parsed = ADAPTER.validate_python(item)
        assert parsed.kind.value == item["kind"]

    with pytest.raises(ValidationError):
        ADAPTER.validate_python({"kind": "unknown_kind"})

    with pytest.raises(ValidationError):
        ADAPTER.validate_python({"kind": "dead", "extra_field": 123})

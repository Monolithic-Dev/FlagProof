"""Operator support table and rule coverage tracking."""

from __future__ import annotations

from dataclasses import dataclass, field

from flagproof.config.model import Condition, Coverage, UnsupportedRule

SUPPORTED_OPERATORS: frozenset[str] = frozenset(
    {
        "EQUAL",
        "NOT_EQUAL",
        "GREATER_THAN",
        "GREATER_THAN_INCLUSIVE",
        "LESS_THAN",
        "LESS_THAN_INCLUSIVE",
        "IN",
        "IS_SET",
        "IS_NOT_SET",
        "MODULO",
        "PERCENTAGE_SPLIT",
        "CONTAINS",
        "NOT_CONTAINS",
    }
)


@dataclass
class CoverageTracker:
    """Tracks supported vs unsupported segment conditions during encoding."""

    supported_ids: set[str] = field(default_factory=set)
    unsupported_by_id: dict[str, UnsupportedRule] = field(default_factory=dict)

    def record_supported(self, condition: Condition) -> None:
        """Record a condition as exactly encoded."""
        if condition.id not in self.unsupported_by_id:
            self.supported_ids.add(condition.id)

    def record_unsupported(
        self,
        condition: Condition,
        segment_name: str,
        reason: str,
    ) -> None:
        """Record a condition as approximated by an unconstrained Bool."""
        self.supported_ids.discard(condition.id)
        self.unsupported_by_id[condition.id] = UnsupportedRule(
            rule_id=condition.id,
            segment=segment_name,
            operator=condition.operator,
            reason=reason,
        )

    def coverage(self) -> Coverage:
        """Return canonical Coverage summary."""
        supported = len(self.supported_ids)
        unsupported_list = sorted(
            self.unsupported_by_id.values(),
            key=lambda u: (u.segment, u.rule_id),
        )
        return Coverage(
            rules_total=supported + len(unsupported_list),
            rules_supported=supported,
            unsupported=unsupported_list,
        )

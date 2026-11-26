"""Canonical constants, enums, and exit codes for Flagproof.

Single source of truth matching docs/architecture.md section 7.
"""

from enum import StrEnum

# Numeric constants
SOLVER_TIMEOUT_MS = 5000
WITNESS_SEARCH_MAX_ATTEMPTS = 20000
MAX_REACHABLE_STATES = 64
MAX_FIX_CANDIDATES = 3
FIXER_MAX_ROUNDS = 3
WATCH_POLL_SECONDS = 30
WATCH_DEBOUNCE_SECONDS = 5
LLM_MAX_OUTPUT_TOKENS = 2000
HTTP_TIMEOUT_SECONDS = 10
HTTP_MAX_RETRIES = 3

# Exit codes
EXIT_OK = 0
EXIT_VIOLATED = 1
EXIT_UNKNOWN = 2
EXIT_USAGE_ERROR = 3
EXIT_FETCH_ERROR = 4
EXIT_ROLLED_BACK = 5


class Verdict(StrEnum):
    """Verification outcome for an invariant or diff check."""

    PROVED = "PROVED"
    VIOLATED = "VIOLATED"
    UNKNOWN = "UNKNOWN"


class FindingStatus(StrEnum):
    """Replay confirmation status for a candidate violation."""

    CONFIRMED = "CONFIRMED"
    UNCONFIRMED = "UNCONFIRMED"


class UnknownReason(StrEnum):
    """Reason a query yielded UNKNOWN."""

    TIMEOUT = "timeout"
    UNSUPPORTED_RULE = "unsupported_rule"
    MODEL_MISMATCH = "model_mismatch"
    UNREALISED_BUCKET = "unrealised_bucket"
    SOLVER_ERROR = "solver_error"


class CandidateStatus(StrEnum):
    """Proving status for a fix candidate."""

    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"


class Severity(StrEnum):
    """Invariant severity level."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ActionKind(StrEnum):
    """Supported actions in the Flagproof action DSL."""

    SET_ENVIRONMENT_DEFAULT = "set_environment_default"
    SET_SEGMENT_OVERRIDE = "set_segment_override"
    REMOVE_SEGMENT_OVERRIDE = "remove_segment_override"
    SET_OVERRIDE_PRIORITY = "set_override_priority"
    ADD_SEGMENT_CONDITION = "add_segment_condition"
    SET_CONDITION_VALUE = "set_condition_value"
    ADD_PREREQUISITE = "add_prerequisite"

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
INTERLOCK_TIMEOUT_MS = 15000
INTERLOCK_DOC_TTL_SECONDS = 30
PENDING_TTL_SECONDS = 3600
ATLAS_MAX_FEATURES = 8
SNAPSHOT_KEEP = 50
RECHECK_TIMEOUT_MS = 10000
ASK_MAX_RESULTS = 20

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
    RECHECK_MISMATCH = "recheck_mismatch"


class Tier(StrEnum):
    """Risk and review attention tier for a verified change."""

    T0 = "T0"
    T1 = "T1"
    T2 = "T2"
    T3 = "T3"


class ExposureClass(StrEnum):
    """Direction of risky-exposure change relative to the base configuration."""

    NO_CHANGE = "NO_CHANGE"
    CONTRACTING = "CONTRACTING"
    EXPANDING = "EXPANDING"
    MIXED = "MIXED"


class PreflightVerdict(StrEnum):
    """Outcome of experiment pre-flight verification."""

    CLEAN = "CLEAN"
    CAUTION = "CAUTION"
    BLOCKED = "BLOCKED"
    UNKNOWN = "UNKNOWN"


class CollisionVerdict(StrEnum):
    """Outcome of multi-change composition and order-dependence analysis."""

    SAFE_TOGETHER = "SAFE_TOGETHER"
    ORDER_DEPENDENT = "ORDER_DEPENDENT"
    JOINT_VIOLATION = "JOINT_VIOLATION"
    INDIVIDUALLY_UNSAFE = "INDIVIDUALLY_UNSAFE"


class EditRole(StrEnum):
    """Causal role of an atomic structural edit in a behavioural diff."""

    CULPRIT = "culprit"
    CONTRIBUTOR = "contributor"


class QueryKind(StrEnum):
    """Closed set of typed query IR operations supported by flagproof ask."""

    CAN_EVER = "can_ever"
    WHO_GETS = "who_gets"
    WHY = "why"
    WHY_NOT = "why_not"
    OVERLAP = "overlap"
    WHAT_IF = "what_if"
    DEAD = "dead"
    LIST = "list"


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

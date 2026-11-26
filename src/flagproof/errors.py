"""Flagproof exception hierarchy mapped to CLI exit codes."""

from flagproof.constants import (
    EXIT_FETCH_ERROR,
    EXIT_ROLLED_BACK,
    EXIT_USAGE_ERROR,
    EXIT_VIOLATED,
)


class FlagproofError(Exception):
    """Base error for all Flagproof failures with an associated CLI exit code."""

    exit_code: int = EXIT_USAGE_ERROR

    def __init__(self, message: str, *, path: str | None = None) -> None:
        super().__init__(message)
        self.path = path


class UsageError(FlagproofError):
    """Invalid CLI usage, missing config, or YAML/DSL validation failure (exit 3)."""

    exit_code: int = EXIT_USAGE_ERROR


class FetchError(FlagproofError):
    """Failed to fetch or parse the Flagsmith environment document (exit 4)."""

    exit_code: int = EXIT_FETCH_ERROR


class RolledBackError(FlagproofError):
    """Apply failed post-write verification and was rolled back (exit 5)."""

    exit_code: int = EXIT_ROLLED_BACK


class VerificationError(FlagproofError):
    """Re-proof failed during apply before any write occurred (exit 1)."""

    exit_code: int = EXIT_VIOLATED

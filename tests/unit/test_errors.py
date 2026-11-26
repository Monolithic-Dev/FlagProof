"""Unit tests for Flagproof error hierarchy and exit codes."""

from flagproof.constants import (
    EXIT_FETCH_ERROR,
    EXIT_ROLLED_BACK,
    EXIT_USAGE_ERROR,
    EXIT_VIOLATED,
)
from flagproof.errors import (
    FetchError,
    FlagproofError,
    RolledBackError,
    UsageError,
    VerificationError,
)


def test_exit_codes() -> None:
    assert issubclass(UsageError, FlagproofError)
    assert issubclass(FetchError, FlagproofError)
    assert issubclass(RolledBackError, FlagproofError)
    assert issubclass(VerificationError, FlagproofError)

    assert UsageError("bad").exit_code == EXIT_USAGE_ERROR == 3
    assert FetchError("net").exit_code == EXIT_FETCH_ERROR == 4
    assert RolledBackError("rb").exit_code == EXIT_ROLLED_BACK == 5
    assert VerificationError("fail").exit_code == EXIT_VIOLATED == 1
    assert UsageError("bad", path="actions[0].segment").path == "actions[0].segment"

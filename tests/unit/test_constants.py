"""Unit tests verifying constants match docs/architecture.md section 7."""

import re
from pathlib import Path

from flagproof import constants


def test_values_match_architecture() -> None:
    arch = Path(__file__).resolve().parents[2] / "docs" / "architecture.md"
    text = arch.read_text(encoding="utf-8")

    # Parse constants table rows like: | `SOLVER_TIMEOUT_MS` | 5000 | ...
    matches = re.findall(r"^\|\s*`([A-Z0-9_]+)`\s*\|\s*(\d+)\s*\|", text, flags=re.MULTILINE)
    assert len(matches) >= 10
    for name, raw_val in matches:
        assert getattr(constants, name) == int(raw_val)

    # Verify exit codes
    assert constants.EXIT_OK == 0
    assert constants.EXIT_VIOLATED == 1
    assert constants.EXIT_UNKNOWN == 2
    assert constants.EXIT_USAGE_ERROR == 3
    assert constants.EXIT_FETCH_ERROR == 4
    assert constants.EXIT_ROLLED_BACK == 5

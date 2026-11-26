"""Evaluate the 2,000-user demo roster through Flagsmith's engine (I-001 check)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from flagproof.config.loader import load_config


def main() -> int:
    try:
        from flagproof.engine.replay import replay_user
    except ImportError:
        print(
            "engine.replay.replay_user is not implemented yet (added in phase 3). "
            "Run this check after phase 3.",
            file=sys.stderr,
        )
        return 1

    demo_dir = Path(__file__).resolve().parent
    config, _ = load_config(document=demo_dir / "environment-document.json")
    roster = json.loads((demo_dir / "roster.json").read_text(encoding="utf-8"))

    forbidden = 0
    for idx, traits in enumerate(roster):
        served = replay_user(config, traits, f"fp-roster-{idx:04d}")
        np = served["new_pricing"]
        tax = served["legacy_tax_rules"]
        if np.enabled and np.value == "B" and not tax.enabled:
            forbidden += 1

    print(f"Checked {len(roster)} users: {forbidden} in a forbidden state")
    return 0


if __name__ == "__main__":
    sys.exit(main())

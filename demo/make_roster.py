"""Generate deterministic 2,000-user demo roster with zero I-001 violating users."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

REGIONS = ["US", "CA", "GB", "AU", "IN", "BR", "JP", "KR", "EU"]
PLANS = ["free", "trial", "pro", "enterprise"]


def _is_forbidden_i001(user: dict[str, Any]) -> bool:
    return (
        user["region"] == "EU"
        and user["plan"] == "pro"
        and user["signup_year"] < 2022
        and user["app_build"] >= 420
    )


def generate_roster(count: int = 2000, seed: int = 42) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    users: list[dict[str, Any]] = []
    while len(users) < count:
        user = {
            "region": rng.choices(REGIONS, weights=[20, 8, 12, 6, 12, 6, 8, 8, 20], k=1)[0],
            "plan": rng.choices(PLANS, weights=[35, 15, 35, 15], k=1)[0],
            "signup_year": rng.randint(2019, 2026),
            "app_build": rng.randint(350, 500),
            "is_internal": rng.random() < 0.05,
            "seats": rng.randint(1, 120),
        }
        if _is_forbidden_i001(user):
            continue
        users.append(user)

    assert len(users) == count
    assert not any(_is_forbidden_i001(u) for u in users)
    return users


def main() -> None:
    out = Path(__file__).resolve().parent / "roster.json"
    roster = generate_roster()
    out.write_bytes((json.dumps(roster, indent=2) + "\n").encode("utf-8"))
    print(f"Wrote {len(roster)} users to {out}")


if __name__ == "__main__":
    main()

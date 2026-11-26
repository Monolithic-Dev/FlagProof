"""Thin wrapper over Flagsmith's percentage hashing and identity composite keys."""

from __future__ import annotations

from flag_engine.utils.hashing import get_hashed_percentage_for_object_ids

DEMO_ENVIRONMENT_KEY = "fp-demo-env"


def percentage_bucket(object_id: int | str, identity_key_value: str) -> float:
    """Return Flagsmith's deterministic percentage bucket in [0, 100) for (object_id, identity)."""
    return float(get_hashed_percentage_for_object_ids([object_id, identity_key_value]))


def identity_key(environment_key: str | None, identifier: str) -> str:
    """Return Flagsmith's composite identity hashing key.

    When replaying a local file document whose api_key is absent or redacted,
    Flagproof uses the constant DEMO_ENVIRONMENT_KEY ('fp-demo-env') so witness
    bucket calculations match identically between solver search and replay.
    """
    if not environment_key or environment_key == "REDACTED_ENV_KEY":
        effective_env_key = DEMO_ENVIRONMENT_KEY
    else:
        effective_env_key = environment_key
    return f"{effective_env_key}_{identifier}"

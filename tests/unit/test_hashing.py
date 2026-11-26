"""Unit tests pinning Flagsmith percentage hashing and composite identity keys."""

from flagproof.config.hashing import DEMO_ENVIRONMENT_KEY, identity_key, percentage_bucket


def test_pinned_bucket_values() -> None:
    assert percentage_bucket(1, identity_key("fp-demo-env", "fp-witness-000001")) == (
        67.4134826965393
    )
    assert percentage_bucket(1, identity_key("fp-demo-env", "fp-witness-000067")) == (
        4.840968193638727
    )
    assert percentage_bucket(42, identity_key("fp-demo-env", "alice@example.com")) == (
        82.6365273054611
    )


def test_bucket_in_range() -> None:
    for i in range(100):
        bucket = percentage_bucket(7, identity_key(DEMO_ENVIRONMENT_KEY, f"user-{i}"))
        assert 0.0 <= bucket < 100.0


def test_identity_key_uses_demo_fallback_when_missing_or_redacted() -> None:
    assert identity_key(None, "u1") == f"{DEMO_ENVIRONMENT_KEY}_u1"
    assert identity_key("", "u1") == f"{DEMO_ENVIRONMENT_KEY}_u1"
    assert identity_key("REDACTED_ENV_KEY", "u1") == f"{DEMO_ENVIRONMENT_KEY}_u1"
    assert identity_key("custom_env_key", "u1") == "custom_env_key_u1"

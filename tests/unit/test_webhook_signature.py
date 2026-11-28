"""Unit tests for constant-time webhook HMAC-SHA256 verification."""

from __future__ import annotations

import hashlib
import hmac

from flagproof.flagsmith.webhook import verify_signature


def _sign(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def test_verify_signature_accepts_valid_hex_case_insensitive() -> None:
    body = b'{"event_type":"FLAG_UPDATED"}'
    sig = _sign("top-secret", body)
    assert verify_signature("top-secret", body, sig)
    assert verify_signature("top-secret", body, f"  {sig.upper()}  ")


def test_verify_signature_rejects_bad_or_empty_values() -> None:
    body = b'{"event_type":"FLAG_UPDATED"}'
    sig = _sign("top-secret", body)
    assert not verify_signature("", body, sig)
    assert not verify_signature("top-secret", body, None)
    assert not verify_signature("top-secret", body, "")
    assert not verify_signature("wrong-secret", body, sig)
    assert not verify_signature("top-secret", b"{}", sig)

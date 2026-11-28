"""E2E tests for webhook signature verification, rate limit, and endpoint (S-07, E-45)."""

from __future__ import annotations

import hashlib
import hmac

from fastapi.testclient import TestClient

from flagproof.flagsmith.webhook import WebhookProcessor, create_webhook_app


def _sign(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def test_webhook_accepts_valid_and_ignores_fake_env_payload() -> None:
    signals: list[str | None] = []
    proc = WebhookProcessor(secret="wh-secret", on_signal=signals.append)
    client = TestClient(create_webhook_app(proc))

    body = b'{"event_type":"FLAG_UPDATED","data":{"changed_by":"alice","fake_flags":{"a":true}}}'
    resp = client.post(
        "/webhook/flagsmith",
        content=body,
        headers={"x-flagsmith-signature": _sign("wh-secret", body)},
    )
    assert resp.status_code == 202
    assert resp.json()["status"] == "accepted"
    assert signals == ["alice"]


def test_webhook_rejects_bad_signature_and_malformed_json() -> None:
    proc = WebhookProcessor(secret="wh-secret", on_signal=lambda _: None)
    client = TestClient(create_webhook_app(proc))

    resp_bad_sig = client.post(
        "/webhook/flagsmith",
        content=b'{"event":"x"}',
        headers={"x-flagsmith-signature": "deadbeef"},
    )
    assert resp_bad_sig.status_code == 401

    bad_json = b"{not json"
    resp_bad_json = client.post(
        "/webhook/flagsmith",
        content=bad_json,
        headers={"x-flagsmith-signature": _sign("wh-secret", bad_json)},
    )
    assert resp_bad_json.status_code == 400


def test_webhook_rate_limits_storm_with_429() -> None:
    now = [100.0]
    proc = WebhookProcessor(
        secret="wh-secret",
        on_signal=lambda _: None,
        clock=lambda: now[0],
    )
    client = TestClient(create_webhook_app(proc))
    body = b'{"event_type":"FLAG_UPDATED"}'
    sig = _sign("wh-secret", body)

    statuses = [
        client.post(
            "/webhook/flagsmith",
            content=body,
            headers={"x-flagsmith-signature": sig},
        ).status_code
        for _ in range(11)
    ]
    assert statuses[:10] == [202] * 10
    assert statuses[10] == 429

    # Advancing clock past 10s resets sliding window
    now[0] += 11.0
    after = client.post(
        "/webhook/flagsmith",
        content=body,
        headers={"x-flagsmith-signature": sig},
    )
    assert after.status_code == 202

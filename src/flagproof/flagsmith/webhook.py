"""Webhook signature verification, rate limiting, and FastAPI/JSON handler."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

MAX_WEBHOOK_BYTES = 256 * 1024
RATE_LIMIT_MAX_REQUESTS = 10
RATE_LIMIT_WINDOW_SECONDS = 10.0


def verify_signature(secret: str, body: bytes, header_value: str | None) -> bool:
    """Constant-time HMAC-SHA256 hex signature verification over the raw request body."""
    if not secret or not header_value:
        return False
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    provided = header_value.strip().lower()
    return hmac.compare_digest(expected, provided)


@dataclass
class WebhookProcessor:
    """Framework-agnostic webhook handler enforcing S-07 and E-45."""

    secret: str
    on_signal: Callable[[str | None], None]
    clock: Callable[[], float] = time.monotonic
    _timestamps: deque[float] = field(default_factory=deque)

    def handle(self, body: bytes, signature_header: str | None) -> tuple[int, dict[str, Any]]:
        now = self.clock()
        while self._timestamps and (now - self._timestamps[0]) > RATE_LIMIT_WINDOW_SECONDS:
            self._timestamps.popleft()
        if len(self._timestamps) >= RATE_LIMIT_MAX_REQUESTS:
            return 429, {"error": "rate_limit_exceeded"}
        self._timestamps.append(now)

        if len(body) > MAX_WEBHOOK_BYTES:
            return 400, {"error": "payload_too_large"}
        if not verify_signature(self.secret, body, signature_header):
            return 401, {"error": "invalid_signature"}

        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return 400, {"error": "malformed_json"}
        if not isinstance(payload, dict):
            return 400, {"error": "malformed_json"}

        # Body is NEVER trusted for flag rules; only optional actor/event metadata is noted
        actor: str | None = None
        data_obj = payload.get("data")
        if isinstance(data_obj, dict):
            author = data_obj.get("changed_by") or data_obj.get("author")
            if isinstance(author, str) and author.strip():
                actor = author.strip()
        self.on_signal(actor)
        return 202, {"status": "accepted"}


def create_webhook_app(processor: WebhookProcessor) -> Any:
    """Create a FastAPI ASGI app for POST /webhook/flagsmith (requires fastapi optional extra)."""
    from fastapi import FastAPI, Request, Response

    app = FastAPI(title="Flagproof Webhook Receiver")

    async def receive_webhook(request: Request) -> Response:
        body = await request.body()
        sig = request.headers.get("x-flagsmith-signature")
        status, payload = processor.handle(body, sig)
        return Response(
            content=json.dumps(payload),
            status_code=status,
            media_type="application/json",
        )

    # Resolve annotations explicitly for FastAPI under PEP 563 (lazy fastapi import).
    receive_webhook.__annotations__ = {"request": Request, "return": Response}
    app.post("/webhook/flagsmith")(receive_webhook)

    return app

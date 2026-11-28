"""Unit tests for flagproof.agents.llm (retries, forced tool_choice, no body log)."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx
import pytest
from pydantic import BaseModel

from flagproof.agents.llm import LLMInvalidOutput, LLMUnavailable, call_structured


class _DemoSchema(BaseModel):
    count: int


def test_no_key_raises_llm_unavailable(monkeypatch: object) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)  # type: ignore[attr-defined]
    monkeypatch.delenv("FLAGPROOF_LLM_REPLAY", raising=False)  # type: ignore[attr-defined]
    with pytest.raises(LLMUnavailable, match="ANTHROPIC_API_KEY"):
        call_structured("sys", {"a": 1}, _DemoSchema)


def test_schema_failure_retries_once_then_invalid_output(monkeypatch: object) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    calls: list[dict[str, Any]] = []

    class _BadClient:
        def __init__(self) -> None:
            self.messages = self

        def create(self, **kwargs: Any) -> Any:
            calls.append(kwargs)
            return SimpleNamespace(
                content=[
                    SimpleNamespace(type="tool_use", name="submit", input={"count": "not-int"})
                ],
                usage=SimpleNamespace(input_tokens=1, output_tokens=1),
            )

    with pytest.raises(LLMInvalidOutput):
        call_structured("sys", {"x": 1}, _DemoSchema, client_factory=lambda: _BadClient())
    assert len(calls) == 2
    assert "validation_error" in calls[1]["messages"][0]["content"]


def test_rate_limit_one_retry_then_unavailable(monkeypatch: object) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    sleeps: list[float] = []
    attempts = 0

    class _RateLimitClient:
        def __init__(self) -> None:
            self.messages = self

        def create(self, **kwargs: Any) -> Any:
            nonlocal attempts
            attempts += 1
            req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
            resp = httpx.Response(429, headers={"retry-after": "35"}, request=req)
            raise anthropic.RateLimitError("rate limited", response=resp, body=None)

    with pytest.raises(LLMUnavailable, match="rate limit"):
        call_structured(
            "sys",
            {"x": 1},
            _DemoSchema,
            client_factory=lambda: _RateLimitClient(),
            sleep_fn=lambda s: sleeps.append(s),
        )
    assert attempts == 2
    assert sleeps == [20.0]


def test_forced_tool_choice_and_temperature_zero_and_body_never_logged(
    monkeypatch: object,
    caplog: Any,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # type: ignore[attr-defined]
    seen_kwargs: list[dict[str, Any]] = []

    class _OkClient:
        def __init__(self) -> None:
            self.messages = self

        def create(self, **kwargs: Any) -> Any:
            seen_kwargs.append(kwargs)
            return SimpleNamespace(
                content=[SimpleNamespace(type="tool_use", name="submit", input={"count": 42})],
                usage=SimpleNamespace(input_tokens=12, output_tokens=3),
            )

    secret_marker = "SECRET_PROMPT_BODY_MARKER_777"
    with caplog.at_level(logging.DEBUG, logger="flagproof.agents.llm"):
        res = call_structured(
            "sys",
            {"secret": secret_marker},
            _DemoSchema,
            client_factory=lambda: _OkClient(),
        )
    assert res.count == 42
    assert seen_kwargs[0]["temperature"] == 0
    assert seen_kwargs[0]["tool_choice"] == {"type": "tool", "name": "submit"}
    assert secret_marker not in caplog.text

"""Anthropic SDK structured tool-calling wrapper with retry, logging safety, and replay."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from flagproof.constants import EXIT_USAGE_ERROR, LLM_MAX_OUTPUT_TOKENS
from flagproof.errors import FlagproofError
from flagproof.report.strings import MSG_LLM_UNAVAILABLE

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class LLMUnavailable(FlagproofError):
    """Raised when ANTHROPIC_API_KEY is missing or the LLM API is unreachable/rate-limited."""

    exit_code: int = EXIT_USAGE_ERROR


class LLMInvalidOutput(FlagproofError):
    """Raised when the LLM fails schema validation twice or emits unknown aliases."""

    exit_code: int = EXIT_USAGE_ERROR


def compute_request_hash(
    system: str, data: dict[str, Any], schema_name: str, tool_name: str
) -> str:
    """Compute a deterministic hash over prompt inputs for record/replay fixtures."""
    canonical = json.dumps(
        {
            "system": system,
            "data": data,
            "schema": schema_name,
            "tool": tool_name,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _extract_tool_payload(response: Any, tool_name: str) -> Any:
    content = getattr(response, "content", None) or []
    for block in content:
        btype = getattr(block, "type", None) or (
            block.get("type") if isinstance(block, dict) else None
        )
        if btype == "tool_use":
            bname = getattr(block, "name", None) or (
                block.get("name") if isinstance(block, dict) else None
            )
            if bname == tool_name:
                return getattr(block, "input", None) or (
                    block.get("input") if isinstance(block, dict) else None
                )
    # Fallback: parse JSON text block if model did not emit tool_use
    for block in content:
        text = getattr(block, "text", None) or (
            block.get("text") if isinstance(block, dict) else None
        )
        if isinstance(text, str):
            stripped = text.strip()
            if stripped.startswith("{"):
                try:
                    return json.loads(stripped)
                except json.JSONDecodeError:
                    pass
    raise ValueError(f"Response contained no '{tool_name}' tool_use block or JSON object")


def _retry_after_seconds(exc: Exception) -> float:
    resp = getattr(exc, "response", None)
    headers = getattr(resp, "headers", {}) if resp is not None else {}
    raw = headers.get("retry-after") or headers.get("Retry-After")
    try:
        secs = float(raw) if raw is not None else 1.0
    except (TypeError, ValueError):
        secs = 1.0
    return max(0.0, min(secs, 20.0))


def _load_replay(replay_dir: Path, req_hash: str, tool_name: str) -> dict[str, Any] | None:
    if not replay_dir.is_dir():
        return None
    for candidate in (
        replay_dir / f"{req_hash}.json",
        replay_dir / f"{tool_name}_{req_hash}.json",
    ):
        if candidate.is_file():
            loaded = json.loads(candidate.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                res = loaded.get("response", loaded)
                return res if isinstance(res, dict) else None
    # Also scan fixtures containing matching request_hash metadata
    for fp in sorted(replay_dir.glob("*.json")):
        try:
            loaded = json.loads(fp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(loaded, dict) and loaded.get("request_hash") == req_hash:
            res = loaded.get("response", loaded)
            return res if isinstance(res, dict) else None
    return None


def _write_record(
    record_dir: Path,
    req_hash: str,
    tool_name: str,
    payload: Any,
) -> None:
    record_dir.mkdir(parents=True, exist_ok=True)
    dest = record_dir / f"{tool_name}_{req_hash}.json"
    dest.write_text(
        json.dumps({"request_hash": req_hash, "response": payload}, indent=2) + "\n",
        encoding="utf-8",
    )


def call_structured(
    system: str,
    data: dict[str, Any],
    schema: type[T],
    *,
    tool_name: str = "submit",
    verbose: bool = False,
    client_factory: Callable[[], Any] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> T:
    """Invoke Anthropic with a single forced tool schema; retry once on validation/rate-limit."""
    model = os.getenv("FLAGPROOF_MODEL", "claude-sonnet-5-5")
    req_hash = compute_request_hash(system, data, schema.__name__, tool_name)

    replay_env = os.getenv("FLAGPROOF_LLM_REPLAY")
    if replay_env:
        replayed = _load_replay(Path(replay_env), req_hash, tool_name)
        if replayed is not None:
            try:
                return schema.model_validate(replayed)
            except ValidationError as exc:
                raise LLMInvalidOutput(f"Replayed fixture failed validation: {exc}") from exc

    api_key = os.getenv("ANTHROPIC_API_KEY")
    if client_factory is None and not api_key:
        raise LLMUnavailable(MSG_LLM_UNAVAILABLE)

    import anthropic

    client = (
        client_factory()
        if client_factory is not None
        else anthropic.Anthropic(api_key=api_key, timeout=30.0, max_retries=0)
    )

    payload_data = dict(data)
    last_validation_err: Exception | None = None

    for schema_attempt in range(2):
        t0 = time.perf_counter()
        raw_resp: Any = None
        for rate_attempt in range(2):
            try:
                raw_resp = client.messages.create(
                    model=model,
                    max_tokens=LLM_MAX_OUTPUT_TOKENS,
                    system=system,
                    tools=[
                        {
                            "name": tool_name,
                            "description": "Submit the result.",
                            "input_schema": schema.model_json_schema(),
                        }
                    ],
                    tool_choice={"type": "tool", "name": tool_name},
                    messages=[
                        {
                            "role": "user",
                            "content": json.dumps({"data": payload_data}, ensure_ascii=False),
                        }
                    ],
                )
                break
            except anthropic.RateLimitError as exc:
                if rate_attempt == 0:
                    sleep_fn(_retry_after_seconds(exc))
                    continue
                raise LLMUnavailable("Anthropic rate limit exceeded after retry.") from exc
            except (anthropic.APIError, OSError, TimeoutError) as exc:
                raise LLMUnavailable(f"Anthropic request failed: {type(exc).__name__}") from exc

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        usage = getattr(raw_resp, "usage", None)
        in_tok = getattr(usage, "input_tokens", 0) if usage is not None else 0
        out_tok = getattr(usage, "output_tokens", 0) if usage is not None else 0
        logger.debug("llm model=%s ms=%d in=%d out=%d", model, elapsed_ms, in_tok, out_tok)
        if verbose:
            print(
                f"llm model={model} ms={elapsed_ms} tokens={in_tok}/{out_tok}",
                file=sys.stderr,
            )

        try:
            raw_obj = _extract_tool_payload(raw_resp, tool_name)
            parsed = schema.model_validate(raw_obj)
            record_env = os.getenv("FLAGPROOF_LLM_RECORD")
            if record_env:
                _write_record(Path(record_env), req_hash, tool_name, raw_obj)
            return parsed
        except (ValidationError, ValueError, TypeError) as exc:
            last_validation_err = exc
            if schema_attempt == 0:
                payload_data = {**data, "validation_error": str(exc)}
                continue
            raise LLMInvalidOutput(
                f"LLM output failed validation twice: {last_validation_err}"
            ) from exc

    raise LLMInvalidOutput(f"LLM output failed validation: {last_validation_err}")

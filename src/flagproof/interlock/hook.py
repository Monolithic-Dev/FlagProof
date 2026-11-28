"""Fail-closed PreToolUse hook entrypoint for Flagproof Interlock (S-09, S-10)."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from flagproof.audit import append_audit
from flagproof.config.loader import load_config
from flagproof.config.model import ConfigModel
from flagproof.constants import INTERLOCK_DOC_TTL_SECONDS, SOLVER_TIMEOUT_MS
from flagproof.interlock.adapters.flagsmith_mcp import translate_tool_call
from flagproof.interlock.decide import evaluate_translated_call
from flagproof.interlock.pending import DEFAULT_PENDING_PATH, append_pending, load_pending
from flagproof.invariants.parser import load_invariants

_CACHE_PATH = Path(".flagproof/interlock_doc_cache.json")


def _load_interlock_config(
    *,
    environment: str | None = None,
    document: Path | None = None,
    ttl_seconds: float = INTERLOCK_DOC_TTL_SECONDS,
) -> tuple[ConfigModel, str]:
    doc_env = os.getenv("FLAGPROOF_DOCUMENT")
    doc_path = document or (Path(doc_env) if doc_env else None)
    if doc_path is not None:
        return load_config(document=doc_path, environment=environment)

    if _CACHE_PATH.is_file():
        age = time.time() - _CACHE_PATH.stat().st_mtime
        if age <= ttl_seconds:
            return load_config(document=_CACHE_PATH, environment=environment)

    cfg, sha = load_config(
        environment=environment,
        api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
        server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
    )
    if cfg.raw:
        try:
            _CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            _CACHE_PATH.write_text(json.dumps(cfg.raw), encoding="utf-8")
            os.chmod(_CACHE_PATH, 0o600)
        except OSError:
            pass
    return cfg, sha


def run_hook_stdin(
    raw_stdin: str,
    *,
    environment: str | None = None,
    invariants_path: Path | None = None,
    document: Path | None = None,
    pending_path: Path = DEFAULT_PENDING_PATH,
    audit_path: Path | None = None,
) -> tuple[int, str, str]:
    """Process PreToolUse stdin payload -> (exit_code, stdout_json, stderr_msg). Never raises."""
    try:
        payload: Any = json.loads(raw_stdin)
        if not isinstance(payload, dict):
            raise ValueError("Hook input must be a JSON object")
        tool_name = str(payload.get("tool_name") or "")
        if not tool_name:
            raise ValueError("Hook input missing tool_name")
        raw_input = payload.get("tool_input") or {}
        if not isinstance(raw_input, dict):
            raise ValueError("Hook tool_input must be an object")

        cfg, sha = _load_interlock_config(environment=environment, document=document)
        inv_p = invariants_path or Path(os.getenv("FLAGPROOF_INVARIANTS", "flagproof.yaml"))
        inv_file = load_invariants(inv_p, cfg)

        translated = translate_tool_call(tool_name, raw_input, cfg)
        pending_actions = load_pending(sha, path=pending_path)
        outcome = evaluate_translated_call(
            translated,
            cfg,
            inv_file,
            pending_actions=pending_actions,
            timeout_ms=SOLVER_TIMEOUT_MS,
        )

        hook_json = outcome.to_hook_json()
        if hook_json is not None:
            append_audit(
                actor="interlock",
                command=tool_name[:100],
                environment=cfg.environment,
                config_sha256=sha,
                result=outcome.verdict_label,
                finding_ids=list(outcome.finding_ids),
                exit_code=0,
                write=False,
                decision=outcome.decision,
                receipt_id=outcome.receipt_id,
                audit_path=audit_path,
            )
            if outcome.decision == "ask" and outcome.receipt_id and outcome.approved_actions:
                append_pending(
                    sha,
                    outcome.receipt_id,
                    list(outcome.approved_actions),
                    path=pending_path,
                )
            return 0, json.dumps(hook_json), ""

        return 0, "", ""
    except Exception as exc:  # noqa: BLE001
        return 2, "", f"Flagproof could not verify; nothing was written ({exc})\n"


def main_interlock(
    *,
    environment: str | None = None,
    invariants_path: Path | None = None,
    document: Path | None = None,
) -> int:
    """Read stdin and run fail-closed hook evaluation."""
    raw = sys.stdin.read()
    code, out, err = run_hook_stdin(
        raw,
        environment=environment,
        invariants_path=invariants_path,
        document=document,
    )
    if out:
        sys.stdout.write(out + "\n")
    if err:
        sys.stderr.write(err)
    return code

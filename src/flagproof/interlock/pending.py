"""Session pending-change ledger for composing unapplied MCP writes (.flagproof/pending.jsonl)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from flagproof.actions.model import Action
from flagproof.constants import PENDING_TTL_SECONDS

DEFAULT_PENDING_PATH = Path(".flagproof/pending.jsonl")


class PendingEntry(BaseModel):
    """Single approved-but-unapplied change recorded during an Interlock session."""

    ts: float
    base_config_sha256: str
    receipt_id: str
    actions: list[Action] = Field(default_factory=list)


def load_pending(
    base_config_sha256: str,
    *,
    path: Path = DEFAULT_PENDING_PATH,
    now: float | None = None,
    ttl_seconds: float = PENDING_TTL_SECONDS,
) -> list[Action]:
    """Load non-expired pending actions matching base_config_sha256."""
    if not path.is_file():
        return []
    ts_now = time.time() if now is None else now
    actions: list[Action] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw:
            continue
        try:
            entry = PendingEntry.model_validate_json(raw)
        except Exception:  # noqa: BLE001
            continue
        if entry.base_config_sha256 != base_config_sha256:
            continue
        if (ts_now - entry.ts) > ttl_seconds:
            continue
        actions.extend(entry.actions)
    return actions


def append_pending(
    base_config_sha256: str,
    receipt_id: str,
    actions: list[Action],
    *,
    path: Path = DEFAULT_PENDING_PATH,
    now: float | None = None,
) -> Path:
    """Append approved change actions to the pending ledger (0600)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    entry = PendingEntry(
        ts=time.time() if now is None else now,
        base_config_sha256=base_config_sha256,
        receipt_id=receipt_id,
        actions=list(actions),
    )
    row: dict[str, Any] = entry.model_dump(mode="json")
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, separators=(",", ":")) + "\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path

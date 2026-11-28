"""Persistent atomic watcher state (.flagproof/state.json)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

DEFAULT_STATE_PATH = Path(".flagproof/state.json")


@dataclass
class WatchState:
    """Persistent watcher tracking hashes, failure counters, and open draft PRs."""

    last_good_sha256: str = ""
    last_checked_at: str = ""
    last_alert_sha256: str = ""
    last_alert_ts: float = 0.0
    consecutive_fetch_failures: int = 0
    open_draft_prs: dict[str, str] = field(default_factory=dict)


def load_state(path: Path = DEFAULT_STATE_PATH) -> WatchState:
    """Load WatchState from JSON; corrupt or missing files reset cleanly."""
    if not path.is_file():
        return WatchState()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError):
        return WatchState()
    if not isinstance(raw, dict):
        return WatchState()
    try:
        last_alert_ts = float(raw.get("last_alert_ts") or 0.0)
        consecutive_fetch_failures = int(raw.get("consecutive_fetch_failures") or 0)
    except (TypeError, ValueError, OverflowError):
        return WatchState()
    return WatchState(
        last_good_sha256=str(raw.get("last_good_sha256") or ""),
        last_checked_at=str(raw.get("last_checked_at") or ""),
        last_alert_sha256=str(raw.get("last_alert_sha256") or ""),
        last_alert_ts=last_alert_ts,
        consecutive_fetch_failures=consecutive_fetch_failures,
        open_draft_prs={str(k): str(v) for k, v in (raw.get("open_draft_prs") or {}).items()}
        if isinstance(raw.get("open_draft_prs"), dict)
        else {},
    )


def save_state(path: Path, state: WatchState) -> None:
    """Atomically persist WatchState via temporary file + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(state), indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)

"""Watcher timestamped environment snapshot archive for culprit & bisect (SNAPSHOT_KEEP=50)."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from flagproof.config.loader import load_config
from flagproof.config.model import ConfigModel
from flagproof.constants import SNAPSHOT_KEEP

DEFAULT_WATCH_SNAPSHOTS_DIR = Path(".flagproof/snapshots")


def archive_snapshot(
    raw: dict[str, Any],
    sha256: str,
    *,
    snapshots_dir: Path = DEFAULT_WATCH_SNAPSHOTS_DIR,
    keep: int = SNAPSHOT_KEEP,
    ts_label: str | None = None,
) -> Path:
    """Save timestamped snapshot JSON (0600) and prune older files past SNAPSHOT_KEEP."""
    snapshots_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(snapshots_dir.parent, 0o700)
        os.chmod(snapshots_dir, 0o700)
    except OSError:
        pass
    stamp = ts_label or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    short8 = sha256.removeprefix("sha256:")[:8]
    dest = snapshots_dir / f"{stamp}-{short8}.json"
    dest.write_text(
        json.dumps(raw, sort_keys=True, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    try:
        os.chmod(dest, 0o600)
    except OSError:
        pass

    files = sorted(
        (p for p in snapshots_dir.glob("*.json") if p.is_file()),
        key=lambda p: (p.name, p.stat().st_mtime_ns),
    )
    if len(files) > keep:
        for stale in files[: len(files) - keep]:
            stale.unlink(missing_ok=True)
    return dest


def load_ordered_snapshots(
    snapshots_dir: Path = DEFAULT_WATCH_SNAPSHOTS_DIR,
) -> list[tuple[str, ConfigModel]]:
    """Load chronologically ordered (filename, ConfigModel) snapshots for bisect."""
    if not snapshots_dir.is_dir():
        return []
    files = sorted(
        (p for p in snapshots_dir.glob("*.json") if p.is_file()),
        key=lambda p: (p.name, p.stat().st_mtime_ns),
    )
    out: list[tuple[str, ConfigModel]] = []
    for p in files:
        cfg, _ = load_config(document=p)
        out.append((p.name, cfg))
    return out

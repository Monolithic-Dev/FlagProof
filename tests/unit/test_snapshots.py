"""Unit tests for document snapshot storage and pruning."""

from __future__ import annotations

import os
import stat
from pathlib import Path

from flagproof.config.loader import MAX_SNAPSHOTS, save_snapshot


def test_prunes_to_20(tmp_path: Path) -> None:
    snap_dir = tmp_path / ".flagproof" / "snapshots"
    created: list[Path] = []
    for idx in range(25):
        p = save_snapshot({"n": idx}, f"sha256:{idx:064x}", snapshots_dir=snap_dir)
        # Ensure strictly increasing mtime_ns across fast writes
        ns = 1_700_000_000_000_000_000 + idx * 1_000_000
        os.utime(p, ns=(ns, ns))
        created.append(p)

    remaining = list(snap_dir.glob("*.json"))
    assert len(remaining) == MAX_SNAPSHOTS
    for stale in created[:5]:
        assert not stale.exists()
    for kept in created[5:]:
        assert kept.exists()


def test_file_mode_0600(tmp_path: Path) -> None:
    snap_dir = tmp_path / ".flagproof" / "snapshots"
    snap = save_snapshot({"a": 1}, "sha256:" + "a" * 64, snapshots_dir=snap_dir)
    assert snap.is_file()
    if os.name == "posix":
        assert stat.S_IMODE(snap.stat().st_mode) == 0o600
        assert stat.S_IMODE(snap_dir.stat().st_mode) == 0o700

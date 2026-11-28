"""Rollback execution and durable pre-write snapshot persistence (E-41..E-43)."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from flagproof.audit import append_audit
from flagproof.errors import RolledBackError
from flagproof.flagsmith.writer import FeatureSnapshot, FlagsmithWriter, IdMap

DEFAULT_ROLLBACK_DIR = Path(".flagproof")


@dataclass
class RollbackResult:
    """Outcome of restoring pre-write Flagsmith snapshots."""

    restored_count: int
    snapshots_path: Path
    hash_matched_before: bool | None = None


def save_rollback_snapshots(
    snapshots: list[FeatureSnapshot],
    plan_id: str,
    *,
    base_dir: Path = DEFAULT_ROLLBACK_DIR,
) -> Path:
    """Persist pre-write snapshots to .flagproof/rollback-<plan_id>.json (0600) before write."""
    base_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(base_dir, 0o700)
    except OSError:
        pass
    dest = base_dir / f"rollback-{plan_id}.json"
    data = json.dumps([asdict(s) for s in snapshots], indent=2) + "\n"
    dest.write_text(data, encoding="utf-8")
    try:
        os.chmod(dest, 0o600)
    except OSError:
        pass
    return dest


def rollback(
    writer: FlagsmithWriter,
    ids: IdMap,
    snapshots: list[FeatureSnapshot],
    completed: int,
    *,
    plan_id: str,
    environment: str,
    before_sha: str,
    snapshots_path: Path,
    doc_sha_fetcher: Callable[[], str] | None = None,
    audit_path: Path | None = None,
) -> RollbackResult:
    """Restore snapshotted features in reverse order, raising RolledBackError loudly on failure."""
    to_restore = list(reversed(snapshots[:completed] if completed > 0 else snapshots))
    restored = 0
    for snap in to_restore:
        try:
            writer.restore(snap, ids)
            restored += 1
        except Exception as exc:  # noqa: BLE001
            append_audit(
                actor="apply",
                command="rollback",
                environment=environment,
                config_sha256=before_sha,
                result="rollback_failed",
                finding_ids=[plan_id],
                exit_code=5,
                write=True,
                detail={"snapshots_path": str(snapshots_path), "error": type(exc).__name__},
                audit_path=audit_path,
            )
            raise RolledBackError(
                f"ROLLBACK FAILED. Restore manually from {snapshots_path} ({exc})"
            ) from exc

    hash_matched: bool | None = None
    if doc_sha_fetcher is not None:
        try:
            hash_matched = doc_sha_fetcher() == before_sha
        except Exception:  # noqa: BLE001
            hash_matched = None

    append_audit(
        actor="apply",
        command="rollback",
        environment=environment,
        config_sha256=before_sha,
        result="rolled_back",
        finding_ids=[plan_id],
        exit_code=5,
        write=True,
        detail={"restored": restored, "hash_matched_before": hash_matched},
        audit_path=audit_path,
    )
    return RollbackResult(
        restored_count=restored,
        snapshots_path=snapshots_path,
        hash_matched_before=hash_matched,
    )

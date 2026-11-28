"""Append-only JSONL audit logging with secret redaction checks."""

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from flagproof.errors import UsageError

DEFAULT_AUDIT_PATH = Path(".flagproof/audit.jsonl")
_FORBIDDEN_KEY_PATTERN = re.compile(r"(^ser\.|Api-Key)", re.IGNORECASE)
_MAX_DETAIL_STR_LEN = 200


def _validate_detail(value: Any, path: str = "detail") -> None:
    """Reject secret-like or oversized string values in audit detail payloads (S-08)."""
    if isinstance(value, str):
        if len(value) > _MAX_DETAIL_STR_LEN:
            raise UsageError(
                f"Audit {path} exceeds {_MAX_DETAIL_STR_LEN} characters.",
                path=path,
            )
        if _FORBIDDEN_KEY_PATTERN.search(value):
            raise UsageError(
                f"Audit {path} contains a forbidden key-like pattern.",
                path=path,
            )
    elif isinstance(value, dict):
        for k, v in value.items():
            _validate_detail(str(k), f"{path}.{k}[key]")
            _validate_detail(v, f"{path}.{k}")
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            _validate_detail(item, f"{path}[{idx}]")


def _ensure_gitignore_entry(base_dir: Path) -> None:
    """Add .flagproof/ to .gitignore if .gitignore exists and lacks it."""
    gitignore = base_dir / ".gitignore"
    if not gitignore.is_file():
        return
    content = gitignore.read_text(encoding="utf-8")
    lines = {line.strip() for line in content.splitlines()}
    if ".flagproof/" not in lines and ".flagproof" not in lines:
        sep = "" if (not content or content.endswith("\n")) else "\n"
        gitignore.write_text(f"{content}{sep}.flagproof/\n", encoding="utf-8")


def append_audit(
    actor: str,
    command: str,
    environment: str,
    config_sha256: str,
    result: str,
    finding_ids: list[str],
    exit_code: int,
    *,
    write: bool = False,
    detail: dict[str, Any] | None = None,
    decision: str | None = None,
    receipt_id: str | None = None,
    audit_path: Path | None = None,
) -> Path:
    """Append one JSONL audit entry to .flagproof/audit.jsonl and return the file path."""
    clean_detail = detail if detail is not None else {}
    _validate_detail(clean_detail)

    target = audit_path or DEFAULT_AUDIT_PATH
    parent = target.parent
    parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(parent, 0o700)
    except OSError:
        pass

    if audit_path is None:
        _ensure_gitignore_entry(Path.cwd())

    entry = {
        "ts": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "actor": actor,
        "command": command,
        "environment": environment,
        "config_sha256": config_sha256,
        "result": result,
        "finding_ids": list(finding_ids),
        "exit_code": exit_code,
        "write": write,
        "detail": clean_detail,
    }
    if decision is not None:
        entry["decision"] = decision
    if receipt_id is not None:
        entry["receipt_id"] = receipt_id
    with target.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, separators=(",", ":")) + "\n")
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    return target

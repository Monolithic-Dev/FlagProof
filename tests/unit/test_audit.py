"""Unit tests for append-only JSONL audit logging."""

import json
import os
import stat
from pathlib import Path

import pytest

from flagproof.audit import append_audit
from flagproof.errors import UsageError


def test_append_creates_dir_0700(tmp_path: Path) -> None:
    audit_file = tmp_path / ".flagproof" / "audit.jsonl"
    append_audit(
        actor="cli",
        command="verify",
        environment="demo",
        config_sha256="sha256:abc",
        result="PROVED",
        finding_ids=[],
        exit_code=0,
        audit_path=audit_file,
    )
    assert audit_file.is_file()
    if os.name == "posix":
        mode = stat.S_IMODE(audit_file.parent.stat().st_mode)
        assert mode == 0o700
        assert stat.S_IMODE(audit_file.stat().st_mode) == 0o600


def test_rejects_key_like_values(tmp_path: Path) -> None:
    audit_file = tmp_path / ".flagproof" / "audit.jsonl"
    with pytest.raises(UsageError):
        append_audit(
            actor="cli",
            command="verify",
            environment="demo",
            config_sha256="sha256:abc",
            result="PROVED",
            finding_ids=[],
            exit_code=0,
            detail={"bad": "ser.SECRETKEY123"},
            audit_path=audit_file,
        )
    with pytest.raises(UsageError):
        append_audit(
            actor="cli",
            command="verify",
            environment="demo",
            config_sha256="sha256:abc",
            result="PROVED",
            finding_ids=[],
            exit_code=0,
            detail={"nested": ["Api-Key xyz"]},
            audit_path=audit_file,
        )
    with pytest.raises(UsageError):
        append_audit(
            actor="cli",
            command="verify",
            environment="demo",
            config_sha256="sha256:abc",
            result="PROVED",
            finding_ids=[],
            exit_code=0,
            detail={"long": "x" * 201},
            audit_path=audit_file,
        )


def test_one_json_object_per_line(tmp_path: Path) -> None:
    audit_file = tmp_path / ".flagproof" / "audit.jsonl"
    for i in range(2):
        append_audit(
            actor="cli",
            command="verify",
            environment="demo",
            config_sha256=f"sha256:{i}",
            result="PROVED",
            finding_ids=["F-0001"] if i else [],
            exit_code=i,
            write=(i == 1),
            detail={"step": i},
            audit_path=audit_file,
        )
    lines = audit_file.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    parsed = [json.loads(line) for line in lines]
    assert parsed[0]["write"] is False
    assert parsed[1]["write"] is True
    assert parsed[1]["finding_ids"] == ["F-0001"]

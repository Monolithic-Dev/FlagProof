"""Hash-bound proof receipts (flagproof.receipt/1) for verified changes."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import z3
from pydantic import BaseModel, Field

from flagproof import __version__
from flagproof.checks.exposure import ExposureReport
from flagproof.config.model import Coverage
from flagproof.constants import Tier, Verdict
from flagproof.errors import UsageError

DEFAULT_RECEIPTS_DIR = Path(".flagproof/receipts")


class ReceiptInvariant(BaseModel):
    id: str
    result: str


class ReceiptKeep(BaseModel):
    id: str
    result: str


class ReceiptTool(BaseModel):
    flagproof: str = __version__
    z3: str
    engine: str


class Receipt(BaseModel):
    """Hash-bound verification receipt schema (flagproof.receipt/1)."""

    schema_id: str = Field(default="flagproof.receipt/1", alias="schema")
    environment: str
    base_config_sha256: str
    change_sha256: str
    invariants_sha256: str
    verdict: Verdict
    tier: Tier
    exposure: ExposureReport
    invariants: list[ReceiptInvariant] = Field(default_factory=list)
    keeps: list[ReceiptKeep] = Field(default_factory=list)
    coverage: Coverage
    tool: ReceiptTool
    created_at: str
    receipt_id: str = ""

    model_config = {"populate_by_name": True}


def _canonical_receipt_id(receipt: Receipt) -> str:
    payload = receipt.model_dump(by_alias=True, exclude={"receipt_id", "created_at"})
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_receipt(
    *,
    environment: str,
    base_config_sha256: str,
    change_sha256: str,
    invariants_sha256: str,
    verdict: Verdict,
    tier: Tier,
    exposure: ExposureReport,
    invariants: list[ReceiptInvariant],
    keeps: list[ReceiptKeep],
    coverage: Coverage,
    created_at: str | None = None,
) -> Receipt:
    """Construct a Receipt and bind receipt_id to its canonical SHA-256."""
    try:
        eng_ver = f"flagsmith-flag-engine=={version('flagsmith-flag-engine')}"
    except PackageNotFoundError:
        eng_ver = "flagsmith-flag-engine==unknown"

    draft = Receipt(
        environment=environment,
        base_config_sha256=base_config_sha256,
        change_sha256=change_sha256,
        invariants_sha256=invariants_sha256,
        verdict=verdict,
        tier=tier,
        exposure=exposure,
        invariants=invariants,
        keeps=keeps,
        coverage=coverage,
        tool=ReceiptTool(z3=z3.get_version_string(), engine=eng_ver),
        created_at=created_at or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    return draft.model_copy(update={"receipt_id": _canonical_receipt_id(draft)})


def verify_receipt_id(receipt: Receipt) -> bool:
    """Return True if receipt.receipt_id matches canonical SHA-256 of its fields."""
    return receipt.receipt_id == _canonical_receipt_id(receipt)


def save_receipt(receipt: Receipt, receipts_dir: Path = DEFAULT_RECEIPTS_DIR) -> Path:
    """Persist a receipt JSON file under .flagproof/receipts/<hex>.json (0600)."""
    receipts_dir.mkdir(parents=True, exist_ok=True)
    hex_id = receipt.receipt_id.removeprefix("sha256:")
    dest = receipts_dir / f"{hex_id}.json"
    dest.write_text(
        json.dumps(receipt.model_dump(by_alias=True), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    try:
        os.chmod(dest, 0o600)
    except OSError:
        pass
    return dest


def load_receipt(receipt_id: str, receipts_dir: Path = DEFAULT_RECEIPTS_DIR) -> Receipt:
    """Load a stored receipt by full sha256:... or prefix."""
    clean = receipt_id.strip().removeprefix("sha256:")
    if not receipts_dir.is_dir():
        raise UsageError(f"Receipt directory not found: {receipts_dir}")
    exact = receipts_dir / f"{clean}.json"
    if exact.is_file():
        return Receipt.model_validate_json(exact.read_text(encoding="utf-8"))
    matches = sorted(p for p in receipts_dir.glob(f"{clean}*.json") if p.is_file())
    if len(matches) == 1:
        return Receipt.model_validate_json(matches[0].read_text(encoding="utf-8"))
    if len(matches) > 1:
        raise UsageError(f"Ambiguous receipt prefix {receipt_id!r} ({len(matches)} matches)")
    raise UsageError(f"Receipt not found: {receipt_id}")


def canonical_hash_obj(data: Any) -> str:
    """Compute sha256:<hex> over an arbitrary JSON-serializable structure."""
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()

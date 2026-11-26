"""Load Flagsmith environment documents from file or live API."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from flagproof.config.model import ConfigModel, from_environment_document
from flagproof.constants import HTTP_MAX_RETRIES, HTTP_TIMEOUT_SECONDS
from flagproof.errors import FetchError, UsageError

logger = logging.getLogger(__name__)

DEFAULT_SNAPSHOTS_DIR = Path(".flagproof/snapshots")
MAX_SNAPSHOTS = 20

MSG_MISSING_KEY = (
    'Set FLAGSMITH_SERVER_KEY (a server-side key starting with "ser.") or pass --document FILE.'
)
MSG_CLIENT_KEY = (
    'That looks like a client-side key. The environment document needs a server-side key ("ser.").'
)


def _mask(key: str | None) -> str:
    """Mask a secret key to its first 4 characters for safe logging (S-08)."""
    if not key:
        return "<unset>"
    return f"{key[:4]}…"


def canonical_sha256(doc: dict[str, Any]) -> str:
    """Compute canonical sha256:<hex> over a JSON document independent of key order."""
    canonical = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_document_from_file(path: Path) -> dict[str, Any]:
    """Load and parse a local environment-document JSON file."""
    if not path.is_file():
        raise UsageError(f"Document file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise UsageError(f"Could not parse JSON document {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise UsageError(f"Environment document {path} must be a JSON object")
    return data


def _validate_server_key(server_key: str | None) -> str:
    if not server_key:
        raise UsageError(MSG_MISSING_KEY)
    if not server_key.startswith("ser."):
        raise UsageError(MSG_CLIENT_KEY)
    return server_key


def fetch_document(
    api_url: str,
    server_key: str,
    *,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Fetch the live Flagsmith environment document with bounded retries on transient errors."""
    valid_key = _validate_server_key(server_key)
    url = f"{api_url.rstrip('/')}/api/v1/environment-document/"
    logger.debug("Fetching environment document from %s (key=%s)", url, _mask(valid_key))

    last_exc: Exception | None = None
    with httpx.Client(timeout=HTTP_TIMEOUT_SECONDS, transport=transport) as client:
        for attempt in range(HTTP_MAX_RETRIES + 1):
            try:
                resp = client.get(url, headers={"X-Environment-Key": valid_key})
            except (httpx.ConnectError, httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if attempt < HTTP_MAX_RETRIES:
                    sleep_fn(float(2**attempt))
                    continue
                raise FetchError(
                    "Could not fetch the environment document (network error). "
                    "Check FLAGSMITH_API_URL."
                ) from exc

            if resp.status_code == 200:
                try:
                    data = resp.json()
                except ValueError as exc:
                    raise FetchError("Environment document response was not valid JSON.") from exc
                if not isinstance(data, dict):
                    raise FetchError("Environment document response must be a JSON object.")
                return data

            if 500 <= resp.status_code < 600 and attempt < HTTP_MAX_RETRIES:
                sleep_fn(float(2**attempt))
                continue

            raise FetchError(
                f"Could not fetch the environment document (HTTP {resp.status_code}). "
                "Check the key and FLAGSMITH_API_URL."
            )

    raise FetchError("Could not fetch the environment document.") from last_exc


def load_config(
    *,
    document: Path | None = None,
    environment: str | None = None,
    api_url: str = "https://api.flagsmith.com",
    server_key: str | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[ConfigModel, str]:
    """Load an environment document (from file or live API) into a ConfigModel and hash."""
    if document is not None:
        raw_doc = load_document_from_file(document)
    else:
        valid_key = _validate_server_key(server_key)
        raw_doc = fetch_document(
            api_url,
            valid_key,
            transport=transport,
            sleep_fn=sleep_fn,
        )

    sha = canonical_sha256(raw_doc)
    config = from_environment_document(raw_doc, environment_name=environment)
    return config, sha


def save_snapshot(
    raw: dict[str, Any],
    sha: str,
    *,
    snapshots_dir: Path | None = None,
) -> Path:
    """Save a raw document snapshot with 0600 permissions and prune to the newest 20."""
    target_dir = snapshots_dir or DEFAULT_SNAPSHOTS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(target_dir.parent, 0o700)
        os.chmod(target_dir, 0o700)
    except OSError:
        pass

    clean_name = sha.removeprefix("sha256:")
    snap_path = target_dir / f"{clean_name}.json"
    snap_path.write_text(
        json.dumps(raw, sort_keys=True, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    try:
        os.chmod(snap_path, 0o600)
    except OSError:
        pass

    files = sorted(
        (p for p in target_dir.glob("*.json") if p.is_file()),
        key=lambda p: (p.stat().st_mtime_ns, p.name),
        reverse=True,
    )
    for stale in files[MAX_SNAPSHOTS:]:
        stale.unlink(missing_ok=True)

    return snap_path

"""Unit tests for config loader and Flagsmith environment-document adapter."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from flagproof.config.loader import (
    MSG_CLIENT_KEY,
    MSG_MISSING_KEY,
    canonical_sha256,
    load_config,
)
from flagproof.config.model import Rule
from flagproof.errors import FetchError, UsageError

DEMO_DOC = Path(__file__).resolve().parents[2] / "demo" / "environment-document.json"


def _count_conditions(rules: list[Rule]) -> int:
    return sum(len(r.conditions) + _count_conditions(r.rules) for r in rules)


def test_demo_snapshot_shape() -> None:
    cfg, sha = load_config(document=DEMO_DOC)
    assert sha.startswith("sha256:")
    assert cfg.config_sha256 == sha
    assert len(cfg.features) == 5
    assert len(cfg.segments) == 9
    assert sum(_count_conditions(s.rules) for s in cfg.segments.values()) == 14

    assert len(cfg.features["new_pricing"].overrides) == 1
    assert len(cfg.features["legacy_tax_rules"].overrides) == 1
    assert len(cfg.features["bulk_discount"].overrides) == 3
    assert len(cfg.features["recs_v2"].overrides) == 4
    assert len(cfg.features["checkout_cta"].overrides) == 1


def test_hash_stable_under_key_reorder() -> None:
    doc_a = {"b": 2, "a": {"y": True, "x": [1, 2]}}
    doc_b = {"a": {"x": [1, 2], "y": True}, "b": 2}
    assert canonical_sha256(doc_a) == canonical_sha256(doc_b)


def test_hash_changes_when_value_changes() -> None:
    doc_a = {"a": 1, "b": "pro"}
    doc_b = {"a": 1, "b": "free"}
    assert canonical_sha256(doc_a) != canonical_sha256(doc_b)


def test_missing_key_without_document_exits_3_message() -> None:
    with pytest.raises(UsageError) as exc_info:
        load_config(document=None, server_key=None)
    assert exc_info.value.exit_code == 3
    assert str(exc_info.value) == MSG_MISSING_KEY


def test_client_key_rejected() -> None:
    with pytest.raises(UsageError) as exc_info:
        load_config(document=None, server_key="clientkey123456")
    assert exc_info.value.exit_code == 3
    assert str(exc_info.value) == MSG_CLIENT_KEY


@respx.mock
def test_http_401_not_retried() -> None:
    route = respx.get("https://api.flagsmith.com/api/v1/environment-document/").mock(
        return_value=httpx.Response(401, json={"detail": "Unauthorized"})
    )
    with pytest.raises(FetchError, match="HTTP 401") as exc_info:
        load_config(server_key="ser.CANARY0000", sleep_fn=lambda _: None)
    assert exc_info.value.exit_code == 4
    assert route.call_count == 1


@respx.mock
def test_http_503_retried_three_times_then_fetch_error() -> None:
    route = respx.get("https://api.flagsmith.com/api/v1/environment-document/").mock(
        return_value=httpx.Response(503, text="Service Unavailable")
    )
    sleeps: list[float] = []
    with pytest.raises(FetchError, match="HTTP 503") as exc_info:
        load_config(server_key="ser.CANARY0000", sleep_fn=sleeps.append)
    assert exc_info.value.exit_code == 4
    assert route.call_count == 4  # initial attempt + 3 retries
    assert sleeps == [1.0, 2.0, 4.0]


@respx.mock
def test_key_never_in_exception_text() -> None:
    canary = "ser.CANARY0000"
    respx.get("https://api.flagsmith.com/api/v1/environment-document/").mock(
        return_value=httpx.Response(403)
    )
    with pytest.raises(FetchError) as exc_info:
        load_config(server_key=canary, sleep_fn=lambda _: None)
    assert canary not in str(exc_info.value)


def test_identity_overrides_are_hashed(tmp_path: Path) -> None:
    doc: dict[str, Any] = json.loads(DEMO_DOC.read_text(encoding="utf-8"))
    raw_identifier = "alice.sensitive@example.com"
    doc["identity_overrides"] = [
        {
            "identifier": raw_identifier,
            "identity_features": [
                {
                    "feature": {"id": 2, "name": "legacy_tax_rules", "type": "STANDARD"},
                    "enabled": False,
                    "feature_state_value": None,
                    "multivariate_feature_state_values": [],
                }
            ],
        }
    ]
    doc_path = tmp_path / "doc.json"
    doc_path.write_text(json.dumps(doc), encoding="utf-8")

    cfg, _ = load_config(document=doc_path)
    assert len(cfg.features["legacy_tax_rules"].identity_overrides) == 1
    dumped = cfg.model_dump_json()
    assert raw_identifier not in dumped
    assert (
        cfg.features["legacy_tax_rules"].identity_overrides[0].identifier_hash.startswith("sha256:")
    )


def test_allocations_over_100_raises(tmp_path: Path) -> None:
    doc = json.loads(DEMO_DOC.read_text(encoding="utf-8"))
    for fs in doc["feature_states"]:
        if fs["feature"]["name"] == "new_pricing":
            fs["multivariate_feature_state_values"][0]["percentage_allocation"] = 120.0
    bad_path = tmp_path / "bad_alloc.json"
    bad_path.write_text(json.dumps(doc), encoding="utf-8")

    with pytest.raises(FetchError) as exc_info:
        load_config(document=bad_path)
    assert exc_info.value.exit_code == 4


def test_missing_segments_key_raises_fetch_error(tmp_path: Path) -> None:
    doc = copy.deepcopy(json.loads(DEMO_DOC.read_text(encoding="utf-8")))
    del doc["project"]["segments"]
    bad_path = tmp_path / "missing_seg.json"
    bad_path.write_text(json.dumps(doc), encoding="utf-8")

    with pytest.raises(FetchError, match="project.segments") as exc_info:
        load_config(document=bad_path)
    assert exc_info.value.exit_code == 4


def test_empty_document_valid(tmp_path: Path) -> None:
    empty_doc = {
        "name": "empty-env",
        "api_key": "fp-demo-env",
        "project": {"id": 1, "name": "Empty", "segments": []},
        "feature_states": [],
        "identity_overrides": [],
    }
    p = tmp_path / "empty.json"
    p.write_text(json.dumps(empty_doc), encoding="utf-8")
    cfg, _ = load_config(document=p)
    assert cfg.environment == "empty-env"
    assert cfg.features == {}
    assert cfg.segments == {}

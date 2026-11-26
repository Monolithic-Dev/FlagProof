"""Unit tests for frozen demo files (roster, sample check, after-edit snapshot)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from demo.make_roster import _is_forbidden_i001, generate_roster
from flagproof.config.loader import load_config

DEMO_DIR = Path(__file__).resolve().parents[2] / "demo"


def test_roster_has_no_forbidden_user() -> None:
    roster = json.loads((DEMO_DIR / "roster.json").read_text(encoding="utf-8"))
    assert len(roster) == 2000
    assert not any(_is_forbidden_i001(user) for user in roster)


def test_roster_deterministic_generation() -> None:
    disk_text = (DEMO_DIR / "roster.json").read_text(encoding="utf-8").replace("\r\n", "\n")
    disk_sha = hashlib.sha256(disk_text.encode("utf-8")).hexdigest()
    regen_bytes = (json.dumps(generate_roster(), indent=2) + "\n").encode("utf-8")
    assert hashlib.sha256(regen_bytes).hexdigest() == disk_sha


def test_after_edit_differs_only_in_bulk_discount_priority() -> None:
    base_cfg, _ = load_config(document=DEMO_DIR / "environment-document.json")
    after_cfg, _ = load_config(document=DEMO_DIR / "environment-document.after-dashboard-edit.json")

    assert base_cfg.features.keys() == after_cfg.features.keys()
    for fname in base_cfg.features:
        if fname != "bulk_discount":
            assert base_cfg.features[fname] == after_cfg.features[fname]

    base_order = [
        base_cfg.segments[o.segment_id].name for o in base_cfg.features["bulk_discount"].overrides
    ]
    after_order = [
        after_cfg.segments[o.segment_id].name for o in after_cfg.features["bulk_discount"].overrides
    ]
    assert base_order == ["high_value", "eu_users", "new_signups"]
    assert after_order == ["high_value", "new_signups", "eu_users"]

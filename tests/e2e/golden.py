"""Golden file assertion helper with UPDATE_GOLDEN=1 regeneration support."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

GOLDEN_DIR = Path(__file__).resolve().parent / "golden"


def normalise_volatile_text(text: str) -> str:
    """Normalise timestamps and version strings for deterministic golden comparisons."""
    out = re.sub(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", "<TS>", text)
    out = re.sub(r"Generated:\s*\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", "Generated: <TS>", out)
    return out.replace("\r\n", "\n").rstrip() + "\n"


def normalise_findings_json(raw_json: str) -> str:
    """Normalise timestamps and tool version fields inside FindingsDoc / DiffResult JSON."""
    data: Any = json.loads(raw_json)
    if "generated_at" in data:
        data["generated_at"] = "<TS>"
    if "tool" in data and isinstance(data["tool"], dict):
        data["tool"]["version"] = "<VER>"
        data["tool"]["engine_version"] = "<ENGINE>"
        data["tool"]["z3_version"] = "<Z3>"
    for f in data.get("findings", []):
        if isinstance(f, dict) and "created_at" in f:
            f["created_at"] = "<TS>"
    for k in ("new_violations", "pre_existing_violations", "unknowns"):
        for f in data.get(k, []):
            if isinstance(f, dict) and "created_at" in f:
                f["created_at"] = "<TS>"
    return json.dumps(data, indent=2) + "\n"


def assert_golden(name: str, actual: str, *, normalise_ts: bool = True) -> None:
    """Compare actual output against tests/e2e/golden/<name>, updating when UPDATE_GOLDEN=1."""
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    target = GOLDEN_DIR / name
    norm_actual = (
        normalise_volatile_text(actual)
        if normalise_ts
        else actual.replace("\r\n", "\n").rstrip() + "\n"
    )
    if os.getenv("UPDATE_GOLDEN") == "1" or not target.is_file():
        target.write_text(norm_actual, encoding="utf-8")
        return
    expected = target.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert norm_actual == expected, f"Golden mismatch for {name}"

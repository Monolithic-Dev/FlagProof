"""SARIF 2.1.0 writer mapping Flagproof findings to flagproof.yaml lines for Code Scanning."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from flagproof import __version__
from flagproof.checks.verify import FindingsDoc
from flagproof.constants import Verdict


def _invariant_line_lookup(invariants_path: Path) -> dict[str, int]:
    """Locate 1-based line numbers for each invariant id in flagproof.yaml."""
    lines_map: dict[str, int] = {}
    if not invariants_path.is_file():
        return lines_map
    for idx, line in enumerate(invariants_path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("- id:") or stripped.startswith("id:"):
            val = stripped.split(":", 1)[1].strip().strip("\"'")
            lines_map[val] = idx
    return lines_map


def build_sarif(
    doc: FindingsDoc,
    *,
    invariants_path: Path = Path("flagproof.yaml"),
    receipt_id: str | None = None,
) -> dict[str, Any]:
    """Build a valid SARIF 2.1.0 document for GitHub Code Scanning."""
    line_map = _invariant_line_lookup(invariants_path)
    rules: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    seen_rules: set[str] = set()

    for f in doc.findings:
        inv_id = f.invariant_id or f.id
        if inv_id not in seen_rules:
            seen_rules.add(inv_id)
            rules.append(
                {
                    "id": inv_id,
                    "name": inv_id,
                    "shortDescription": {"text": f.description or f"Flagproof invariant {inv_id}"},
                }
            )
        if f.verdict == Verdict.PROVED:
            continue

        level = "error" if f.verdict == Verdict.VIOLATED else "warning"
        w_str = (
            " ".join(f"{k}={v}" for k, v in f.witness.traits.items())
            if f.witness
            else (f.reason or "unproved")
        )
        msg = f"{inv_id} {f.verdict.value}: {f.description} ({w_str})".strip()
        fp_src = f"{doc.config_sha256}:{inv_id}:{f.verdict.value}:{w_str}"
        fp = hashlib.sha256(fp_src.encode("utf-8")).hexdigest()

        results.append(
            {
                "ruleId": inv_id,
                "level": level,
                "message": {"text": msg},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": invariants_path.as_posix()},
                            "region": {"startLine": line_map.get(inv_id, 1)},
                        }
                    }
                ],
                "partialFingerprints": {"flagproof/v1": fp},
                "properties": {
                    "receipt_id": receipt_id,
                    "witness": f.witness.model_dump(mode="json") if f.witness else None,
                    "coverage": doc.coverage.model_dump(mode="json"),
                },
            }
        )

    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "Flagproof",
                        "version": __version__,
                        "rules": rules,
                    }
                },
                "results": results,
            }
        ],
    }


def write_sarif(
    doc: FindingsDoc,
    dest: Path,
    *,
    invariants_path: Path = Path("flagproof.yaml"),
    receipt_id: str | None = None,
) -> Path:
    """Write SARIF 2.1.0 file cleanly."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    sarif = build_sarif(doc, invariants_path=invariants_path, receipt_id=receipt_id)
    dest.write_text(json.dumps(sarif, indent=2) + "\n", encoding="utf-8")
    return dest

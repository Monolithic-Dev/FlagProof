"""Proof bundle writer and offline tamper + cvc5 verifier (U10 / FR-36)."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import z3
from pydantic import BaseModel, Field

from flagproof import __version__
from flagproof.bundle.badge import write_badge_svg
from flagproof.bundle.recheck import cvc5_available, recheck_smt2
from flagproof.bundle.sarif import write_sarif
from flagproof.checks.verify import FindingsDoc, verify
from flagproof.config.model import ConfigModel, Coverage
from flagproof.constants import RECHECK_TIMEOUT_MS, SOLVER_TIMEOUT_MS, Verdict
from flagproof.errors import UsageError, VerificationError
from flagproof.invariants.compile import compile_invariant_violation
from flagproof.invariants.schema import InvariantFile
from flagproof.solver.domains import Domains
from flagproof.solver.encode import encode_config
from flagproof.solver.export import query_to_smt2


class RecheckEntry(BaseModel):
    invariant_id: str
    z3_verdict: Verdict
    cvc5_result: str
    agreed: bool
    smt2_path: str
    smt2_sha256: str


class AttestationDoc(BaseModel):
    """Hash-bound (unsigned) attestation summarizing the proof bundle."""

    schema_id: str = Field(default="flagproof.bundle/1", alias="schema")
    signed: bool = False
    environment: str
    config_sha256: str
    generated_at: str
    tools: dict[str, str]
    coverage: Coverage
    queries: dict[str, str] = Field(default_factory=dict)  # filename -> sha256
    recheck_status: str
    verdicts: dict[str, str] = Field(default_factory=dict)

    model_config = {"populate_by_name": True}


def _sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def write_bundle(
    config: ConfigModel,
    inv_file: InvariantFile,
    *,
    out_dir: Path = Path("out/bundle"),
    invariants_path: Path = Path("flagproof.yaml"),
    timeout_ms: int = SOLVER_TIMEOUT_MS,
    recheck_timeout_ms: int = RECHECK_TIMEOUT_MS,
) -> tuple[AttestationDoc, FindingsDoc, list[RecheckEntry]]:
    """Generate a full proof bundle with SMT2 queries, cvc5 recheck, SARIF, and badge."""
    out_dir.mkdir(parents=True, exist_ok=True)
    queries_dir = out_dir / "queries"
    queries_dir.mkdir(parents=True, exist_ok=True)

    doc = verify(config, inv_file, timeout_ms=timeout_ms)
    domains = Domains.from_config(config, declared=inv_file.traits)
    enc = encode_config(config, domains=domains)
    buckets = domains.bucket_constraints()
    by_id = {inv.id: inv for inv in inv_file.invariants}

    recheck_rows: list[RecheckEntry] = []
    query_hashes: dict[str, str] = {}
    mismatch_found = False
    has_cvc5 = cvc5_available()

    for f in doc.findings:
        inv_id = f.invariant_id or f.id
        inv = by_id.get(inv_id)
        if inv is None:
            continue
        viol = compile_invariant_violation(enc, inv)
        smt2_text = query_to_smt2([*buckets, viol], timeout_ms=timeout_ms)
        smt2_file = queries_dir / f"{inv_id}.smt2"
        smt2_file.write_text(smt2_text, encoding="utf-8")
        smt2_sha = _sha256_bytes(smt2_file.read_bytes())
        query_hashes[f"queries/{inv_id}.smt2"] = smt2_sha

        if f.verdict == Verdict.UNKNOWN:
            cvc5_res = "skipped"
            agreed = True
        elif not has_cvc5:
            cvc5_res = "not_run"
            agreed = True
        else:
            cvc5_res = recheck_smt2(smt2_text, timeout_ms=recheck_timeout_ms)
            expected = "unsat" if f.verdict == Verdict.PROVED else "sat"
            agreed = cvc5_res == expected
            if not agreed and cvc5_res in ("sat", "unsat"):
                mismatch_found = True

        recheck_rows.append(
            RecheckEntry(
                invariant_id=inv_id,
                z3_verdict=f.verdict,
                cvc5_result=cvc5_res,
                agreed=agreed,
                smt2_path=f"queries/{inv_id}.smt2",
                smt2_sha256=smt2_sha,
            )
        )

    try:
        eng_ver = version("flagsmith-flag-engine")
    except PackageNotFoundError:
        eng_ver = "unknown"
    try:
        cvc5_ver = version("cvc5") if has_cvc5 else "not-installed"
    except PackageNotFoundError:
        cvc5_ver = "unknown"

    recheck_status = (
        "mismatch"
        if mismatch_found
        else (f"{len(recheck_rows)}/{len(recheck_rows)} agreed" if has_cvc5 else "recheck: not run")
    )

    attestation = AttestationDoc(
        environment=doc.environment,
        config_sha256=doc.config_sha256,
        generated_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        tools={
            "flagproof": __version__,
            "z3": z3.get_version_string(),
            "cvc5": cvc5_ver,
            "flagsmith_flag_engine": eng_ver,
        },
        coverage=doc.coverage,
        queries=query_hashes,
        recheck_status=recheck_status,
        verdicts={(f.invariant_id or f.id): f.verdict.value for f in doc.findings},
    )

    (out_dir / "recheck.json").write_text(
        json.dumps([r.model_dump(mode="json") for r in recheck_rows], indent=2) + "\n",
        encoding="utf-8",
    )
    (out_dir / "attestation.json").write_text(
        json.dumps(attestation.model_dump(mode="json", by_alias=True), indent=2) + "\n",
        encoding="utf-8",
    )
    write_sarif(doc, out_dir / "flagproof.sarif", invariants_path=invariants_path)
    write_badge_svg(doc, out_dir / "badge.svg")
    return attestation, doc, recheck_rows


def verify_bundle(bundle_dir: Path, *, timeout_ms: int = RECHECK_TIMEOUT_MS) -> dict[str, Any]:
    """Verify query file hashes in attestation.json and re-run cvc5 recheck when installed."""
    att_path = bundle_dir / "attestation.json"
    if not att_path.is_file():
        raise UsageError(f"Bundle missing attestation.json: {bundle_dir}", path="bundle")

    att = AttestationDoc.model_validate_json(att_path.read_text(encoding="utf-8"))
    has_cvc5 = cvc5_available()
    checked = 0
    for rel_path, expected_sha in sorted(att.queries.items()):
        q_file = bundle_dir / rel_path
        if not q_file.is_file():
            raise VerificationError(f"Bundle query file missing: {rel_path}")
        actual_sha = _sha256_bytes(q_file.read_bytes())
        if actual_sha != expected_sha:
            raise VerificationError(
                f"Bundle hash mismatch for {rel_path}: expected {expected_sha}, got {actual_sha}"
            )
        inv_id = q_file.stem
        expected_v = att.verdicts.get(inv_id)
        if has_cvc5 and expected_v in ("PROVED", "VIOLATED"):
            res = recheck_smt2(q_file.read_text(encoding="utf-8"), timeout_ms=timeout_ms)
            want = "unsat" if expected_v == "PROVED" else "sat"
            if res != want:
                raise VerificationError(
                    f"Second-solver recheck_mismatch on {inv_id}: Z3={expected_v}, cvc5={res}"
                )
        checked += 1

    return {
        "bundle_dir": str(bundle_dir),
        "queries_verified": checked,
        "cvc5_checked": has_cvc5,
        "recheck_status": att.recheck_status,
    }

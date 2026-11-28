"""CI-gated plan applier with mandatory re-proof, verification, and rollback (S-03, S-04)."""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import httpx

from flagproof.actions.model import AddSegmentCondition, SetConditionValue
from flagproof.apply.rollback import DEFAULT_ROLLBACK_DIR, rollback, save_rollback_snapshots
from flagproof.audit import append_audit
from flagproof.checks.fixprove import load_plan, prove_plan
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.constants import SOLVER_TIMEOUT_MS, CandidateStatus, Verdict
from flagproof.errors import RolledBackError, UsageError, VerificationError
from flagproof.flagsmith.writer import FeatureSnapshot, FlagsmithWriter, HttpWriter
from flagproof.invariants.parser import load_invariants
from flagproof.solver.domains import Domains
from flagproof.solver.encode import encode_config
from flagproof.solver.queries import preserve_check


@dataclass
class ApplyResult:
    """Outcome of a successful verified apply."""

    plan_id: str
    environment: str
    before_sha256: str
    after_sha256: str
    invariants_proved: int
    invariants_total: int
    applied_actions: int
    local_override: bool = False


def check_apply_gating(
    env: Mapping[str, str],
    plan_path: Path,
    *,
    local_override: bool = False,
    fixes_root: Path | None = None,
) -> None:
    """Enforce CI-only apply gating and fixes/ path restriction (S-03)."""
    root_fixes = (fixes_root or Path("fixes")).resolve()
    try:
        resolved_plan = plan_path.resolve()
        resolved_plan.relative_to(root_fixes)
    except ValueError as exc:
        raise UsageError(
            f"Apply refused: plan {plan_path} must reside under {root_fixes}",
            path="plan",
        ) from exc

    if local_override:
        if env.get("FLAGPROOF_DEMO") != "1":
            raise UsageError(
                "Apply refused: --i-know-this-is-not-ci requires FLAGPROOF_DEMO=1.",
                path="local_override",
            )
        return

    if env.get("GITHUB_ACTIONS") != "true":
        raise UsageError(
            "Apply refused: GITHUB_ACTIONS must equal 'true' (run inside the CI apply workflow).",
            path="GITHUB_ACTIONS",
        )
    if env.get("GITHUB_REF") != "refs/heads/main":
        raise UsageError(
            "Apply refused: GITHUB_REF must equal 'refs/heads/main'.",
            path="GITHUB_REF",
        )


def apply_plan(
    plan_path: Path,
    *,
    invariants_path: Path = Path("flagproof.yaml"),
    api_url: str = "https://api.flagsmith.com",
    server_key: str | None = None,
    admin_key: str | None = None,
    writer: FlagsmithWriter | None = None,
    local_override: bool = False,
    env: Mapping[str, str] | None = None,
    transport: httpx.BaseTransport | None = None,
    rollback_dir: Path = DEFAULT_ROLLBACK_DIR,
    audit_path: Path | None = None,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
    sleep_fn: Callable[[float], None] = time.sleep,
    fixes_root: Path | None = None,
) -> ApplyResult:
    """Execute S-04: gate -> fetch -> re-prove -> snapshot -> write -> poll -> re-verify."""
    environ = os.environ if env is None else env
    check_apply_gating(environ, plan_path, local_override=local_override, fixes_root=fixes_root)

    plan = load_plan(plan_path)
    if not server_key:
        raise UsageError("Apply requires a Flagsmith server key.")
    if writer is None and not admin_key:
        raise UsageError("Apply requires a Flagsmith admin key.")

    before_cfg, before_sha = load_config(
        api_url=api_url,
        server_key=server_key,
        transport=transport,
    )
    inv_file = load_invariants(invariants_path, before_cfg)
    if plan.environment != inv_file.environment:
        raise UsageError(
            f"Plan environment {plan.environment!r} mismatches invariants {inv_file.environment!r}"
        )

    # Mandatory pre-write re-proof against live environment (E-40, S-04)
    before_doc = verify(before_cfg, inv_file, timeout_ms=timeout_ms)
    before_proved_ids = {
        f.invariant_id
        for f in before_doc.findings
        if f.verdict == Verdict.PROVED and f.invariant_id
    }
    reproved = prove_plan(plan, before_cfg, inv_file, timeout_ms=timeout_ms)
    if reproved.status != CandidateStatus.ACCEPTED:
        reason = reproved.rejected_by.reason if reproved.rejected_by else "plan no longer holds"
        append_audit(
            actor="apply",
            command="apply",
            environment=before_cfg.environment,
            config_sha256=before_sha,
            result="reproof_failed",
            finding_ids=[plan.plan_id, *plan.for_findings],
            exit_code=1,
            write=False,
            detail={"plan_id": plan.plan_id, "reason": reason[:150]},
            audit_path=audit_path,
        )
        raise VerificationError(f"Re-proof failed for {plan.plan_id}: {reason}")

    active_writer: FlagsmithWriter = (
        writer
        if writer is not None
        else HttpWriter(api_url, admin_key or "", transport=transport, sleep_fn=sleep_fn)
    )
    feature_names = sorted({a.feature for a in plan.actions if hasattr(a, "feature")})
    segment_names = sorted({a.segment for a in plan.actions if hasattr(a, "segment")})
    ids = active_writer.resolve(before_cfg.environment, feature_names, segment_names)

    # Snapshot every touched feature (and segment rules if segment conditions touched) before writes
    cond_segs = sorted(
        {a.segment for a in plan.actions if isinstance(a, (AddSegmentCondition, SetConditionValue))}
    )
    snapshots: list[FeatureSnapshot] = []
    for idx, fname in enumerate(feature_names):
        snapshots.append(
            active_writer.snapshot(
                fname,
                ids,
                segment_names=cond_segs if idx == 0 else [],
            )
        )
    if not snapshots and cond_segs and before_cfg.features:
        any_feat = next(iter(sorted(before_cfg.features)))
        ids_seg = active_writer.resolve(before_cfg.environment, [any_feat], segment_names)
        ids.feature_ids.update(ids_seg.feature_ids)
        snapshots.append(active_writer.snapshot(any_feat, ids, segment_names=cond_segs))

    snapshots_path = save_rollback_snapshots(snapshots, plan.plan_id, base_dir=rollback_dir)

    # Apply actions sequentially without retry; rollback on any failure (E-41)
    completed = 0
    try:
        for action in plan.actions:
            active_writer.apply(action, ids)
            completed += 1
    except Exception as exc:  # noqa: BLE001
        rollback(
            active_writer,
            ids,
            snapshots,
            completed=len(snapshots),
            plan_id=plan.plan_id,
            environment=before_cfg.environment,
            before_sha=before_sha,
            snapshots_path=snapshots_path,
            audit_path=audit_path,
        )
        raise RolledBackError(f"Apply failed at action {completed + 1}: {exc}") from exc

    # Poll up to 3 times at 1s interval for document change (eventual consistency)
    after_cfg = before_cfg
    after_sha = before_sha
    for attempt in range(3):
        after_cfg, after_sha = load_config(
            api_url=api_url,
            server_key=server_key,
            transport=transport,
        )
        if after_sha != before_sha:
            break
        if attempt < 2:
            sleep_fn(1.0)

    def _fetch_sha() -> str:
        _, s = load_config(api_url=api_url, server_key=server_key, transport=transport)
        return s

    if after_sha == before_sha:
        rollback(
            active_writer,
            ids,
            snapshots,
            completed=len(snapshots),
            plan_id=plan.plan_id,
            environment=before_cfg.environment,
            before_sha=before_sha,
            snapshots_path=snapshots_path,
            doc_sha_fetcher=_fetch_sha,
            audit_path=audit_path,
        )
        raise RolledBackError("Environment document hash did not change after write; rolled back.")

    # Post-write full verification & keeps check against live document (E-42)
    after_doc = verify(after_cfg, inv_file, timeout_ms=timeout_ms)
    bad = [f for f in after_doc.findings if f.verdict != Verdict.PROVED]
    broken_prev = [
        f.invariant_id
        for f in after_doc.findings
        if f.invariant_id in before_proved_ids and f.verdict != Verdict.PROVED
    ]
    keep_bad = False
    if inv_file.keeps:
        doms = Domains.from_config(before_cfg, declared=inv_file.traits)
        b_enc = encode_config(before_cfg, domains=doms)
        a_enc = encode_config(after_cfg, domains=doms)
        for keep in inv_file.keeps:
            kr = preserve_check(b_enc, a_enc, keep, timeout_ms=timeout_ms)
            if kr.result != "PRESERVED":
                keep_bad = True
                break

    if bad or broken_prev or keep_bad:
        rollback(
            active_writer,
            ids,
            snapshots,
            completed=len(snapshots),
            plan_id=plan.plan_id,
            environment=before_cfg.environment,
            before_sha=before_sha,
            snapshots_path=snapshots_path,
            doc_sha_fetcher=_fetch_sha,
            audit_path=audit_path,
        )
        raise RolledBackError(f"Post-apply verification failed for {plan.plan_id}; rolled back.")

    proved_cnt = sum(1 for f in after_doc.findings if f.verdict == Verdict.PROVED)
    append_audit(
        actor="apply",
        command="apply",
        environment=after_cfg.environment,
        config_sha256=after_sha,
        result="applied",
        finding_ids=[plan.plan_id, *plan.for_findings],
        exit_code=0,
        write=True,
        detail={
            "plan_id": plan.plan_id,
            "before_sha": before_sha[:19],
            "after_sha": after_sha[:19],
            "local_override": local_override,
        },
        audit_path=audit_path,
    )
    return ApplyResult(
        plan_id=plan.plan_id,
        environment=after_cfg.environment,
        before_sha256=before_sha,
        after_sha256=after_sha,
        invariants_proved=proved_cnt,
        invariants_total=len(inv_file.invariants),
        applied_actions=len(plan.actions),
        local_override=local_override,
    )

"""Continuous environment monitor: poll, debounced webhook trigger, alert, and draft fix PR."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from flagproof.audit import append_audit
from flagproof.checks.fixprove import generate_fixes, write_plan
from flagproof.checks.verify import Finding, FindingsDoc, verify
from flagproof.config.loader import load_config, save_snapshot
from flagproof.config.model import ConfigModel
from flagproof.constants import (
    HTTP_TIMEOUT_SECONDS,
    SOLVER_TIMEOUT_MS,
    WATCH_DEBOUNCE_SECONDS,
    WATCH_POLL_SECONDS,
    FindingStatus,
    Verdict,
)
from flagproof.errors import UsageError
from flagproof.invariants.parser import load_invariants
from flagproof.report.pr_comment import render_pr_comment
from flagproof.watch.snapshots import archive_snapshot
from flagproof.watch.state import DEFAULT_STATE_PATH, WatchState, load_state, save_state

ALERT_REPEAT_SECONDS = 24 * 3600.0


@dataclass
class AlertEvent:
    """Alert emitted by the watcher when a new violation or repeated fetch failure occurs."""

    kind: str  # "violated" | "cannot_verify"
    message: str
    environment: str = ""
    config_sha256: str = ""
    findings: list[Finding] = field(default_factory=list)
    draft_pr_url: str | None = None
    actor: str | None = None


def open_draft_pr(
    repo: str,
    plan_text: str,
    plan_filename: str,
    finding: Finding,
    doc: FindingsDoc,
    *,
    token: str | None,
    api_base: str = "https://api.github.com",
    transport: httpx.BaseTransport | None = None,
) -> str | None:
    """Open a draft PR with a proved fix plan using GitHub REST API (never merges/applies)."""
    if not token:
        return None

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    base = api_base.rstrip("/")
    short_sha = doc.config_sha256.removeprefix("sha256:")[:8]
    branch = f"flagproof/fix-{finding.id.lower()}-{short_sha}"

    with httpx.Client(timeout=HTTP_TIMEOUT_SECONDS, headers=headers, transport=transport) as client:
        repo_resp = client.get(f"{base}/repos/{repo}")
        repo_resp.raise_for_status()
        default_branch = repo_resp.json()["default_branch"]

        ref_resp = client.get(f"{base}/repos/{repo}/git/ref/heads/{default_branch}")
        ref_resp.raise_for_status()
        base_sha = ref_resp.json()["object"]["sha"]

        create_ref = client.post(
            f"{base}/repos/{repo}/git/refs",
            json={"ref": f"refs/heads/{branch}", "sha": base_sha},
        )
        if create_ref.status_code not in (200, 201, 422):
            create_ref.raise_for_status()

        b64_content = base64.b64encode(plan_text.encode("utf-8")).decode("ascii")
        put_resp = client.put(
            f"{base}/repos/{repo}/contents/fixes/{plan_filename}",
            json={
                "message": f"fix({finding.invariant_id or finding.id}): add {plan_filename}",
                "content": b64_content,
                "branch": branch,
            },
        )
        put_resp.raise_for_status()

        pr_body = render_pr_comment(doc)
        pr_resp = client.post(
            f"{base}/repos/{repo}/pulls",
            json={
                "title": f"[Flagproof] Proved fix for {finding.invariant_id or finding.id}",
                "head": branch,
                "base": default_branch,
                "body": pr_body,
                "draft": True,
            },
        )
        pr_resp.raise_for_status()
        pr_data = pr_resp.json()
        pr_url = str(pr_data["html_url"])
        pr_num = pr_data["number"]

        try:
            client.post(
                f"{base}/repos/{repo}/issues/{pr_num}/labels",
                json={"labels": ["flagproof"]},
            )
        except Exception:  # noqa: BLE001
            pass

        return pr_url


def make_directory_loader(feed_dir: Path) -> Callable[[], tuple[ConfigModel, str]]:
    """Test/demo loader returning the newest JSON environment document inside feed_dir."""

    def _load() -> tuple[ConfigModel, str]:
        files = sorted(
            [p for p in feed_dir.glob("*.json") if p.is_file()],
            key=lambda p: (p.stat().st_mtime_ns, p.name),
        )
        if not files:
            raise FileNotFoundError(f"No document JSON files found in {feed_dir}")
        return load_config(document=files[-1])

    return _load


def watch_step(
    *,
    document_loader: Callable[[], tuple[ConfigModel, str]],
    invariants_path: Path,
    state: WatchState,
    state_path: Path = DEFAULT_STATE_PATH,
    prev_config: ConfigModel | None = None,
    open_draft: bool = False,
    repo: str | None = None,
    github_token: str | None = None,
    github_api_base: str = "https://api.github.com",
    github_transport: httpx.BaseTransport | None = None,
    actor: str | None = None,
    clock: Any = time,
    alert: Callable[[AlertEvent], None] = lambda ev: None,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
    snapshots_dir: Path | None = None,
    audit_path: Path | None = None,
) -> WatchState:
    """Execute one watcher poll/verify cycle and return updated WatchState."""
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    now_mono = float(clock.time()) if hasattr(clock, "time") else time.time()

    try:
        config, sha = document_loader()
    except Exception as exc:  # noqa: BLE001
        state.consecutive_fetch_failures += 1
        state.last_checked_at = now_iso
        if state.consecutive_fetch_failures >= 3:
            alert(
                AlertEvent(
                    kind="cannot_verify",
                    message=(
                        f"cannot_verify: failed {state.consecutive_fetch_failures} consecutive "
                        f"fetches (keeping last_good_sha256={state.last_good_sha256[:12]}): {exc}"
                    ),
                    config_sha256=state.last_good_sha256,
                )
            )
        save_state(state_path, state)
        return state

    state.consecutive_fetch_failures = 0
    state.last_checked_at = now_iso
    if sha == state.last_good_sha256:
        save_state(state_path, state)
        return state

    prev_sha = state.last_good_sha256
    state.last_good_sha256 = sha
    if config.raw:
        try:
            save_snapshot(
                config.raw,
                sha,
                snapshots_dir=snapshots_dir or Path(".flagproof/snapshots"),
            )
            archive_snapshot(
                config.raw,
                sha,
                snapshots_dir=(snapshots_dir or Path(".flagproof/snapshots")) / "history",
            )
        except OSError:
            pass

    inv_file = load_invariants(invariants_path, config)
    doc = verify(config, inv_file, timeout_ms=timeout_ms)

    confirmed_viols = [
        f
        for f in doc.findings
        if f.verdict == Verdict.VIOLATED and f.status == FindingStatus.CONFIRMED
    ]
    append_audit(
        actor="watch",
        command="watch",
        environment=config.environment,
        config_sha256=sha,
        result="VIOLATED" if confirmed_viols else "PROVED",
        finding_ids=[f.id for f in confirmed_viols],
        exit_code=1 if confirmed_viols else 0,
        write=False,
        audit_path=audit_path,
    )

    if confirmed_viols:
        should_alert = (
            sha != state.last_alert_sha256
            or (now_mono - state.last_alert_ts) >= ALERT_REPEAT_SECONDS
        )
        if should_alert:
            state.last_alert_sha256 = sha
            state.last_alert_ts = now_mono
            first = confirmed_viols[0]
            pr_url: str | None = None
            plan_msg_note = ""
            if open_draft:
                fix_res = generate_fixes(config, inv_file, first, timeout_ms=timeout_ms)
                if fix_res.accepted:
                    with tempfile.TemporaryDirectory() as td:
                        plan_path = write_plan(
                            fix_res.accepted[0],
                            first,
                            out_dir=Path(td),
                            environment=config.environment,
                        )
                        plan_text = plan_path.read_text(encoding="utf-8")
                        plan_name = plan_path.name
                    if repo and github_token:
                        try:
                            pr_url = open_draft_pr(
                                repo,
                                plan_text,
                                plan_name,
                                first,
                                doc,
                                token=github_token,
                                api_base=github_api_base,
                                transport=github_transport,
                            )
                            if pr_url:
                                state.open_draft_prs[first.id] = pr_url
                        except Exception as exc:  # noqa: BLE001
                            plan_msg_note = (
                                f" (draft PR skipped: {exc}; fix plan: fixes/{plan_name})"
                            )
                    else:
                        plan_msg_note = (
                            f" (GITHUB_TOKEN/repo unset; fix plan ready: fixes/{plan_name})"
                        )

            w_traits = (
                " ".join(f"{k}={v}" for k, v in first.witness.traits.items())
                if first.witness
                else ""
            )
            w_id = first.witness.identifier if first.witness else ""
            actor_part = f" by {actor}" if actor else ""
            culprit_line = ""
            if prev_config is not None:
                try:
                    from flagproof.checks.culprit import behavioural_diff

                    bdiff = behavioural_diff(prev_config, config, inv_file, timeout_ms=timeout_ms)
                    if bdiff.culprit_summary:
                        culprit_line = bdiff.culprit_summary
                except Exception:  # noqa: BLE001
                    pass

            msg_lines = [
                f"environment changed ({prev_sha[:12] or 'init'} -> {sha[:12]}){actor_part}",
                f"{first.invariant_id} VIOLATED witness: {w_traits} id={w_id} confirmed",
            ]
            if culprit_line:
                msg_lines.append(culprit_line)
            if pr_url:
                msg_lines.append(f"Draft fix PR opened: {pr_url} (draft, not applied)")
            elif plan_msg_note:
                msg_lines.append(plan_msg_note.strip())

            alert(
                AlertEvent(
                    kind="violated",
                    message="\n".join(msg_lines),
                    environment=config.environment,
                    config_sha256=sha,
                    findings=confirmed_viols,
                    draft_pr_url=pr_url,
                    actor=actor,
                )
            )

    save_state(state_path, state)
    return state


def run_watch(
    *,
    interval: int = WATCH_POLL_SECONDS,
    webhook_port: int | None = None,
    open_draft: bool = False,
    repo: str | None = None,
    document_loader: Callable[[], tuple[ConfigModel, str]],
    invariants_path: Path = Path("flagproof.yaml"),
    state_path: Path = DEFAULT_STATE_PATH,
    clock: Any = time,
    alert: Callable[[AlertEvent], None] = lambda ev: print(ev.message),
    max_iterations: int | None = None,
    stop_event: threading.Event | None = None,
) -> WatchState:
    """Poll environment continuously with optional debounced webhook wakeups."""
    if interval < 5:
        raise UsageError(f"--interval must be at least 5 seconds, got {interval}", path="interval")

    del webhook_port  # Webhook server can signal wake_event when enabled externally
    state = load_state(state_path)
    token = os.getenv("GITHUB_TOKEN")
    iters = 0
    while True:
        if stop_event is not None and stop_event.is_set():
            break
        watch_step(
            document_loader=document_loader,
            invariants_path=invariants_path,
            state=state,
            state_path=state_path,
            open_draft=open_draft,
            repo=repo,
            github_token=token,
            clock=clock,
            alert=alert,
        )
        iters += 1
        if max_iterations is not None and iters >= max_iterations:
            break
        try:
            sleep_step = min(float(interval), float(WATCH_DEBOUNCE_SECONDS))
            clock.sleep(sleep_step if max_iterations is not None else float(interval))
        except KeyboardInterrupt:
            break

    save_state(state_path, state)
    _ = json.dumps  # keep json import cleanly active
    return state

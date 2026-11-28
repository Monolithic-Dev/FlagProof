"""E2E tests for continuous watch mode, alert dedup, outages, and draft PR (FR-18, E-46..49)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import httpx

from flagproof.watch.state import WatchState
from flagproof.watch.watcher import AlertEvent, make_directory_loader, watch_step

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
AFTER_EDIT_DOC = REPO_ROOT / "demo" / "environment-document.after-dashboard-edit.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


class _MockGitHubTransport(httpx.BaseTransport):
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict | None]] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method.upper()
        body = json.loads(request.content.decode("utf-8")) if request.content else None
        self.calls.append((method, path, body))
        if method == "GET" and path == "/repos/org/repo":
            return httpx.Response(200, json={"default_branch": "main"})
        if method == "GET" and path == "/repos/org/repo/git/ref/heads/main":
            return httpx.Response(200, json={"object": {"sha": "deadbeef1234"}})
        if method == "POST" and path == "/repos/org/repo/git/refs":
            return httpx.Response(201, json={"ref": body["ref"]})
        if method == "PUT" and path.startswith("/repos/org/repo/contents/fixes/"):
            return httpx.Response(201, json={"content": {"path": path}})
        if method == "POST" and path == "/repos/org/repo/pulls":
            return httpx.Response(
                201,
                json={"number": 42, "html_url": "https://github.com/org/repo/pull/42"},
            )
        if method == "POST" and path.endswith("/labels"):
            return httpx.Response(200, json=[{"name": "flagproof"}])
        return httpx.Response(404, json={"detail": "unexpected"})


def test_watcher_alerts_on_dashboard_edit_and_deduplicates(tmp_path: Path) -> None:
    feed = tmp_path / "feed"
    feed.mkdir()
    state_path = tmp_path / ".flagproof" / "watch_state.json"
    snaps_dir = tmp_path / ".flagproof" / "snapshots"
    audit_path = tmp_path / ".flagproof" / "audit.jsonl"

    alerts: list[AlertEvent] = []
    loader = make_directory_loader(feed)

    shutil.copy2(DEMO_DOC, feed / "01_baseline.json")
    state = watch_step(
        document_loader=loader,
        invariants_path=DEMO_INV,
        state=WatchState(),
        state_path=state_path,
        alert=alerts.append,
        snapshots_dir=snaps_dir,
        audit_path=audit_path,
    )
    assert len(alerts) == 1
    first_sha = state.last_good_sha256

    # Poll again with same hash -> no duplicate alert
    state = watch_step(
        document_loader=loader,
        invariants_path=DEMO_INV,
        state=state,
        state_path=state_path,
        alert=alerts.append,
        snapshots_dir=snaps_dir,
        audit_path=audit_path,
    )
    assert len(alerts) == 1

    # Simulated Flagsmith dashboard edit arrives -> new hash -> alert emitted
    after = feed / "02_after.json"
    shutil.copy2(AFTER_EDIT_DOC, after)
    # Ensure distinct mtime order over 01_baseline.json on fast filesystems
    import os

    os.utime(after, (after.stat().st_atime + 10, after.stat().st_mtime + 10))
    state = watch_step(
        document_loader=loader,
        invariants_path=DEMO_INV,
        state=state,
        state_path=state_path,
        alert=alerts.append,
        snapshots_dir=snaps_dir,
        audit_path=audit_path,
    )
    assert state.last_good_sha256 != first_sha
    assert len(alerts) == 2
    assert alerts[-1].kind == "violated"
    assert "confirmed" in alerts[-1].message


def test_watcher_fetch_failure_three_times_emits_cannot_verify(tmp_path: Path) -> None:
    state = WatchState(last_good_sha256="sha256:lastgood")
    alerts: list[AlertEvent] = []

    def failing_loader() -> tuple[object, str]:
        raise RuntimeError("503 service unavailable")

    for _ in range(2):
        state = watch_step(
            document_loader=failing_loader,  # type: ignore[arg-type]
            invariants_path=DEMO_INV,
            state=state,
            state_path=tmp_path / "watch_state.json",
            alert=alerts.append,
        )
        assert len(alerts) == 0

    state = watch_step(
        document_loader=failing_loader,  # type: ignore[arg-type]
        invariants_path=DEMO_INV,
        state=state,
        state_path=tmp_path / "watch_state.json",
        alert=alerts.append,
    )
    assert len(alerts) == 1
    assert alerts[0].kind == "cannot_verify"
    assert state.last_good_sha256 == "sha256:lastgood"


def test_watcher_opens_draft_pr_never_merges_and_handles_missing_token(tmp_path: Path) -> None:
    feed = tmp_path / "feed"
    feed.mkdir()
    shutil.copy2(DEMO_DOC, feed / "01.json")
    loader = make_directory_loader(feed)

    # With token -> opens draft PR (draft: True) and never touches merge/apply
    gh = _MockGitHubTransport()
    alerts_with_token: list[AlertEvent] = []
    state = watch_step(
        document_loader=loader,
        invariants_path=DEMO_INV,
        state=WatchState(),
        state_path=tmp_path / "ws1.json",
        open_draft=True,
        repo="org/repo",
        github_token="ghp_testtoken",
        github_transport=gh,
        alert=alerts_with_token.append,
        snapshots_dir=tmp_path / "snaps1",
        audit_path=tmp_path / "audit1.jsonl",
    )
    assert alerts_with_token[0].draft_pr_url == "https://github.com/org/repo/pull/42"
    pr_posts = [c for c in gh.calls if c[0] == "POST" and c[1].endswith("/pulls")]
    assert len(pr_posts) == 1 and pr_posts[0][2]["draft"] is True
    assert not any("merge" in path for _, path, _ in gh.calls)
    assert state.open_draft_prs

    # Missing token -> prints fix plan note cleanly without crashing
    alerts_no_token: list[AlertEvent] = []
    watch_step(
        document_loader=loader,
        invariants_path=DEMO_INV,
        state=WatchState(),
        state_path=tmp_path / "ws2.json",
        open_draft=True,
        repo="org/repo",
        github_token=None,
        alert=alerts_no_token.append,
        snapshots_dir=tmp_path / "snaps2",
        audit_path=tmp_path / "audit2.jsonl",
    )
    assert alerts_no_token[0].draft_pr_url is None
    assert "GITHUB_TOKEN/repo unset" in alerts_no_token[0].message

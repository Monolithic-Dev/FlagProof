"""Unit tests for atomic WatchState persistence and corrupt-state recovery."""

from __future__ import annotations

from pathlib import Path

from flagproof.watch.state import WatchState, load_state, save_state


def test_atomic_write(tmp_path: Path) -> None:
    state_path = tmp_path / ".flagproof" / "watch_state.json"
    state = WatchState(
        last_good_sha256="sha256:abc123",
        last_checked_at="2026-11-28T00:00:00Z",
        last_alert_sha256="sha256:abc123",
        last_alert_ts=42.5,
        consecutive_fetch_failures=0,
        open_draft_prs={"F-0001": "https://github.com/org/repo/pull/7"},
    )
    save_state(state_path, state)
    assert state_path.is_file()
    assert not (state_path.with_suffix(".json.tmp")).exists()

    loaded = load_state(state_path)
    assert loaded == state


def test_corrupt_state_resets_safely(tmp_path: Path) -> None:
    state_path = tmp_path / "watch_state.json"
    state_path.write_text("{not valid json", encoding="utf-8")
    loaded = load_state(state_path)
    assert loaded == WatchState()

    state_path.write_text("[1, 2, 3]", encoding="utf-8")
    assert load_state(state_path) == WatchState()

    state_path.write_text('{"last_alert_ts":"not-a-number"}', encoding="utf-8")
    assert load_state(state_path) == WatchState()

    state_path.write_text('{"consecutive_fetch_failures": {}}', encoding="utf-8")
    assert load_state(state_path) == WatchState()

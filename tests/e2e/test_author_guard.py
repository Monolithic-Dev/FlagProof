"""Tests for scripts/author_guard.py (S-05, E-50)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from scripts.author_guard import check_flagproof_yaml_commits, is_agent_author


def test_is_agent_author_variants() -> None:
    assert is_agent_author("Alice Human", "alice@example.com", "") is False
    assert is_agent_author("dependabot[bot]", "bot@users.noreply.github.com", "") is True
    assert is_agent_author("github-actions[bot]", "actions@github.com", "") is True
    assert is_agent_author("flagproof-agent", "dev@example.com", "") is True
    assert is_agent_author("Human", "human@example.com", "flagproof-agent") is True


def test_author_guard_git_history(tmp_path: Path, monkeypatch: object) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.chdir(repo)  # type: ignore[attr-defined]

    def git(*args: str, env_extra: dict[str, str] | None = None) -> None:
        import os

        env = {**os.environ, **(env_extra or {})}
        subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True)

    git("init")
    git("config", "user.name", "Alice Human")
    git("config", "user.email", "alice@example.com")
    (repo / "flagproof.yaml").write_text("version: 1\n", encoding="utf-8")
    (repo / "fixes").mkdir()
    git("add", "flagproof.yaml")
    git("commit", "-m", "base")
    git("branch", "-M", "main")

    # Bot touching fixes/ only must NOT trigger guard on flagproof.yaml
    git("checkout", "-b", "bot-fix")
    (repo / "fixes" / "P-0001.yaml").write_text("version: 1\n", encoding="utf-8")
    git("add", "fixes/P-0001.yaml")
    git(
        "commit",
        "-m",
        "bot fix plan",
        env_extra={"GIT_AUTHOR_NAME": "dependabot[bot]", "GIT_AUTHOR_EMAIL": "bot@github.com"},
    )
    assert check_flagproof_yaml_commits("main", "HEAD") == []

    # Bot touching flagproof.yaml MUST fail
    (repo / "flagproof.yaml").write_text("version: 1\n# edited\n", encoding="utf-8")
    git("add", "flagproof.yaml")
    git(
        "commit",
        "-m",
        "bot edit",
        env_extra={"GIT_AUTHOR_NAME": "flagproof-agent", "GIT_AUTHOR_EMAIL": "agent@flagproof"},
    )
    assert check_flagproof_yaml_commits("main", "HEAD") == ["flagproof-agent"]

    # Trailer Generated-by: flagproof-agent also caught
    git("checkout", "main")
    git("checkout", "-b", "trailer-edit")
    (repo / "flagproof.yaml").write_text("version: 1\n# trailer\n", encoding="utf-8")
    git("add", "flagproof.yaml")
    git("commit", "-m", "human commit\n\nGenerated-by: flagproof-agent")
    assert check_flagproof_yaml_commits("main", "HEAD") == ["Alice Human"]

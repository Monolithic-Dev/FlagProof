"""Unit tests verifying action.yml, GitHub workflows, CODEOWNERS, and key isolation."""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_action_yaml_and_workflows_parse_and_isolate_admin_key() -> None:
    action_data = yaml.safe_load((REPO_ROOT / "action.yml").read_text(encoding="utf-8"))
    check_wf = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "flagproof-check.yml").read_text(encoding="utf-8")
    )
    apply_wf = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "flagproof-apply.yml").read_text(encoding="utf-8")
    )

    assert action_data["name"] == "Flagproof Check"
    assert "environment" in action_data["inputs"]
    assert "verdict" in action_data["outputs"]
    assert action_data["runs"]["using"] == "composite"

    assert "pull_request" in check_wf.get("on", check_wf.get(True, {}))
    assert apply_wf["concurrency"]["group"] == "flagsmith-prod"
    assert apply_wf["concurrency"]["cancel-in-progress"] is False
    assert apply_wf["jobs"]["apply-plans"]["environment"] == "flagsmith-prod"

    # Admin key may only appear in flagproof-apply.yml among workflows/action/src(except cli.py)
    assert "FLAGSMITH_ADMIN_KEY" not in (REPO_ROOT / "action.yml").read_text(encoding="utf-8")
    for wf in (REPO_ROOT / ".github" / "workflows").glob("*.yml"):
        if wf.name == "flagproof-apply.yml":
            assert "FLAGSMITH_ADMIN_KEY" in wf.read_text(encoding="utf-8")
        else:
            assert "FLAGSMITH_ADMIN_KEY" not in wf.read_text(encoding="utf-8")

    codeowners = (REPO_ROOT / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
    assert "flagproof.yaml" in codeowners
    assert "fixes/" in codeowners

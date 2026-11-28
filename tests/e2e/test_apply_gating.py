"""E2E tests for apply gating matrix (S-03) and v2 feature versioning error (E-44)."""

from __future__ import annotations

from pathlib import Path

import pytest

from flagproof.apply.applier import apply_plan, check_apply_gating
from flagproof.checks.fixprove import generate_fixes, write_plan
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.errors import UsageError
from flagproof.invariants.parser import load_invariants
from tests.e2e.mock_flagsmith import MockFlagsmithTransport

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"


@pytest.mark.parametrize(
    ("gh_actions", "gh_ref", "under_fixes", "local_override", "demo_env", "allowed"),
    [
        ("true", "refs/heads/main", True, False, "", True),
        ("", "refs/heads/main", True, False, "", False),
        ("true", "refs/heads/feat", True, False, "", False),
        ("true", "refs/heads/main", False, False, "", False),
        ("", "", True, True, "1", True),
        ("", "", True, True, "", False),
        ("", "", False, True, "1", False),
    ],
)
def test_apply_gating_matrix(
    tmp_path: Path,
    gh_actions: str,
    gh_ref: str,
    under_fixes: bool,
    local_override: bool,
    demo_env: str,
    allowed: bool,
) -> None:
    fixes_root = tmp_path / "fixes"
    fixes_root.mkdir()
    other_dir = tmp_path / "proposals"
    other_dir.mkdir()
    plan_path = (fixes_root if under_fixes else other_dir) / "P-0001.yaml"
    plan_path.write_text("version: 1\n", encoding="utf-8")

    env = {
        "GITHUB_ACTIONS": gh_actions,
        "GITHUB_REF": gh_ref,
        "FLAGPROOF_DEMO": demo_env,
    }
    if allowed:
        check_apply_gating(env, plan_path, local_override=local_override, fixes_root=fixes_root)
    else:
        with pytest.raises(UsageError):
            check_apply_gating(env, plan_path, local_override=local_override, fixes_root=fixes_root)


def test_v2_versioning_exit_3(tmp_path: Path) -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)
    f1 = verify(cfg, inv_file).findings[0]
    c1 = generate_fixes(cfg, inv_file, f1).accepted[0]

    fixes_root = tmp_path / "fixes"
    plan_path = write_plan(c1, f1, out_dir=fixes_root, environment="demo")

    mock = MockFlagsmithTransport.from_file(DEMO_DOC, v2_versioning=True)
    with pytest.raises(UsageError, match="v2") as exc_info:
        apply_plan(
            plan_path,
            invariants_path=DEMO_INV,
            api_url="https://mock.flagsmith",
            server_key="ser.demo",
            admin_key="adm.demo",
            env={"GITHUB_ACTIONS": "true", "GITHUB_REF": "refs/heads/main"},
            transport=mock,
            rollback_dir=tmp_path / ".flagproof",
            audit_path=tmp_path / ".flagproof" / "audit.jsonl",
            sleep_fn=lambda _: None,
            fixes_root=fixes_root,
        )
    assert exc_info.value.exit_code == 3
    assert mock.write_calls == []

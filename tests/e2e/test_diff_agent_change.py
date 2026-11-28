"""End-to-end test for agent rollout change diff (violated then corrected)."""

from __future__ import annotations

from pathlib import Path

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import SetConditionValue, load_change
from flagproof.checks.diff import diff_change
from flagproof.config.loader import load_config
from flagproof.constants import Verdict
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"
AGENT_CHANGE = REPO_ROOT / "demo" / "agent_rollout_change.json"
CORRECTED_CHANGE = REPO_ROOT / "demo" / "agent_rollout_change.corrected.json"


def test_diff_agent_change_and_corrected() -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv_file = load_invariants(DEMO_INV, cfg)

    # Against a pre-rollout baseline (-1 split -> no users in beta_pro), agent change is VIOLATED
    pre_rollout = apply_actions(
        cfg,
        [
            SetConditionValue(
                kind="set_condition_value",
                segment="beta_pro",
                operator="PERCENTAGE_SPLIT",
                value="-1",
            )
        ],
    )
    agent_chg = load_change(AGENT_CHANGE)
    res_agent = diff_change(pre_rollout, inv_file, agent_chg, alternatives=True)
    assert res_agent.verdict == Verdict.VIOLATED
    assert [f.invariant_id for f in res_agent.new_violations] == ["I-001"]
    assert res_agent.new_violations[0].witness is not None
    assert res_agent.alternatives
    assert res_agent.alternatives[0].accepted

    # Applying the corrected change (with eu_legacy_retired control override) is PROVED + keeps ok
    corr_chg = load_change(CORRECTED_CHANGE)
    res_corr = diff_change(pre_rollout, inv_file, corr_chg)
    assert res_corr.verdict == Verdict.PROVED
    assert not res_corr.new_violations
    assert not res_corr.pre_existing_violations
    assert all(k.result == "PRESERVED" for k in res_corr.keeps)

    # On the live demo snapshot itself, pre_existing I-001 is resolved by the corrected change
    res_demo_corr = diff_change(cfg, inv_file, corr_chg)
    assert res_demo_corr.verdict == Verdict.PROVED
    assert not res_demo_corr.pre_existing_violations

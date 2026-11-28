"""Golden benchmark runner for Bench-lite 16 realistic agent proposals (U12 / FR-38)."""

from __future__ import annotations

import json
from pathlib import Path

from flagproof.actions.apply_memory import apply_actions
from flagproof.actions.model import SetSegmentOverride, load_change
from flagproof.checks.diff import diff_change
from flagproof.config.loader import load_config
from flagproof.config.model import ServeState
from flagproof.engine.replay import replay_user
from flagproof.invariants.compile import eval_invariant_violation_concrete
from flagproof.invariants.parser import load_invariants

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"
BENCH_DIR = REPO_ROOT / "bench"
ROSTER_PATH = REPO_ROOT / "demo" / "roster.json"


def test_bench_16_proposals_match_expected_and_compare_roster() -> None:
    base_cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, base_cfg)
    s1 = apply_actions(
        base_cfg,
        [
            SetSegmentOverride(
                kind="set_segment_override",
                feature="new_pricing",
                segment="eu_legacy_retired",
                serve=ServeState(enabled=True, value="control"),
                priority="top",
            )
        ],
    )
    expected = json.loads((BENCH_DIR / "expected.json").read_text(encoding="utf-8"))
    roster = json.loads(ROSTER_PATH.read_text(encoding="utf-8"))

    blocked_total = 0
    roster_missed = 0

    for row in expected:
        bid = row["id"]
        chg = load_change(BENCH_DIR / "corpus" / f"{bid}.json")
        res = diff_change(s1, inv, chg)
        assert res.verdict.value == row["verdict"], (
            f"{bid}: expected {row['verdict']}, got {res.verdict.value}"
        )
        assert res.tier.value == row["tier"], (
            f"{bid}: expected tier {row['tier']}, got {res.tier.value}"
        )

        if row["verdict"] == "VIOLATED":
            blocked_total += 1
            # Check how many of the blocked proposals slip past the 2,000-user sample roster
            cand_cfg = apply_actions(s1, chg.actions)
            roster_caught = False
            for idx, traits in enumerate(roster):
                served_after = replay_user(cand_cfg, traits, f"fp-roster-{idx:04d}")
                if any(
                    eval_invariant_violation_concrete(i, traits, served_after)
                    for i in inv.invariants
                ):
                    roster_caught = True
                    break
            if not roster_caught:
                roster_missed += 1

    assert blocked_total == 7
    assert roster_missed >= 1

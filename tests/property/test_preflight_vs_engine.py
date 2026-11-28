"""Property test checking Experiment Pre-flight pinning & arm replay against Flagsmith engine."""

from __future__ import annotations

from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from flagproof.config.loader import load_config
from flagproof.engine.replay import replay_user
from flagproof.invariants.parser import load_invariants
from flagproof.solver.domains import Domains
from flagproof.solver.experiments import encode_experiment_config

DEMO_DOC = Path(__file__).resolve().parents[2] / "demo" / "environment-document.json"
DEMO_INV = Path(__file__).resolve().parents[2] / "flagproof.yaml"


@given(
    plan=st.sampled_from(["free", "trial", "pro", "enterprise"]),
    region=st.sampled_from(["EU", "US", "UK", "KR"]),
    idx=st.integers(min_value=1, max_value=200),
)
def test_preflight_pinned_and_arm_replay_agreement(plan: str, region: str, idx: int) -> None:
    cfg, _ = load_config(document=DEMO_DOC)
    inv = load_invariants(DEMO_INV, cfg)
    domains = Domains.from_config(cfg, declared=inv.traits)
    _, exp_cfg = encode_experiment_config(
        cfg,
        feature_name="checkout_cta",
        arms={"default": 50.0, "upgrade": 50.0},
        domains=domains,
    )
    served = replay_user(exp_cfg, {"plan": plan, "region": region}, f"user-{idx}")["checkout_cta"]
    # Users in free_tier (plan free or trial) are always pinned to upgrade by priority-1 override
    if plan in ("free", "trial"):
        assert served.value == "upgrade"
    else:
        assert served.value in ("default", "upgrade")

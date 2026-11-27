"""Determinism property test (P5): same input produces byte-identical findings."""

from __future__ import annotations

import pytest
from hypothesis import given

from flagproof.checks.verify import verify
from flagproof.config.model import ConfigModel
from flagproof.invariants.schema import FeatureAtom, Invariant, InvariantFile
from tests.property.test_encoder_vs_engine import FIXED_SPECS, st_config


def _strip_timestamps(payload: dict[str, object]) -> dict[str, object]:
    out = dict(payload)
    out.pop("generated_at", None)
    findings = []
    for item in payload.get("findings", []):  # type: ignore[attr-defined]
        d = dict(item)
        d.pop("created_at", None)
        findings.append(d)
    out["findings"] = findings
    return out


@pytest.mark.timeout(300)
@given(config=st_config())
def test_same_input_same_findings(config: ConfigModel) -> None:
    """P5: Repeated verify() calls produce identical verdicts, findings, and witnesses."""
    traits = {name: {"name": name, "type": spec.type} for name, spec in FIXED_SPECS.items()}
    f1 = config.features[sorted(config.features)[0]]
    atom = (
        FeatureAtom(feature=f1.name, serves="A")
        if f1.kind == "multivariate"
        else FeatureAtom(feature=f1.name, enabled=True)
    )
    inv_file = InvariantFile(
        version=1,
        environment=config.environment,
        traits=traits,
        invariants=[
            Invariant(
                id="I-001",
                description="determinism check 1",
                severity="critical",
                never=atom,
            )
        ],
    )

    doc1 = verify(config, inv_file)
    doc2 = verify(config, inv_file)
    d1 = _strip_timestamps(doc1.model_dump(mode="json", by_alias=True))
    d2 = _strip_timestamps(doc2.model_dump(mode="json", by_alias=True))
    assert d1 == d2

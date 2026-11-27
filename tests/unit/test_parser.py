"""Unit tests for flagproof.invariants.parser and schema validation."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from flagproof.config.loader import load_config
from flagproof.errors import UsageError
from flagproof.invariants.parser import load_invariants
from flagproof.invariants.schema import AllExpr, FeatureAtom, Invariant, Keep, UserAtom

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"
INV_LANG_MD = REPO_ROOT / "docs" / "invariant-language.md"


def _write_yaml(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "inv.yaml"
    p.write_text(text.lstrip("\n"), encoding="utf-8")
    return p


def test_valid_file_parses() -> None:
    config = load_config(document=DEMO_DOC)[0]
    inv_file = load_invariants(DEMO_INV, config)
    assert inv_file.version == 1
    assert inv_file.environment == "demo"
    assert [inv.id for inv in inv_file.invariants] == ["I-001", "I-002", "I-003"]
    assert [k.id for k in inv_file.keeps] == ["K-001", "K-002"]


def test_every_example_in_invariant_language_md_parses(tmp_path: Path) -> None:
    config = load_config(document=DEMO_DOC)[0]
    md = INV_LANG_MD.read_text(encoding="utf-8")
    blocks = re.findall(r"```yaml\s*\n(.*?)```", md, flags=re.DOTALL)
    assert blocks

    full_docs = 0
    for idx, block in enumerate(blocks):
        parsed: Any = yaml.safe_load(block)
        if not isinstance(parsed, dict):
            continue
        if "version" in parsed and "invariants" in parsed:
            full_docs += 1
            p = tmp_path / f"doc_{idx}.yaml"
            p.write_text(block, encoding="utf-8")
            if parsed.get("environment") == "demo":
                inv_file = load_invariants(p, config)
                assert inv_file.invariants
        elif "id" in parsed and ("never" in parsed or "implies" in parsed):
            inv = Invariant.model_validate(parsed)
            assert inv.id.startswith("I-")
        elif "id" in parsed and "population" in parsed:
            keep = Keep.model_validate(parsed)
            assert keep.id.startswith("K-")

    assert full_docs >= 1


def test_unknown_feature_line_number(tmp_path: Path) -> None:
    config = load_config(document=DEMO_DOC)[0]
    p = _write_yaml(
        tmp_path,
        """
version: 1
environment: demo
traits:
  plan: { type: string }
invariants:
  - id: I-001
    description: unknown feature test
    severity: critical
    never:
      feature: nonexistent_flag
      enabled: true
""",
    )
    with pytest.raises(UsageError) as exc_info:
        load_invariants(p, config)
    msg = str(exc_info.value)
    assert "inv.yaml:10:" in msg or "inv.yaml:11:" in msg
    assert "nonexistent_flag" in msg


def test_unknown_trait(tmp_path: Path) -> None:
    config = load_config(document=DEMO_DOC)[0]
    p = _write_yaml(
        tmp_path,
        """
version: 1
environment: demo
traits:
  plan: { type: string }
invariants:
  - id: I-001
    description: unknown trait test
    severity: high
    never:
      all:
        - { feature: new_pricing, serves: B }
        - { user: { undeclared_trait: { equals: "x" } } }
""",
    )
    with pytest.raises(UsageError, match="undeclared trait 'undeclared_trait'"):
        load_invariants(p, config)


def test_bad_id_format(tmp_path: Path) -> None:
    config = load_config(document=DEMO_DOC)[0]
    p = _write_yaml(
        tmp_path,
        """
version: 1
environment: demo
invariants:
  - id: INV-1
    description: bad id format test
    severity: high
    never: { feature: legacy_tax_rules, enabled: false }
""",
    )
    with pytest.raises(UsageError, match="I-NNN"):
        load_invariants(p, config)


def test_both_never_and_implies(tmp_path: Path) -> None:
    config = load_config(document=DEMO_DOC)[0]
    p = _write_yaml(
        tmp_path,
        """
version: 1
environment: demo
invariants:
  - id: I-001
    description: both never and implies test
    severity: high
    never: { feature: legacy_tax_rules, enabled: false }
    implies:
      if: { feature: legacy_tax_rules, enabled: true }
      then: { feature: new_pricing, serves: A }
""",
    )
    with pytest.raises(UsageError, match="exactly one of 'never' or 'implies'"):
        load_invariants(p, config)


def test_depth_over_6(tmp_path: Path) -> None:
    config = load_config(document=DEMO_DOC)[0]
    leaf: Any = FeatureAtom(feature="legacy_tax_rules", enabled=False)
    for _ in range(7):
        leaf = AllExpr(all=[leaf])
    with pytest.raises(ValueError, match="depth"):
        Invariant(id="I-001", description="too deep", severity="high", never=leaf)

    p = _write_yaml(
        tmp_path,
        """
version: 1
environment: demo
invariants:
  - id: I-001
    description: depth over 6 test
    severity: high
    never:
      all:
        - all:
            - all:
                - all:
                    - all:
                        - all:
                            - all:
                                - { feature: legacy_tax_rules, enabled: false }
""",
    )
    with pytest.raises(UsageError, match="depth"):
        load_invariants(p, config)

    with pytest.raises(ValueError):
        UserAtom(user={"plan": {"unknown_op": "pro"}})


def test_environment_mismatch_exit_3(tmp_path: Path) -> None:
    config = load_config(document=DEMO_DOC)[0]
    p = _write_yaml(
        tmp_path,
        """
version: 1
environment: production
invariants:
  - id: I-001
    description: env mismatch test
    severity: high
    never: { feature: legacy_tax_rules, enabled: false }
""",
    )
    with pytest.raises(UsageError, match="does not match loaded environment"):
        load_invariants(p, config)


def test_collects_multiple_errors(tmp_path: Path) -> None:
    config = load_config(document=DEMO_DOC)[0]
    p = _write_yaml(
        tmp_path,
        """
version: 1
environment: demo
traits: {}
invariants:
  - id: I-001
    description: multiple errors test
    severity: high
    never:
      all:
        - { feature: missing_flag_one, enabled: true }
        - { user: { missing_trait_one: { equals: "x" } } }
        - { feature: missing_flag_two, enabled: false }
""",
    )
    with pytest.raises(UsageError) as exc_info:
        load_invariants(p, config)
    msg = str(exc_info.value)
    assert len(msg.splitlines()) >= 3
    assert "missing_flag_one" in msg
    assert "missing_trait_one" in msg
    assert "missing_flag_two" in msg

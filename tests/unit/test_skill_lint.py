"""Lint test for .claude/skills/flagproof/SKILL.md (U11 / FR-37)."""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL_PATH = REPO_ROOT / ".claude" / "skills" / "flagproof" / "SKILL.md"


def test_skill_frontmatter_word_count_and_references() -> None:
    text = SKILL_PATH.read_text(encoding="utf-8")
    assert text.startswith("---\n")
    _, fm_raw, body = text.split("---\n", 2)
    fm = yaml.safe_load(fm_raw)
    assert fm["name"] == "flagproof"
    assert isinstance(fm["description"], str) and len(fm["description"]) > 10

    words = body.split()
    assert len(words) < 400, f"SKILL.md body has {len(words)} words (limit < 400)"

    assert (REPO_ROOT / ".claude" / "skills" / "flagproof" / "references" / "dsl.md").is_file()
    assert (REPO_ROOT / ".claude" / "skills" / "flagproof" / "references" / "tiers.md").is_file()

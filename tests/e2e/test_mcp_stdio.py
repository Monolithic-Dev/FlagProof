"""End-to-end stdio tests for the Flagproof MCP server."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DOC = REPO_ROOT / "demo" / "environment-document.json"
DEMO_INV = REPO_ROOT / "flagproof.yaml"
AGENT_CHG = REPO_ROOT / "demo" / "agent_rollout_change.json"


async def _exercise_mcp_session() -> None:
    env = dict(os.environ)
    env["FLAGPROOF_DOCUMENT"] = str(DEMO_DOC)
    env["FLAGPROOF_INVARIANTS"] = str(DEMO_INV)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "flagproof", "mcp"],
        env=env,
        cwd=str(REPO_ROOT),
    )

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            names = {t.name for t in listed.tools}
            assert names == {
                "flagproof_list_invariants",
                "flagproof_verify_change",
                "flagproof_explain_user",
                "flagproof_suggest_fix",
                "flagproof_propose_invariant",
                "flagproof_preflight_experiment",
                "flagproof_ramp_check",
                "flagproof_ask",
                "flagproof_collide",
            }

            # 1. list_invariants
            r_list = await session.call_tool("flagproof_list_invariants", {"include_status": True})
            d_list = json.loads(r_list.content[0].text)  # type: ignore[union-attr]
            assert d_list["environment"] == "demo"
            assert [i["id"] for i in d_list["invariants"]] == ["I-001", "I-002", "I-003"]

            # 2. verify_change (valid)
            chg = json.loads(AGENT_CHG.read_text(encoding="utf-8"))
            r_diff = await session.call_tool(
                "flagproof_verify_change",
                {"change": chg, "alternatives": True},
            )
            d_diff = json.loads(r_diff.content[0].text)  # type: ignore[union-attr]
            assert d_diff["environment"] == "demo"
            assert d_diff["coverage"]["rules_supported"] == 14
            assert d_diff["tier"] == "T2"
            assert str(d_diff["receipt_id"]).startswith("sha256:")

            # 2b. verify_change malformed (E-60) -> structured error, no crash
            r_bad = await session.call_tool(
                "flagproof_verify_change",
                {"change": {"environment": "demo", "actions": [{"kind": "bad"}]}},
            )
            d_bad: dict[str, Any] = json.loads(r_bad.content[0].text)  # type: ignore[union-attr]
            assert "error" in d_bad
            assert d_bad["error"]["code"] == "invalid_change"

            # 3. explain_user
            r_exp = await session.call_tool(
                "flagproof_explain_user",
                {"traits": {"region": "EU", "plan": "pro", "signup_year": 2021, "app_build": 430}},
            )
            d_exp = json.loads(r_exp.content[0].text)  # type: ignore[union-attr]
            assert d_exp["engine_agrees"] is True
            assert "new_pricing" in d_exp["served"]

            # 4. suggest_fix (F-0001 and invalid args)
            r_fix = await session.call_tool("flagproof_suggest_fix", {"finding_id": "F-0001"})
            d_fix = json.loads(r_fix.content[0].text)  # type: ignore[union-attr]
            assert d_fix["candidates"]
            assert d_fix["candidates"][0]["plan_id"] is None

            r_fix_err = await session.call_tool("flagproof_suggest_fix", {})
            d_fix_err = json.loads(r_fix_err.content[0].text)  # type: ignore[union-attr]
            assert d_fix_err["error"]["code"] == "invalid_arguments"

            # 5. propose_invariant stub
            r_prop = await session.call_tool(
                "flagproof_propose_invariant",
                {"text": "Never show beta to EU free users"},
            )
            d_prop = json.loads(r_prop.content[0].text)  # type: ignore[union-attr]
            assert d_prop["error"]["code"] == "llm_unavailable"


def test_mcp_stdio_all_tools(tmp_path: Path) -> None:
    fixes_before = set((REPO_ROOT / "fixes").glob("*")) if (REPO_ROOT / "fixes").exists() else set()
    asyncio.run(_exercise_mcp_session())
    fixes_after = set((REPO_ROOT / "fixes").glob("*")) if (REPO_ROOT / "fixes").exists() else set()
    assert fixes_before == fixes_after
    _ = tmp_path


async def _exercise_mcp_with_replay(replay_dir: Path) -> None:
    env = dict(os.environ)
    env["FLAGPROOF_DOCUMENT"] = str(DEMO_DOC)
    env["FLAGPROOF_INVARIANTS"] = str(DEMO_INV)
    env["FLAGPROOF_LLM_REPLAY"] = str(replay_dir)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "flagproof", "mcp"],
        env=env,
        cwd=str(REPO_ROOT),
    )

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            r_prop = await session.call_tool(
                "flagproof_propose_invariant",
                {"text": "Never serve B to free users"},
            )
            d_prop = json.loads(r_prop.content[0].text)  # type: ignore[union-attr]
            assert d_prop["validation"] == "ok"
            assert d_prop["draft_path"]

            # Clean up written proposal created inside repo proposals/ during MCP test
            created = REPO_ROOT / d_prop["draft_path"]
            if created.is_file():
                created.unlink()
            if (REPO_ROOT / "proposals").is_dir() and not any((REPO_ROOT / "proposals").iterdir()):
                (REPO_ROOT / "proposals").rmdir()


def test_mcp_stdio_with_llm_replay() -> None:
    replay_dir = REPO_ROOT / "tests" / "agents" / "fixtures"
    asyncio.run(_exercise_mcp_with_replay(replay_dir))

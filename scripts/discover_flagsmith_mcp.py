"""Discover tools exposed by an MCP server (default: official Flagsmith MCP stdio command)."""

from __future__ import annotations

import argparse
import asyncio
import json
import shlex
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def _dump_tools(cmd: str, out_path: Path) -> int:
    parts = shlex.split(cmd)
    params = StdioServerParameters(command=parts[0], args=parts[1:])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            res = await session.list_tools()
            tools = [
                {
                    "name": t.name,
                    "description": t.description or "",
                    "inputSchema": t.inputSchema,
                }
                for t in res.tools
            ]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({"tools": tools}, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(tools)} tools to {out_path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Dump MCP server tools/list JSON.")
    parser.add_argument(
        "--cmd",
        default="uv run flagproof mcp",
        help="Stdio MCP command to inspect.",
    )
    parser.add_argument(
        "--out",
        default="src/flagproof/interlock/flagsmith_mcp_tools.json",
        help="Destination JSON path.",
    )
    args = parser.parse_args()
    return asyncio.run(_dump_tools(args.cmd, Path(args.out)))


if __name__ == "__main__":
    raise SystemExit(main())

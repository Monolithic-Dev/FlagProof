"""Generate Claude Code .claude/settings.json hook configuration for Flagproof Interlock."""

from __future__ import annotations

import json
from typing import Any


def build_claude_settings(
    *,
    server_name: str = "flagsmith",
    environment: str = "demo",
) -> dict[str, Any]:
    """Return Claude Code PreToolUse settings matching the Flagsmith MCP server and Bash."""
    matcher = f"mcp__{server_name}__.*"
    return {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": matcher,
                    "hooks": [
                        {
                            "type": "command",
                            "command": "flagproof",
                            "args": ["interlock", "--environment", environment],
                            "timeout": 20,
                            "onFailure": "block",
                            "statusMessage": "Flagproof is proving this change…",
                        }
                    ],
                },
                {
                    "matcher": "Bash",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "flagproof",
                            "args": ["interlock", "--environment", environment],
                            "timeout": 20,
                            "onFailure": "block",
                            "statusMessage": "Flagproof is checking direct API writes…",
                        }
                    ],
                },
            ]
        }
    }


def render_claude_settings(
    *,
    server_name: str = "flagsmith",
    environment: str = "demo",
) -> str:
    """Format Claude Code PreToolUse hook configuration as pretty JSON."""
    return (
        json.dumps(
            build_claude_settings(server_name=server_name, environment=environment), indent=2
        )
        + "\n"
    )

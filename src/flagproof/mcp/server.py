"""MCP server registration and transport runner for Flagproof."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from flagproof.mcp.tools import (
    flagproof_ask,
    flagproof_collide,
    flagproof_explain_user,
    flagproof_list_invariants,
    flagproof_preflight_experiment,
    flagproof_propose_invariant,
    flagproof_ramp_check,
    flagproof_suggest_fix,
    flagproof_verify_change,
)
from flagproof.report.strings import MCP_INSTRUCTIONS


def build_mcp_server(*, port: int = 8765) -> MCPServer:
    """Create the read-only Flagproof MCPServer instance with all 9 tools registered."""
    server = MCPServer("flagproof", instructions=MCP_INSTRUCTIONS)
    if hasattr(server, "settings") and hasattr(server.settings, "port"):
        server.settings.port = port

    server.tool(name="flagproof_list_invariants")(flagproof_list_invariants)
    server.tool(name="flagproof_verify_change")(flagproof_verify_change)
    server.tool(name="flagproof_explain_user")(flagproof_explain_user)
    server.tool(name="flagproof_suggest_fix")(flagproof_suggest_fix)
    server.tool(name="flagproof_propose_invariant")(flagproof_propose_invariant)
    server.tool(name="flagproof_preflight_experiment")(flagproof_preflight_experiment)
    server.tool(name="flagproof_ramp_check")(flagproof_ramp_check)
    server.tool(name="flagproof_ask")(flagproof_ask)
    server.tool(name="flagproof_collide")(flagproof_collide)
    return server


def run_mcp_server(*, http: bool = False, port: int = 8765) -> None:
    """Run the Flagproof MCP server over stdio (default) or streamable HTTP."""
    server = build_mcp_server(port=port)
    if http:
        server.run(transport="streamable-http")
    else:
        server.run(transport="stdio")

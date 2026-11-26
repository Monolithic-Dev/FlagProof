"""Day 0 verification script (Phase 1 / Gate G0)."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path


def _mask(value: str | None) -> str:
    if not value:
        return "<unset>"
    return f"{value[:4]}..."


def main() -> int:
    rows: list[tuple[str, str, str]] = []
    fatal = False

    # Item 1: Environment variables / raw day0 doc
    raw_day0 = Path("demo/raw-document-day0.json")
    ser_key = os.getenv("FLAGSMITH_SERVER_KEY")
    if raw_day0.is_file():
        rows.append(("1. Env doc", "PASS", f"{raw_day0} present"))
    else:
        rows.append(
            (
                "1. Env doc",
                "PENDING",
                f"demo/raw-document-day0.json missing (FLAGSMITH_SERVER_KEY={_mask(ser_key)})",
            )
        )

    # Item 2: Engine + Z3 imports & engine-test-data
    try:
        flag_engine = importlib.import_module("flag_engine")
        fe_ver = getattr(flag_engine, "__version__", "installed")
        rows.append(("2a. flag-engine", "PASS", f"imported ({fe_ver})"))
    except Exception as exc:
        rows.append(("2a. flag-engine", "FAIL", str(exc)))
        fatal = True

    try:
        z3 = importlib.import_module("z3")
        rows.append(("2b. z3-solver", "PASS", f"z3 {z3.get_version_string()}"))
    except Exception as exc:
        rows.append(("2b. z3-solver", "FAIL", str(exc)))
        fatal = True

    test_data = Path("vendor/engine-test-data")
    if test_data.exists() and any(test_data.iterdir()):
        rows.append(("2c. engine-test-data", "PASS", str(test_data)))
    else:
        rows.append(("2c. engine-test-data", "PENDING", "vendor/engine-test-data not populated"))

    # Item 6: MCP SDK import check
    try:
        try:
            importlib.import_module("mcp.server.mcpserver")
            rows.append(("6. MCP server", "PASS", "mcp.server.mcpserver.MCPServer (mcp 2.x)"))
        except ImportError:
            importlib.import_module("mcp.server.fastmcp")
            rows.append(("6. MCP server", "PASS", "mcp.server.fastmcp.FastMCP (mcp 1.x)"))
    except Exception as exc:
        rows.append(("6. MCP server", "WARN", str(exc)))

    # Item 8: PyPI name availability
    try:
        import httpx

        resp = httpx.get("https://pypi.org/pypi/flagproof/json", timeout=5.0)
        if resp.status_code == 404:
            rows.append(("8. PyPI 'flagproof'", "PASS", "available (404)"))
        elif resp.status_code == 200:
            rows.append(("8. PyPI 'flagproof'", "TAKEN", "use fallback 'flagproof-cli'"))
        else:
            rows.append(("8. PyPI 'flagproof'", "WARN", f"HTTP {resp.status_code}"))
    except Exception as exc:
        rows.append(("8. PyPI 'flagproof'", "WARN", f"offline/error: {exc}"))

    print(f"{'Item':<22} | {'Status':<8} | Note")
    print("-" * 72)
    for item, status, note in rows:
        print(f"{item:<22} | {status:<8} | {note}")

    return 1 if fatal else 0


if __name__ == "__main__":
    sys.exit(main())

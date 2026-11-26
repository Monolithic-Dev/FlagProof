# Flagproof — Day 0 Notes

Recorded during Phase 1 setup on `2026-11-26`.

## Summary Table

| Item | Status | Observed / Decision |
|---|---|---|
| 1. Environment document | PENDING | `FLAGSMITH_SERVER_KEY` not yet configured in local environment; `demo/raw-document-day0.json` pending live project creation. |
| 2. Engine, Z3 & `engine-test-data` | DONE (local) | `flagsmith-flag-engine==11.1.2`, `z3-solver==5.4.1.0`, `vendor/engine-test-data` pinned at `da82e780a5a662ded227fd1f6f63307166b4cebe` (102 cases, v2.0.0 schema). |
| 3. Prerequisite routes | PENDING | Needs live Flagsmith project / API key; FR-25 defaults to off until confirmed. |
| 4. Write routes & webhook scheme | PENDING | Needs live Organisation API key (`FLAGSMITH_ADMIN_KEY`). `FlagsmithWriter` interface remains behind `flagsmith/writer.py`. |
| 5. Experiment cycle | PENDING | Needs live project with Experimentation; FR-22 defaults to off. |
| 6. MCP transport | DONE (SDK check) | `mcp==2.3.0` installed. Note: `FastMCP` was renamed to `MCPServer` (`from mcp.server.mcpserver import MCPServer`) in `mcp` 2.x. Default `stdio` transport; verify HTTP path with Claude Code once Phase 6 wires `server.py`. |
| 7. Hackathon FAQ | PENDING | Confirm video length limit, submission form fields, and AI disclosure requirements manually. |
| 8. PyPI name & GitHub Environment | PARTIAL | PyPI `https://pypi.org/pypi/flagproof/json` returned HTTP 404 (name `flagproof` is available). GitHub repo `Monolithic-Dev/FlagProof` is active (`main` default, rebase merge allowed). GitHub Environment `flagsmith-prod` creation pending repo admin setup. |

## Detailed Observations (Item 2 & Item 6)

- **`flagsmith-flag-engine` (`11.1.2`):**
  - Evaluation entry point: `flag_engine.engine.get_evaluation_result(context: EvaluationContext) -> EvaluationResult`
  - `EvaluationContext` fields: `environment`, `identity`, `segments`, `features`, `flags` (v2 context engine model, replacing v1 `EnvironmentModel` / `IdentityModel` / `get_identity_feature_states`).
  - Hashing function: `flag_engine.utils.hashing.get_hashed_percentage_for_object_ids(object_ids: Iterable[SupportsStr], iterations: int = 1) -> float`.
- **`vendor/engine-test-data` (`da82e780a5a662ded227fd1f6f63307166b4cebe`):**
  - Contains `schema.json` (v2.0.0) and 102 JSON/JSON5 test case files under `test_cases/`.
  - Each case includes `"context"` (`environment`, `features`, `identity`, `segments`) and expected `"result"`.
- **`mcp` (`2.3.0`):**
  - `mcp.server.fastmcp` does not exist in `mcp` 2.x; use `mcp.server.mcpserver.MCPServer` (or pin `mcp<2`). Phase 6 (`src/flagproof/mcp/server.py`) should use `MCPServer`.

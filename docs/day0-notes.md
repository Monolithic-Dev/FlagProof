# Flagproof — Day 0 Notes

Recorded during Phase 1 setup and live self-hosted Flagsmith verification on `2026-11-26`.

## Summary Table

| Item | Status | Observed / Decision |
|---|---|---|
| 1. Environment document | DONE | Bootstrapped local Flagsmith via Docker Compose (`http://localhost:8000`, `use_v2_feature_versioning: false`), generated `FLAGSMITH_SERVER_KEY` (`ser.`) and `FLAGSMITH_ADMIN_KEY`, and saved sanitized snapshot to `demo/raw-document-day0.json`. |
| 2. Engine, Z3 & `engine-test-data` | DONE | `flagsmith-flag-engine==11.1.2`, `z3-solver==5.4.1.0`, `vendor/engine-test-data` pinned at `da82e780a5a662ded227fd1f6f63307166b4cebe` (102 cases, v2.0.0 schema). |
| 3. Prerequisite routes | DONE (OFF) | Probed `/api/v1/projects/{id}/features/{id}/dependencies/` (returns frontend HTML, `POST` returns `405`). Flagsmith has no native prerequisite rules; **FR-25 = OFF**. |
| 4. Write routes & webhook scheme | DONE | Confirmed live Management API routes (updated `docs/api-spec.md` §6). Key corrections: `update-priorities` uses `POST` (`PUT` → `403`), override creation needs `POST /api/v1/features/featurestates/` with dict `feature_state_value`. Webhook header `X-Flagsmith-Signature` (HMAC-SHA256 hex of raw body) confirmed in Flagsmith docs. |
| 5. Experiment cycle | DONE (OFF) | `EXPERIMENTATION_ENABLED: 'true'` in local Docker, no experiment system segments appear in the environment document; **FR-22 = OFF** for v1. |
| 6. MCP transport | DONE (SDK check) | `mcp==2.3.0` installed. Note: `FastMCP` was renamed to `MCPServer` (`from mcp.server.mcpserver import MCPServer`) in `mcp` 2.x. Default `stdio` transport; verify HTTP path with Claude Code once Phase 6 wires `server.py`. |
| 7. Hackathon FAQ | DONE | Confirmed via WeMakeDevs Toggle Wars rules: public GitHub repo + README + 2–3 min demo video (~15s problem, main live demo + Flagsmith setup); AI tools allowed with **mandatory disclosure** in README/submission. |
| 8. PyPI name & GitHub Environment | DONE | PyPI `https://pypi.org/pypi/flagproof/json` returned HTTP 404 (`flagproof` available). GitHub repo `Monolithic-Dev/FlagProof` active (`main` default, rebase merge allowed). GitHub Environment `flagsmith-prod` created (`id: 28650193523`); required-reviewer rule returns 422 while repo is `PRIVATE` on Free plan—enable required reviewers once flipped to `PUBLIC` before submission (fallback: branch protection + CODEOWNERS review). |

## Detailed Observations

### Item 1: Live Environment Document Shape (`demo/raw-document-day0.json`)
- Top-level keys: `id`, `api_key`, `project`, `feature_states`, `identity_overrides`, `name`, `allow_client_traits`, `updated_at`, `hide_sensitive_data`, `hide_disabled_flags`, `use_identity_composite_key_for_hashing`, `use_identity_overrides_in_local_eval`.
- `project` keys: `id`, `name`, `organisation`, `hide_disabled_flags`, `segments`, `enable_realtime_updates`, `server_key_only_feature_ids`.
- **Segment rules & conditions:** Live inside `project.segments[i].rules[]`; condition property key is **`property_`** (`null` for `PERCENTAGE_SPLIT`).
- **Segment overrides:** Live inside **`project.segments[i].feature_states[]`** (not top-level `feature_states`), each with `feature_segment: {"priority": int}`, `django_id`, `enabled`, `feature_state_value`, and `multivariate_feature_state_values`.
- **Multivariate allocations:** Each `multivariate_feature_state_values[]` entry has `multivariate_feature_option: {value, id, key}` and `percentage_allocation: float`. Hash key is `django_id`.
- **Identity overrides:** Top-level `identity_overrides[]` with `identifier`, `composite_key`, and `identity_features[]`.

### Item 2 & Item 6: Engine, `engine-test-data`, and MCP SDK
- **`flagsmith-flag-engine` (`11.1.2`):**
  - Evaluation entry point: `flag_engine.engine.get_evaluation_result(context: EvaluationContext) -> EvaluationResult`
  - `EvaluationContext` fields: `environment`, `identity`, `segments`, `features`, `flags` (v2 context engine model, replacing v1 `EnvironmentModel` / `IdentityModel` / `get_identity_feature_states`).
  - Hashing function: `flag_engine.utils.hashing.get_hashed_percentage_for_object_ids(object_ids: Iterable[SupportsStr], iterations: int = 1) -> float`.
- **`vendor/engine-test-data` (`da82e780a5a662ded227fd1f6f63307166b4cebe`):**
  - Contains `schema.json` (v2.0.0) and 102 JSON/JSON5 test case files under `test_cases/`.
  - Each case includes `"context"` (`environment`, `features`, `identity`, `segments`) and expected `"result"`.
- **`mcp` (`2.3.0`):**
  - `mcp.server.fastmcp` does not exist in `mcp` 2.x; use `mcp.server.mcpserver.MCPServer` (or pin `mcp<2`). Phase 6 (`src/flagproof/mcp/server.py`) should use `MCPServer`.

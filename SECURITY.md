# Security Policy

## Credential Separation

Flagproof enforces strict separation between read-only verification keys and Flagsmith write credentials:

- **`FLAGSMITH_SERVER_KEY` / `FLAGSMITH_ENV_KEY` (`ser.*`):** Read-only environment document access for `verify`, `diff`, `watch`, `atlas`, `ask`, `preflight`, `ramp`, `collide`, `mcp`, and `interlock`.
- **`FLAGSMITH_ADMIN_KEY`:** Held exclusively by the CI-gated `flagproof apply` job (`src/flagproof/apply/` and `src/flagproof/flagsmith/writer.py`). Read-only CLI commands, MCP tools, and the Claude Code Interlock hook never read, log, or import write credentials (`tests/unit/test_key_separation.py`, `tests/unit/test_import_rules.py`).
- **Proof Bundles & Snapshots:** `flagproof bundle` and `flagproof watch` exclude raw user identifiers and secrets (`S-11`, `S-12`).

## Reporting Issues

Please open a private security advisory or GitHub issue on the repository with reproduction steps.

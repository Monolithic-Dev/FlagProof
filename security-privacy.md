# Flagproof — Security and Privacy

Flagproof reads a production feature-flag configuration and sits next to AI agents. Its security story is part of the product: **who can change what, with which key, and who signs.** Names and constants: `architecture.md` section 7.

## 1. Assets

| Asset | Sensitivity |
|---|---|
| `FLAGSMITH_ADMIN_KEY` (write) | Highest: can change production flags |
| `FLAGSMITH_SERVER_KEY` (`ser.`, read the environment document) | High: exposes full targeting configuration and identity overrides |
| `ANTHROPIC_API_KEY`, `GITHUB_TOKEN`, `FLAGPROOF_WEBHOOK_SECRET` | Medium |
| `flagproof.yaml` (the invariants) | Integrity-critical: weakening it silently disables protection |
| Environment document contents (rules, identifiers in overrides) | Business-sensitive, may include personal identifiers |

## 2. Threat model

| # | Threat | Control |
|---|---|---|
| T1 | An AI agent applies an unsafe flag change | Agents have no write key. MCP is read-only. Apply only in CI after human merge (S-01, S-02, S-03) |
| T2 | An agent or attacker weakens an invariant | CODEOWNERS + branch protection + agent-author guard (S-05) |
| T3 | Prompt injection through flag or segment names, descriptions, trait values | Aliasing, structural summary, schema-validated output, LLM executes nothing (S-06) |
| T4 | A forged webhook triggers noise or misdirects the watcher | Signature check; payload is only a signal; poll is authoritative (S-07) |
| T5 | A stale or tampered fix plan is applied | Applier re-proves against the live document; verify after apply; rollback (S-04) |
| T6 | Secrets or identifiers leak in logs, reports or LLM prompts | Redaction rules and tests (S-08) |
| T7 | A false "PROVED" gives false assurance | Soundness rules, unsupported operators downgrade to UNKNOWN, replay, parity, coverage line (see `solver-encoding.md` section 1) |
| T8 | Supply-chain compromise of Flagproof itself | Pinned versions, lockfile, no install scripts, Action pinned to a release tag and commit SHA |
| T9 | Denial of service via a huge document or pathological rule | Solver timeout, rule/invariant caps, response-size caps |

## 3. Security checks (IDs are referenced from other files; each has a test)

| ID | Check | Test |
|---|---|---|
| S-01 | **Key separation.** `verify`, `lint`, `diff`, `explain`, `fix`, `prove`, `watch`, `mcp`, `report`, `propose-invariant` read only `FLAGSMITH_SERVER_KEY`. They never read `FLAGSMITH_ADMIN_KEY` | `tests/unit/test_key_separation.py`: run each command with `FLAGSMITH_ADMIN_KEY` set to a canary and assert the canary never appears in any HTTP request, log or output (mock transport) |
| S-02 | **Write client isolation.** `flagsmith/writer.py` is importable only from `apply/` | `tests/unit/test_import_rules.py` (rules table in `project-structure.md` section 2) |
| S-03 | **Apply gating.** `flagproof apply` refuses unless: `GITHUB_ACTIONS=true`, `GITHUB_REF=refs/heads/main`, the plan file is under `fixes/`, and the workflow runs in GitHub Environment `flagsmith-prod` (required reviewers = the second human gate). The local override `--i-know-this-is-not-ci` is allowed only with `FLAGPROOF_DEMO=1`, prints a warning, and is logged | `tests/e2e/test_apply_gating.py` |
| S-04 | **Re-prove, verify, rollback.** Apply: re-fetch the document → re-prove the plan → write → re-fetch → re-verify all invariants → on any failure restore snapshots and exit 5 | `tests/e2e/test_apply_rollback.py` with a mock Flagsmith that fails at step N |
| S-05 | **Invariants are human-owned.** `.github/CODEOWNERS` lists `flagproof.yaml` and `fixes/` with a human team; branch protection requires code-owner review; the Action's agent-author guard fails a PR that changes `flagproof.yaml` when any commit author matches `*[bot]`, `flagproof-agent`, or carries the trailer `Generated-by: flagproof-agent` | `tests/e2e/test_author_guard.py` |
| S-06 | **LLM isolation.** Structural summary, aliasing, schema validation, no tool execution, no keys/identifiers in prompts | `tests/agents/test_no_leak.py`, `tests/agents/test_injection.py` |
| S-07 | **Webhook authenticity.** HMAC verified with constant-time compare; body not trusted; rate limit | `tests/e2e/test_webhook.py` |
| S-08 | **Redaction.** Keys never logged (masked to first 4 characters `ser.…`); identity identifiers hashed in `ConfigModel`; reports show only synthetic witness identifiers | `tests/unit/test_redaction.py` (grep outputs of an end-to-end run for canary key and canary identifier) |

## 4. Human sign-off model (the Track 02 story)

| Action | Agent | Human | Machine |
|---|---|---|---|
| Draft an invariant | yes (`proposals/`) | | |
| Approve an invariant | no | **yes** (PR, code owner) | |
| Check invariants and changes | | | solver and engine |
| Propose a fix | yes (Fixer) | | solver re-proves |
| Approve a fix | no | **yes** (PR, code owner) | Action re-proves |
| Apply a fix | no | **approves the `flagsmith-prod` environment** | applier with write key |
| Roll back | | | applier, automatically on failed verification |

## 5. Privacy

- **Data processed:** the environment document (rules, segment definitions, overrides). Identity overrides may contain personal identifiers; Flagproof hashes them on load and never writes raw identifiers to disk, logs, reports or LLM prompts. Replay needs the raw document in memory only.
- **Witnesses are synthetic.** A witness describes a *class* of users (trait values and a made-up identifier `fp-witness-xxxxxx`), never a real person.
- **LLM data flow:** only the aliased structural summary (section 3 of `ai-pipeline.md`) leaves the machine, to the Anthropic API, and only when an agent feature is used. `--no-llm` keeps everything local.
- **Local files:** `.flagproof/snapshots/` holds raw documents (last 20). Add `.flagproof/` to `.gitignore` (the README says so; `flagproof` creates a `.gitignore` entry on first run if absent). Snapshots may contain identifiers: directory permissions 0700.
- **Telemetry:** none.
- **Retention:** audit log is append-only and local; user owns rotation.
- **No account, no hosted component.**

## 6. Secure defaults

- Default network access: read-only GET of the environment document.
- Default LLM: off unless `ANTHROPIC_API_KEY` is set.
- Timeouts everywhere; no unbounded loops; caps in `invariant-language.md` section 3.
- Dependencies pinned; `pip-audit` in CI.
- Container/Action: runs as non-root.

## 7. What Flagproof does not protect against

State this in the README under "Limits":
1. Rules or operators it cannot model (reported as unsupported/UNKNOWN).
2. Identity overrides (listed, not proven over).
3. Changes made after the last check (the watcher narrows the window to seconds to `WATCH_POLL_SECONDS`, it does not eliminate it).
4. A malicious human with code-owner rights and the admin key.
5. Bugs in Flagsmith's engine itself (Flagproof inherits its behaviour as the oracle).
6. Whether an invariant is the *right* business rule.

## 8. Assumptions and open items

- GitHub Environments with required reviewers are available for the demo repo (public repos on free plans support this; confirm on Day 0 and, if unavailable, document the second gate as "protected branch + required review" only).
- Webhook signature details are confirmed on Day 0 (`api-spec.md` section 5).
- `*[bot]` author matching is a heuristic guard on top of CODEOWNERS, not a replacement.

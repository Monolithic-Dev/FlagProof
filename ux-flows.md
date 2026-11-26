# Flagproof — UX Flows

Flagproof has no app UI. Its user experience is: terminal output, one static HTML report with **witness cards**, pull-request comments, watcher alerts, and the MCP conversation inside an agent. This file defines each surface. Names: `architecture.md` section 7.

## 1. Principles

1. **Lead with a person, not a formula.** A violation is shown as "a user like this exists", with trait values and an identifier. No SMT output is ever shown.
2. **Always show the oracle.** Every violation card says "confirmed by the Flagsmith engine".
3. **Always show coverage.** Every result carries "14 of 14 rules covered".
4. **Say what is AI-written.** Explanations carry a label; witness tables are verified.
5. **Never say "safe" without "for every possible user, under the supported operators".**
6. **Colour is never the only signal** (icon and text word on every state).

## 2. Surfaces

| Surface | Produced by | Audience |
|---|---|---|
| Terminal text | `report/text.py` | engineer |
| `out/report.html` | `report/card.py` + templates | judges, reviewers (offline, single file) |
| PR comment | `report/pr_comment.py` | reviewers |
| Watcher alert (stdout, optional Slack-style webhook out is out of scope) | `watch/watcher.py` | on-call |
| MCP tool output | `mcp/tools.py` | agents |

## 3. Witness card (HTML) — the hero element

Layout (one card per VIOLATED finding; width 720 px max, responsive down to 360 px):

```
┌──────────────────────────────────────────────────────────────────┐
│ ✖ VIOLATED  · critical · I-001                                   │
│ Never serve new_pricing=B while legacy_tax_rules is off.         │
├──────────────────────────────────────────────────────────────────┤
│ A user like this exists                                          │
│   region        EU                                               │
│   plan          pro                                              │
│   signup_year   2021                                             │
│   app_build     430                                              │
│   identifier    fp-witness-000067  (bucket 17.4 / 100, rule ≤ 30)│
├──────────────────────────────────────────────────────────────────┤
│ What the real Flagsmith engine serves this user      ✔ confirmed │
│   new_pricing        enabled  B        ← segment beta_pro (P1)   │
│   legacy_tax_rules   disabled          ← segment eu_legacy_retired (P1) │
├──────────────────────────────────────────────────────────────────┤
│ Why a sample check misses it                                     │
│   Matches 0 of 2,000 roster users (demo/roster.json).            │
├──────────────────────────────────────────────────────────────────┤
│ AI-written explanation (not verified)                            │
│   …                                                              │
├──────────────────────────────────────────────────────────────────┤
│ Proved fixes (2 accepted, 1 rejected)   [expand]                 │
└──────────────────────────────────────────────────────────────────┘
```

Rules:
- Header icon and word: `✖ VIOLATED`, `✔ PROVED`, `? UNKNOWN`. Severity as text.
- The roster line ("Matches 0 of 2,000 roster users") appears only when a roster file is given (`--roster PATH`; used in the demo, FR-24 subset). Never a claim about third-party tools.
- "decided by" lines come from the concrete evaluator, cross-checked against the engine.
- Fix section lists each candidate: actions in plain words, proof badge `✔ proved: I-001, I-002, I-003`, keep badges `✔ K-001 preserved` / `✖ K-002 violated (witness: …)`. Rejected candidates are visible and greyed with the reason.

**Report page (`out/report.html`):**
1. Header: environment, config hash (first 12 chars), time, tool versions.
2. Summary strip: `1 violated · 2 proved · 0 unknown`, coverage `14 / 14 rules`.
3. Witness cards for violated findings (first).
4. Proof list for PROVED invariants: one line each with the coverage statement.
5. Lint section (if run): shadowed overrides, unreachable variants.
6. "Not covered" footer: identity overrides count, unsupported rules, modelling gaps (`solver-encoding.md` section 10).
7. Footer: "Generated offline. No data left this machine except as described in the README."

Technical: one file, inline CSS, no JS required (a single small inline script only for expand/collapse, with `<details>` as the no-JS fallback), light and dark via `prefers-color-scheme`, system font stack, `lang` attribute, landmarks and heading order, contrast at least 4.5:1, print stylesheet (cards do not split across pages).

## 4. Flows

### Flow A: first run (judge or new user)

1. `make demo` (or `flagproof verify --document …`).
2. Terminal shows the reference output (`api-spec.md` section 1) in under 3 s.
3. Report opens; the first thing visible is the violated card.
4. Next-step hint printed at the bottom: `Try: flagproof fix --finding F-0001  ·  flagproof lint`.

### Flow B: violation → proved fix → human approval

1. `verify` prints F-0001.
2. `flagproof fix --finding F-0001` prints candidates:
   ```
   F-0001  fix candidates
     C1  ✔ ACCEPTED  set override: new_pricing → control for segment eu_legacy_retired (top)
         proved I-001 I-002 I-003 · keeps K-001 K-002 preserved · changes 1 user class
     C2  ✔ ACCEPTED  require legacy_tax_rules for new_pricing            (only if prerequisites available)
     C3  ✖ REJECTED  exclude region=EU from beta_pro
         breaks K-002: EU pro users since 2022 would lose B  (witness: …)
   Wrote fixes/P-0001.yaml (C1), fixes/P-0002.yaml (C2)
   ```
3. Engineer opens a PR containing the plan; the Action comments (section 6); a code owner approves and merges.
4. The apply workflow waits for the `flagsmith-prod` environment reviewer; after approval it applies and prints `verified: 3/3 invariants PROVED after apply`.

### Flow C: agent loop (scene 5)

Transcript shape inside Claude Code:

```
agent  → flagproof_verify_change(change=raise beta_pro split 30→50, alternatives=true)
tool   ← VIOLATED · I-001 · witness {region: EU, plan: pro, signup_year: 2021, app_build: 430} · 1 accepted alternative
agent  : "The change lets EU legacy users get B with tax rules off. I'll add a control override for eu_legacy_retired."
agent  → flagproof_verify_change(change=[split 50, override eu_legacy_retired→control], alternatives=false)
tool   ← PROVED · keeps preserved
agent  : writes fixes/P-0003.yaml and opens a PR for a human to approve
```

### Flow D: live watcher

1. `flagproof watch --open-draft-pr` running in a terminal beside the Flagsmith dashboard.
2. Someone changes `bulk_discount` override priority in the dashboard.
3. Within `WATCH_POLL_SECONDS` (or immediately via webhook) the terminal prints:
   ```
   ⚠ 14:02:11  environment changed (sha256:9f2c… → sha256:41ab…)  by <audit-log actor if available>
   I-002  VIOLATED  witness: region=EU plan=free signup_year=2025 id=fp-witness-000004  confirmed
   Draft fix PR opened: https://github.com/<org>/<repo>/pull/12   (draft, not applied)
   ```
4. The watcher never applies anything.

### Flow E: propose an invariant

1. `flagproof propose-invariant "never show beta features to EU free users"` (or the MCP tool).
2. Output shows the draft YAML, validation `ok`, and the dry-check verdict against the live environment (for example "Currently PROVED").
3. The human copies it to `flagproof.yaml` in a PR.

## 5. Errors and empty states (exact copy)

| Situation | Message |
|---|---|
| No invariants in file | `No invariants defined in flagproof.yaml. Nothing to prove. Try: flagproof propose-invariant "…"` (exit 0) |
| Missing key and no `--document` | `Set FLAGSMITH_SERVER_KEY (a server-side key starting with "ser.") or pass --document FILE.` (exit 3) |
| Client-side key used | `That looks like a client-side key. The environment document needs a server-side key ("ser.").` (exit 3) |
| Cannot fetch document | `Could not fetch the environment document (HTTP 401). Check the key and FLAGSMITH_API_URL.` (exit 4) |
| Unsupported rules | `2 of 14 rules use operators Flagproof cannot model (REGEX). Results touching them are UNKNOWN, not safe.` |
| Timeout | `I-004 UNKNOWN (timeout after 5000 ms). Not proven, not violated.` |
| Witness did not replay | `Internal modelling mismatch for I-001. Logged to out/parity_bugs.jsonl. This is not reported as a violation.` |
| v2 versioning on apply | `This environment uses feature versioning v2, which apply does not support yet.` (exit 3) |
| LLM unavailable | `AI features are off (no ANTHROPIC_API_KEY). Using deterministic fixes only.` |

## 6. PR comment (markdown)

```
### Flagproof · env `demo` · config `9f2c8e1a4b7d`
**Result: ✖ 1 violated · ✔ 2 proved · ? 0 unknown** · coverage 14/14 rules

| | Invariant | Severity | Result |
|---|---|---|---|
| ✖ | I-001 Never serve new_pricing=B while legacy_tax_rules is off | critical | VIOLATED (confirmed by the Flagsmith engine) |
| ✔ | I-002 … | high | PROVED for every possible user |
| ✔ | I-003 … | medium | PROVED for every possible user |

<details><summary>Witness for I-001</summary>

`region=EU plan=pro signup_year=2021 app_build=430` · `fp-witness-000067`
</details>

For fix plans: `Plan P-0001 · ✔ proved I-001, I-002, I-003 · ✔ keeps K-001, K-002 preserved · re-proved against the live environment just now`.
Full report attached as the `flagproof-report` artifact.
```

The comment is updated in place (marker `<!-- flagproof -->`), not appended.

## 7. Accessibility and internationalisation

- Report passes keyboard navigation and a screen-reader pass (landmarks, `details/summary`, tables with headers).
- English only for the hackathon; strings live in `report/strings.py` for later translation.
- Terminal output respects `NO_COLOR` and `--no-color`; icons have ASCII fallbacks (`[X] [OK] [?]`) when the locale is not UTF-8.

## 8. Assumptions and open items

- "by <audit-log actor>" in the watcher line is shown only if the audit-log API/webhook gives it (Day 0 item 4); otherwise omitted.
- The "Matches 0 of 2,000 roster users" line needs `--roster` and is a plain count (part of FR-13); population shares (FR-24) stay Tier 3.

# Moonshots (only if everything else is green)

These are **not** part of the plan. They exist so that if the team is ahead of schedule, nobody improvises a risky idea at 2 AM. Rules:

1. A moonshot starts only after G3U-b is green **and** the backup video exists. That means no earlier than Nov 28 evening, and never after the Nov 29 12:00 freeze.
2. Each has a **timebox**. When it expires, stop and delete the branch; do not extend.
3. A moonshot appears in the README or video **only if it works from a clean clone**. Do not mention one that does not.
4. Anything touching feasibility below that I have not verified is marked UNVERIFIED.

| ID | Moonshot | What it adds | Cost (timebox) | Feasibility | Judge value |
|---|---|---|---|---|---|
| M1 | **Browser playground**: the demo environment, editable rules, live verdicts with no install | "Try it" for judges who will not install anything | 3 h | Z3 in the browser is possible through WebAssembly. `z3-pyodide` was **alpha** in my research. The npm `z3-solver` package may need cross-origin isolation headers, which static hosts may not allow (recollection; UNVERIFIED). Fallback: ship precomputed verdicts and a small JS evaluator, label it "precomputed" | Impact, Demo (for those who click) |
| M2 | **Multi-engine differential fuzz**: random environment documents and identities through two Flagsmith engines, report any disagreement | Credibility, and possibly an upstream finding | 3 h | Needs a second engine callable locally (for example the JavaScript or Go engine) and its local-evaluation API. **UNVERIFIED** that it is practical in 3 h | Use of Flagsmith, Creativity (if it finds something real) |
| M3 | **Self-hosted Flagsmith in Docker** for the live apply and rollback scene | Demo robustness (no cloud dependency), reproducible for judges | 2 h | Flagsmith documents self-hosting with Docker; exact compose file and seeding **UNVERIFIED** | Demo reliability |
| M4 | **Chat alert** for the watcher (a message with the witness and culprit line) | Polished watcher scene | 1 h | Webhook post is simple; needs a workspace | Low |
| M5 | **Population weights** for exposure (the existing FR-24): "newly reaches about N% of your traffic" | Real percentages instead of example cohorts | 3 h | Needs a trait distribution file; honest only when the file is supplied | Impact |
| M6 | **Upstream report**: package any engine or MCP discrepancy found as a clean issue for Flagsmith | Goodwill with organizers | 1 h | Only if a real discrepancy exists | Use of Flagsmith |

## Recommendation if you get 3 spare hours

M3 first (it de-risks the live demo, which is the most likely way to lose points), then M5. M1 and M2 are the most impressive and the most likely to waste the time. If you try M2 and find nothing, a single sentence in the README ("N random cases agreed across engines") is still a credibility gain; if you find something real, M6.

## What not to attempt

Anything that changes the encoder after G4; a rewrite of the report as a single-page app; anything requiring a new paid account or API key; anything whose success you cannot demonstrate from a clean clone.

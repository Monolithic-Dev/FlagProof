# Flagproof — Distribution

Flagproof ships as a package, not a deployed app. "Distribution" means: how a judge or user installs it, runs the demo, and connects an agent. Nothing here needs servers.

## 1. Artefacts

| Artefact | Where | Who uses it |
|---|---|---|
| Python package `flagproof` | PyPI (or TestPyPI if the name is taken: see A4 in `prd.md`) and GitHub release wheel | Anyone with Python 3.11+ |
| Source repo | GitHub, MIT license | Judges, contributors |
| GitHub Action | same repo (`action.yml` at root), referenced as `uses: <org>/flagproof@v0.1.0` | CI users |
| MCP server | `flagproof mcp`, runnable with `uvx flagproof mcp` | Claude Code and other MCP clients |
| Demo bundle | `demo/` in the repo | Judges |
| Static report | `out/report.html` produced by the CLI; a sample is committed as `docs/sample-report.html` | Judges who will not run anything |
| Demo video | uploaded per hackathon rules (YouTube unlisted or as required) | Judges |
| Architecture diagram | `docs/architecture.png` (Mermaid → PNG) | README, video |

## 2. Install and quickstart (README must work from a clean clone; gate G4)

```bash
# Option A: from PyPI
pip install flagproof
# Option B: from source
git clone https://github.com/<org>/flagproof && cd flagproof
make install

# 60-second offline demo (no Flagsmith account, no LLM)
make demo
# equivalent to:
flagproof verify --document demo/environment-document.json \
                 --invariants flagproof.yaml --out out/ --no-llm
open out/report.html     # xdg-open on Linux
```

Expected: I-001 VIOLATED with a witness, I-002 and I-003 PROVED, coverage 14 of 14.

Further demo commands (all offline):

```bash
python demo/sample_check.py                       # roster of 2,000 users: finds nothing
flagproof lint --document demo/environment-document.json
flagproof diff --document demo/environment-document.json --change demo/agent_rollout_change.json --alternatives
flagproof fix  --document demo/environment-document.json --finding F-0001 --no-llm
flagproof explain --document demo/environment-document.json \
    --traits '{"region":"EU","plan":"pro","signup_year":2021,"app_build":430}'
```

Live mode (needs a Flagsmith project):

```bash
export FLAGSMITH_SERVER_KEY=ser.xxxxx
export FLAGSMITH_API_URL=https://api.flagsmith.com     # or your self-hosted URL
python demo/seed_demo.py                                # creates the demo environment (needs FLAGSMITH_ADMIN_KEY once)
flagproof verify --environment demo
```

## 3. Release process

1. `make gate-freeze` green (G4).
2. Version `0.1.0` in `src/flagproof/__init__.py` and `pyproject.toml`.
3. `python -m build`; upload with `twine` (or `uv publish`) to PyPI; if the name is unavailable, publish as the fallback name from A4 and update README and `action.yml`.
4. Tag `v0.1.0`; GitHub release with wheel, sdist and `docs/sample-report.html`.
5. In the demo repo, pin `action.yml` consumers to the tag.

Rollback of a bad release: yank the PyPI version, delete the tag, re-release `0.1.1`.

## 4. Connecting an agent (MCP)

**Claude Code:**

```bash
claude mcp add flagproof \
  --env FLAGSMITH_SERVER_KEY=ser.xxxxx \
  --env FLAGSMITH_API_URL=https://api.flagsmith.com \
  -- uvx flagproof mcp
```

Project-scoped config (`.mcp.json`) equivalent:

```json
{
  "mcpServers": {
    "flagproof": {
      "command": "uvx",
      "args": ["flagproof", "mcp"],
      "env": {
        "FLAGSMITH_SERVER_KEY": "${FLAGSMITH_SERVER_KEY}",
        "FLAGSMITH_API_URL": "https://api.flagsmith.com"
      }
    }
  }
}
```

HTTP transport (for remote agents): `flagproof mcp --http --port 8765` and point the client at `http://localhost:8765/mcp` (path depends on the SDK; confirm on Day 0 item 6).

**CLAUDE.md snippet to ship in the README:**

```
Before changing any Flagsmith flag, segment override or rollout, call flagproof_verify_change.
Never apply a change whose verdict is VIOLATED. If VIOLATED, read the witness and revise.
You cannot approve invariants; propose them with flagproof_propose_invariant and open a PR.
```

## 5. GitHub Action usage (copy-paste in README)

```yaml
name: flagproof
on:
  pull_request:
    paths: ["flagproof.yaml", "fixes/**"]
jobs:
  check:
    runs-on: ubuntu-latest
    permissions: {contents: read, pull-requests: write}
    steps:
      - uses: actions/checkout@v4
        with: {fetch-depth: 0}
      - uses: <org>/flagproof@v0.1.0
        with:
          environment: demo
          server-key: ${{ secrets.FLAGSMITH_SERVER_KEY }}
```

Apply workflow template in `docs/apply-workflow.yml` (uses GitHub Environment `flagsmith-prod`).

## 6. Hackathon submission pack (finish by Nov 29 17:00 IST)

| Item | Source | Done check |
|---|---|---|
| Repo link (public, MIT, README) | this repo | opens logged-out |
| Demo video (about 3 minutes; confirm length limit on Day 0 item 7) | `demo/record.md` | plays logged-out, audio clear, shows witness + replay + proved fix + human approval + agent loop |
| Backup video take | recorded Nov 28 | stored locally |
| Project description | `README.md` summary, 150 words | |
| "How we use Flagsmith" slide/section | README section "Flagsmith features used" | lists: environment document, segments with nested rules, overrides and priority, multivariate, percentage split, identity overrides, the flag engine as oracle, Management API, webhooks, MCP |
| AI-use disclosure (if the rules require it) | README section "AI use" | matches hackathon FAQ |
| Team and contact | README | |
| Track selection: Track 02 | submission form | |
| Sample report | `docs/sample-report.html` | opens offline |

Submission format is unknown until Day 0 item 7; adapt this table to the form.

## 7. README structure

1. One-line tagline and a 20-second GIF of the witness card.
2. The problem in three sentences ("preview says safe; one user in ten thousand disagrees").
3. 60-second quickstart (section 2).
4. How it works: diagram, the invariant example, the witness, the replay.
5. The trust story: replay, parity, coverage, deterministic core, "LLM proposes, solver disposes, human signs".
6. Agent boundary table (`security-privacy.md` section 4).
7. Interfaces: CLI, MCP, Action, watcher.
8. Flagsmith features used.
9. Limits (`security-privacy.md` section 7) and what is unverified.
10. Related work, stated neutrally: sample-based previews and approval gateways solve a different half; Flagproof verifies rule state.
11. AI use and license.

Do not name or criticise other entries in the README or video.

## 8. Assumptions and open items

- PyPI name availability (A4); GitHub org/user placeholder `<org>` is filled at repo creation.
- `uvx` is available on the judge's machine; the README also gives the `pip install` path.
- Docker image is out of scope for the hackathon (Tier 3 at most).

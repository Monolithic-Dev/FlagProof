# Flagproof — Data Model

No database. State is files and in-memory pydantic models. Names are canonical (`architecture.md` section 7).

## 1. Storage map

| Data | Location | Written by | Notes |
|---|---|---|---|
| Invariants and keeps | `flagproof.yaml` | humans (PR) | protected by CODEOWNERS |
| Agent drafts | `proposals/*.yaml` | Policy Writer | unprotected on purpose |
| Fix plans | `fixes/P-xxxx.yaml` | `flagproof fix` / Fixer | merged by humans, applied by CI |
| Findings | `out/findings.json` | `verify`, `diff`, `lint` | machine output |
| Report | `out/report.html` | report renderer | witness cards, offline |
| Parity bugs | `out/parity_bugs.jsonl` | replay | UNCONFIRMED witnesses |
| Audit log | `.flagproof/audit.jsonl` | every command that reads or writes | append-only |
| Watcher state | `.flagproof/state.json` | watcher | last good hash, last alert |
| Document snapshot | `.flagproof/snapshots/<sha>.json` | watcher | last 20 kept |

## 2. ConfigModel (normalised view of the environment document)

All raw-shape knowledge lives in `config/model.py::from_environment_document`. Everything else uses these models.

```python
class Condition(BaseModel):
    id: str                      # stable: f"{segment_id}.{path}.{index}"
    operator: str                # EQUAL, NOT_EQUAL, GREATER_THAN, ..., PERCENTAGE_SPLIT, ...
    property: str | None         # trait name; None for PERCENTAGE_SPLIT
    value: str                   # raw string from the document

class Rule(BaseModel):
    type: Literal["ALL", "ANY", "NONE"]
    conditions: list[Condition]
    rules: list["Rule"]          # nested

class Segment(BaseModel):
    id: int
    name: str
    rules: list[Rule]            # top-level rules are ANDed

class FeatureValue(BaseModel):
    enabled: bool
    value: str | int | bool | None     # explicit value; None for pure boolean flags
    allocations: dict[str, float] | None  # variant value -> percentage (multivariate), sums <= 100

class SegmentOverride(BaseModel):
    segment_id: int
    priority: int                # lower wins
    state: FeatureValue

class IdentityOverride(BaseModel):
    identifier_hash: str         # sha256 of identifier; raw identifier never stored
    state: FeatureValue

class Feature(BaseModel):
    id: int
    name: str
    kind: Literal["boolean", "multivariate", "string", "int"]
    values: list[str]            # possible values (variants), [] for boolean
    default: FeatureValue
    state_id: int                # hash key for multivariate allocation
    overrides: list[SegmentOverride]
    identity_overrides: list[IdentityOverride]
    prerequisites: list["Prerequisite"]   # empty unless FR-25 is available

class Prerequisite(BaseModel):
    feature: str
    must_be_enabled: bool = True
    must_serve: str | None = None

class ConfigModel(BaseModel):
    environment: str             # environment name
    environment_key_hash: str    # sha256 of the key; raw key never stored
    config_sha256: str           # "sha256:<hex>" of canonical JSON of the raw document
    features: dict[str, Feature]
    segments: dict[int, Segment]
    raw: dict                    # raw document for replay; excluded from serialization
```

`identity_overrides` hold only hashed identifiers in `ConfigModel`. Replay uses `raw`, never the hashed list.

## 3. Invariant models (`invariants/schema.py`)

```python
class UserAtom(BaseModel):  user: dict[str, dict[str, object]]
class FeatureAtom(BaseModel):
    feature: str
    enabled: bool | None = None
    serves: str | int | bool | None = None
    serves_not: str | int | bool | None = None
Expr = FeatureAtom | UserAtom | AllExpr | AnyExpr | NotExpr

class Invariant(BaseModel):
    id: str; description: str; severity: Severity
    never: Expr | None = None
    implies: ImpliesExpr | None = None     # exactly one of never/implies

class Keep(BaseModel):
    id: str; description: str
    mode: Literal["preserve", "absolute"] = "preserve"
    population: Expr
    expect: Expr

class InvariantFile(BaseModel):
    version: Literal[1]; environment: str
    traits: dict[str, TraitSpec]
    invariants: list[Invariant]; keeps: list[Keep] = []
```

## 4. Action DSL (`actions/model.py`)

Shared by change files, fix plans, the Fixer agent output and the applier.

```python
class ServeState(BaseModel):
    enabled: bool
    value: str | int | bool | None = None

class SetEnvironmentDefault(BaseModel):
    kind: Literal["set_environment_default"]
    feature: str; serve: ServeState

class SetSegmentOverride(BaseModel):
    kind: Literal["set_segment_override"]
    feature: str; segment: str          # segment name
    serve: ServeState
    priority: int | Literal["top", "bottom"] = "top"

class RemoveSegmentOverride(BaseModel):
    kind: Literal["remove_segment_override"]
    feature: str; segment: str

class SetOverridePriority(BaseModel):
    kind: Literal["set_override_priority"]
    feature: str; segment: str
    priority: int | Literal["top", "bottom"]

class AddSegmentCondition(BaseModel):
    kind: Literal["add_segment_condition"]
    segment: str
    operator: str; property: str | None; value: str
    # added to the segment's top-level ALL rule; affects every feature using the segment

class SetConditionValue(BaseModel):
    kind: Literal["set_condition_value"]
    segment: str
    operator: str                      # selects the condition to change, e.g. PERCENTAGE_SPLIT
    property: str | None = None        # needed when the segment has several conditions with that operator
    value: str
    # valid in change files and fix plans; NOT offered to the Fixer agent in v1
    # (used for "raise the beta_pro split from 30 to 50" in the agent demo scene)

class AddPrerequisite(BaseModel):
    kind: Literal["add_prerequisite"]
    feature: str; requires: str
    must_serve: str | None = None
```

Segments and features are referenced by **name** in the DSL (human-readable in PRs); the applier resolves names to IDs. Names must be unique within the environment/project; otherwise exit 3.

## 5. Findings and proofs

```python
class Coverage(BaseModel):
    rules_total: int
    rules_supported: int
    unsupported: list[UnsupportedRule]

class Witness(BaseModel):
    traits: dict[str, str | int | float | bool]
    identifier: str | None               # fp-witness-000123; None if unrealised
    buckets: dict[str, BucketNote]       # key -> {value: float, cell: [lo, hi], rule: str}
    served: dict[str, ServeState]        # per relevant feature, from the real engine

class Finding(BaseModel):
    id: str                              # F-0001
    kind: Literal["invariant", "change", "lint", "keep", "parity_bug"]
    invariant_id: str | None
    keep_id: str | None
    verdict: Literal["PROVED", "VIOLATED", "UNKNOWN"]
    status: Literal["CONFIRMED", "UNCONFIRMED"] | None   # None for PROVED
    reason: str | None                   # timeout | unsupported_rule | model_mismatch | solver_error | unrealised_bucket
    severity: Severity
    witness: Witness | None
    explanation: str | None              # LLM text allowed, display only, marked "AI-written"
    coverage: Coverage
    config_sha256: str
    created_at: str                      # ISO 8601 UTC

class LintFinding(BaseModel):
    id: str
    lint: Literal["shadowed_override", "unreachable_variant", "impossible_segment"]
    feature: str | None; segment: str | None; variant: str | None
    detail: str
```

`findings.json` top level:

```json
{
  "schema": "flagproof.findings/1",
  "environment": "demo",
  "config_sha256": "sha256:...",
  "generated_at": "2026-11-26T10:00:00Z",
  "summary": {"proved": 2, "violated": 1, "unknown": 0},
  "coverage": {"rules_total": 14, "rules_supported": 14, "unsupported": []},
  "findings": [],
  "lint": [],
  "tool": {"name": "flagproof", "version": "0.1.0", "engine_version": "...", "z3_version": "..."}
}
```

## 6. Fix plan file (`fixes/P-xxxx.yaml`)

```yaml
version: 1
plan_id: P-0001
environment: demo
for_findings: [F-0001]
created_by: flagproof-fixer        # or "template"
status: PROPOSED                   # PROPOSED | APPLIED | ROLLED_BACK
actions:
  - kind: set_segment_override
    feature: new_pricing
    segment: eu_legacy_retired
    serve: {enabled: true, value: control}
    priority: top
proof:
  invariants_checked: [I-001, I-002, I-003]
  result: PROVED
  keeps_checked: [K-001, K-002]
  coverage: {rules_total: 14, rules_supported: 14}
  config_sha256: "sha256:..."      # hash of the document the proof was made against
rollback:
  - kind: remove_segment_override
    feature: new_pricing
    segment: eu_legacy_retired
```

Rules: `proof.config_sha256` is advisory (stale detection). The plan file's `status` field is also advisory (recorded in `.flagproof/audit.jsonl` and workflow summaries rather than committed back to protected `main`). The applier **re-proves**; it never trusts the file's proof. `rollback` is generated by `actions/apply_memory.py::inverse(actions, before_config)` and also re-checked (applying rollback to the post-state must reproduce the pre-state, tested).

## 7. Audit log entry (`.flagproof/audit.jsonl`)

One JSON object per line:

```json
{"ts":"2026-11-26T10:00:00Z","actor":"cli|mcp|watch|apply|agent","command":"verify","environment":"demo",
 "config_sha256":"sha256:...","result":"VIOLATED","finding_ids":["F-0001"],"exit_code":1,
 "write":false,"detail":{}}
```

No keys, no identifiers. `write: true` only for `apply` and rollback entries.

## 8. Watcher state (`.flagproof/state.json`)

```json
{"last_good_sha256":"sha256:...","last_checked_at":"...","last_alert_sha256":"sha256:...",
 "consecutive_fetch_failures":0,"open_draft_prs":{"F-0007":"https://github.com/.../pull/12"}}
```

## 9. Demo configuration (the fixed demo data)

Environment `demo`. Frozen in `demo/environment-document.json`; `demo/seed_demo.py` recreates it in a real project.

**Features**

| Feature | Kind | Values | Default | Notes |
|---|---|---|---|---|
| `new_pricing` | multivariate | `control`, `B` | enabled, `control`, B at 0% | |
| `legacy_tax_rules` | boolean | n/a | enabled | |
| `bulk_discount` | boolean | n/a | disabled | |
| `recs_v2` | boolean | n/a | disabled | |
| `checkout_cta` | multivariate | `default`, `upgrade`, `urgency` | enabled, `default`; `upgrade` 0%, `urgency` 0% | `urgency` never served |

**Segments (14 rules in total)**

| Segment | Rule | Rules |
|---|---|---|
| `beta_pro` | ALL: `plan EQUAL pro`; `PERCENTAGE_SPLIT <= 30` | 2 |
| `eu_legacy_retired` | ALL: `region EQUAL EU`; `signup_year LESS_THAN 2022`; `app_build GREATER_THAN_INCLUSIVE 420` | 3 |
| `eu_users` | ALL: `region EQUAL EU` | 1 |
| `mobile_modern` | ALL: `app_build GREATER_THAN_INCLUSIVE 400` | 1 |
| `free_tier` | ALL: `plan IN free,trial` | 1 |
| `employee` | ALL: `is_internal EQUAL true` | 1 |
| `high_value` | ALL: `plan EQUAL enterprise`; `seats GREATER_THAN_INCLUSIVE 50` | 2 |
| `new_signups` | ALL: `signup_year GREATER_THAN_INCLUSIVE 2025` | 1 |
| `kr_beta` | ANY: `region EQUAL KR`; `region EQUAL JP` | 2 |

**Overrides (priority 1 wins)**

| Feature | P1 | P2 | P3 | P4 |
|---|---|---|---|---|
| `new_pricing` | `beta_pro` → enabled, `B` | | | |
| `legacy_tax_rules` | `eu_legacy_retired` → disabled | | | |
| `bulk_discount` | `high_value` → enabled | `eu_users` → disabled | `new_signups` → enabled | |
| `recs_v2` | `mobile_modern` → enabled | `eu_legacy_retired` → disabled (**shadowed**: its rules imply `app_build >= 420`, so `mobile_modern` always matches first) | `kr_beta` → enabled | `employee` → enabled |
| `checkout_cta` | `free_tier` → enabled, `upgrade` | | | |

**Expected results (used by tests and the video)**

| Item | Expected |
|---|---|
| I-001 | `VIOLATED`; witness traits `{region: EU, plan: pro, signup_year: 2021, app_build: 430}` (the solver may return other values in the same region; the test asserts the *shape*: region EU, plan pro, signup_year < 2022, app_build ≥ 420, bucket for `beta_pro` ≤ 30) |
| I-002 | `PROVED` (high_value needs enterprise; `eu_users` outranks `new_signups`; default disabled) |
| I-003 | `PROVED` (zero-weight variant, no override serves `urgency`) |
| Lint | 1 shadowed override (`recs_v2` / `eu_legacy_retired`), 1 unreachable variant (`checkout_cta` / `urgency`), 0 impossible segments |
| Fix candidates for F-0001 | C1 `set_segment_override` `new_pricing` / `eu_legacy_retired` → control, priority top: ACCEPTED. C2 `add_prerequisite` `new_pricing` requires `legacy_tax_rules`: ACCEPTED if FR-25 available, else omitted. C3 `add_segment_condition` `beta_pro` + `region NOT_EQUAL EU`: REJECTED (violates K-002) |
| Roster sample (`demo/sample_check.py`) | 2,000 users, 0 forbidden states (the roster contains no EU pro pre-2022 build ≥ 420 user) |
| Agent change (`demo/agent_rollout_change.json`) | raises `beta_pro` split from 30 to 50: still VIOLATED, witness differs; used in the agent-loop scene |
| Watcher change (`demo/environment-document.after-dashboard-edit.json`) | a dashboard edit moves the `new_signups` override of `bulk_discount` to priority 1 (above `eu_users`). I-002 becomes `VIOLATED`; witness shape: region EU, plan free, signup_year ≥ 2025. Validated by `tests/e2e/test_watcher.py` |

## 10. Assumptions and open items

- The watcher scene's edit (section 9) is validated in `tests/e2e/test_watcher.py` before filming.
- `IdentityOverride.identifier_hash` protects identifiers in logs; replay needs the raw document, which stays in memory and is not logged.
- Multivariate `allocations` shape depends on Day 0 item 1.

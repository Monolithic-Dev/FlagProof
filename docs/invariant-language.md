# Flagproof — Invariant Language

The human-owned rules file, `flagproof.yaml`. This file is the contract between the humans (who sign) and the solver (who checks). Only humans change it (CODEOWNERS). Agents may only write drafts to `proposals/`.

## 1. File shape

```yaml
version: 1
environment: demo

traits:                      # declared user traits and their types
  region:       {type: string}
  plan:         {type: string}
  signup_year:  {type: int}
  app_build:    {type: int}
  is_internal:  {type: bool}
  seats:        {type: int}

invariants:
  - id: I-001
    description: "Never serve new_pricing=B while legacy_tax_rules is off (tax mismatch)."
    severity: critical
    never:
      all:
        - {feature: new_pricing, serves: B}
        - {feature: legacy_tax_rules, enabled: false}

  - id: I-002
    description: "EU free-plan users never get the bulk discount (regulatory)."
    severity: high
    never:
      all:
        - {user: {region: {equals: EU}}}
        - {user: {plan: {equals: free}}}
        - {feature: bulk_discount, enabled: true}

  - id: I-003
    description: "checkout_cta must never serve the unfinished 'urgency' variant."
    severity: medium
    never:
      feature: checkout_cta
      serves: urgency

keeps:
  - id: K-001
    description: "Non-EU pro users who get B today must still get B."
    mode: preserve
    population:
      all:
        - {user: {plan: {equals: pro}}}
        - {user: {region: {not_equals: EU}}}
    expect: {feature: new_pricing, serves: B}

  - id: K-002
    description: "EU pro users who signed up in 2022 or later and get B today must still get B."
    mode: preserve
    population:
      all:
        - {user: {plan: {equals: pro}}}
        - {user: {region: {equals: EU}}}
        - {user: {signup_year: {gte: 2022}}}
    expect: {feature: new_pricing, serves: B}
```

## 2. Grammar

### 2.1 Top level

| Key | Type | Required | Notes |
|---|---|---|---|
| `version` | int | yes | must be `1` |
| `environment` | string | yes | the Flagsmith environment name this file is for; `verify` refuses to run against another environment without `--environment` override |
| `traits` | map name → `{type, allowed_values?}` | yes | `type` in `string`, `int`, `float`, `bool`. `allowed_values` (list) closes a string domain and enables CONTAINS support |
| `invariants` | list | yes (may be empty) | |
| `keeps` | list | no | |

### 2.2 Invariant

| Key | Type | Required | Notes |
|---|---|---|---|
| `id` | `I-\d{3}` | yes | unique |
| `description` | string | yes | shown on cards; max 200 chars |
| `severity` | `critical`\|`high`\|`medium`\|`low` | yes | |
| exactly one of `never` / `implies` | expr | yes | |

- `never: <expr>`: no user may satisfy `expr`. Solver asks SAT of `expr`.
- `implies: {if: <expr>, then: <expr>}`: for every user, `if → then`. Equivalent to `never: all: [if, not: then]`; kept as sugar because it reads naturally.

### 2.3 Expression

```
expr  := atom | {all: [expr+]} | {any: [expr+]} | {not: expr}
atom  := {feature: NAME, enabled: BOOL}
       | {feature: NAME, serves: VALUE}          # implies the feature is enabled for that user
       | {feature: NAME, serves_not: VALUE}      # enabled and value != VALUE
       | {user: {TRAIT: {OP: VALUE}}}            # one or more traits in one map = all must hold
```

User operators: `equals`, `not_equals`, `gt`, `gte`, `lt`, `lte`, `in` (list), `is_set` (bool), `modulo: [divisor, remainder]`.

- `serves: V` means `enabled[f] ∧ value[f] == V`. For a boolean feature with no value, use `enabled`.
- Referencing an unknown feature or trait, or a value that is not among the feature's values, is a **validation error** (exit 3) with a line number.
- A user atom on a trait not declared in `traits:` is a validation error.

### 2.4 Keep

| Key | Type | Required | Notes |
|---|---|---|---|
| `id` | `K-\d{3}` | yes | |
| `description` | string | yes | |
| `mode` | `preserve`\|`absolute` | no (default `preserve`) | |
| `population` | expr over user atoms only | yes | |

The optional `--roster` file accepts either the original list of trait objects or weighted entries
of the form `{traits: {...}, weight: 2.5}`. Findings retain the raw match count and additionally
report the weighted population share when weights are supplied (or default to weight `1`).
| `expect` | expr | yes | |

Semantics:

- **preserve**: for every user in `population` who currently satisfies `expect`, the changed config must still satisfy `expect`. Checked as UNSAT of `population ∧ expect(old) ∧ ¬expect(new)`.
- **absolute**: for every user in `population`, the changed config satisfies `expect`. Checked as UNSAT of `population ∧ ¬expect(new)`.

Keeps are not checked by `verify` (they are about changes). They are checked by `diff` and by fix proving. `verify --keeps` additionally checks `absolute` keeps against the current config.

## 3. Validation rules (exit code 3 on failure)

1. YAML parses; `version == 1`.
2. IDs unique and well-formed.
3. All referenced features exist in the document and values exist in their value sets (features with free-form string values accept any string and produce a warning).
4. All referenced traits are declared.
5. `severity` valid; `description` length ≤ 200.
6. At most 200 invariants and 200 keeps (guards solver time).
7. `environment` matches the loaded environment (name or key) unless overridden.
8. Expressions nest at most 6 levels deep.

Errors print `flagproof.yaml:LINE: message`.

## 4. Compilation

`invariants/compile.py` turns an expr into a Z3 Bool over an `Encoding` (see `solver-encoding.md`), and also provides `eval_concrete(expr, user, served_state)` for replay checks.

| Atom | Z3 term |
|---|---|
| `{feature: f, enabled: true}` | `enabled[f]` |
| `{feature: f, enabled: false}` | `Not(enabled[f])` |
| `{feature: f, serves: V}` | `And(enabled[f], value[f] == V)` |
| `{feature: f, serves_not: V}` | `And(enabled[f], value[f] != V)` |
| `{user: {t: {equals: x}}}` | `isset[t] ∧ val[t] == x` (same as the condition encoding) |

## 5. Proposals (agent drafts)

The Policy Writer writes `proposals/<slug>.yaml` containing one invariant (or keep) in the same grammar plus metadata:

```yaml
proposed_by: policy-writer
source_text: "Never show beta features to EU free users"
status: DRAFT
invariants:
  - id: I-004          # placeholder; the human assigns the final ID in the PR
    description: ...
    severity: high
    never: ...
```

A draft is never read by `verify`. A human copies it into `flagproof.yaml` in a PR. The Action fails any PR where an agent identity edits `flagproof.yaml` (checks commit author against `proposals/` bot allowlist; see `security-privacy.md` S-05).

## 6. Examples of useful invariants (for the Policy Writer prompt and the README)

```yaml
# Regulatory: no marketing experiment for under-consent users
- id: I-010
  severity: critical
  description: "Users without consent never see personalised recs."
  never:
    all:
      - {user: {consent: {equals: false}}}
      - {feature: recs_v2, enabled: true}

# Dependency: B pricing requires modern app builds
- id: I-011
  severity: high
  description: "new_pricing=B only on app builds >= 420."
  implies:
    if: {feature: new_pricing, serves: B}
    then: {user: {app_build: {gte: 420}}}
```

## 7. Assumptions and open items

- A single environment per `flagproof.yaml` in the hackathon version; multi-environment is out of scope.
- The `modulo` user operator mirrors the Flagsmith segment operator and uses the same `divisor|remainder` semantics.
- Features with free-form string values (no declared value set) cannot have `serves` values validated; the parser only warns.

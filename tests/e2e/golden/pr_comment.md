<!-- flagproof -->
### Flagproof · env `demo` · config `bef190d9b443`
**Result: ✖ 1 violated · ✔ 2 proved · ? 0 unknown** · coverage 14/14 rules

| | Invariant | Severity | Result |
|---|---|---|---|
| ✖ | I-001 Never serve new_pricing=B while legacy_tax_rules is off (tax mismatch). | critical | VIOLATED (confirmed by the Flagsmith engine) |
| ✔ | I-002 EU free-plan users never get the bulk discount (regulatory). | high | PROVED for every possible user |
| ✔ | I-003 checkout_cta must never serve the unfinished 'urgency' variant. | medium | PROVED for every possible user |

<details><summary>Witness for I-001</summary>

`app_build=420 plan=pro region=EU signup_year=2021` · `fp-witness-000004`
</details>

Plan P-0001 · ✔ proved I-001, I-002, I-003 · ✔ keeps K-001, K-002 preserved · re-proved against the live environment just now.

Full report attached as the `flagproof-report` artifact.

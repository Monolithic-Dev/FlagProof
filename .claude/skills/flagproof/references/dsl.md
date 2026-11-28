# Flagproof Action DSL Reference

Top-level `Change` payload passed to `flagproof_verify_change` or `flagproof diff --change`:

```json
{
  "environment": "demo",
  "actions": [
    {
      "kind": "set_segment_override",
      "feature": "new_pricing",
      "segment": "eu_legacy_retired",
      "serve": {"enabled": true, "value": "control"},
      "priority": "top"
    }
  ]
}
```

Supported `actions[].kind` values:
- `set_environment_default`: `{kind, feature, serve: {enabled, value}}`
- `set_segment_override`: `{kind, feature, segment, serve: {enabled, value}, priority: int | "top" | "bottom"}`
- `remove_segment_override`: `{kind, feature, segment}`
- `set_override_priority`: `{kind, feature, segment, priority}`
- `add_segment_condition`: `{kind, segment, operator, property, value}`
- `set_condition_value`: `{kind, segment, operator, value, property?}`
- `add_prerequisite`: `{kind, feature, prerequisite: {feature, must_be_enabled, must_serve?}}`

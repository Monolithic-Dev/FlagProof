"""User-facing UI copy, coverage sentences, modeling gaps, and error messages."""

from __future__ import annotations

MSG_NO_INVARIANTS = (
    "No invariants defined in flagproof.yaml. Nothing to prove. "
    'Try: flagproof propose-invariant "..."'
)
MSG_MISSING_KEY = (
    'Set FLAGSMITH_SERVER_KEY (a server-side key starting with "ser.") or pass --document FILE.'
)
MSG_CLIENT_KEY = (
    'That looks like a client-side key. The environment document needs a server-side key ("ser.").'
)
MSG_LLM_UNAVAILABLE = "AI features are off (no ANTHROPIC_API_KEY). Using deterministic fixes only."
MSG_NO_FIX_FOUND = "No automatic fix found; see witness"
MSG_V2_NOT_SUPPORTED = (
    "This environment uses feature versioning v2, which apply does not support yet."
)

REPORT_OFFLINE_FOOTER = (
    "Generated offline. No data left this machine except as described in the README."
)

MODELLING_GAPS: tuple[str, ...] = (
    "Identity overrides are not covered by default.",
    "Experiments' system segments are not modelled unless present in the document.",
    "Flagsmith transforms outside the env document (Edge Proxy, SDKs) are out of scope.",
    "Time-based behaviour is out of scope.",
)

MCP_INSTRUCTIONS = (
    "Before changing any Flagsmith flag, call flagproof_verify_change. "
    "Check verdict, tier, and receipt_id on PROVED diffs and quote them for sign-off. "
    "Never apply a change whose verdict is VIOLATED. "
    "If it is VIOLATED, read the witness, revise, and call again. "
    "You cannot approve invariants."
)

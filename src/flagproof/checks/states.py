"""Reachable feature-state delta analysis between base and modified configs."""

from __future__ import annotations

from pydantic import BaseModel, Field

from flagproof.config.model import ServeState
from flagproof.solver.encode import Encoding
from flagproof.solver.queries import reachable_states


class StateDelta(BaseModel):
    """States added or removed across tracked features after a change."""

    added: list[dict[str, ServeState]] = Field(default_factory=list)
    removed: list[dict[str, ServeState]] = Field(default_factory=list)
    truncated: bool = False


def _state_signature(
    state: dict[str, ServeState],
    features: list[str],
) -> tuple[tuple[str, bool, str | int | bool | None], ...]:
    return tuple((f, state[f].enabled, state[f].value) for f in features)


def _sig_sort_key(
    sig: tuple[tuple[str, bool, str | int | bool | None], ...],
) -> tuple[tuple[str, bool, str], ...]:
    return tuple((f, en, "" if v is None else str(v)) for f, en, v in sig)


def state_delta(
    base_enc: Encoding,
    new_enc: Encoding,
    features: list[str],
) -> StateDelta:
    """Compute reachable feature-state combinations added and removed by a change."""
    tracked = sorted(
        f for f in set(features) if f in base_enc.config.features and f in new_enc.config.features
    )
    if not tracked:
        return StateDelta()

    base_rs = reachable_states(base_enc, tracked)
    new_rs = reachable_states(new_enc, tracked)

    base_by_sig = {_state_signature(s, tracked): s for s in base_rs.states}
    new_by_sig = {_state_signature(s, tracked): s for s in new_rs.states}

    added = [
        new_by_sig[sig] for sig in sorted(new_by_sig, key=_sig_sort_key) if sig not in base_by_sig
    ]
    removed = [
        base_by_sig[sig] for sig in sorted(base_by_sig, key=_sig_sort_key) if sig not in new_by_sig
    ]
    return StateDelta(
        added=added,
        removed=removed,
        truncated=base_rs.truncated or new_rs.truncated,
    )

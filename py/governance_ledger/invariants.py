"""Small, reusable invariant predicates for governance-ledger consumers."""
from __future__ import annotations

from typing import Iterable

from .contracts import Event, LedgerError


def can_satisfy_production_gate(event: Event) -> bool:
    """Return true only for a committed, authorized production event.

    Synthetic and quarantine rows are evidence about tests or containment;
    they can never satisfy a real production gate even when their content is
    byte-for-byte identical to a production row.
    """

    return (
        event.event_class == "production"
        and event.state == "COMMITTED"
        and bool(event.auth_ref)
    )


def production_only(events: Iterable[Event]) -> list[Event]:
    return [event for event in events if can_satisfy_production_gate(event)]


def require_production_gate(event: Event) -> None:
    if not can_satisfy_production_gate(event):
        raise LedgerError(
            f"event {event.op_id} 不满足生产门："
            f"class={event.event_class}, state={event.state}, auth_ref={event.auth_ref!r}"
        )


def external_transition_allowed(before: str, after: str) -> bool:
    if before == "APPLYING":
        return after in ("UNKNOWN", "COMMITTED", "ABORTED")
    if before == "UNKNOWN":
        return after in ("COMMITTED", "ABORTED")
    return False

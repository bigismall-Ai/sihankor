"""Export real I1 ledger events as immutable I2 event packages."""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from governance_ledger import Event, Ledger

from .contracts import (
    Checkpoint,
    DecisionClaim,
    EventCategory,
    EventPackage,
    EventRecord,
    EventRef,
    Inventory,
    InventoryEntry,
)
from .freeze import ensure_active
from .pages import event_payload, serialize_event_page


DecisionClaims = (
    Mapping[EventRef | tuple[str, int], Sequence[DecisionClaim]]
    | Callable[[Event], Sequence[DecisionClaim]]
)


def _claims_for_event(
    event: Event,
    ref: EventRef,
    decision_claims: DecisionClaims | None,
) -> tuple[DecisionClaim, ...]:
    if decision_claims is None:
        return ()
    if callable(decision_claims):
        selected = decision_claims(event)
    else:
        selected = decision_claims.get(
            ref, decision_claims.get((ref.stream, ref.seq), ())
        )
    claims = tuple(selected)
    if any(not isinstance(claim, DecisionClaim) for claim in claims):
        raise TypeError("decision claim projection must return DecisionClaim values")
    return claims


class LedgerPackageExporter:
    """Read-only adapter from ``governance_ledger.Ledger`` to I2 packages."""

    def __init__(self, ledger: Ledger, freezer: object) -> None:
        self.ledger = ledger
        self.freezer = freezer

    def export(
        self,
        package_ref: str,
        *,
        stream: str | None = None,
        after_seq: int = 0,
        checkpoint: Checkpoint | None = None,
        decision_claims: DecisionClaims | None = None,
    ) -> EventPackage:
        """Export ``Ledger.read`` results using deterministic page bytes."""

        if not isinstance(package_ref, str) or not package_ref:
            raise ValueError("package_ref must be a non-empty string")
        ensure_active(self.freezer)
        events = self.ledger.read(stream=stream, after_seq=after_seq)
        records: list[EventRecord] = []
        for event in events:
            ref = EventRef(event.stream, event.seq)
            records.append(
                EventRecord(
                    stream=event.stream,
                    seq=event.seq,
                    op_id=event.op_id,
                    category=EventCategory(event.event_class),
                    parent_refs=tuple(
                        EventRef(*self._split_parent(parent))
                        for parent in event.parents
                    ),
                    payload_bytes=self._payload_bytes(event),
                    page_bytes=serialize_event_page(event),
                    decision_claims=_claims_for_event(
                        event, ref, decision_claims
                    ),
                )
            )
        inventory = Inventory(
            inventory_ref=f"inventory:{package_ref}",
            device_id=self.ledger.writer_id,
            entries=tuple(
                InventoryEntry(
                    event_ref=record.ref,
                    byte_length=len(record.page_bytes),
                    parent_refs=record.parent_refs,
                    locator=f"records/{record.stream}/{record.seq}.bin",
                )
                for record in records
            ),
            complete=True,
        )
        package = EventPackage(
            schema_version="i2-event-package/v1",
            package_ref=package_ref,
            device_id=self.ledger.writer_id,
            inventory=inventory,
            records=tuple(records),
            checkpoint=checkpoint,
            complete=True,
        )
        # A freeze that won the race while the read was in progress must not be
        # followed by a successful export.
        ensure_active(self.freezer)
        return package

    @staticmethod
    def _split_parent(parent: str) -> tuple[str, int]:
        stream, sep, seq_text = parent.rpartition(":")
        if not sep or not stream:
            raise ValueError(f"invalid I1 parent reference: {parent!r}")
        return stream, int(seq_text)

    @staticmethod
    def _payload_bytes(event: Event) -> bytes:
        # Use the same I1-compatible content encoding as the page serializer.
        return event_payload(event)[0]


def export_event_package(
    ledger: Ledger,
    freezer: object,
    package_ref: str,
    **kwargs: Any,
) -> EventPackage:
    """Convenience wrapper around :class:`LedgerPackageExporter`."""

    return LedgerPackageExporter(ledger, freezer).export(package_ref, **kwargs)


__all__ = ["DecisionClaims", "LedgerPackageExporter", "export_event_package"]

"""Real byte-for-byte reconciliation for I2 event packages."""
from __future__ import annotations

from dataclasses import dataclass

from .contracts import (
    EVENT_PACKAGE_SCHEMA,
    DecisionSlot,
    EventPackage,
    EventRecord,
    EventRef,
    Finding,
    FreezeController,
    FreezeFailed,
    FreezeReceipt,
    FreezeRequest,
    FreezeScope,
    ReconcileRequest,
    ReconcileState,
    ReconciliationReport,
)
from .freeze import ensure_active


_PRIORITY = {
    ReconcileState.INCOMPLETE_PACKAGE: 0,
    ReconcileState.FORK_SAME_ID_DIFFERENT_BYTES: 1,
    ReconcileState.MISSING_PARENT: 2,
    ReconcileState.DECISION_SLOT_CONFLICT: 3,
}


@dataclass(frozen=True)
class _Analysis:
    findings: tuple[Finding, ...]
    freeze_request: FreezeRequest | None


def _package_problem(package: EventPackage, request: ReconcileRequest) -> str | None:
    if package.schema_version != EVENT_PACKAGE_SCHEMA:
        return "unsupported package schema"
    if not package.package_ref or not package.device_id:
        return "package identity is incomplete"
    if package.complete is not True:
        return "package is not declared complete"
    if package.inventory.complete is not True:
        return "inventory is not declared complete"
    if package.inventory.device_id != package.device_id:
        return "inventory device_id does not match package device_id"

    record_refs = [record.ref for record in package.records]
    if len(set(record_refs)) != len(record_refs):
        return "package contains duplicate event identities"
    entry_refs = [entry.event_ref for entry in package.inventory.entries]
    if len(set(entry_refs)) != len(entry_refs):
        return "inventory contains duplicate event identities"
    if set(record_refs) != set(entry_refs):
        return "inventory entries do not exactly cover package records"

    by_ref = {record.ref: record for record in package.records}
    for entry in package.inventory.entries:
        record = by_ref[entry.event_ref]
        if not record.page_bytes:
            return f"event {entry.event_ref!r} has no page bytes"
        if entry.byte_length != len(record.page_bytes):
            return f"event {entry.event_ref!r} byte_length does not match page_bytes"
        if entry.parent_refs != record.parent_refs:
            return f"event {entry.event_ref!r} inventory parents do not match record"
        if entry.event_ref in record.parent_refs:
            return f"event {entry.event_ref!r} is its own parent"

    checkpoint = package.checkpoint
    if checkpoint is not None:
        if checkpoint.device_id != package.device_id:
            return "checkpoint device_id does not match package device_id"
        if checkpoint not in request.checkpoints:
            return "package checkpoint was not supplied in the request"
        checkpoint_inventory = next(
            (
                inventory
                for inventory in request.checkpoint_inventories
                if inventory.inventory_ref == checkpoint.inventory_ref
            ),
            None,
        )
        if checkpoint_inventory is None:
            return "package checkpoint inventory was not supplied"
        if checkpoint_inventory.complete is not True:
            return "package checkpoint inventory is not complete"
        if checkpoint_inventory.device_id != checkpoint.device_id:
            return "checkpoint inventory device_id does not match checkpoint"
    return None


def _checkpoint_refs(request: ReconcileRequest) -> set[EventRef]:
    refs: set[EventRef] = set()
    for inventory in request.checkpoint_inventories:
        if inventory.complete:
            refs.update(entry.event_ref for entry in inventory.entries)
    return refs


def _all_records(request: ReconcileRequest) -> list[tuple[EventPackage, EventRecord]]:
    return [
        (package, record)
        for package in request.packages
        for record in package.records
    ]


def _fork_findings(
    records: list[tuple[EventPackage, EventRecord]],
) -> list[Finding]:
    variants: dict[EventRef, list[tuple[bytes, str]]] = {}
    for package, record in records:
        choices = variants.setdefault(record.ref, [])
        if not any(page_bytes == record.page_bytes for page_bytes, _ in choices):
            choices.append((record.page_bytes, package.package_ref))

    findings: list[Finding] = []
    for ref in sorted(variants, key=lambda item: (item.stream, item.seq)):
        choices = variants[ref]
        if len(choices) > 1:
            package_refs = ", ".join(package_ref for _, package_ref in choices)
            findings.append(
                Finding(
                    state=ReconcileState.FORK_SAME_ID_DIFFERENT_BYTES,
                    event_refs=(ref,),
                    detail=f"same event identity has different page_bytes: {package_refs}",
                )
            )
    return findings


def _missing_parent_findings(
    records: list[tuple[EventPackage, EventRecord]],
    known_refs: set[EventRef],
) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[tuple[EventRef, EventRef]] = set()
    for package, record in records:
        for parent in record.parent_refs:
            key = (record.ref, parent)
            if parent in known_refs or key in seen:
                continue
            seen.add(key)
            findings.append(
                Finding(
                    state=ReconcileState.MISSING_PARENT,
                    event_refs=(record.ref, parent),
                    detail=(
                        f"parent {parent!r} of {record.ref!r} is absent from "
                        f"package {package.package_ref!r} and complete checkpoint inventories"
                    ),
                )
            )
    return findings


def _decision_findings(
    records: list[tuple[EventPackage, EventRecord]],
) -> list[Finding]:
    claims_by_slot: dict[DecisionSlot, list[tuple[bytes, EventRef]]] = {}
    for _package, record in records:
        for claim in record.decision_claims:
            choices = claims_by_slot.setdefault(claim.slot, [])
            if not any(
                conclusion == claim.conclusion_bytes
                for conclusion, _ref in choices
            ):
                choices.append((claim.conclusion_bytes, record.ref))

    findings: list[Finding] = []
    for slot in sorted(
        claims_by_slot,
        key=lambda item: (item.entity_kind, item.entity_id, item.slot_name),
    ):
        choices = claims_by_slot[slot]
        if len(choices) > 1:
            findings.append(
                Finding(
                    state=ReconcileState.DECISION_SLOT_CONFLICT,
                    event_refs=tuple(
                        dict.fromkeys(ref for _conclusion, ref in choices)
                    ),
                    decision_slots=(slot,),
                    detail="same decision slot has different conclusion_bytes",
                )
            )
    return findings


def _freeze_request(
    findings: tuple[Finding, ...],
    incomplete_packages: tuple[EventPackage, ...],
) -> FreezeRequest | None:
    if not findings:
        return None
    primary = min(
        findings,
        key=lambda finding: _PRIORITY[finding.state],
    )
    primary_findings = tuple(
        finding for finding in findings if finding.state == primary.state
    )
    event_refs = tuple(
        dict.fromkeys(
            ref
            for finding in primary_findings
            for ref in finding.event_refs
        )
    )
    decision_slots = tuple(
        dict.fromkeys(
            slot
            for finding in primary_findings
            for slot in finding.decision_slots
        )
    )

    if primary.state == ReconcileState.INCOMPLETE_PACKAGE:
        package_ref = incomplete_packages[0].package_ref
        scope = FreezeScope("package", package_ref)
        if not event_refs:
            event_refs = tuple(
                record.ref for record in incomplete_packages[0].records
            )
    elif primary.state == ReconcileState.DECISION_SLOT_CONFLICT:
        slot = decision_slots[0]
        scope = FreezeScope("entity", f"{slot.entity_kind}:{slot.entity_id}")
    else:
        scope = FreezeScope("device", event_refs[0].stream)

    details = " | ".join(finding.detail for finding in primary_findings)
    return FreezeRequest(
        state=primary.state,
        scope=scope,
        event_refs=event_refs,
        decision_slots=decision_slots,
        reason=details or primary.state.value,
    )


def _analyze(request: ReconcileRequest) -> _Analysis:
    incomplete_packages: list[EventPackage] = []
    incomplete_findings: list[Finding] = []
    for package in request.packages:
        problem = _package_problem(package, request)
        if problem is not None:
            incomplete_packages.append(package)
            incomplete_findings.append(
                Finding(
                    state=ReconcileState.INCOMPLETE_PACKAGE,
                    event_refs=tuple(record.ref for record in package.records),
                    detail=f"{package.package_ref}: {problem}",
                )
            )
    if incomplete_findings:
        findings = tuple(incomplete_findings)
        return _Analysis(
            findings=findings,
            freeze_request=_freeze_request(findings, tuple(incomplete_packages)),
        )

    records = _all_records(request)
    known_refs = {record.ref for _package, record in records}
    known_refs.update(_checkpoint_refs(request))
    findings = tuple(
        _fork_findings(records)
        + _missing_parent_findings(records, known_refs)
        + _decision_findings(records)
    )
    return _Analysis(
        findings=findings,
        freeze_request=_freeze_request(findings, ()),
    )


class ByteReconciler:
    """Real reconciler: exact bytes, parent closure, and decision-slot checks."""

    def reconcile(
        self, request: ReconcileRequest, freezer: FreezeController
    ) -> ReconciliationReport:
        ensure_active(freezer)
        analysis = _analyze(request)
        if analysis.freeze_request is None:
            ensure_active(freezer)
            return ReconciliationReport(
                state=ReconcileState.IDENTICAL_REPLICA,
                frozen=False,
                findings=(),
                freeze_receipt=None,
            )

        try:
            receipt = freezer.freeze(analysis.freeze_request)
        except Exception as exc:
            raise FreezeFailed(f"required freeze was not confirmed: {exc}") from exc
        if not isinstance(receipt, FreezeReceipt) or not receipt.accepted:
            reason = getattr(receipt, "reason", "freeze receipt was not accepted")
            raise FreezeFailed(reason or "freeze receipt was not accepted")

        primary = min(
            analysis.findings,
            key=lambda finding: _PRIORITY[finding.state],
        )
        return ReconciliationReport(
            state=primary.state,
            frozen=True,
            findings=analysis.findings,
            freeze_receipt=receipt,
        )


__all__ = ["ByteReconciler"]

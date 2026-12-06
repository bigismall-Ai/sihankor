"""Team B adapters for Team A's not-yet-supplied I1 control ledger.

This module deliberately does not import or modify the ledger core.  Team A
must provide the four-method ``ControlLedger`` surface documented in
``docs/teamb-b32-device-controller.md``.  Missing or malformed authority data
fails closed; the replica freezer is never used as a fallback.

Production unfreeze remains disabled by the frozen contract constant.  The
adapter therefore returns an independent rejection receipt without calling the
control ledger for an unfreeze request.
"""
from __future__ import annotations

import os
from typing import Mapping, Protocol

from .canonical import canonical_base64
from .contracts import (
    CONTROL_REJECTION_RECEIPT_SCHEMA,
    LEDGER_CONTROL_AUTHORITY,
    PRODUCTION_UNFREEZE_ENABLED,
    V04_SCOPE,
    Checkpoint,
    CheckpointError,
    CheckpointReceipt,
    CheckpointRequest,
    ControlRejectionReceipt,
    ContractError,
    FreezeError,
    FreezeReceipt,
    FreezeRequest,
    FreezeStateUnavailable,
    IntegrationError,
    OpaqueRef,
)

DEVICE_CONTROL_ENV = "SIH_GOVERNANCE_V04_WIRING"
_ENABLED_VALUES = {"1", "true", "on", "yes"}


class ControlLedger(Protocol):
    """The minimum Team A authority surface required by these adapters."""

    def append_control(self, request: Mapping[str, object]) -> Mapping[str, object]:
        """Atomically apply one control request and return its receipt."""

    def read_control_state(self, device_id: str) -> Mapping[str, object]:
        """Return ``{"frozen": bool}`` from authoritative committed state."""

    def append_checkpoint(self, checkpoint: Mapping[str, object]) -> Mapping[str, object]:
        """Atomically write one I1 checkpoint and return its receipt."""

    def read_checkpoint(
        self, checkpoint_ref: Mapping[str, object], expected_device_id: str
    ) -> Mapping[str, object]:
        """Return one committed checkpoint, rejecting device mismatches."""


def device_control_enabled(environ: Mapping[str, str]) -> bool:
    """Read the shared opt-in switch; absence and other values mean off."""

    return environ.get(DEVICE_CONTROL_ENV, "").strip().lower() in _ENABLED_VALUES


def _mapping(value: object, error_type: type[IntegrationError], name: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise error_type(f"{name} must be a mapping")
    return value


def _call(
    ledger: ControlLedger,
    method: str,
    error_type: type[IntegrationError],
    *args: object,
) -> Mapping[str, object]:
    try:
        value = getattr(ledger, method)(*args)
    except TimeoutError:
        raise
    except error_type:
        raise
    except Exception as exc:
        raise error_type(f"control ledger {method} failed") from exc
    return _mapping(value, error_type, f"{method} result")


def _rejection(
    value: Mapping[str, object],
    *,
    error_type: type[IntegrationError],
) -> ControlRejectionReceipt:
    if value.get("accepted") is not False:
        raise error_type("control ledger did not return an explicit rejection")
    try:
        # Construct a fresh six-field value: no backend metadata can leak into
        # the public rejection shape or turn it into a success receipt.
        return ControlRejectionReceipt(
            schema_version=CONTROL_REJECTION_RECEIPT_SCHEMA,
            control_id=value["control_id"],
            action=value["action"],
            device_id=value["device_id"],
            reason_code=value["reason_code"],
            created_at=value["created_at"],
        )
    except (KeyError, ContractError, TypeError, ValueError) as exc:
        raise error_type("control ledger returned an invalid rejection") from exc


def _freeze_payload(request: FreezeRequest) -> dict[str, object]:
    return {
        "schema_version": request.schema_version,
        "control_id": request.control_id,
        "device_id": request.device_id,
        "action": request.action,
        "actor": request.actor,
        "reason": request.reason,
        "authorization_ref": request.authorization_ref,
        "event_refs": [ref.to_dict() for ref in request.event_refs],
        "decision_slots": [canonical_base64(slot) for slot in request.decision_slots],
        "scope": request.scope,
        "through_local_seq": request.through_local_seq,
        "inventory_ref": request.inventory_ref.to_dict() if request.inventory_ref else None,
        "checkpoint_ref": request.checkpoint_ref.to_dict() if request.checkpoint_ref else None,
    }


class DeviceControllerAdapter:
    """Adapt a Team A control ledger to the frozen ``DeviceController`` seam."""

    writer_id = LEDGER_CONTROL_AUTHORITY

    def __init__(self, control_ledger: ControlLedger) -> None:
        if control_ledger is None:
            raise FreezeError("I1 control ledger interface is required")
        for method in ("append_control", "read_control_state"):
            if not callable(getattr(control_ledger, method, None)):
                raise FreezeError(f"I1 control ledger interface missing {method}")
        self.control_ledger = control_ledger

    def _reject(self, request: FreezeRequest, reason_code: str) -> ControlRejectionReceipt:
        return ControlRejectionReceipt(
            schema_version=CONTROL_REJECTION_RECEIPT_SCHEMA,
            control_id=request.control_id,
            action=request.action,
            device_id=request.device_id,
            reason_code=reason_code,
            created_at="2026-12-06T00:00:00Z",
        )

    def freeze(self, request: FreezeRequest) -> FreezeReceipt | ControlRejectionReceipt:
        if type(request) is not FreezeRequest:
            raise FreezeError("invalid_request_type")
        if request.action != "freeze" or request.device_id != self.writer_id:
            return self._reject(request, "invalid_request")
        try:
            value = _call(self.control_ledger, "append_control", FreezeError, _freeze_payload(request))
        except TimeoutError:
            return self._reject(request, "timeout")
        except FreezeError:
            return self._reject(request, "freeze_unconfirmed")
        if value.get("accepted") is False:
            receipt = _rejection(
                value,
                error_type=FreezeError,
            )
            if (receipt.control_id, receipt.action, receipt.device_id) != (
                request.control_id,
                request.action,
                request.device_id,
            ):
                raise FreezeError("control ledger rejection binding mismatch")
            return receipt
        try:
            receipt = FreezeReceipt(
                schema_version=value["schema_version"],
                freeze_id=value["freeze_id"],
                device_id=value["device_id"],
                action=value["action"],
                authorization_ref=value.get("authorization_ref"),
                reason=value["reason"],
                accepted=value["accepted"],
                state=value["state"],
                reason_code=value["reason_code"],
                control_seq=value["control_seq"],
                created_at=value["created_at"],
            )
        except (KeyError, ContractError, TypeError, ValueError) as exc:
            raise FreezeError("control ledger returned an invalid freeze receipt") from exc
        if receipt.freeze_id != request.control_id or receipt.action != request.action:
            raise FreezeError("control ledger freeze receipt binding mismatch")
        if receipt.device_id != request.device_id or receipt.authorization_ref != request.authorization_ref:
            raise FreezeError("control ledger freeze receipt device/authorization mismatch")
        if receipt.reason != request.reason or receipt.state != "frozen":
            raise FreezeError("control ledger freeze receipt state mismatch")
        return receipt

    def unfreeze(self, request: FreezeRequest) -> FreezeReceipt | ControlRejectionReceipt:
        if type(request) is not FreezeRequest:
            raise FreezeError("invalid_request_type")
        if PRODUCTION_UNFREEZE_ENABLED is not False:
            raise FreezeError("production unfreeze policy changed without a new ruling")
        # No environment flag may override this frozen production guard.
        return self._reject(request, "authorization_required")

    def is_frozen(self) -> bool:
        try:
            value = _call(self.control_ledger, "read_control_state", FreezeStateUnavailable, self.writer_id)
        except TimeoutError as exc:
            raise FreezeStateUnavailable("control ledger read_control_state timed out") from exc
        frozen = value.get("frozen")
        if type(frozen) is not bool:
            raise FreezeStateUnavailable("control ledger returned invalid freeze state")
        return frozen


class CheckpointAuthorityAdapter:
    """Adapt Team A's single I1 authority to the checkpoint contract."""

    def __init__(self, control_ledger: ControlLedger) -> None:
        if control_ledger is None:
            raise CheckpointError("I1 control ledger interface is required")
        for method in ("append_checkpoint", "read_checkpoint"):
            if not callable(getattr(control_ledger, method, None)):
                raise CheckpointError(f"I1 control ledger interface missing {method}")
        self.control_ledger = control_ledger

    def _reject(self, request: CheckpointRequest, reason_code: str) -> ControlRejectionReceipt:
        return ControlRejectionReceipt(
            schema_version=CONTROL_REJECTION_RECEIPT_SCHEMA,
            control_id=f"checkpoint:{request.checkpoint_ref.local_id}",
            action="checkpoint",
            device_id=request.device_id,
            reason_code=reason_code,
            created_at="2026-12-06T00:00:00Z",
        )

    def write_checkpoint(
        self, request: CheckpointRequest
    ) -> CheckpointReceipt | ControlRejectionReceipt:
        if type(request) is not CheckpointRequest:
            raise CheckpointError("invalid_request_type")
        if request.device_id != LEDGER_CONTROL_AUTHORITY or request.scope != V04_SCOPE:
            raise CheckpointError("checkpoint authority binding mismatch")
        try:
            value = _call(
                self.control_ledger,
                "append_checkpoint",
                CheckpointError,
                {
                    "checkpoint_ref": request.checkpoint_ref.to_dict(),
                    "device_id": request.device_id,
                    "scope": request.scope,
                    "through_local_seq": request.through_local_seq,
                    "inventory_ref": request.inventory_ref.to_dict(),
                },
            )
        except TimeoutError:
            return self._reject(request, "timeout")
        except CheckpointError:
            return self._reject(request, "checkpoint_unconfirmed")
        if value.get("accepted") is False:
            receipt = _rejection(
                value,
                error_type=CheckpointError,
            )
            if receipt.control_id != f"checkpoint:{request.checkpoint_ref.local_id}" or receipt.action != "checkpoint" or receipt.device_id != request.device_id:
                raise CheckpointError("control ledger checkpoint rejection binding mismatch")
            return receipt
        try:
            receipt = CheckpointReceipt(
                schema_version=value["schema_version"],
                checkpoint_ref=OpaqueRef(**value["checkpoint_ref"]),
                device_id=value["device_id"],
                scope=value["scope"],
                through_local_seq=value["through_local_seq"],
                inventory_ref=OpaqueRef(**value["inventory_ref"]),
                accepted=value["accepted"],
                reason_code=value["reason_code"],
                control_seq=value["control_seq"],
                created_at=value["created_at"],
            )
        except (KeyError, ContractError, TypeError, ValueError) as exc:
            raise CheckpointError("control ledger returned an invalid checkpoint receipt") from exc
        if (
            receipt.checkpoint_ref != request.checkpoint_ref
            or receipt.inventory_ref != request.inventory_ref
            or receipt.device_id != request.device_id
            or receipt.scope != request.scope
            or receipt.through_local_seq != request.through_local_seq
        ):
            raise CheckpointError("control ledger checkpoint receipt binding mismatch")
        return receipt

    def read_checkpoint(self, checkpoint_ref: OpaqueRef, expected_device_id: str) -> Checkpoint:
        if type(checkpoint_ref) is not OpaqueRef:
            raise CheckpointError("invalid_ref_type")
        if expected_device_id != LEDGER_CONTROL_AUTHORITY:
            raise CheckpointError("checkpoint device mismatch")
        try:
            value = _call(
                self.control_ledger,
                "read_checkpoint",
                CheckpointError,
                checkpoint_ref.to_dict(),
                expected_device_id,
            )
        except TimeoutError as exc:
            raise CheckpointError("control ledger read_checkpoint timed out") from exc
        try:
            checkpoint = Checkpoint(
                schema_version=value["schema_version"],
                checkpoint_ref=OpaqueRef(**value["checkpoint_ref"]),
                device_id=value["device_id"],
                scope=value["scope"],
                through_local_seq=value["through_local_seq"],
                inventory_ref=OpaqueRef(**value["inventory_ref"]),
                control_seq=value["control_seq"],
                created_at=value["created_at"],
            )
        except (KeyError, ContractError, TypeError, ValueError) as exc:
            raise CheckpointError("control ledger returned an invalid checkpoint") from exc
        if checkpoint.checkpoint_ref != checkpoint_ref or checkpoint.device_id != expected_device_id:
            raise CheckpointError("control ledger checkpoint read binding mismatch")
        return checkpoint


def read_checkpoint(
    request: Mapping[str, object], i1_reader: CheckpointAuthorityAdapter
) -> dict[str, object]:
    """Resolve the I2 v2 read contract through the supplied I1 reader only.

    Unlike ``CheckpointAuthorityAdapter.read_checkpoint``, this public seam
    accepts a schema-shaped request rather than a caller-constructed reference.
    It never writes, repairs, backfills, or accepts checkpoint content.
    """

    if not isinstance(request, Mapping) or set(request) != {
        "schema_version",
        "checkpoint_ref",
        "expected_device_id",
    }:
        raise CheckpointError("invalid i2 read checkpoint request shape")
    if request["schema_version"] != "i2-read-checkpoint-request/v2":
        raise CheckpointError("unsupported i2 read checkpoint request schema")
    raw_ref = request["checkpoint_ref"]
    if not isinstance(raw_ref, Mapping) or set(raw_ref) != {"copy_id", "source_id", "local_id"}:
        raise CheckpointError("checkpoint_ref must be an opaque-ref mapping")
    ref_values = dict(raw_ref)
    for name, maximum in (("copy_id", 128), ("source_id", 128), ("local_id", 256)):
        value = ref_values[name]
        if (
            not isinstance(value, str)
            or not 1 <= len(value) <= maximum
            or any(ord(character) < 32 or ord(character) == 127 for character in value)
        ):
            raise CheckpointError(f"invalid checkpoint_ref {name}")
    device_id = request["expected_device_id"]
    if (
        not isinstance(device_id, str)
        or not 1 <= len(device_id) <= 128
        or any(ord(character) < 32 or ord(character) == 127 for character in device_id)
    ):
        raise CheckpointError("invalid expected_device_id")
    reader_method = getattr(i1_reader, "read_checkpoint", None)
    if not callable(reader_method):
        raise CheckpointError("i1_reader is required")
    checkpoint_ref = OpaqueRef(**ref_values)
    try:
        checkpoint = reader_method(checkpoint_ref, device_id)
    except CheckpointError:
        raise
    except Exception as exc:
        raise CheckpointError("i1 checkpoint read failed") from exc
    if type(checkpoint) is not Checkpoint:
        raise CheckpointError("i1_reader must return an authoritative Checkpoint")
    if checkpoint.checkpoint_ref != checkpoint_ref or checkpoint.device_id != device_id:
        raise CheckpointError("i1 checkpoint ref/device mismatch")
    return {
        "schema_version": "i2-read-checkpoint-result/v2",
        "authority": "i1",
        "checkpoint": checkpoint.to_dict(),
    }


def build_device_control_adapters(
    control_ledger: ControlLedger | None,
    *,
    environ: Mapping[str, str] | None = None,
) -> tuple[DeviceControllerAdapter, CheckpointAuthorityAdapter] | None:
    """Build both adapters only under the shared, default-off switch."""

    environment = environ if environ is not None else os.environ
    if not device_control_enabled(environment):
        return None
    if control_ledger is None:
        raise IntegrationError("device control wiring requires Team A's I1 control ledger")
    return DeviceControllerAdapter(control_ledger), CheckpointAuthorityAdapter(control_ledger)


__all__ = [
    "DEVICE_CONTROL_ENV",
    "CheckpointAuthorityAdapter",
    "ControlLedger",
    "DeviceControllerAdapter",
    "build_device_control_adapters",
    "device_control_enabled",
    "read_checkpoint",
]

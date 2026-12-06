"""Public data contracts for the zero-cryptography governance ledger.

The ledger deliberately stores ordinary references and bytes.  It does not
verify signatures, authorize requests, or compute content hashes.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

EVENT_CLASSES = ("production", "synthetic", "quarantine")
EVENT_STATES = ("COMMITTED", "APPLYING", "ABORTED", "UNKNOWN")
# Legacy callers did not provide an explicit type.  Keeping one stable,
# explicit default preserves their behaviour without inferring a type from
# content (which would make the stored type depend on payload spelling).
DEFAULT_EVENT_TYPE = "legacy.append"
EXTERNAL_RESOLUTION_EVENT_TYPE = "external.resolution"


class LedgerError(RuntimeError):
    """Base failure for storage and invariant violations."""


class WriterLocked(LedgerError):
    """Another cooperative writer already owns this device ledger."""


@dataclass(frozen=True, init=False)
class AppendRequest:
    """A request to append one event.

    ``event_class`` defaults to ``synthetic`` so a caller cannot accidentally
    create a production event by omitting the class.  ``class_`` is accepted
    as a Python-friendly alias; mapping requests may use the key ``class``.
    """

    op_id: str
    actor: str
    content: Any
    device: str | None
    stream: str | None
    object_key: str | None
    expected_version: int | None
    parents: tuple[str, ...]
    event_class: str
    time: str | None
    state: str | None
    external: bool
    auth_ref: str | None
    event_type: str

    def __init__(
        self,
        op_id: str,
        actor: str,
        content: Any,
        *,
        device: str | None = None,
        stream: str | None = None,
        object_key: str | None = None,
        expected_version: int | None = None,
        parents: tuple[str, ...] | list[str] | str | None = (),
        event_class: str | None = None,
        class_: str | None = None,
        time: str | None = None,
        state: str | None = None,
        external: bool = False,
        auth_ref: str | None = None,
        event_type: str | None = None,
    ) -> None:
        if event_class is not None and class_ is not None and event_class != class_:
            raise LedgerError("event_class 与 class_ 同传但不一致")
        selected_class = event_class if event_class is not None else class_
        if parents is None:
            normalized_parents: tuple[str, ...] = ()
        elif isinstance(parents, str):
            normalized_parents = (parents,)
        else:
            normalized_parents = tuple(parents)
        object.__setattr__(self, "op_id", op_id)
        object.__setattr__(self, "actor", actor)
        object.__setattr__(self, "content", content)
        object.__setattr__(self, "device", device)
        object.__setattr__(self, "stream", stream)
        object.__setattr__(self, "object_key", object_key)
        object.__setattr__(self, "expected_version", expected_version)
        object.__setattr__(self, "parents", normalized_parents)
        object.__setattr__(
            self, "event_class", selected_class if selected_class is not None else "synthetic"
        )
        object.__setattr__(self, "time", time)
        object.__setattr__(self, "state", state)
        object.__setattr__(self, "external", bool(external))
        object.__setattr__(self, "auth_ref", auth_ref)
        object.__setattr__(
            self, "event_type", DEFAULT_EVENT_TYPE if event_type is None else event_type
        )

    @property
    def class_(self) -> str:
        return self.event_class


@dataclass(frozen=True)
class Event:
    """One immutable ledger event.

    Event identity is ``(stream, seq)``.  ``id`` is only a local insertion
    order used to read resolution markers; it is not a cross-device identity.
    """

    stream: str
    seq: int
    op_id: str
    actor: str
    device: str
    auth_ref: str | None
    expected_version: int | None
    content: Any
    parents: tuple[str, ...]
    event_class: str
    time: str
    object_key: str | None = None
    state: str = "COMMITTED"
    external: bool = False
    target_op_id: str | None = None
    event_type: str = DEFAULT_EVENT_TYPE
    content_type: str | None = None
    events_id: int | None = None
    local_seq: int | None = None

    @property
    def class_(self) -> str:
        return self.event_class

    def __getattr__(self, name: str) -> Any:
        # ``class`` is a Python keyword but remains a useful mapping-style
        # spelling for callers inspecting the frozen contract.
        if name == "class":
            return self.event_class
        raise AttributeError(name)

    def __getitem__(self, key: str) -> Any:
        if key == "class":
            return self.event_class
        if key == "class_":
            return self.event_class
        try:
            return getattr(self, key)
        except AttributeError as exc:
            raise KeyError(key) from exc


@dataclass(frozen=True)
class AppendResult:
    """Result of an append or an idempotent replay.

    Rejections have ``event=None``, ``created=False`` and ``state=REJECTED``.
    A replay returns the first event and ``created=False``.  If an external
    operation became uncertain, its replay reports ``state=UNKNOWN`` rather
    than retrying the external effect.
    """

    event: Event | None
    created: bool
    state: str
    reason_code: str


Request = AppendRequest


def coerce_request(request: AppendRequest | Mapping[str, Any]) -> AppendRequest:
    """Normalize the mapping form without silently accepting misspelled keys."""

    if isinstance(request, AppendRequest):
        return request
    if not isinstance(request, Mapping):
        raise LedgerError("request 必须是 AppendRequest 或映射")

    allowed = {
        "op_id", "actor", "content", "device", "stream", "object_key",
        "expected_version", "parents", "event_class", "class", "class_",
        "time", "state", "external", "auth_ref", "event_type",
    }
    unknown = sorted(set(request) - allowed)
    if unknown:
        raise LedgerError(f"request 含未知键：{unknown}")
    missing = [key for key in ("op_id", "actor", "content") if key not in request]
    if missing:
        raise LedgerError(f"request 缺必填键：{missing}")

    class_values = [
        request[key]
        for key in ("event_class", "class", "class_")
        if key in request and request[key] is not None
    ]
    if len(set(class_values)) > 1:
        raise LedgerError("event_class/class/class_ 同传但不一致")
    selected_class = class_values[0] if class_values else None
    return AppendRequest(
        op_id=request["op_id"],
        actor=request["actor"],
        content=request["content"],
        device=request.get("device"),
        stream=request.get("stream"),
        object_key=request.get("object_key"),
        expected_version=request.get("expected_version"),
        parents=request.get("parents", ()),
        event_class=selected_class,
        time=request.get("time"),
        state=request.get("state"),
        external=bool(request.get("external", False)),
        auth_ref=request.get("auth_ref"),
        event_type=request.get("event_type"),
    )

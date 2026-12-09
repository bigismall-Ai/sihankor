"""共享夹具 `_step3b_ledger_appender_adapter.py`——治理台账追加器的**替身核心**（一件当夹具用）（1家当夹具用）。

为什么有这一份：替身核心（替身请求／替身事件／替身结果／替身账本）被 runtime 的一件当夹具用——搬后跨家 import 落空。规矩（R204／R209）：**测试件不许
import 别的家的测试件**；被多家共用的那部分抽进**唯一登记的夹具家**
（``toolkit/devices/runtime-tests/tests/``），各家从这儿取。

本件只放**被共用的那部分**；**用例**留在原家（用例不许搬家）。

取法：裸名（夹具家本身在搜索路径上，见登记面 ``[homes] runtime_tests``）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Any
from governance_integration.contracts import DeviceEventRef

DEFAULT_EVENT_TIME = '2026-12-06T12:34:56Z'

@dataclass(frozen=True)
class FakeRequest:
    op_id: str
    actor: str
    content: Any
    device: str
    stream: str
    object_key: str | None
    expected_version: int | None
    parents: tuple[str, ...]
    event_class: str
    time: str
    state: str
    external: bool
    auth_ref: str | None
    event_type: str

@dataclass(frozen=True)
class FakeEvent:
    stream: str
    seq: int
    op_id: str
    actor: str
    device: str
    auth_ref: str | None
    expected_version: int | None
    content: Any
    content_type: str
    parents: tuple[str, ...]
    event_class: str
    time: str
    object_key: str | None
    state: str
    external: bool
    event_type: str
    local_seq: int
    events_id: int

@dataclass(frozen=True)
class FakeResult:
    event: FakeEvent | None
    created: bool
    state: str
    reason_code: str

def _content_type(content: Any) -> str:
    if isinstance(content, bytes):
        return 'bytes'
    if isinstance(content, str):
        return 'text'
    return 'json'

class FakeLedger:

    def __init__(self, writer_id: str='device-A') -> None:
        self.writer_id = writer_id
        self.requests: list[FakeRequest] = []
        self.events: list[FakeEvent] = []
        self.results: list[FakeResult] = []
        self._by_op: dict[str, FakeRequest] = {}
        self._stream_seq: dict[str, int] = {}
        self._local_seq = 0
        self.event_overrides: dict[str, Any] = {}
        self.result_overrides: dict[str, Any] = {}
        self.reject_reason: str | None = None
        self.append_error: BaseException | None = None
        self.preview_calls = 0
        self.transaction_entries = 0
        self.transaction_exits = 0

    def append(self, request: FakeRequest) -> FakeResult:
        self.requests.append(request)
        if self.append_error is not None:
            raise self.append_error
        if self.reject_reason is not None:
            result = FakeResult(None, False, 'REJECTED', self.reject_reason)
            self.results.append(result)
            return result
        previous = self._by_op.get(request.op_id)
        if previous is not None:
            if previous != request:
                result = FakeResult(None, False, 'REJECTED', 'op_id_reuse')
                self.results.append(result)
                return result
            event = next((event for event in self.events if event.op_id == request.op_id))
            result = FakeResult(event, False, event.state, 'idempotent_replay')
            self.results.append(result)
            return result
        self._stream_seq[request.stream] = self._stream_seq.get(request.stream, 0) + 1
        self._local_seq += 1
        event = FakeEvent(stream=request.stream, seq=self._stream_seq[request.stream], op_id=request.op_id, actor=request.actor, device=request.device, auth_ref=request.auth_ref, expected_version=request.expected_version, content=request.content, content_type=_content_type(request.content), parents=request.parents, event_class=request.event_class, time=request.time or DEFAULT_EVENT_TIME, object_key=request.object_key, state=request.state, external=request.external, event_type=request.event_type, local_seq=self._local_seq, events_id=self._local_seq)
        event = replace(event, **self.event_overrides)
        result = FakeResult(event, True, event.state, 'ok')
        result = replace(result, **self.result_overrides)
        self.events.append(event)
        self.results.append(result)
        self._by_op[request.op_id] = request
        return result

    def preview_next_ref(self, stream: str, *, offset: int=0) -> DeviceEventRef:
        self.preview_calls += 1
        return DeviceEventRef(self.writer_id, self._local_seq + offset + 1)

    @contextmanager
    def transaction(self):
        self.transaction_entries += 1
        snapshot = (list(self.requests), list(self.events), list(self.results), dict(self._by_op), dict(self._stream_seq), self._local_seq)
        try:
            yield self
        except BaseException:
            self.requests, self.events, self.results, self._by_op, self._stream_seq, self._local_seq = snapshot
            raise
        finally:
            self.transaction_exits += 1

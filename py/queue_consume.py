#!/usr/bin/env python3
"""排队与恰好一次消费（queue-consume）——序律与消费律的执法面：排队入队／队首转准入／取消定序／幂等消费。

用法：
    python3 py/queue_consume.py --selftest        # 负例自证（闸可杀：坏料必被抓住）
退出码：0＝绿；1＝有红；2＝用法错。

判据住 core/law/lease-policy.toml（[queue] 队列容量／排队位寿命／队列账，
  [consume] 作用域闭集／状态闭集／消费账）；法条住 core/mathematical-model/lease.toml
  （LSE-07 序律、LSE-08 恰好一次消费律）——本件只求值，代码零私设规则
  （闭集、容量、寿命、字段、账路全部现读政策件）。

纪律（照租约工具的执法面风格）：
  · 账＝append-only＋哈希链（篡改中间行必被链验抓住）；只追加不改历史行。
  · 排队位与准入位分开占位：位空且容量许可→准入；位占满且请求带排队位→入队
    （先来先服务，seq 逐键单调）；位占满且请求不带排队位→拒签（fail-fast 兼容不破）。
  · 取消事件定序在它所针对的准入之后：cancel 的 seq 必须大于其 target 准入的 seq
    （追认永不越过它要取消的准入）——否则拒。
  · 消费只在确定性程序写的记录上判定「已消费」：账上已有完成记录→重放原结果、
    不重执行（执行计数不增）；同键换请求哈希→冲突红；无完成记录且租约已确定性
    到期→重派合法（到期即授知，无第三态）。
  · 作用域越闭集→拒载（闭集空位不预授权）。
"""
from __future__ import annotations

import hashlib
import json
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
POLICY = PATHS.join("core_law", "lease-policy.toml")
TOOL = "queue-consume"

REQUIRED_SECTIONS = ("schema", "states", "events", "params", "sweep", "wiring",
                     "ledger", "queue", "consume")


class QueueConsumeError(Exception):
    """排队／消费面的红（失败关闭，不猜、不默认）。"""


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


# ==========================================================================
# 一、政策件装载（fail-closed：缺段／越闭集／坏值一律拒载）
# ==========================================================================
def load_policy(path: Path = POLICY) -> dict:
    """读政策件并即验（[queue]／[consume] 缺段、越闭集、坏类型＝拒载，不猜默认值）。"""
    path = Path(path)
    if not path.is_file():
        raise QueueConsumeError(f"政策件缺件：{path}（fail-closed，不跳过）")
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise QueueConsumeError(f"政策件解析失败：{exc}")
    missing = [s for s in REQUIRED_SECTIONS if s not in doc]
    if missing:
        raise QueueConsumeError(f"政策件缺段：{'、'.join(missing)}（fail-closed，不跳过）")

    queue, consume = doc["queue"], doc["consume"]
    for key in ("capacity_per_key", "slot_ttl_hours"):
        val = queue.get(key)
        if not isinstance(val, int) or isinstance(val, bool) or val < 1:
            raise QueueConsumeError(f"政策件 [queue].{key} 不合法（正整数）：{val!r}")
    q_events = queue.get("events")
    if not isinstance(q_events, list) or not q_events:
        raise QueueConsumeError("政策件 [queue].events 不合法（须非空数组）")
    if len(set(q_events)) != len(q_events):
        raise QueueConsumeError(f"政策件 [queue].events 有重复：{q_events}")

    scopes = consume.get("scope_closed_set")
    if not isinstance(scopes, list) or not scopes:
        raise QueueConsumeError("政策件 [consume].scope_closed_set 不合法（须非空数组）")
    if len(set(scopes)) != len(scopes):
        raise QueueConsumeError(f"政策件 [consume].scope_closed_set 有重复：{scopes}")
    statuses = consume.get("statuses")
    if not isinstance(statuses, list) or not statuses:
        raise QueueConsumeError("政策件 [consume].statuses 不合法（须非空数组）")

    for sec, name in ((queue, "queue"), (consume, "consume")):
        fields = sec.get("ledger_fields")
        if not isinstance(fields, list) or not fields:
            raise QueueConsumeError(f"政策件 [{name}].ledger_fields 不合法（须非空数组）")
        if len(set(fields)) != len(fields):
            raise QueueConsumeError(f"政策件 [{name}].ledger_fields 有重复：{fields}")
        if not isinstance(sec.get("ledger_path"), str) or not sec["ledger_path"]:
            raise QueueConsumeError(f"政策件 [{name}].ledger_path 不合法（须非空字符串）")
        if not isinstance(sec.get("genesis"), str) or not sec["genesis"]:
            raise QueueConsumeError(f"政策件 [{name}].genesis 不合法（须非空字符串）")
    return doc


# ==========================================================================
# 二、账（append-only＋哈希链；字段闭集现读政策件）
# ==========================================================================
def sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def row_hash(body: dict, prev: str) -> str:
    b = {k: v for k, v in body.items() if k not in ("prev", "hash")}
    return sha16(prev + "|" + canon(b))


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_book(path: Path, sec: dict) -> tuple[list[dict], list[str]]:
    """装载一本账并即验（越型事件／多键／缺键／链断＝红单）。"""
    fields = list(sec["ledger_fields"])
    events = list(sec.get("events", []))
    genesis = str(sec["genesis"])
    rows: list[dict] = []
    problems: list[str] = []
    path = Path(path)
    if not path.exists():
        return rows, problems
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"第 {i} 行不是 JSON（{exc}）")
            continue
        if not isinstance(row, dict):
            problems.append(f"第 {i} 行不是对象")
            continue
        extra = sorted(set(row) - set(fields))
        missing = sorted(set(fields) - set(row))
        if extra:
            problems.append(f"第 {i} 行多键 {extra}（字段闭集）")
        if missing:
            problems.append(f"第 {i} 行缺键 {missing}")
        if events and row.get("event") not in events:
            problems.append(f"第 {i} 行事件越闭集 {events}：{row.get('event')!r}")
        rows.append(row)
    prev = genesis
    for i, row in enumerate(rows, start=1):
        if row.get("prev") != prev:
            problems.append(f"第 {i} 行 prev 链断（对上条的 hash）")
        if "hash" in row:
            expect = row_hash(row, str(row.get("prev", "")))
            if row.get("hash") != expect:
                problems.append(f"第 {i} 行 hash 对不上（账本被改过）")
        prev = str(row.get("hash", prev))
    return rows, problems


def append_row(draft: dict, path: Path, sec: dict) -> dict:
    """追加一行账（字段闭集越型即拒；prev/hash 由本件补；只追加不改历史行）。"""
    fields = [f for f in sec["ledger_fields"] if f not in ("prev", "hash")]
    extra = sorted(set(draft) - set(fields))
    missing = sorted(set(fields) - set(draft))
    if extra or missing:
        raise QueueConsumeError(f"账行字段越闭集：多键 {extra}／缺键 {missing}（须 {fields}）")
    events = list(sec.get("events", []))
    if events and draft.get("event") not in events:
        raise QueueConsumeError(f"账行事件越闭集 {events}：{draft.get('event')!r}")
    path = Path(path)
    rows, problems = load_book(path, sec)
    if problems:
        raise QueueConsumeError("账本身坏了：" + "；".join(problems[:3]))
    body = dict(draft)
    body["prev"] = str(rows[-1]["hash"]) if rows else str(sec["genesis"])
    body["hash"] = row_hash(body, body["prev"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(body, ensure_ascii=False, sort_keys=True) + "\n")
    return body


def _queue_path(policy: dict, repo: Path) -> Path:
    return Path(repo) / str(policy["queue"]["ledger_path"])


def _consume_path(policy: dict, repo: Path) -> Path:
    return Path(repo) / str(policy["consume"]["ledger_path"])


# ==========================================================================
# 三、排队面（LSE-07 序律）——准入位与队列位分开占位
# ==========================================================================
def _next_seq(rows: list[dict], key: str) -> int:
    """逐键单调的序位（先来先服务的序号面）——同键行数＋一。"""
    return sum(1 for r in rows if str(r.get("key")) == key) + 1


def _key_rows(rows: list[dict], key: str) -> list[dict]:
    return [r for r in rows if str(r.get("key")) == key]


def _admitted_seqs(rows: list[dict], key: str) -> set[int]:
    return {int(r.get("seq", 0)) for r in _key_rows(rows, key)
            if str(r.get("event")) == "admitted"}


def _closed_seqs(rows: list[dict], key: str) -> set[int]:
    closed: set[int] = set()
    for r in _key_rows(rows, key):
        ev = str(r.get("event"))
        if ev in ("cancelled", "released"):
            closed.add(int(r.get("target", 0)))
    return closed


def _pending_seqs(rows: list[dict], key: str) -> set[int]:
    """仍在排队（已入队、既未准入也未取消）的序位。"""
    admitted = _admitted_seqs(rows, key)
    closed = _closed_seqs(rows, key)
    pending: set[int] = set()
    for r in _key_rows(rows, key):
        if str(r.get("event")) != "enqueued":
            continue
        s = int(r.get("seq", 0))
        if s not in admitted and s not in closed:
            pending.add(s)
    return pending


def admit(*, key: str, policy: dict, repo: Path, has_slot: bool,
          note: str = "") -> dict:
    """同键准入（LSE-01 互斥 × LSE-06 押金 × LSE-07 序律）。

    位空且容量许可→直接准入；位占满且请求带排队位→入队（先来先服务）；
    位占满且请求不带排队位→拒签（fail-fast 兼容不破）。
    """
    if not key.strip():
        raise QueueConsumeError("准入缺键——拒签")
    sec = policy["queue"]
    path = _queue_path(policy, repo)
    rows, problems = load_book(path, sec)
    if problems:
        raise QueueConsumeError("队列账装载红：" + "；".join(problems[:3]))
    krows = _key_rows(rows, key)
    occupied = _admitted_seqs(krows, key) - _closed_seqs(krows, key)
    pending = _pending_seqs(krows, key)
    capacity = int(sec["capacity_per_key"])
    if not occupied and not pending:
        seq = _next_seq(rows, key)
        row = append_row({"key": key, "event": "admitted", "seq": seq, "target": 0,
                          "ts": _utc_now(), "note": note or "准入（位空且容量许可）"},
                         path, sec)
        return {"decision": "admitted", "key": key, "seq": seq, "row": row}
    if not has_slot:
        raise QueueConsumeError(
            f"准入位被占（键 {key}）且请求不带排队位——拒签（fail-fast 兼容不破）")
    if len(pending) >= capacity:
        raise QueueConsumeError(
            f"队列容量已满（键 {key}：{len(pending)}/{capacity}）——拒签")
    seq = _next_seq(rows, key)
    row = append_row({"key": key, "event": "enqueued", "seq": seq, "target": 0,
                      "ts": _utc_now(), "note": note or "入队（带排队位，先来先服务）"},
                     path, sec)
    return {"decision": "queued", "key": key, "seq": seq, "row": row}


def serve_order(policy: dict, repo: Path, key: str) -> list[int]:
    """同键排队服务序＝入队序（先来先服务）——按 seq 升序。"""
    rows, problems = load_book(_queue_path(policy, repo), policy["queue"])
    if problems:
        raise QueueConsumeError("队列账装载红：" + "；".join(problems[:3]))
    return sorted(_pending_seqs(rows, key))


def serve_next(*, key: str, policy: dict, repo: Path, note: str = "") -> dict:
    """队首转准入：位空且容量许可时，队首（seq 最小者）转准入——先来先服务。"""
    sec = policy["queue"]
    path = _queue_path(policy, repo)
    rows, problems = load_book(path, sec)
    if problems:
        raise QueueConsumeError("队列账装载红：" + "；".join(problems[:3]))
    krows = _key_rows(rows, key)
    occupied = _admitted_seqs(krows, key) - _closed_seqs(krows, key)
    if occupied:
        raise QueueConsumeError(f"准入位被占（键 {key}）——队首不得越位")
    pending = sorted(_pending_seqs(rows, key))
    if not pending:
        raise QueueConsumeError(f"键 {key} 队列为空——无队首可转")
    seq = pending[0]
    row = append_row({"key": key, "event": "admitted", "seq": seq, "target": 0,
                      "ts": _utc_now(), "note": note or "队首转准入（先来先服务）"},
                     path, sec)
    return {"decision": "admitted", "key": key, "seq": seq, "row": row}


def release(*, key: str, target_seq: int, policy: dict, repo: Path,
            note: str = "") -> dict:
    """释放准入位（归还／到期后腾位）——释放后队首可转准入（先来先服务）。"""
    if not key.strip():
        raise QueueConsumeError("释放缺键——拒")
    sec = policy["queue"]
    path = _queue_path(policy, repo)
    rows, problems = load_book(path, sec)
    if problems:
        raise QueueConsumeError("队列账装载红：" + "；".join(problems[:3]))
    krows = _key_rows(rows, key)
    if int(target_seq) not in _admitted_seqs(krows, key):
        raise QueueConsumeError(
            f"释放的目标准入不在场（键 {key}：seq {target_seq}）——拒")
    seq = _next_seq(rows, key)
    row = append_row({"key": key, "event": "released", "seq": seq,
                      "target": int(target_seq), "ts": _utc_now(),
                      "note": note or "释放准入位"}, path, sec)
    return {"decision": "released", "key": key, "seq": seq, "row": row}


def cancel(*, key: str, target_seq: int, policy: dict, repo: Path,
           note: str = "") -> dict:
    """取消（LSE-07 序律的取消偏序）——cancel 的 seq 必须大于其 target 准入的 seq。

    追认永不越过它要取消的准入：目标准入不在场（还没准入）或不在本键→拒。
    """
    if not key.strip():
        raise QueueConsumeError("取消缺键——拒")
    sec = policy["queue"]
    path = _queue_path(policy, repo)
    rows, problems = load_book(path, sec)
    if problems:
        raise QueueConsumeError("队列账装载红：" + "；".join(problems[:3]))
    krows = _key_rows(rows, key)
    if int(target_seq) not in _admitted_seqs(krows, key):
        raise QueueConsumeError(
            f"取消的目标准入不在场（键 {key}：seq {target_seq}）——拒"
            "（追认永不越过它要取消的准入）")
    seq = _next_seq(rows, key)
    if seq <= int(target_seq):
        raise QueueConsumeError(
            f"取消事件定序不在目标准入之后（键 {key}：cancel {seq} ≤ target {target_seq}）——拒")
    row = append_row({"key": key, "event": "cancelled", "seq": seq,
                      "target": int(target_seq), "ts": _utc_now(),
                      "note": note or "取消（定序在目标准入之后）"}, path, sec)
    return {"decision": "cancelled", "key": key, "seq": seq, "row": row}


# ==========================================================================
# 四、消费面（LSE-08 恰好一次消费律）——幂等键三件＋确定性授知
# ==========================================================================
def _idem(scope: str, key: str, req_hash: str) -> tuple[str, str, str]:
    """幂等键三件＝作用域×键×请求哈希。"""
    return (str(scope), str(key), str(req_hash))


def consume(*, scope: str, key: str, req_hash: str, policy: dict, repo: Path,
            execute=None, lease_expired: bool = False) -> dict:
    """恰好一次消费（LSE-08）。

    ① 作用域越闭集→拒载（闭集空位不预授权）；
    ② 账上已有同幂等键的完成记录→重放原结果、不重执行（执行计数不增）；
    ③ 同键换请求哈希→冲突红；
    ④ 无完成记录且租约已确定性到期→重派合法（到期即授知，无第三态）。
    """
    scopes = list(policy["consume"]["scope_closed_set"])
    if str(scope) not in scopes:
        raise QueueConsumeError(
            f"作用域 {scope!r} 越闭集 {scopes}——拒载（闭集空位不预授权）")
    if not str(key).strip():
        raise QueueConsumeError("消费缺键——拒")
    statuses = list(policy["consume"]["statuses"])
    sec = policy["consume"]
    path = _consume_path(policy, repo)
    rows, problems = load_book(path, sec)
    if problems:
        raise QueueConsumeError("消费账装载红：" + "；".join(problems[:3]))
    same_key = [r for r in rows if str(r.get("scope")) == str(scope)
                and str(r.get("key")) == str(key)]
    for r in same_key:
        if str(r.get("req_hash")) != str(req_hash):
            row = append_row({"scope": str(scope), "key": str(key),
                              "req_hash": str(req_hash), "status": "conflict",
                              "result": "", "source_event": "consume.conflict",
                              "ts": _utc_now(),
                              "note": "同键换请求哈希——冲突红"},
                             path, sec)
            raise QueueConsumeError(
                f"同键换请求哈希（键 {key}：账 {r.get('req_hash')} ≠ 新 {req_hash}）"
                f"——冲突红（已落 conflict 行 {row.get('hash')}）")
    done = [r for r in same_key
            if str(r.get("status")) in ("completed", "dispatched")]
    if done:
        first = done[0]
        return {"decision": "replayed", "idem": _idem(scope, key, req_hash),
                "result": str(first.get("result", "")), "executed": False,
                "source_event": str(first.get("source_event", "")),
                "row": first}
    expired = bool(lease_expired)
    result = ""
    if execute is not None:
        result = execute(scope, key, req_hash)
    status = "dispatched" if expired else "completed"
    source = "lease.expired" if expired else "consume.executed"
    row = append_row({"scope": str(scope), "key": str(key), "req_hash": str(req_hash),
                      "status": status, "result": str(result), "source_event": source,
                      "ts": _utc_now(),
                      "note": ("租约已确定性到期→重派合法（到期即授知）" if expired
                               else "消费完成（确定性程序记的完成记录）")},
                     path, sec)
    if status not in statuses:
        raise QueueConsumeError(f"状态越闭集 {statuses}：{status!r}")
    return {"decision": status, "idem": _idem(scope, key, req_hash),
            "result": str(result), "executed": True, "source_event": source, "row": row}


# ==========================================================================
# 五、负例自证（闸可杀，不自证）
# ==========================================================================
def selftest() -> int:
    out: list[tuple[str, bool, str]] = []

    def rec(name: str, ok: bool, detail: str = "") -> None:
        out.append((name, bool(ok), str(detail)))

    policy = load_policy(POLICY)
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        try:
            admit(key="k1", policy=policy, repo=repo, has_slot=True)
            rec("闸可杀·位占满且不带排队位即拒签（fail-fast 兼容不破）", False, "")
        except QueueConsumeError as exc:
            rec("闸可杀·位占满且不带排队位即拒签（fail-fast 兼容不破）",
                "拒签" in str(exc), str(exc))
        try:
            consume(scope="external-send", key="k1", req_hash="h1",
                    policy=policy, repo=repo)
            rec("闸可杀·作用域越闭集即拒载", False, "")
        except QueueConsumeError as exc:
            rec("闸可杀·作用域越闭集即拒载", "越闭集" in str(exc), str(exc))
        calls = {"n": 0}

        def _exec(scope, key, req_hash):
            calls["n"] += 1
            return "r1"

        a = consume(scope="internal-consume", key="k9", req_hash="h1",
                    policy=policy, repo=repo, execute=_exec)
        b = consume(scope="internal-consume", key="k9", req_hash="h1",
                    policy=policy, repo=repo, execute=_exec)
        rec("闸可杀·同键同哈希二次消费即重放（执行计数不增）",
            b["decision"] == "replayed" and calls["n"] == 1 and b["result"] == a["result"],
            f"{a['decision']}→{b['decision']} 计数={calls['n']}")
        try:
            consume(scope="internal-consume", key="k9", req_hash="h2",
                    policy=policy, repo=repo, execute=_exec)
            rec("闸可杀·同键换请求哈希即冲突红", False, "")
        except QueueConsumeError as exc:
            rec("闸可杀·同键换请求哈希即冲突红", "冲突红" in str(exc), str(exc))
        c = consume(scope="internal-consume", key="k8", req_hash="h1",
                    policy=policy, repo=repo, execute=_exec, lease_expired=True)
        rec("对照·到期即授知→重派合法（无第三态）",
            c["decision"] == "dispatched" and c["executed"], str(c["decision"]))
    for name, ok, detail in out:
        print(f"  [{'OK' if ok else 'RED'}] {name}" + (f"：{detail}" if detail else ""))
    red = [n for n, ok, _ in out if not ok]
    if red:
        print(f"  [RED] {len(red)} 项负例自证红")
        return 1
    print(f"  负例自证全绿（{len(out)} 项）")
    return 0


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        try:
            return selftest()
        except QueueConsumeError as exc:
            print(f"  [RED] {exc}")
            return emit("reject", str(exc), 1)
    return emit("usage", "queue_consume.py --selftest", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

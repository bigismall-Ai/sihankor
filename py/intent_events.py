#!/usr/bin/env python3
"""意图事件账（intent-events）——intent.hypothesis.* 三型从运行日志接进正式账本。

工单批执法面（分支 law/workorder-roundtable，2026-11-10）第 5 处改动。

账位选择（侦察结论，如实报告）：
  material-events.ndjson 是誊写员域的断言转移账——kind 闭集 {logged}、事件键闭集
  {kind,claim,from,to,fact,by,prev,hash}（py/transcriber.py EVENT_KEYS／EVENT_KINDS
  冻结；RT-12 住 core/law/rulings/transcriber-v1.md），假设事件体 (h, kappa, state)
  装不进那套键闭集，域也不同（断言转移 vs 假设状态）。扩它的词表＝动另一域的冻结
  schema，越权。故新开侧账 core/law/intent-events.ndjson：同 material-events 口径
  （append-only、无时间戳、无随机、prev 链、sha16），事件型闭集不另立——直接读
  py/tide_poc.py EVENT_TYPES 里 D5 意图事件族入账批已扩员的三型（册、码同名绑定）。

事件体照 INT-23/24/25 见证夹具口径带 (h, kappa, state)（kappa＝精确有理串）。
工单面消费：runtime/sihruntime/workorder.py 与 py/chat_entry.py 按只读面重放本账，
查「来源假设是否认准（state=C）」与封口时 κ（AGT-17）。两读者不 import 本件
（runtime 不进 py/ 的 PYTHONPATH）——重放逻辑约 30 行，两侧各持一份同口径副本，
公式与 tide_poc.append_event 逐字一致（sha16(prev|type|canon(payload))）。

用法（进程内）：
    from intent_events import append_event, replay_hypotheses
    append_event("intent.hypothesis.transitioned",
                 {"h": "h1", "kappa": "1/2", "state": "C"})
    replay_hypotheses(load_events())   # → {"h1": {"kappa": "1/2", "state": "C"}}
环境变量 SIH_INTENT_EVENTS 覆盖账位（测试用）；缺省 core/law/intent-events.ndjson。
本件不设命令行入口（不是 CLI、不上 cli-registry 册）——自检经 intent-chain 的
selftest 进程内调 _selftest()，册外 CLI 红线（自报门册盘对表）即由此起。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER_ENV = "SIH_INTENT_EVENTS"
LEDGER = ROOT / "core" / "law" / "intent-events.ndjson"
GENESIS = "0" * 16

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tide_poc  # noqa: E402  事件型闭集住址（D5 批扩员；import 无副作用）


class IntentLedgerError(Exception):
    """意图事件账红：坏行／哈希链断／型越闭集——fail-closed。"""


# 三型名从 tide_poc.EVENT_TYPES 现读（前缀过滤，不抄字面量清单进本件）。
_PREFIX = "intent.hypothesis."
_HYP_KINDS = tuple(sorted(t for t in tide_poc.EVENT_TYPES if t.startswith(_PREFIX)))
#: 结构角色 → 事件名（opened／kappa_changed／transitioned，按尾段对应；
#: 与 INT-23/24/25 见证夹具的谓词尾段同名对表）。
KIND_OF_ROLE = {t[len(_PREFIX):]: t for t in _HYP_KINDS}


def _canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _chain_hash(prev: str, type_: str, payload: dict) -> str:
    import hashlib
    return hashlib.sha256((prev + "|" + type_ + "|" + _canon(payload))
                          .encode("utf-8")).hexdigest()[:16]


def ledger_path() -> Path:
    return Path(os.environ.get(LEDGER_ENV, "") or LEDGER)


def load_events(path: Path | None = None) -> list[dict]:
    """读账＋验链（fail-closed）：坏行／型越闭集／prev/hash 对不上即抛。"""
    p = Path(path) if path is not None else ledger_path()
    if not p.exists():
        return []
    out: list[dict] = []
    for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError as exc:
            raise IntentLedgerError(f"意图事件账第 {i} 行不是 JSON：{exc}") from exc
        if not isinstance(ev, dict) or ev.get("type") not in _HYP_KINDS:
            raise IntentLedgerError(
                f"意图事件账第 {i} 行事件型越闭集（{_HYP_KINDS}）")
        if ev.get("t") != len(out):
            raise IntentLedgerError(f"意图事件账第 {i} 行 t 断（期望 {len(out)}）")
        prev = out[-1]["hash"] if out else GENESIS
        if ev.get("prev") != prev:
            raise IntentLedgerError(f"意图事件账第 {i} 行 prev 链断")
        if ev.get("hash") != _chain_hash(prev, ev["type"], ev.get("payload", {})):
            raise IntentLedgerError(f"意图事件账第 {i} 行 hash 与重算不符（被改或伪造）")
        out.append(ev)
    return out


def append_event(type_: str, payload: dict, path: Path | None = None) -> dict:
    """追加一条意图事件（型须在闭集；同输入在相同账头下重放字节确定）。"""
    if type_ not in _HYP_KINDS:
        raise IntentLedgerError(f"事件型 {type_!r} 不在闭集（{_HYP_KINDS}）")
    body = {"h": str(payload.get("h", "")), "kappa": str(payload.get("kappa", "")),
            "state": str(payload.get("state", ""))}
    if not body["h"] or not body["kappa"] or not body["state"]:
        raise IntentLedgerError("事件体须带齐 (h, kappa, state)（INT-23/24/25 口径）")
    p = Path(path) if path is not None else ledger_path()
    events = load_events(p)                     # 追加前先验链：不往坏账上接
    prev = events[-1]["hash"] if events else GENESIS
    ev = {"type": type_, "payload": body, "t": len(events),
          "prev": prev, "hash": _chain_hash(prev, type_, body)}
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(_canon(ev) + "\n")
    return ev


def replay_hypotheses(events: list[dict]) -> dict[str, dict]:
    """折叠出各假设现态：{h: {"kappa": str, "state": str}}（纯账投影，不猜）。"""
    out: dict[str, dict] = {}
    for ev in events:
        p = ev.get("payload", {})
        h = str(p.get("h", ""))
        if h:
            out[h] = {"kappa": str(p.get("kappa", "")),
                      "state": str(p.get("state", ""))}
    return out


def hypothesis_state(h: str, path: Path | None = None) -> tuple[str, str]:
    """查一条假设的 (state, kappa)；不在账＝("", "")（调用方按未认准处理）。"""
    row = replay_hypotheses(load_events(path)).get(str(h))
    return (row["state"], row["kappa"]) if row else ("", "")


def _selftest() -> int:
    """最小自检：追加→重放→防篡改（红得起来）。"""
    import tempfile

    ok = True
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "intent-events.ndjson"
        trans = KIND_OF_ROLE.get("transitioned", "")
        append_event(trans, {"h": "t1:same", "kappa": "3/4", "state": "C"}, path=p)
        state, kappa = hypothesis_state("t1:same", path=p)
        print(f"  [{'PASS' if state == 'C' and kappa == '3/4' else 'FAIL'}] "
              f"追加后重放现态 (h, kappa, state)=({{'t1:same'}}, {kappa}, {state})")
        ok &= state == "C" and kappa == "3/4"
        # 负例①：型越闭集必拒
        try:
            append_event("intent.hypothesis.made_up", {"h": "x", "kappa": "1", "state": "C"},
                         path=p)
            print("  [FAIL] 型越闭集未拒")
            ok = False
        except IntentLedgerError:
            print("  [PASS] 型越闭集必拒（fail-closed）")
        # 负例②：事件体缺 (h, kappa, state) 必拒
        try:
            append_event(trans, {"h": "x"}, path=p)
            print("  [FAIL] 缺字段未拒")
            ok = False
        except IntentLedgerError:
            print("  [PASS] 事件体缺 (h, kappa, state) 必拒（INT-25 口径）")
        # 负例③：改一字→链断
        text = p.read_text(encoding="utf-8").replace("3/4", "4/5", 1)
        p.write_text(text, encoding="utf-8")
        try:
            load_events(p)
            print("  [FAIL] 篡改未检出")
            ok = False
        except IntentLedgerError:
            print("  [PASS] 改一字链断（append-only 哈希链）")
    print(f"  intent_events 自检：{'全绿' if ok else '有红'}")
    return 0 if ok else 1

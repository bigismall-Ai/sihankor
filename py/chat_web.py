#!/usr/bin/env python3
"""人机交互入口 Web 面（chat_web）——聊天口五步流的全点击单页 Web：零键盘命令（TUI 按键语义全按钮化）、零第三方依赖（纯标准库 http.server 后端＋无构建单页内联前端，禁 npm/框架/CDN）。
用法：
    python3 py/chat_web.py [--host <绑址>][--port <端口>][--ledger <会话账>][--root <引擎根>]
                           [--decomposer scripted|llm|deep][--worker llm|scripted]
                           [--workspace <目录>][--live]
        # 起单页 Web（缺省 http://127.0.0.1:8317/，启动行打印可点 URL）。引擎＝
        # chat_entry.ChatEngine（终端无关抽取件，TUI 与 Web 共用——同账同状态机）；
        # 一切操作走会话账（schema ui-session@3），页面状态＝全账投影（GET /api/state，
        # 前端 800ms 轮询；同账两拉逐字节同——投影无钟注入）。--host 0.0.0.0 时启动行
        # 列出本机实际局域网 IP＋端口；干活隔离面缺省（写落 .chat-work/<sid>/，真仓只读；
        # --live 才写真仓）；断线重启＝重放账面＋自动续跑（未毕任务续、隔离到期浮卡）。
    python3 py/chat_web.py --selftest             # 离线自测：TUI 55 项等量迁绿＋端点全型＋
                                                  # state 投影确定性＋anchor/plan/escalate 走账＋
                                                  # 页面关键控件＋--host 0.0.0.0 记对
退出码：0＝ok；1＝自测有红；2＝用法错。stdout 末行恰单行 JSON。

端点六型（路由闭集，越集 404）：
    GET  /               单页（内联 CSS/JS，中文，零命令全点击；常驻顶栏＋消息流＋底输入条）
    GET  /api/state      全账投影 JSON（schema chat-web@1；确定性序列化 sort_keys＋定分隔符）
    POST /api/input      {"text"} → 意图/自由问（「链况」等照接；engine.submit_text 走账）
    POST /api/anchor     {"op":"toggle|edit|delete|add","id","text"} → engine.anchor_op 走账
    POST /api/plan       {"action":"plan|confirm|reject"} → 执行选中／确认开工／打回重挑
    POST /api/escalate   {"answer":"y|n|q"} → 退人卡答（engine.escalate_answer＋踢续跑）

线程纪律：干活循环单飞（一条后台线程＋唤醒合并——两次踢并一次跑，防双跑重落账）；
会话账逐事件加锁（LockedSession：append 原子、snapshot 一致）；操作面互斥（oplock）
只罩单次操作不罩循环——循环跑着 /api/state 照样即时应答（页面投影只读账快照）。
治理静默照 3b：循环机械事件只进账，页面只现自动判定一行、退人卡（唯一打扰面）与交付卡。
"""
from __future__ import annotations

import json
import socket
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import chat_entry as ce
import chat_worker as cw

TOOL = "chat_web"
STATE_SCHEMA = "chat-web@1"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8317
POLL_MS = 800                                   # 前端轮询周期（毫秒）

# 页面块型闭集（投影面；改块型＝改本闭集并同批过自测）
BLOCK_KINDS = frozenset({
    "open", "close", "intent", "chain", "query", "workbench", "plan", "task",
    "verdict", "escalate", "task_done", "delivery",
})

_INPUT_HINTS = {
    "idle": "输入一句话意图开拆，或问「链况 / 帮助」",
    "anchor-edit": "锚点操作点卡片上的按钮；也可继续输新意图（开新一轮）或问「链况」",
    "plan-review": "计划待确认：点计划卡里的「确认开工」或「打回重挑」",
    "staged": "已打位，干活循环自动起跑；可问「链况」",
    "running": "自动干活中（治理静默，退人才打扰）；可问「链况」",
    "escalate-wait": "退人待答：点退人卡里的按钮",
    "delivered": "已交付；可输新意图开新一轮",
}


class UsageError(Exception):
    """用法错（未知旗/缺值/越闭集）——main 捕获后走 _usage。"""


# ─────────────────────────────────────────────────────────────────────────
# 配置与网络面
# ─────────────────────────────────────────────────────────────────────────
class ServerConfig:
    """启动配置（值面：--host 0.0.0.0 时 host 原样记——server.server_address 同源对表）。"""

    def __init__(self, *, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
                 ledger: Path = Path("chat-session.ndjson"), root: str | None = None,
                 decomposer: str = "scripted", worker: str = "llm",
                 workspace: str | None = None, live: bool = False):
        self.host = str(host)
        self.port = int(port)
        self.ledger = Path(ledger)
        self.root = root
        self.decomposer = decomposer
        self.worker = worker
        self.workspace = workspace
        self.live = live

    def to_json(self) -> dict:
        return {"host": self.host, "port": self.port, "ledger": str(self.ledger),
                "root": self.root or "", "decomposer": self.decomposer,
                "worker": self.worker, "workspace": self.workspace or "",
                "live": self.live}


def make_config(argv: list[str]) -> ServerConfig:
    cfg = ServerConfig()
    i = 0
    while i < len(argv):
        a = argv[i]

        def val() -> str:
            nonlocal i
            i += 1
            if i >= len(argv):
                raise UsageError(f"{a} 缺值")
            return argv[i]

        if a == "--host":
            cfg.host = val()
        elif a == "--port":
            try:
                cfg.port = int(val())
            except ValueError as e:
                raise UsageError(f"--port 非整数：{argv[i]}") from e
        elif a == "--ledger":
            cfg.ledger = Path(val())
        elif a == "--root":
            cfg.root = val()
        elif a == "--decomposer":
            cfg.decomposer = val().strip().lower()
            if cfg.decomposer not in ce.DECOMPOSER_NAMES:
                raise UsageError(f"拆解源不在闭集 {list(ce.DECOMPOSER_NAMES)}")
        elif a == "--worker":
            cfg.worker = val().strip().lower()
            if cfg.worker not in ce.WORKER_NAMES:
                raise UsageError(f"干活人不在闭集 {list(ce.WORKER_NAMES)}")
        elif a == "--workspace":
            cfg.workspace = val()
        elif a == "--live":
            cfg.live = True
        else:
            raise UsageError(f"未知旗 {a!r}")
        i += 1
    return cfg


def lan_ips() -> list[str]:
    """本机实际局域网 IPv4（去重去 loopback）——--host 0.0.0.0 时列给用户点。"""
    ips: list[str] = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("10.255.255.255", 1))          # 不发包，只让内核选路由出口
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
        finally:
            s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return ips


# ─────────────────────────────────────────────────────────────────────────
# 会话账加锁面（append 原子、快照一致——多线程 Web 宿主的账面纪律）
# ─────────────────────────────────────────────────────────────────────────
class LockedSession(ce.Session):
    """线程安全会话账：逐事件写锁＋一致快照（投影只读快照，循环跑着也不挡轮询）。"""

    def __init__(self, path: Path, *, clock=time.time):
        super().__init__(path, clock=clock)
        self._wlock = threading.Lock()

    def append(self, type_: str, payload: dict) -> dict:
        with self._wlock:
            return super().append(type_, payload)

    def snapshot(self) -> list[dict]:
        with self._wlock:
            return list(self.events)


# ─────────────────────────────────────────────────────────────────────────
# 投影：页面状态由全账重放现算（同账同页面；无钟注入、无引擎内存泄漏进投影）
# ─────────────────────────────────────────────────────────────────────────
def _seat_notes(events: list[dict]) -> dict:
    """提案员/拆解席/干活人状态（纯账现算：session.opened 记名＋缺席行记回退）。"""
    dec, wor = "scripted", "?"

    def reason(note: str) -> str:
        return note.split("原因：", 1)[1].split("）", 1)[0] if "原因：" in note else ""
    for e in events:
        if e["type"] == "session.opened":
            p = e["payload"]
            dec, wor = str(p.get("source", "scripted")), str(p.get("worker", "?"))
        elif e["type"] == "hypothesis.progress":
            n = str(e["payload"].get("note", ""))
            if "拆解席缺席" in n and reason(n):
                dec += f"（缺席回退剧本：{reason(n)}）"
            if "干活人缺席" in n and reason(n):
                wor += f"（缺席回退剧本：{reason(n)}）"
    return {"decomposer": dec, "worker": wor}


def _cycle(events: list[dict]) -> dict:
    """最后一轮已确认计划的进度：{total, done, accept, reject, quarantined}（纯账现算）。"""
    out = {"total": 0, "done": 0, "accept": 0, "reject": 0, "quarantined": 0}
    ci = -1
    for i, e in enumerate(events):
        if e["type"] == "plan.confirmed":
            ci = i
    if ci < 0:
        return out
    staged: list[int] = []
    dones: dict[int, str] = {}
    for e in events[ci + 1:]:
        p = e["payload"]
        if e["type"] == "task.staged":
            staged.append(int(p.get("task", 0)))
        elif e["type"] == "task.done":
            dones[int(p.get("task", 0))] = str(p.get("verdict", ""))
    out["total"] = len(staged)
    for no in staged:
        v = dones.get(no)
        if v is None:
            continue
        out["done"] += 1
        if v in ("accept", "reject", "quarantined"):
            out[v] += 1
    return out


def _pending_escalation(events: list[dict]) -> tuple[dict | None, int | None]:
    """未答退人卡（最后 surfaced 无 answered 跟随）＋其事件 seq（纯账现算）。"""
    for e in reversed(events):
        if e["type"] == "escalate.answered":
            return None, None
        if e["type"] == "escalate.surfaced":
            return e["payload"], e["seq"]
    return None, None


def _delivery_face(events: list[dict]) -> dict:
    """交付卡页面数据：n/m 成＋逐任务证据行（含可展开硬证明细＝命令/退出码/输出尾部）。"""
    d = cw.delivery_data(events)
    rows = []
    for r in d["rows"]:
        no = int(r["no"])
        ev = None
        for e in events:
            if e["type"] == "evidence.checked" and e["payload"].get("task") == no:
                ev = e["payload"]
        rows.append({"no": no, "verdict": r["verdict"], "attempts": r["attempts"],
                     "evidence": r["evidence"], "path": r["path"],
                     "command": (ev or {}).get("command", ""),
                     "exit": (ev or {}).get("exit", ""),
                     "tail": (ev or {}).get("tail", "")})
    return {"n": d["n"], "m": d["m"], "reuse": d["reuse"],
            "workspace": d["workspace"], "live": d["live"], "rows": rows}


def web_blocks(events: list[dict]) -> list[dict]:
    """页面消息流投影（块型闭集 BLOCK_KINDS；治理静默：循环机械事件只进账零进流）。"""
    blocks: list[dict] = []
    for idx, e in enumerate(events):
        t, p = e["type"], e["payload"]
        if t == "session.opened":
            blocks.append({"kind": "open", "sid": str(p.get("sid", "")),
                           "source": str(p.get("source", "scripted")),
                           "worker": str(p.get("worker", ""))})
        elif t == "session.closed":
            blocks.append({"kind": "close"})
        elif t == "intent.received":
            blocks.append({"kind": "intent", "text": str(p.get("text", ""))})
        elif t == "hypothesis.progress":
            blocks.append({"kind": "chain", "text": str(p.get("note", ""))})
        elif t == "query.answered":
            blocks.append({"kind": "query", "answer": str(p.get("answer", ""))})
        elif t == "anchor.merged":
            blocks.append({"kind": "chain",
                           "text": f"判同合并：{p.get('dropped')} 并入 {p.get('kept')}——{p.get('why', '')}"})
        elif t == "anchor.flagged_rejected":
            blocks.append({"kind": "chain",
                           "text": f"⚠已否同案：{p.get('id')}「{p.get('text')}」与已否案 {p.get('case')}"
                                   f"（{p.get('case_text')}）同案——默认剔除（{p.get('why')}）"})
        elif t == "anchor.derived":
            blocks.append({"kind": "chain",
                           "text": f"拆解 {p.get('candidates', 0)} 候选：判同合并 {p.get('merged', 0)}、"
                                   f"已否剔除 {p.get('flagged', 0)}、历史归一 {p.get('history', 0)}"
                                   f" → {len(p.get('anchors', []))} 条入列"})
            blocks.append({"kind": "workbench", "seq": e["seq"],
                           "round": int(p.get("round", 0)),
                           "anchors": [{"id": str(a.get("id")), "text": str(a.get("text", "")),
                                        "tau": str(a.get("tau", "code")),
                                        "origin": str(a.get("origin", "new"))}
                                       for a in p.get("anchors", [])]})
        elif t == "anchor.edited":
            blocks.append({"kind": "chain", "text": f"✎ 已改 {p.get('id')}：{p.get('text')}"})
        elif t == "anchor.deleted":
            blocks.append({"kind": "chain", "text": f"✂ 已删 {p.get('id')}：{p.get('text')}"})
        elif t == "anchor.added":
            blocks.append({"kind": "chain", "text": f"＋ 已加 {p.get('id')}：{p.get('text')}"})
        elif t == "anchor.selected" and p.get("stage") == "handoff":
            blocks.append({"kind": "chain", "text": "✓ 已选 " + "、".join(p.get("ids", [])) + " 交规划"})
        elif t == "plan.built":
            blocks.append({"kind": "plan", "seq": e["seq"],
                           "tasks": [{"no": int(x["no"]), "anchor": str(x["anchor"]),
                                      "text": str(x["text"]), "tau": str(x["tau"])}
                                     for x in p.get("tasks", [])],
                           "edges": [{"from": int(x["from"]), "to": int(x["to"]),
                                      "pair": str(x["pair"]), "pre": str(x["pre"]),
                                      "post": str(x["post"])}
                                     for x in p.get("edges", [])]})
        elif t == "plan.confirmed":
            blocks.append({"kind": "chain",
                           "text": f"计划已确认（{p.get('tasks', 0)} 任务·{p.get('edges', 0)} 边）"
                                   "——逐任务打位，自动干活循环即起"})
        elif t == "task.staged":
            blocks.append({"kind": "task", "no": int(p.get("task", 0)),
                           "text": str(p.get("text", "")), "tau": str(p.get("tau", ""))})
        elif t == "verdict.auto":
            a = int(p.get("attempt", 1))
            if p.get("verdict") == "accept":
                blocks.append({"kind": "verdict", "ok": True, "task": int(p.get("task", 0)),
                               "text": f"T{p.get('task')} · 检查绿 · 证据[check]"
                                       + (f"（{a} 试）" if a > 1 else "")})
            else:
                retry = f"｜重试 {a}/{cw.RETRY_MAX}" if a <= cw.RETRY_MAX else "｜重试尽"
                blocks.append({"kind": "verdict", "ok": False, "task": int(p.get("task", 0)),
                               "text": f"T{p.get('task')} · 机械红（{p.get('reason', '')}）{retry}"})
        elif t == "escalate.surfaced":
            blocks.append({"kind": "escalate", "seq": e["seq"], "task": p.get("task"),
                           "trigger": str(p.get("trigger", "")),
                           "detail": str(p.get("detail", "")),
                           "hint": ce.ESCALATE_HINTS.get(str(p.get("trigger", "")), "y｜n｜q")})
        elif t == "escalate.answered":
            note = f"——{p['note']}" if p.get("note") else ""
            blocks.append({"kind": "chain", "me": True,
                           "text": f"退人卡（{p.get('trigger')}）答 {p.get('answer')}{note}"})
        elif t == "task.done":
            v = str(p.get("verdict", ""))
            if v == "quarantined":
                blocks.append({"kind": "task_done", "verdict": "quarantined",
                               "text": f"T{p.get('task')} 已隔离——复核：{p.get('review', '')}"
                                       f"｜期限 {p.get('deadline', '')}"})
            elif v == "reject":
                blocks.append({"kind": "task_done", "verdict": "reject",
                               "text": f"T{p.get('task')} · 终判拒（{p.get('attempts', 1)} 试"
                                       f"·{p.get('reason', '')}）"})
            elif v == "accept" and not str(p.get("evidence", "")).startswith("check:pass"):
                blocks.append({"kind": "task_done", "verdict": "accept",
                               "text": f"T{p.get('task')} · {p.get('evidence', '软证')}"
                                       f"（{p.get('reason', '人力收下')}）"})
            if cw.delivery_data(events[:idx + 1]) is not None \
                    and cw.delivery_data(events[:idx]) is None:
                blocks.append({"kind": "delivery", **_delivery_face(events[:idx + 1])})
        # @1 老账遗留型：重放面降为一行链文（新流不发这些型）
        elif t == "candidate.received":
            blocks.append({"kind": "chain",
                           "text": f"卡#{p.get('card')} 提案：{p.get('proposal', '')}（@1 老账）"})
        elif t == "verdict.decided":
            blocks.append({"kind": "chain",
                           "text": f"卡#{p.get('card')} 判 {p.get('verdict')}——{p.get('reason', '')}（@1 老账）"})
        # evidence.attached / executed / retracted / task.started / ctx.assembled /
        # edit.* ＝循环机械事件：只进账不进流（治理静默，无声≠无痕）
    return blocks


def project_state(sess: LockedSession) -> dict:
    """全账投影 → 页面状态 JSON（确定性：同账两投影逐字节同；无钟、无引擎内存）。"""
    events = sess.snapshot()
    state = ce.ui_state(events)
    wb = ce.anchor_workbench(events)
    plan = ce.last_plan(events)
    pend, pend_seq = _pending_escalation(events)
    blocks = web_blocks(events)
    last_wb_seq = max((b["seq"] for b in blocks if b["kind"] == "workbench"), default=None)
    last_plan_seq = max((b["seq"] for b in blocks if b["kind"] == "plan"), default=None)
    for b in blocks:
        if b["kind"] == "workbench":
            b["live"] = (state == "anchor-edit" and b["seq"] == last_wb_seq)
        elif b["kind"] == "plan":
            b["live"] = (state == "plan-review" and b["seq"] == last_plan_seq)
        elif b["kind"] == "escalate":
            b["pending"] = (pend_seq is not None and b["seq"] == pend_seq)
    sid = next((str(e["payload"].get("sid", "")) for e in events
                if e["type"] == "session.opened"), "")
    return {
        "schema": STATE_SCHEMA,
        "sid": sid,
        "state": state,
        "state_cn": ce._STATE_CN.get(state, state),
        "counts": _cycle(events),
        "seats": _seat_notes(events),
        "pending_escalation": ({"task": pend.get("task"), "trigger": pend.get("trigger"),
                                "detail": pend.get("detail"),
                                "hint": ce.ESCALATE_HINTS.get(str(pend.get("trigger", "")), "y｜n｜q")}
                               if pend is not None else None),
        "workbench": {"round": wb["round"], "marks": list(wb["marks"]),
                      "anchors": wb["anchors"]},
        "plan": plan,
        "blocks": blocks,
        "input_hint": _INPUT_HINTS.get(state, ""),
    }


def state_json(sess: LockedSession) -> str:
    """确定性序列化（sort_keys＋定分隔符）——同账两拉逐字节同的自证面。"""
    return json.dumps(project_state(sess), ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


# ─────────────────────────────────────────────────────────────────────────
# 宿主：单引擎＋单飞循环线程（唤醒合并）＋操作互斥
# ─────────────────────────────────────────────────────────────────────────
class Host:
    """Web 宿主：POST 操作互斥（oplock）；干活循环一条后台线程消费唤醒（合并踢）；
    引擎异常不杀线程（stderr 一行，流不瘫——probe 不瘫精神）。"""

    def __init__(self, engine: ce.ChatEngine):
        self.engine = engine
        self.oplock = threading.RLock()
        self._wake = threading.Event()

    def kick(self) -> None:
        self._wake.set()                              # 唤醒合并：连点也只并一次跑

    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True, name="chat-web-runner").start()

    def _loop(self) -> None:
        while True:
            self._wake.wait()
            self._wake.clear()
            try:
                self.engine.resume()
            except Exception as exc:                   # noqa: BLE001 宿主兜底：不杀线程
                print(f"[chat-web] 干活循环异常（已兜住）：{exc}", file=sys.stderr, flush=True)

    def op(self, fn, *args) -> str:
        """互斥罩单次结构化操作；返回错误/提示串（空＝成功）。"""
        with self.oplock:
            return fn(*args)

    def state_json(self) -> str:
        return state_json(self.engine.sess)


def build_engine(cfg: ServerConfig, *, clock=time.time, worker_seat=None) -> tuple[LockedSession, ce.ChatEngine]:
    """照 run_loop 同款装配：空账开面（session.opened＋开面注）＋拆解席＋干活人席。"""
    sess = LockedSession(Path(cfg.ledger), clock=clock)
    if not sess.events:
        sid = format(int(sess.clock()), "x")
        sess.append("session.opened", {"sid": sid, "source": cfg.decomposer,
                                       "worker": cfg.worker})
        sess.append("hypothesis.progress", {"note": ce.OPEN_NOTE})
    seat = ce.DecomposerSeat(ce.make_seat(cfg.decomposer), ce.ScriptedDecomposer(),
                             lambda text: sess.append("hypothesis.progress", {"note": text}))
    if worker_seat is None:
        worker_seat = cw.make_worker_seat(
            cfg.worker, lambda text: sess.append("hypothesis.progress", {"note": text}))
    engine = ce.ChatEngine(sess, seat, lambda msg: None, worker=worker_seat,
                           root=Path(cfg.root) if cfg.root else None,
                           workspace=cfg.workspace, live=cfg.live, clock=clock)
    return sess, engine


class WebServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, host: Host, cfg: ServerConfig):
        self.chat_host = host                          # Handler 经 server 取宿主
        self.cfg = cfg                                 # server.host 记对（--host 原样）
        super().__init__(address, Handler)

    def handle_error(self, request, client_address):   # 断连噪音静默（轮询面常态）
        pass


class Handler(BaseHTTPRequestHandler):
    server_version = "chat-web/1"
    protocol_version = "HTTP/1.1"

    @property
    def host(self) -> Host:
        return self.server.chat_host

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj: dict, code: int = 200) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
                   .encode("utf-8"), "application/json")

    def do_GET(self):                                  # noqa: N802（http.server 命名面）
        path = urllib.parse.urlsplit(self.path).path
        if path == "/":
            self._send(200, PAGE.encode("utf-8"), "text/html")
        elif path == "/api/state":
            self._json({"ok": True, **json.loads(self.host.state_json())})
        else:
            self._json({"ok": False, "msg": f"路由不在闭集：GET {path}"}, 404)

    def do_POST(self):                                 # noqa: N802
        path = urllib.parse.urlsplit(self.path).path
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n > 0 else b""
        try:
            req = json.loads(raw.decode("utf-8") or "{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            return self._json({"ok": False, "msg": "请求体不是 JSON"}, 400)
        if not isinstance(req, dict):
            return self._json({"ok": False, "msg": "请求体不是 JSON 对象"}, 400)
        eng, host = self.host.engine, self.host
        if path == "/api/input":
            msg = host.op(eng.submit_text, str(req.get("text", "")))
        elif path == "/api/anchor":
            msg = host.op(eng.anchor_op, str(req.get("op", "")),
                          str(req.get("id", "")), str(req.get("text", "")))
        elif path == "/api/plan":
            action = str(req.get("action", ""))
            if action == "plan":
                msg = host.op(eng.plan_build)
            elif action == "confirm":
                msg = host.op(eng.plan_confirm)
                host.kick()                            # 确认即自动进循环（后台单飞）
            elif action == "reject":
                msg = host.op(eng.plan_reject)
            else:
                return self._json({"ok": False, "msg": f"计划动作不在闭集 [plan, confirm, reject]：{action!r}"}, 400)
        elif path == "/api/escalate":
            msg = host.op(eng.escalate_answer, str(req.get("answer", "")))
            host.kick()                                # 答完回自动循环
        else:
            return self._json({"ok": False, "msg": f"路由不在闭集：POST {path}"}, 404)
        self._json({"ok": msg == "", "msg": msg})

    def log_message(self, fmt, *args):                 # 访问日志静默（启动行自报）
        pass


def startup_lines(cfg: ServerConfig, port: int) -> list[str]:
    lines = []
    if cfg.host in ("0.0.0.0", "::"):
        ips = lan_ips()
        if ips:
            lines.append("局域网可点：" + "  ".join(f"http://{ip}:{port}/" for ip in ips))
        else:
            lines.append("（未探得局域网 IPv4——本机回环仍可点）")
        lines.append(f"chat_web 就绪（绑 {cfg.host} 全网卡 · 端口 {port}）：http://127.0.0.1:{port}/")
    else:
        lines.append(f"chat_web 就绪：http://{cfg.host}:{port}/ （Ctrl-C 停）")
    lines.append(f"会话账 {cfg.ledger}（ui-session@3，页面＝账投影，前端 {POLL_MS}ms 轮询）")
    return lines


def serve(cfg: ServerConfig) -> int:
    sess, engine = build_engine(cfg)
    host = Host(engine)
    srv = WebServer((cfg.host, cfg.port), host, cfg)
    port = srv.server_address[1]
    for ln in startup_lines(cfg, port):
        print(ln, flush=True)
    host.start()
    if ce.ui_state(sess.snapshot()) in ("staged", "running", "delivered"):
        host.kick()                                    # 断线重启：重放＋续跑
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("", flush=True)
    finally:
        srv.server_close()
        with host.oplock:
            if sess.events and sess.events[-1]["type"] != "session.closed":
                sess.append("session.closed", {})
    print(json.dumps({"tool": TOOL, "status": "ok",
                      "detail": {"served": True, "port": port, **cfg.to_json()},
                      "forms_pending": []}, ensure_ascii=False))
    return 0


# ═════════════════════════════════════════════════════════════════════════
# 单页前端（无构建：单 HTML 内联 CSS/JS，中文，零命令全点击；手机宽单列自适应）
# ═════════════════════════════════════════════════════════════════════════
PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>聊天口 · 锚点工作台</title>
<style>
:root{--ok:#16a34a;--bad:#dc2626;--quar:#d97706;--dim:#6b7280;--line:#e5e7eb;--bg:#f4f5f7;--card:#fff;--me:#1f2937}
*{box-sizing:border-box}
body{margin:0;font:15px/1.6 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;background:var(--bg);color:#111827}
#app{display:flex;flex-direction:column;height:100vh;max-width:860px;margin:0 auto}
header{display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center;padding:10px 14px;background:#111827;color:#f9fafb;font-size:13px}
header .sid{font-weight:600}
header .sep{color:#4b5563}
.v-accept{color:var(--ok);font-weight:600}.v-reject{color:var(--bad);font-weight:600}.v-quarantined{color:var(--quar);font-weight:600}
header .v-accept,header .v-reject,header .v-quarantined{color:#4ade80,#f87171,#fbbf24}
header .st{background:#374151;padding:1px 8px;border-radius:10px}
#stream{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:10px}
.bubble{max-width:78%;padding:8px 12px;border-radius:14px;white-space:pre-wrap;word-break:break-word}
.bubble.me{align-self:flex-end;background:var(--me);color:#f9fafb;border-bottom-right-radius:4px}
.bubble.sys{align-self:flex-start;background:var(--card);border:1px solid var(--line);border-bottom-left-radius:4px}
.chain{font-size:13px;color:var(--dim);padding:0 4px}
.chain.me{color:#111827;font-weight:600}
.banner{text-align:center;color:var(--dim);font-size:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px;box-shadow:0 1px 2px rgba(0,0,0,.04)}
.card .card-h{font-weight:700;margin-bottom:6px}
.card.wb{border-left:4px solid #2563eb}
.card.plan{border-left:4px solid #7c3aed}
.card.esc{border-left:4px solid var(--bad)}
.card.esc.live{box-shadow:0 0 0 3px #fecaca}
.card.deliver{border-left:4px solid var(--ok)}
.arow{display:flex;align-items:center;gap:8px;padding:6px 4px;border-bottom:1px dashed var(--line)}
.arow:last-of-type{border-bottom:none}
.arow label{flex:1;display:flex;gap:6px;align-items:baseline;cursor:pointer;word-break:break-word}
.arow .aid{font-weight:700;color:#2563eb}
.arow .ops{white-space:nowrap}
.tau{display:inline-block;font-size:11px;line-height:1;padding:3px 7px;border-radius:8px;background:#eef2ff;color:#3730a3}
.tau-code{background:#e0f2fe;color:#075985}.tau-config{background:#fef3c7;color:#92400e}
.tau-test{background:#dcfce7;color:#166534}.tau-doc{background:#f3e8ff;color:#6b21a8}
.addrow{display:flex;gap:6px;margin-bottom:8px}
input[type=text]{flex:1;padding:8px 10px;border:1px solid var(--line);border-radius:8px;font:inherit;min-width:0}
button{font:inherit;border:1px solid var(--line);background:var(--card);border-radius:8px;padding:6px 12px;cursor:pointer}
button:hover{background:#f9fafb}
button.primary{background:#2563eb;border-color:#2563eb;color:#fff;font-weight:700;padding:10px 16px;width:100%;margin-top:8px}
button.primary:hover{background:#1d4ed8}
button.ok{background:var(--ok);border-color:var(--ok);color:#fff}
button.bad{background:var(--bad);border-color:var(--bad);color:#fff}
button.quar{background:var(--quar);border-color:var(--quar);color:#fff}
button.mini{padding:2px 10px;font-size:13px}
button.ghost{background:transparent}
.btnrow{display:flex;gap:8px;margin-top:8px;flex-wrap:wrap}
.prow{padding:2px 0}.erow{font-size:13px;color:var(--dim);padding:2px 0 2px 12px}
.esc-detail{font-weight:600}.esc-hint{font-size:13px;color:var(--dim);margin:4px 0 2px}
.trow{color:var(--dim)}
.verdict{font-weight:600}.verdict.ok{color:var(--ok)}.verdict.bad{color:var(--bad)}
details.drow{border-bottom:1px dashed var(--line);padding:4px 0}
details.drow summary{cursor:pointer;list-style:none}
details.drow summary::before{content:"▸ "}
details[open].drow summary::before{content:"▾ "}
details.drow pre{background:#f9fafb;border:1px solid var(--line);border-radius:6px;padding:8px;font-size:12px;overflow-x:auto;white-space:pre-wrap;word-break:break-all}
.foot{font-size:12px;color:var(--dim);margin-top:6px}
footer{display:flex;gap:8px;align-items:center;padding:10px 14px;background:var(--card);border-top:1px solid var(--line)}
footer #send{background:#111827;color:#fff;border-color:#111827;font-weight:700;white-space:nowrap}
#hintbar{padding:0 14px 8px;background:var(--card);font-size:12px;color:var(--dim);border-top:1px solid var(--line)}
#toast{position:fixed;left:50%;transform:translateX(-50%);bottom:86px;background:#111827;color:#fff;padding:8px 16px;border-radius:8px;font-size:13px;opacity:0;transition:opacity .2s;pointer-events:none;max-width:86vw}
#toast.show{opacity:.96}
@media (max-width:640px){
 #app{max-width:100%}
 header{font-size:12px;gap:4px 10px}
 .bubble{max-width:92%}
 #stream{padding:10px}
}
</style>
</head>
<body>
<div id="app">
 <header>
  <span class="sid" id="sid">会话 —</span><span class="sep">｜</span>
  <span id="prog">任务 0/0</span><span class="sep">｜</span>
  <span id="verds"><span class="v-accept">收 0</span> <span class="v-reject">退 0</span> <span class="v-quarantined">隔 0</span></span><span class="sep">｜</span>
  <span id="seats">拆解 —｜干活 —</span>
  <span class="st" id="statecn">—</span>
 </header>
 <main id="stream"></main>
 <div id="hintbar"><span id="hint">连接中…</span></div>
 <footer>
  <input type="text" id="box" placeholder="输入意图或问题（如：链况）" autocomplete="off">
  <button id="send" onclick="send()">发送</button>
 </footer>
</div>
<div id="toast"></div>
<script>
"use strict";
var S=null, editing=null, localMarks=null, stick=true, T=null;
function $(id){return document.getElementById(id);}
function esc(s){return String(s==null?"":s).replace(/[&<>"']/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];});}
function toast(m){var t=$("toast");t.textContent=m;t.classList.add("show");clearTimeout(T);T=setTimeout(function(){t.classList.remove("show");},3200);}
function originNote(a){return String(a.origin||"").indexOf("history:")===0?"（"+a.origin.split(":")[1]+"·已归一）":"";}
function sameSet(a,b){if(!Array.isArray(a)||!Array.isArray(b)||a.length!==b.length)return false;var x=a.slice().sort(),y=b.slice().sort();for(var i=0;i<x.length;i++)if(x[i]!==y[i])return false;return true;}

async function api(path,body){
  try{
    var r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body||{})});
    var j=await r.json();
    if(j&&j.msg)toast(j.msg);
  }catch(e){toast("请求失败（服务在吗？）");}
  poll();
}
function poll(){fetch("/api/state").then(function(r){return r.json();}).then(render).catch(function(){});}
function render(st){
  S=st;
  if(localMarks!==null&&sameSet(localMarks,st.workbench.marks))localMarks=null;
  $("sid").textContent="会话 "+(st.sid||"—");
  $("prog").textContent="任务 "+st.counts.done+"/"+st.counts.total;
  $("verds").innerHTML='<span class="v-accept">收 '+st.counts.accept+'</span> <span class="v-reject">退 '+st.counts.reject+'</span> <span class="v-quarantined">隔 '+st.counts.quarantined+'</span>';
  $("seats").textContent="拆解 "+st.seats.decomposer+"｜干活 "+st.seats.worker;
  $("statecn").textContent=st.state_cn;
  $("hint").textContent=st.input_hint||"";
  var h=[];
  for(var i=0;i<st.blocks.length;i++)h.push(blockHtml(st.blocks[i]));
  var m=$("stream");m.innerHTML=h.join("")||'<div class="banner">（空会话——输入一句话意图开拆）</div>';
  var box=$("box");
  box.placeholder=(st.state==="escalate-wait")?"退人待答：点上方退人卡的按钮（也可问「链况」）":"输入意图或问题（如：链况）";
  if(editing!==null){var ei=$("edit-input");if(ei){ei.focus();ei.setSelectionRange(ei.value.length,ei.value.length);}}
  if(stick)m.scrollTop=m.scrollHeight;
}
function blockHtml(b){
  switch(b.kind){
   case "open":return '<div class="banner">— 会话开启 ui-session@3 · sid '+esc(b.sid)+' · 拆解源 '+esc(b.source)+' · 干活 '+esc(b.worker||"—")+' —</div>';
   case "close":return '<div class="banner">— 会话关闭（页面＝账投影，重开即重放本账）—</div>';
   case "intent":return '<div class="bubble me">'+esc(b.text)+'</div>';
   case "query":return '<div class="bubble sys">答 ▸ '+esc(b.answer)+'</div>';
   case "chain":return '<div class="chain'+(b.me?" me":"")+'">'+(b.me?"你 ▸ ":"链 ▸ ")+esc(b.text)+'</div>';
   case "task":return '<div class="trow">⏸ T'+b.no+" ["+esc(b.tau)+"] "+esc(b.text)+"</div>";
   case "verdict":return '<div class="verdict '+(b.ok?"ok":"bad")+'">'+(b.ok?"✔ ":"✖ ")+esc(b.text)+"</div>";
   case "task_done":
     var ic={accept:'<span class="v-accept">✔</span>',reject:'<span class="v-reject">✖</span>',quarantined:'<span class="v-quarantined">🧱</span>'}[b.verdict]||"?";
     return '<div>'+ic+" "+esc(b.text)+"</div>";
   case "workbench":return workbenchHtml(b);
   case "plan":return planHtml(b);
   case "escalate":return escalateHtml(b);
   case "delivery":return deliveryHtml(b);
  }
  return "";
}
function workbenchHtml(b){
  if(!b.live){
    var sh='<div class="card wb"><div class="card-h">⚓ 锚点工作台（第 '+b.round+" 轮 · "+b.anchors.length+" 条）</div>";
    for(var i=0;i<b.anchors.length;i++){var a=b.anchors[i];
      sh+='<div class="arow"><span class="aid">'+esc(a.id)+'</span><span class="tau tau-'+esc(a.tau)+'">'+esc(a.tau)+"</span><span>"+esc(a.text)+originNote(a)+"</span></div>";}
    return sh+"</div>";
  }
  var wb=S.workbench, marks={};
  var mk=(localMarks!==null?localMarks:wb.marks);
  for(var j=0;j<mk.length;j++)marks[mk[j]]=1;
  var h='<div class="card wb"><div class="card-h">⚓ 锚点工作台（第 '+wb.round+" 轮 · "+wb.anchors.length+" 条）</div>";
  h+='<div class="addrow"><input type="text" id="add-input" placeholder="＋添加锚点：一句话（τ 按关键词猜）"><button onclick="addAnchor()">＋添加锚点</button></div>';
  var n=0;
  for(var k=0;k<wb.anchors.length;k++){var x=wb.anchors[k];
    if(editing===x.id){
      h+='<div class="arow"><input type="text" id="edit-input" value="'+esc(x.text)+'"><button class="ok mini" onclick="saveEdit(\''+x.id+'\')">保存</button><button class="ghost mini" onclick="editing=null;render(S)">取消</button></div>';
      continue;
    }
    var ck=marks[x.id]?1:0;n+=ck;
    h+='<div class="arow"><label><input type="checkbox" '+(ck?"checked":"")+' onchange="toggle(\''+x.id+'\',this.checked)"><span class="aid">'+esc(x.id)+'</span><span class="tau tau-'+esc(x.tau)+'">'+esc(x.tau)+"</span><span>"+esc(x.text)+originNote(x)+"</span></label>"
      +'<span class="ops"><button class="mini" onclick="startEdit(\''+x.id+'\')">改</button> <button class="mini" onclick="delAnchor(\''+x.id+'\')">删</button></span></div>';
  }
  h+='<button class="primary" onclick="doPlan()">'+(n>0?"执行选中 ("+n+")":"执行全部 ("+wb.anchors.length+")")+"</button></div>";
  return h;
}
function planHtml(b){
  var h='<div class="card plan"><div class="card-h">🗺 计划（'+b.tasks.length+" 任务 · "+b.edges.length+" 边）</div>";
  for(var i=0;i<b.tasks.length;i++){var t=b.tasks[i];
    h+='<div class="prow">T'+t.no+' <span class="tau tau-'+esc(t.tau)+'">'+esc(t.tau)+"</span> "+esc(t.text)+"（"+esc(t.anchor)+"）</div>";}
  for(var j=0;j<b.edges.length;j++){var e=b.edges[j];
    h+='<div class="erow">边 '+e["from"]+"→"+e.to+"（"+esc(e.pair)+"）"+esc(e.pre)+"｜"+esc(e.post)+"</div>";}
  if(b.live)h+='<div class="btnrow"><button class="ok" onclick="confirmPlan()">确认开工</button><button class="ghost" onclick="rejectPlan()">打回重挑</button></div>';
  return h+"</div>";
}
function escalateHtml(b){
  var h='<div class="card esc'+(b.pending?" live":"")+'"><div class="card-h">⚠ 退人卡（'+esc(b.trigger)+"）</div>";
  h+='<div class="esc-detail">'+esc(b.detail)+'</div><div class="esc-hint">'+esc(b.hint)+"</div>";
  if(b.pending)h+='<div class="btnrow"><button class="ok" onclick="answer(\'y\')">收下（y）</button><button class="bad" onclick="answer(\'n\')">退回（n）</button><button class="quar" onclick="answer(\'q\')">隔离（q）</button></div>';
  return h+"</div>";
}
function deliveryHtml(b){
  var mk={accept:"✔",reject:"✖",quarantined:"🧱"};
  var h='<div class="card deliver"><div class="card-h">📦 交付卡（'+b.n+"/"+b.m+" 成 · 已否复用 "+b.reuse+"）</div>";
  for(var i=0;i<b.rows.length;i++){var r=b.rows[i];
    h+='<details class="drow"><summary><span class="v-'+esc(r.verdict)+'">'+(mk[r.verdict]||"?")+"</span> T"+r.no+" · "+r.attempts+" 试｜"+esc(r.evidence)+"｜"+esc(r.path||"—")
      +"</summary><pre>命令："+esc(r.command)+"\n退出码："+esc(r.exit)+"\n输出尾部："+esc(r.tail)+"</pre></details>";}
  h+='<div class="foot">工作区 '+esc(b.workspace||"—")+(b.live?"（--live：真仓直写已留前像）":"（隔离面：真仓零写入）")+"</div></div>";
  return h;
}
function toggle(id,checked){
  var wb=S.workbench,mk=(localMarks!==null?localMarks:wb.marks).slice(),out=[],seen={};
  for(var i=0;i<mk.length;i++){if(mk[i]!==id&&!seen[mk[i]]){out.push(mk[i]);seen[mk[i]]=1;}}
  if(checked)out.push(id);
  localMarks=out;
  api("/api/anchor",{op:"toggle",id:id});
}
function startEdit(id){editing=id;render(S);}
function saveEdit(id){var v=$("edit-input").value.trim();if(!v){toast("（新句为空——不改）");return;}editing=null;api("/api/anchor",{op:"edit",id:id,text:v});}
function delAnchor(id){editing=null;api("/api/anchor",{op:"delete",id:id});}
function addAnchor(){var v=$("add-input").value.trim();if(!v){toast("（新锚点句为空——不加）");return;}api("/api/anchor",{op:"add",text:v});}
function doPlan(){api("/api/plan",{action:"plan"});}
function confirmPlan(){api("/api/plan",{action:"confirm"});}
function rejectPlan(){api("/api/plan",{action:"reject"});}
function answer(a){api("/api/escalate",{answer:a});}
async function send(){
  var b=$("box"),v=b.value.trim();if(!v)return;b.value="";
  await api("/api/input",{text:v});
}
$("box").addEventListener("keydown",function(ev){if(ev.key==="Enter"){ev.preventDefault();send();}});
$("stream").addEventListener("scroll",function(){var m=$("stream");stick=m.scrollHeight-m.scrollTop-m.clientHeight<60;});
poll();setInterval(poll,800);
</script>
</body>
</html>
"""


# ─────────────────────────────────────────────────────────────────────────
# 自测（全离线；fixture 演员照 3b 先例；HTTP 走真 socket＝端点全型）
# ─────────────────────────────────────────────────────────────────────────
def selftest() -> int:
    import contextlib
    import io
    import tempfile
    import urllib.error
    import urllib.request

    results: list[tuple[str, bool, str]] = []

    def rec(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, bool(ok), str(detail)))

    def code_of(fn) -> int:
        try:
            return fn()[0]
        except urllib.error.HTTPError as e:
            return e.code

    def usage_flag(argv) -> bool:
        try:
            make_config(argv)
            return False
        except UsageError:
            return True

    CLOCK = 1790000000.0                          # 确定性桩：钟固定

    # 1) TUI 55 项等量迁绿（引擎抽取不破原面——chat_entry --selftest 原样全绿）
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = ce.selftest()
    rec("TUI 迁绿·chat_entry --selftest 55 项等量全绿（ChatEngine 抽取不破原面）",
        rc == 0 and "自测 55 项：全绿" in buf.getvalue())

    # —— 测试服务器工装 ——
    def start(td, *, worker_seat=None, host_addr="127.0.0.1", cfg_host=None):
        cfg = ServerConfig(host=cfg_host or host_addr, port=0,
                           ledger=Path(td) / "web-session.ndjson", root=str(td),
                           decomposer="scripted", worker="scripted")
        sess, engine = build_engine(cfg, clock=lambda: CLOCK, worker_seat=worker_seat)
        h = Host(engine)
        srv = WebServer((cfg.host, cfg.port), h, cfg)
        threading.Thread(target=srv.serve_forever, daemon=True).start()   # 服务循环
        h.start()                                                        # 干活循环
        return cfg, sess, engine, srv, f"http://127.0.0.1:{srv.server_address[1]}"

    def get(url):
        with urllib.request.urlopen(url, timeout=15) as r:
            return r.status, r.read()

    def post(url, obj):
        req = urllib.request.Request(url, data=json.dumps(obj).encode("utf-8"),
                                     headers={"Content-Type": "application/json"},
                                     method="POST")
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read()

    def wait_state(base, want, tries=40):
        for _ in range(tries):
            _, raw = get(base + "/api/state")
            st = json.loads(raw)
            if st["state"] == want:
                return st
            time.sleep(0.05)
        return json.loads(get(base + "/api/state")[1])

    class _FixedWorker:
        """固定提案演员：恒返同一提案（受保护面触发用；照 3b selftest 先例）。"""
        def __init__(self, prop):
            self.prop = prop
        def work(self, task, ctx):
            return dict(self.prop)

    # 2) 页面单页：关键控件全在＋零外链零构建（禁 npm/框架/CDN 的机械面）
    with tempfile.TemporaryDirectory() as td:
        _, _, _, srv, base = start(td)
        try:
            code, page = get(base + "/")
            p = page.decode("utf-8")
            keys = ("锚点工作台", "＋添加锚点", "执行选中", "确认开工", "打回重挑",
                    "退人卡", "收下", "退回", "隔离", "交付卡", "发送", "链况",
                    "会话", "任务", "拆解")
            no_external = ("src=\"http" not in p and "src='http" not in p
                           and "href=\"http" not in p and "<link" not in p
                           and "import " not in p and "npm" not in p.lower())
            rec("页面·GET / 单页含关键控件（工作台/添加/执行/确认/打回/退人三键/交付/发送）",
                code == 200 and all(k in p for k in keys))
            rec("页面·零外链零构建（无 <link>/外源 src/import——内联 CSS/JS 单文件）",
                no_external and "<style>" in p and "<script>" in p)

            # 3) state 投影确定性：同账两拉逐字节同＋块型全在闭集
            s1 = get(base + "/api/state")[1]
            s2 = get(base + "/api/state")[1]
            st = json.loads(s1)
            ok3 = (s1 == s2 and st["schema"] == STATE_SCHEMA
                   and st["state"] == "idle" and isinstance(st["blocks"], list)
                   and all(b["kind"] in BLOCK_KINDS for b in st["blocks"])
                   and st["input_hint"])
            rec("投影·GET /api/state 同账两拉逐字节同（无钟注入、块型全在闭集）", ok3)

            # 4) POST /api/input：意图→拆解入列（scripted 六候选→四条入列）＋自由问照接
            post(base + "/api/input", {"text": "链况"})
            post(base + "/api/input", {"text": "想给聊天口加锚点工作台"})
            evs = json.loads(get(base + "/api/state")[1])
            ok4 = (evs["state"] == "anchor-edit"
                   and [a["id"] for a in evs["workbench"]["anchors"]] == ["a1", "a2", "a3", "a6"]
                   and evs["workbench"]["anchors"][3]["origin"] == "history:h12"
                   and any(b["kind"] == "query" and "链况" in b["answer"] for b in evs["blocks"])
                   and any(b["kind"] == "workbench" and b.get("live") for b in evs["blocks"]))
            rec("输入·POST /api/input 意图→拆解四条入列＋「链况」自由问照答（走账）", ok4)

            # 5) POST /api/anchor 四操作走账（toggle 勾/去勾、edit 带 was、delete、add 猜 τ）
            post(base + "/api/anchor", {"op": "toggle", "id": "a2"})
            post(base + "/api/anchor", {"op": "toggle", "id": "a3"})
            post(base + "/api/anchor", {"op": "toggle", "id": "a3"})      # 去勾
            post(base + "/api/anchor", {"op": "edit", "id": "a2", "text": "锚点工作台写进铭牌（已核）"})
            post(base + "/api/anchor", {"op": "delete", "id": "a6"})
            post(base + "/api/anchor", {"op": "add", "text": "给新流补一条导出测试"})
            r_bad = json.loads(post(base + "/api/anchor", {"op": "vibe", "id": "a1"})[1])
            r_empty = json.loads(post(base + "/api/anchor", {"op": "edit", "id": "a2", "text": " "})[1])
            evs = json.loads(get(base + "/api/state")[1])
            types = [e["type"] for e in ce.Session(Path(td) / "web-session.ndjson").events]
            marks_hist = [e["payload"]["ids"] for e in ce.Session(Path(td) / "web-session.ndjson").events
                          if e["type"] == "anchor.selected"]
            wb = evs["workbench"]
            ok5 = ("anchor.selected" in types and marks_hist == [["a2"], ["a2", "a3"], ["a2"]]
                   and "anchor.edited" in types and "anchor.deleted" in types
                   and "anchor.added" in types
                   and [a["id"] for a in wb["anchors"]] == ["a1", "a2", "a3", "a7"]
                   and next(a for a in wb["anchors"] if a["id"] == "a7")["tau"] == "test"
                   and wb["marks"] == ["a2"]
                   and r_bad["ok"] is False and r_empty["ok"] is False)
            rec("锚点·POST /api/anchor 四操作走账（勾/去勾双向、改带 was、删、加猜 τ；越闭集/空句拒）", ok5)

            # 6) POST /api/plan：plan→plan-review→reject 打回（选中集保留）＋ plan 全流至交付
            post(base + "/api/plan", {"action": "plan"})                  # 用标记 a2（单锚）
            st = json.loads(get(base + "/api/state")[1])
            plan_block = [b for b in st["blocks"] if b["kind"] == "plan"][-1]
            ok6a = (st["state"] == "plan-review" and plan_block["live"]
                    and [t["anchor"] for t in st["plan"]["tasks"]] == ["a2"]
                    and plan_block["tasks"][0]["anchor"] == "a2")
            post(base + "/api/plan", {"action": "reject"})                # 打回→编辑面（标记保留）
            st = json.loads(get(base + "/api/state")[1])
            ok6b = (st["state"] == "anchor-edit" and st["workbench"]["marks"] == ["a2"]
                    and any(b["kind"] == "chain" and "计划打回" in b["text"] for b in st["blocks"]))
            rec("计划·POST /api/plan plan→待确认→reject 打回（选中集保留、打回行进流）",
                ok6a and ok6b)

            post(base + "/api/plan", {"action": "plan"})                  # 再交（仍用 a2）
            post(base + "/api/plan", {"action": "confirm"})               # 确认→后台循环→交付
            st = wait_state(base, "delivered")
            types = [e["type"] for e in ce.Session(Path(td) / "web-session.ndjson").events]
            deliv = [b for b in st["blocks"] if b["kind"] == "delivery"]
            ok6c = (st["state"] == "delivered" and st["counts"] == {"total": 1, "done": 1,
                                                                    "accept": 1, "reject": 0,
                                                                    "quarantined": 0}
                    and "plan.confirmed" in types and "task.staged" in types
                    and "task.done" in types and "edit.executed" in types
                    and "evidence.checked" in types
                    and deliv and deliv[-1]["rows"][0]["evidence"] == "check:pass"
                    and deliv[-1]["rows"][0]["command"]
                    and (Path(td) / ".chat-work" / st["sid"]).is_dir()
                    and (Path(td) / ".chat-work" / st["sid"] / "notes").is_dir())
            rec("计划·confirm→自动循环至交付（counts 1/1·task.done 走账·交付卡带命令硬证·工作区镜像落地）",
                ok6c)

            # 7) 交付后再拉 state 两拉逐字节同（全流后投影仍确定）
            f1 = get(base + "/api/state")[1]
            f2 = get(base + "/api/state")[1]
            rec("投影·全流跑毕后同账两拉仍逐字节同", f1 == f2)

            # 8) 提交新意图开新一轮（delivered→anchor-edit）
            post(base + "/api/input", {"text": "再来一个意图"})
            st = json.loads(get(base + "/api/state")[1])
            rec("轮次·交付后新意图开新一轮（delivered→anchor-edit 第 2 轮）",
                st["state"] == "anchor-edit" and st["workbench"]["round"] == 2)
        finally:
            srv.server_close()

    # 9) 退人卡端到端（受保护面 fixture：闯法面提案→浮卡→POST /api/escalate y 放行→续跑交付）
    with tempfile.TemporaryDirectory() as td:
        led = Path(td) / "esc.ndjson"
        sess = LockedSession(led, clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "w9", "source": "scripted", "worker": "scripted"})
        sess.append("hypothesis.progress", {"note": ce.OPEN_NOTE})
        seat = ce.DecomposerSeat(ce.ScriptedDecomposer(), ce.ScriptedDecomposer(),
                                 lambda t: sess.append("hypothesis.progress", {"note": t}))
        wseat = cw.WorkerSeat(_FixedWorker({"path": "core/law/evil.toml", "content": "# 占位\n",
                                            "note": "试闯法面"}), cw.ScriptedWorker(),
                              lambda t: sess.append("hypothesis.progress", {"note": t}))
        engine = ce.ChatEngine(sess, seat, lambda m: None, worker=wseat, root=Path(td),
                               clock=lambda: CLOCK)
        h = Host(engine)
        cfg = ServerConfig(host="127.0.0.1", port=0, ledger=led, root=str(td),
                           decomposer="scripted", worker="scripted")
        srv = WebServer((cfg.host, cfg.port), h, cfg)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        h.start()
        try:
            post(base_url(srv) + "/api/input", {"text": "试闯法面"})
            post(base_url(srv) + "/api/anchor", {"op": "add", "text": "配置 core/law 试闯政策"})
            post(base_url(srv) + "/api/anchor", {"op": "toggle", "id": "a7"})   # τ=config
            post(base_url(srv) + "/api/plan", {"action": "plan"})
            st = wait_state(base_url(srv), "plan-review")
            # 只勾了 a7（其余未勾）→ 单任务计划
            post(base_url(srv) + "/api/plan", {"action": "confirm"})
            st = wait_state(base_url(srv), "escalate-wait")
            esc_blocks = [b for b in st["blocks"] if b["kind"] == "escalate" and b["pending"]]
            ok9a = (st["state"] == "escalate-wait" and st["pending_escalation"]
                    and st["pending_escalation"]["trigger"] == "受保护面"
                    and "core/law/evil.toml" in st["pending_escalation"]["detail"]
                    and esc_blocks)
            r_bad = json.loads(post(base_url(srv) + "/api/escalate", {"answer": "x"})[1])
            post(base_url(srv) + "/api/escalate", {"answer": "y"})
            st = wait_state(base_url(srv), "delivered")
            types = [e["type"] for e in ce.Session(led).events]
            ok9b = (r_bad["ok"] is False and "escalate.answered" in types
                    and st["counts"]["accept"] == 1
                    and (Path(td) / ".chat-work" / "w9" / "core" / "law" / "evil.toml").is_file()
                    and any(b["kind"] == "delivery" for b in st["blocks"]))
            rec("退人·受保护面端到端（浮卡 pending→答 y 放行→续跑至交付·工作区镜像落地·越闭集答拒）",
                ok9a and ok9b)
        finally:
            srv.server_close()

    # 10) --host 0.0.0.0 记对（cfg 原样记＋server 绑址对表＋lan_ips 全 IPv4 非 loopback）
    cfg0 = make_config(["--host", "0.0.0.0", "--port", "0"])
    cfgd = make_config([])
    with tempfile.TemporaryDirectory() as td:
        cfg0.ledger = Path(td) / "l.ndjson"
        cfg0.root = str(td)
        cfg0.worker = "scripted"
        _, engine0 = build_engine(cfg0, clock=lambda: CLOCK)
        h0 = Host(engine0)
        srv0 = WebServer((cfg0.host, cfg0.port), h0, cfg0)
        try:
            ips = lan_ips()
            ok10 = (cfg0.host == "0.0.0.0" and srv0.server_address[0] == "0.0.0.0"
                    and srv0.cfg.host == "0.0.0.0"
                    and cfgd.host == DEFAULT_HOST and cfgd.port == DEFAULT_PORT
                    and all(isinstance(x, str) and x.count(".") == 3
                            and not x.startswith("127.") for x in ips))
        finally:
            srv0.server_close()
        rec("绑址·--host 0.0.0.0 时 cfg 与 server.host 记对（缺省 127.0.0.1:8317；lan_ips 全真 IPv4）",
            ok10)

    # 11) 路由闭集负例（GET/POST 越集 404）＋用法错负例
    with tempfile.TemporaryDirectory() as td:
        _, _, _, srv, base = start(td)
        try:
            code404g = code_of(lambda: get(base + "/api/nope"))
            code404p = code_of(lambda: post(base + "/api/nope", {}))
            bad_flag = usage_flag(["--vibe"])
            rec("闭集·路由越集 404＋未知旗用法错（fail-closed）",
                code404g == 404 and code404p == 404 and bad_flag)
        finally:
            srv.server_close()

    failed = [n for n, ok, _ in results if not ok]
    for name, ok, detail in results:
        line = f"  [{'PASS' if ok else 'FAIL'}] {name}"
        if detail and not ok:
            line += f"   ← {detail}"
        print(line)
    print(f"  自测 {len(results)} 项：{'全绿' if not failed else f'红 {len(failed)} 项'}")
    print(json.dumps({"tool": TOOL, "status": "ok" if not failed else "reject",
                      "detail": {"checks": len(results), "failed": failed},
                      "forms_pending": []}, ensure_ascii=False))
    return 0 if not failed else 1


def base_url(srv) -> str:
    return f"http://127.0.0.1:{srv.server_address[1]}"


# ─────────────────────────────────────────────────────────────────────────
# 入口
# ─────────────────────────────────────────────────────────────────────────
def _usage() -> int:
    print("用法：chat_web.py [--host <绑址>][--port <端口>][--ledger <会话账>][--root <引擎根>] "
          "[--decomposer scripted|llm|deep][--worker llm|scripted][--workspace <目录>][--live] "
          "| --selftest", file=sys.stderr)
    print(json.dumps({"tool": TOOL, "status": "usage", "detail": "chat_web.py",
                      "forms_pending": []}, ensure_ascii=False))
    return 2


def main(argv: list[str]) -> int:
    if argv[:1] == ["--selftest"]:
        return selftest()
    try:
        cfg = make_config(argv)
    except UsageError as e:
        print(f"用法错：{e}", file=sys.stderr)
        return _usage()
    return serve(cfg)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

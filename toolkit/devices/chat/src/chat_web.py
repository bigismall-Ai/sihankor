#!/usr/bin/env python3
"""人机交互入口 Web 面（chat_web）——聊天口五步流的全点击单页 Web：零键盘命令（TUI 按键语义全按钮化）、零第三方依赖（纯标准库 http.server 后端＋无构建单页内联前端，禁 npm/框架/CDN）；拆解检出接线批：--decomposer llm 真拆解＋判同塔去重＋跨会话记忆（chat-memory），已否剔除锚点灰条带〔救回〕；自主档位批：顶栏三档切换（guided 引导／semi 半自主／auto 全自主——即时生效走账）＋auto 档锚点工作台只读速览＋输入框句首临时档（「这单直接干」＝本单 auto、「这单先给我看」＝本单 guided）；问句分流批：意图先判 task|question（判官独立批：llm 拆解席判官共用一次调用、deep/scripted 拆解席判官自发一次独立调用〔chat-router 记名〕，LLM 缺席才退句末问号启发且缺席原因入事件——build_engine 生产装配自动配判官），问句走答问路径出答问卡（query.answered.llm 渲进右栏）不出任务，检查执法按落点扩展名选型、τ 纠偏留痕（tau_corrected）不判红。
三栏版（左导航·中展示·右聊天侧栏；桌面宽度优先）：
    左＝组织架构（只读席位树：主编排 G 席·GLM-5.3／拆解 proposer·按会话实际／执行 worker·
        按会话实际／语义眼 c7tower·启动时本地探测在线/离线，拿不到标未配置）＋项目列表
        （项目可建、项目下模块可建、点模块＝切换当前工作模块；v1 不做删除/改名）；
    中＝展示框（空态指引→锚点工作台→计划卡→执行进度→交付卡；退人红卡唯一打断面置顶；
        极简顶条＝当前模块路径＋状态＋档位三选一切换＋单飞占用注记）；
    右＝聊天侧栏（当前模块聊天历史滚动＋上下文小节：锚点数/任务进度/干活人/全局单飞/
        最近一次上下文装配字符数＋常驻底部输入框）。
用法：
    python3 sih chat-web [--host <绑址>][--port <端口>][--ledger <会话账>][--root <引擎根>]
                           [--decomposer scripted|llm|deep][--worker llm|scripted]
                           [--workspace <目录>][--live][--mode guided|semi|auto]
        # 起三栏单页 Web（缺省 http://127.0.0.1:8317/）。引擎＝chat_entry.ChatEngine
        # （每模块一个实例、一个会话账——互相独立，多标签不串台）；一切会话操作走
        # 会话账（schema ui-session@3，词表闭集零改动），页面状态＝全账投影
        # （GET /api/state，前端 800ms 轮询；同账两拉逐字节同——投影无钟注入）。
        # 断线重启＝重放账面＋自动续跑（未毕任务续、隔离到期浮卡）＋按管理面恢复项目/模块。
        # 拆解检出接线批：启动建议 --decomposer llm（真拆解＋判同塔去重＋跨会话记忆
        # state/chat-memory/chat-memory.toml——持久面全宿主一份可写；判同塔＝塔桥共享一进程，
        # SIH_TOWER_PYTHON 指定解释器；塔缺席退 canon-only＋一行如实记）；缺省 scripted
        # 保测试稳定。
        # 自主档位批：--mode 设初始档（缺省 guided；已有会话以账内最后一次切档为准）；
        # 顶栏三选一切档即时生效走账（session.mode_changed）；auto 档锚点工作台仍显示
        # （只读速览、不等待——拆解结果可见但流不停，人可事后翻账）；输入框句首
        # 「这单直接干 …」＝本意图 auto、「这单先给我看 …」＝本意图 guided（仅当单生效
        # 不落会话档，走账 intent_mode_override）。退人五触发任何档照停（法拦不住跳）。
    python3 sih chat-web --selftest             # 离线自测：TUI 70 项等量迁绿＋端点全型＋
                                                  # state 投影确定性＋anchor·plan·escalate 走账＋
                                                  # 页面关键控件＋--host 0.0.0.0 记对＋
                                                  # 项目/模块面＋救回端到端＋
                                                  # 自主档位端到端（切档/auto 零停/临时档/semi 一停）
退出码：0＝ok；1＝自测有红；2＝用法错。stdout 末行恰单行 JSON。

数据模型（本批新增，管理面≠账本）：
    <ledger 同目录>/web-projects.json —— {"projects":[{"id","name","modules":
    [{"id","name","sid"}]}]}。项目/模块＝管理面状态（原子替换写）；模块首次选中时若无
    sid → 经 ChatEngine 新建会话（账件 <ledger 同目录>/web-<sid>.ndjson），sid 记回
    json；主账本（--ledger 件）＝默认模块的会话账（首跑主账本已有旧会话→默认模块绑旧
    sid，历史承接到新界面；空账→开新会话——用户进来零配置可用）。chat 会话账
    （ui-session@3 事件闭集）一字不动——管理数据不进账本；含 @1/@2 老行的账照常重放。
    选择态由浏览器持有（localStorage 记选中模块 id），请求随带 module_id（缺省＝默认
    模块）；刷新按上次选中模块恢复，聊天历史与工作台状态从账投影恢复（流＝账投影不破）。

端点十型（路由闭集，越集 404）：
    GET  /               单页（内联 CSS/JS，中文，三栏全点击）
    GET  /api/state      当前模块全账投影 JSON（?module=<id>，缺省默认模块；
                         schema chat-web@2；确定性序列化 sort_keys＋定分隔符；
                         另带 projects 树＋org 席位树＋busy 单飞面）
    GET  /api/projects   列项目/模块/默认模块＋org（管理面只读投影）
    POST /api/projects   {"name"} → 建项目
    POST /api/modules    {"project_id","name"} → 建模块（不建会话——首次选中才绑）
    POST /api/select     {"module_id"} → 选模块（未绑会话即建会话记回 json）
    POST /api/input      {"module_id","text"} → 意图/自由问（engine.submit_text 走账）
    POST /api/anchor     {"module_id","op":"toggle|edit|delete|add|rescue","id","text","target"?}
                         → 走账（rescue＝已否剔除/扣留翻案：灰条带〔救回〕→ anchor.rescued
                         落账入列（落点从扣留记录原样带回）；edit 带 target＝一并改落点）
    POST /api/plan       {"module_id","action":"plan|confirm|reject"} → 执行选中／
                         确认开工／打回重挑（confirm 受全局单飞约束：别的模块在跑即拒）
    POST /api/escalate   {"module_id","answer":"y|n|q"} → 退人卡答＋踢续跑
    POST /api/mode       {"module_id","mode":"guided|semi|auto"} → 切档（走账
                         session.mode_changed、即时生效；越闭集 ok:false）

线程纪律：每模块一条干活循环后台线程（各持唤醒 Event）；全局 runlock 串行化一切
resume()——同时最多一个 worker 在跑（原型约束，别的模块点「确认开工」即拒并如实提示
「已有任务在跑（某项目·某模块）」）；会话账逐事件写锁（LockedSession：append 原子、
snapshot 一致）；操作面互斥（oplock）只罩单次操作不罩循环——循环跑着 /api/state 照样
即时应答。治理静默照 3b：循环机械事件只进账，页面只现自动判定一行、退人卡与交付卡。
"""
from __future__ import annotations

import json
import os
import re
import socket
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import desk_wake as _wake
import chat_entry as ce
import chat_worker as cw

TOOL = "chat_web"
STATE_SCHEMA = "chat-web@2"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8317
POLL_MS = 800                                   # 前端轮询周期（毫秒）
BUSY_STATES = ("staged", "running", "escalate-wait")   # 单飞占用态（退人待答也占位）

# 页面块型闭集（投影面；改块型＝改本闭集并同批过自测）
BLOCK_KINDS = frozenset({
    "open", "close", "intent", "chain", "query", "workbench", "plan", "task",
    "verdict", "escalate", "task_done", "delivery",
})

_INPUT_HINTS = {
    "idle": "输入一句话意图开拆，或问「链况 / 帮助」；句首「这单直接干」＝本单全自主、「这单先给我看」＝本单引导",
    "anchor-edit": "锚点操作点中间栏卡片上的按钮；也可继续输新意图（开新一轮）或问「链况」",
    "plan-review": "计划待确认：点中间栏计划卡里的「确认开工」或「打回重挑」",
    "staged": "已打位，干活循环自动起跑；可问「链况」",
    "running": "自动干活中（治理静默，退人才打扰）；可问「链况」",
    "escalate-wait": "退人待答：点中间栏置顶的退人卡按钮",
    "delivered": "已交付；可输新意图开新一轮",
}


class UsageError(Exception):
    """用法错（未知旗/缺值/越闭集）——main 捕获后走 _usage。"""


class ModuleLookupError(Exception):
    """模块/项目不在册（404 面）。"""


# ─────────────────────────────────────────────────────────────────────────
# 配置与网络面
# ─────────────────────────────────────────────────────────────────────────
class ServerConfig:
    """启动配置（值面：--host 0.0.0.0 时 host 原样记——server.server_address 同源对表）。"""

    def __init__(self, *, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
                 ledger: Path = Path("chat-session.ndjson"), root: str | None = None,
                 decomposer: str = "llm", worker: str = "llm",
                 workspace: str | None = None, live: bool = False,
                 mode: str = "guided"):
        self.host = str(host)
        self.port = int(port)
        self.ledger = Path(ledger)
        self.root = root
        self.decomposer = decomposer
        self.worker = worker
        self.workspace = workspace
        self.live = live
        self.mode = mode

    @property
    def projects_path(self) -> Path:
        """管理面件（web-projects.json）＝ledger 同目录（非账本）。"""
        return self.ledger.parent / "web-projects.json"

    def to_json(self) -> dict:
        return {"host": self.host, "port": self.port, "ledger": str(self.ledger),
                "root": self.root or "", "decomposer": self.decomposer,
                "worker": self.worker, "workspace": self.workspace or "",
                "live": self.live, "mode": self.mode,
                "projects": str(self.projects_path)}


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
        elif a == "--mode":
            cfg.mode = val().strip().lower()
            if cfg.mode not in ce.MODES:
                raise UsageError(f"档位不在闭集 {list(ce.MODES)}")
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


def _ledger_sid(path: Path) -> str | None:
    """账内会话号（首个 session.opened 的 sid；无账/无开面＝None）。轻读面：逐行找到即止。"""
    try:
        with open(path, encoding="utf-8") as f:
            for ln in f:
                if not ln.strip():
                    continue
                try:
                    ev = json.loads(ln)
                except json.JSONDecodeError:
                    return None
                if isinstance(ev, dict) and ev.get("type") == "session.opened":
                    return str(ev.get("payload", {}).get("sid", ""))
    except OSError:
        return None
    return None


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
            gear = str(p.get("mode", ""))
            blocks.append({"kind": "open", "sid": str(p.get("sid", "")),
                           "source": str(p.get("source", "scripted")),
                           "worker": str(p.get("worker", "")),
                           "mode": gear if gear in ce.MODES else "guided"})
        elif t == "session.closed":
            blocks.append({"kind": "close"})
        elif t == "intent.received":
            blocks.append({"kind": "intent", "text": str(p.get("text", ""))})
        elif t == "session.mode_changed":               # 档位批：切档一行进流
            blocks.append({"kind": "chain",
                           "text": (f"档位切换：{p.get('from')}"
                                    f"（{ce.MODE_SHORT.get(str(p.get('from', '')), '')}）"
                                    f" → {p.get('to')}"
                                    f"（{ce.MODE_SHORT.get(str(p.get('to', '')), '')}）")})
        elif t == "intent_mode_override":               # 档位批：临时档一行进流
            m = str(p.get("mode", ""))
            blocks.append({"kind": "chain",
                           "text": f"临时档：本单 {m}（{ce.MODE_SHORT.get(m, '')}）"
                                   "——仅本意图生效，会话档不变"})
        elif t == "hypothesis.progress":
            blocks.append({"kind": "chain", "text": str(p.get("note", ""))})
        elif t == "query.answered":
            blocks.append({"kind": "query", "answer": str(p.get("answer", ""))})
        elif t == "intent.routed":                     # 问句分流批：分流一行进流
            went = ("走答问路径" if p.get("kind") == "question" else "照旧拆解")
            lack = f"·缺席 {p['reason']}" if p.get("reason") else ""
            blocks.append({"kind": "chain",
                           "text": f"意图分流：{p.get('kind')}（{went}·判官 {p.get('via')}{lack}）"})
        elif t == "query.answered.llm":                 # 问句分流批：答问卡（问答员）
            blocks.append({"kind": "query", "answer": str(p.get("answer", "")), "llm": True})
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
        elif t == "anchor.rescued":
            blocks.append({"kind": "chain",
                           "text": f"＋ 已救回 {p.get('id')}：{p.get('text')}"
                                   f"（原剔除案 {p.get('case')}——翻案入列）"})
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


def project_state(sess: LockedSession, *, module: dict, projects: list, org: list,
                  busy: bool, busy_module: str) -> dict:
    """全账投影 → 页面状态 JSON（确定性：同账两投影逐字节同；无钟、无引擎内存）。
    module/projects/org/busy 由宿主快照传入（管理面与全局单飞面，非账内数据）。"""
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
    ctx_chars = next((int(e["payload"].get("chars", 0)) for e in reversed(events)
                      if e["type"] == "ctx.assembled"), None)
    mode = ce.current_mode(events)                    # 档位＝纯账投影（老账＝guided）
    return {
        "schema": STATE_SCHEMA,
        "sid": sid,
        "module": module,
        "projects": projects,
        "org": org,
        "busy": bool(busy),
        "busy_module": busy_module,
        "state": state,
        "state_cn": ce._STATE_CN.get(state, state),
        "mode": mode,
        "mode_cn": ce.MODE_TIP.get(mode, mode),
        "counts": _cycle(events),
        "seats": _seat_notes(events),
        "pending_escalation": ({"task": pend.get("task"), "trigger": pend.get("trigger"),
                                "detail": pend.get("detail"),
                                "hint": ce.ESCALATE_HINTS.get(str(pend.get("trigger", "")), "y｜n｜q")}
                               if pend is not None else None),
        "workbench": {"round": wb["round"], "marks": list(wb["marks"]),
                      "anchors": wb["anchors"], "flagged": ce.flagged_anchors(events)},
        "plan": plan,
        "blocks": blocks,
        "input_hint": _INPUT_HINTS.get(state, ""),
        "ctx_chars": ctx_chars,
    }


# ─────────────────────────────────────────────────────────────────────────
# 管理面：web-projects.json（项目/模块/会话绑定——非账本；访问一律在宿主 oplock 下）
# ─────────────────────────────────────────────────────────────────────────
_PID = re.compile(r"p(\d+)$")
_MID = re.compile(r"m(\d+)$")


class ProjectStore:
    """管理面状态件：{"projects":[{"id","name","modules":[{"id","name","sid"}]}]}。
    原子替换写（tmp＋os.replace——半写不进盘）；形不合 fail-closed 拒载（不猜）。"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.projects: list[dict] = []
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            doc = json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError, UnicodeDecodeError) as e:
            raise RuntimeError(f"管理面件 {self.path} 读不得（fail-closed）：{e}") from e
        projects = doc.get("projects") if isinstance(doc, dict) else None
        if not isinstance(projects, list):
            raise RuntimeError(f"管理面件 {self.path} 形不合（须 {{\"projects\":[…]}}）")
        for p in projects:
            if (not isinstance(p, dict) or not isinstance(p.get("id"), str)
                    or not isinstance(p.get("name"), str)
                    or not isinstance(p.get("modules"), list)):
                raise RuntimeError(f"管理面件 {self.path} 项目行形不合：{p!r}")
            for m in p["modules"]:
                if (not isinstance(m, dict) or not isinstance(m.get("id"), str)
                        or not isinstance(m.get("name"), str)
                        or not isinstance(m.get("sid"), str)):
                    raise RuntimeError(f"管理面件 {self.path} 模块行形不合：{m!r}")
        self.projects = projects

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps({"projects": self.projects}, ensure_ascii=False,
                                  sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)

    def next_project_id(self) -> str:
        mx = max((int(_PID.match(p["id"]).group(1)) for p in self.projects
                  if isinstance(p.get("id"), str) and _PID.fullmatch(p["id"])), default=0)
        return f"p{mx + 1}"

    def next_module_id(self) -> str:
        mx = 0
        for p in self.projects:
            for m in p["modules"]:
                if isinstance(m.get("id"), str) and _MID.fullmatch(m["id"]):
                    mx = max(mx, int(_MID.fullmatch(m["id"]).group(1)))
        return f"m{mx + 1}"

    def find_module(self, module_id: str) -> tuple[dict | None, dict | None]:
        for p in self.projects:
            for m in p["modules"]:
                if m["id"] == module_id:
                    return p, m
        return None, None

    def snapshot(self) -> list:
        return json.loads(json.dumps(self.projects))


def module_face(p: dict, m: dict) -> dict:
    return {"id": m["id"], "name": m["name"], "sid": str(m.get("sid", "")),
            "project_id": p["id"], "project_name": p["name"]}


def probe_eye() -> str:
    """语义眼 c7tower 探测（本地文件面，零网络、不加载模型）：塔桥解释器（SIH_TOWER_PYTHON，
    缺省 venv-c1）＋桥件＋模型件齐＝在线，否则离线（如实探测，不编数）。宿主缓存一次。"""
    py = os.environ.get("SIH_TOWER_PYTHON", "").strip() or ce.TOWER_PYTHON_DEFAULT
    if not Path(py).is_file() or not ce.TOWER_RUNNER.is_file():
        return "离线"
    try:
        from eyes import load_policy
        from eyes.c7tower import _resolve                # noqa: SLF001 同仓探测面（文件解析复用）
        onnx, vocab = _resolve(load_policy().get("c7", {}))
        if not onnx or not vocab or not Path(onnx).is_file() or not Path(vocab).is_file():
            return "离线"
    except Exception:
        return "离线"
    return "在线"


# ─────────────────────────────────────────────────────────────────────────
# 宿主：多模块（每模块一引擎一循环线程）＋全局单飞 runlock＋操作互斥 oplock
# ─────────────────────────────────────────────────────────────────────────
class _Runtime:
    """单模块运行时：引擎＋会话＋唤醒 Event（循环线程各持一份）。"""

    def __init__(self, module_id: str, sid: str, sess, engine):
        self.module_id = module_id
        self.sid = sid
        self.sess = sess
        self.engine = engine
        self.wake = threading.Event()


class Host:
    """Web 宿主（多模块）：POST 操作互斥（oplock）；每模块一条干活循环后台线程；全局
    runlock 串行化一切 resume()——同时最多一个 worker 在跑（原型约束，busy 面如实）；
    引擎异常不杀线程（stderr 一行，流不瘫——probe 不瘫精神）。"""

    def __init__(self, cfg: ServerConfig, *, clock=time.time, worker_seat_factory=None,
                 eye_probe=None, judger=None, memory=None, router=None):
        self.cfg = cfg
        self.clock = clock
        self.oplock = threading.RLock()
        self.runlock = threading.Lock()            # 全局单飞：一次最多一个模块的循环在跑
        self.store = ProjectStore(cfg.projects_path)
        self.runtimes: dict[str, _Runtime] = {}
        self._worker_seat_factory = worker_seat_factory   # f(sess, sid, module_id) → seat
        self._eye_status = eye_probe() if eye_probe is not None else probe_eye()
        # 持久面与塔桥全宿主一份（多模块共享：一记忆件一桥进程；缺省生产装配＝可写记忆＋塔换装，
        # 自测注入 fixture judger/只读记忆保确定性）；本地四件套批：判同交叉/闸桥全宿主一份
        # （一进程双角色，每模块引擎共享；角色缺席独立降级如实记）；判官独立批：router 直注
        # fixture 判官保自测确定性（缺省 None → build_engine 生产装配自动配）
        self.memory = memory if memory is not None else ce.ChatMemory(writable=True)
        self.bridge = ce.TowerBridge()
        self.judge_bridge = ce.JudgeBridge()
        self._judger = judger
        self._router = router
        self._sid_seq = 0
        if self._judger is None:                     # 生产装配：塔桥后台预热（冷起 ~2s 挪出首问）
            threading.Thread(target=ce.warm_tower, args=(ce.TowerJudger(
                threshold=self.memory.match_threshold, bridge=self.bridge),),
                daemon=True).start()
            threading.Thread(target=ce.warm_judge, args=(self.judge_bridge,),
                             daemon=True).start()
        with self.oplock:
            self._init_projects()
            self._ensure_all_runtimes()

    # —— 首跑初始化与管理面 ——
    def _init_projects(self) -> None:
        """管理面无项目时建「默认项目＋默认模块」：默认模块绑主账本会话——主账本已有
        旧会话→绑旧 sid（历史承接到新界面，含 @1/@2 老行照常重放）；空账→开新会话。"""
        if self.store.projects:
            return
        sid = _ledger_sid(self.cfg.ledger)
        if sid is None:
            rt = self._build_runtime("m1", sid=None, ledger=self.cfg.ledger)
            sid = rt.sid
        self.store.projects = [{"id": "p1", "name": "默认项目",
                                "modules": [{"id": "m1", "name": "默认模块", "sid": sid}]}]
        self.store.save()

    def _default_module(self) -> tuple[dict, dict]:
        """默认模块＝首项目首模块；一个都没有就补一个（保零配置可用）。"""
        for p in self.store.projects:
            for m in p["modules"]:
                return p, m
        if not self.store.projects:
            self.store.projects.append({"id": self.store.next_project_id(),
                                        "name": "默认项目", "modules": []})
        p = self.store.projects[0]
        m = {"id": self.store.next_module_id(), "name": "默认模块", "sid": ""}
        p["modules"].append(m)
        self.store.save()
        return p, m

    def _module_ledger(self, sid: str) -> Path:
        """sid → 会话账件：主账本的会话→主账本；其余→<ledger 目录>/web-<sid>.ndjson。"""
        if sid and sid == _ledger_sid(self.cfg.ledger):
            return self.cfg.ledger
        return self.cfg.ledger.parent / f"web-{sid}.ndjson"

    def _new_sid(self) -> str:
        """新会话号：钟面十六进制＋进程内序号（确定性、不撞已用 sid 与既有账件）。"""
        used = {str(m.get("sid", "")) for p in self.store.projects for m in p["modules"]}
        main_sid = _ledger_sid(self.cfg.ledger)
        while True:
            self._sid_seq += 1
            sid = f"{format(int(self.clock()), 'x')}{self._sid_seq}"
            if sid in used or sid == main_sid:
                continue
            if (self.cfg.ledger.parent / f"web-{sid}.ndjson").exists():
                continue
            return sid

    # —— 运行时（引擎懒建：每模块一实例，会话互相独立；持久面与塔桥全宿主共享一份）——
    def _build_runtime(self, module_id: str, *, sid, ledger: Path) -> _Runtime:
        if module_id in self.runtimes:
            return self.runtimes[module_id]
        fac = None
        if self._worker_seat_factory is not None:
            fac = lambda sess, s: self._worker_seat_factory(sess, s, module_id)  # noqa: E731
        sess, engine = build_engine(self.cfg, clock=self.clock, ledger=ledger, sid=sid,
                                    worker_seat_factory=fac, judger=self._judger,
                                    memory=self.memory, tower_bridge=self.bridge,
                                    judge_bridge=None if self._judger is not None
                                    else self.judge_bridge,
                                    router=self._router)
        real_sid = next((str(e["payload"].get("sid", "")) for e in sess.events
                         if e["type"] == "session.opened"), "")
        rt = _Runtime(module_id, real_sid, sess, engine)
        self.runtimes[module_id] = rt
        threading.Thread(target=self._loop, args=(rt,), daemon=True,
                         name=f"chat-web-runner-{module_id}").start()
        return rt

    def _ensure_runtime(self, m: dict) -> _Runtime:
        return self._build_runtime(m["id"], sid=m.get("sid") or None,
                                   ledger=self._module_ledger(str(m.get("sid", ""))))

    def _ensure_all_runtimes(self) -> None:
        for p in self.store.projects:
            for m in p["modules"]:
                if m.get("sid"):
                    self._ensure_runtime(m)

    def _loop(self, rt: _Runtime) -> None:
        while True:
            rt.wake.wait()
            rt.wake.clear()
            with self.runlock:                          # 全局单飞执法面
                try:
                    rt.engine.resume()
                except Exception as exc:                 # noqa: BLE001 宿主兜底：不杀线程
                    print(f"[chat-web] 干活循环异常（已兜住·{rt.module_id}）：{exc}",
                          file=sys.stderr, flush=True)

    def resume_needed(self) -> None:
        """断线重启：各模块重放后，未毕任务（staged/running）与已交付（隔离到期面）踢续跑。"""
        with self.oplock:
            for rt in list(self.runtimes.values()):
                if ce.ui_state(rt.sess.snapshot()) in ("staged", "running", "delivered"):
                    rt.wake.set()

    # —— 模块解析（缺省＝默认模块；未绑会话的模块首次解析即建会话记回 json）——
    def resolve_module(self, module_id=None) -> tuple[dict, dict]:
        with self.oplock:
            if module_id in (None, ""):
                p, m = self._default_module()
            else:
                p, m = self.store.find_module(str(module_id))
                if m is None:
                    raise ModuleLookupError(f"模块不在册：{module_id}")
            if not m.get("sid"):
                sid = self._new_sid()
                self._build_runtime(m["id"], sid=sid,
                                    ledger=self.cfg.ledger.parent / f"web-{sid}.ndjson")
                m["sid"] = sid
                self.store.save()
            else:
                self._ensure_runtime(m)
            return p, m

    # —— 全局单飞面 ——
    def busy_face(self, except_module: str | None = None) -> tuple[bool, str]:
        """任一模块在跑/待答（staged/running/escalate-wait）＝忙；返回 (busy, 展示名)。
        except_module＝排除自身（确认开工的拒签面：别模块在跑才拒）。"""
        with self.oplock:
            for rt in list(self.runtimes.values()):
                if except_module is not None and rt.module_id == except_module:
                    continue
                if ce.ui_state(rt.sess.snapshot()) in BUSY_STATES:
                    p, m = self.store.find_module(rt.module_id)
                    name = f"{p['name']}·{m['name']}" if m else rt.module_id
                    return True, name
        return False, ""

    # —— 投影面 ——
    def _org_face_seats(self, seats: dict) -> list[dict]:
        dec, wor = str(seats.get("decomposer", "")), str(seats.get("worker", ""))
        return [
            {"role": "主编排", "who": "G 席（GLM-5.3）", "note": "编排席位（用户裁定）"},
            {"role": "拆解", "who": "proposer·" + (dec if dec not in ("", "?") else "未配置"),
             "note": "按当前会话实际"},
            {"role": "执行", "who": "worker·" + (wor if wor not in ("", "?") else "未配置"),
             "note": "按当前会话实际"},
            {"role": "语义眼", "who": "c7tower·" + self._eye_status, "note": "启动时本地探测"},
        ]

    def _org_face(self, rt: _Runtime) -> list[dict]:
        return self._org_face_seats(_seat_notes(rt.sess.snapshot()))

    def state_face(self, module_id=None) -> dict:
        with self.oplock:
            p, m = self.resolve_module(module_id)
            rt = self.runtimes[m["id"]]
            busy, busy_name = self.busy_face()
            return project_state(rt.sess, module=module_face(p, m),
                                 projects=self.store.snapshot(),
                                 org=self._org_face(rt), busy=busy, busy_module=busy_name)

    def state_json_for(self, module_id=None) -> str:
        """确定性序列化（sort_keys＋定分隔符）——同账两拉逐字节同的自证面。"""
        return json.dumps(self.state_face(module_id), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))

    def projects_face(self) -> dict:
        with self.oplock:
            p, m = self._default_module()
            return {"projects": self.store.snapshot(), "default_module": m["id"],
                    "org": self._org_face_seats({"decomposer": self.cfg.decomposer,
                                                 "worker": self.cfg.worker})}

    # —— 操作面 ——
    def op(self, fn, *args) -> str:
        """互斥罩单次结构化操作；返回错误/提示串（空＝成功）。"""
        with self.oplock:
            return fn(*args)


def build_engine(cfg: ServerConfig, *, clock=time.time, ledger=None, sid=None,
                 worker_seat=None, worker_seat_factory=None, judger=None,
                 memory=None, tower_bridge=None,
                 judge_bridge=None, router=None) -> tuple[LockedSession, ce.ChatEngine]:
    """照 run_loop 同款装配（可指定账件与 sid）：空账开面（session.opened＋开面注）＋
    拆解席＋干活人席＋判同件＋质检闸＋持久面。worker_seat 直注（自测）；worker_seat_factory
    (sess, sid) 按会话现配（多模块宿主逐会话各配一份——预算计数各会话独立）；judger 直注
    （自测确定性）；缺省＝TowerJudger 塔换装（塔缺席退 canon-only＋一行如实记，bridge 可
    注入共享桥进程；本地四件套批：cross＝交叉席 c7x5 分格〔CRITERIA-C7X5 冻结合并式——
    塔判异才问交叉，judge_bridge 可注入共享〕＋GateKeeper 质检闸〔INT-08，同桥 gate 角色〕）；memory 缺省＝可写持久面
    （state/chat-memory/chat-memory.toml——跨会话记忆）；拆解与干活共用会话预算 SessionBudget 一份；
    router 直注（自测确定性——判官独立批：判官独立件 LlmRouter 注入面）缺省＝decomposer
    非 llm 时自动配 ce.LlmRouter（判官自发一次调用，缺席才退启发式）。"""
    sess = LockedSession(Path(ledger if ledger is not None else cfg.ledger), clock=clock)
    if not sess.events:
        use_sid = sid or format(int(sess.clock()), "x")
        sess.append("session.opened", {"sid": use_sid, "source": cfg.decomposer,
                                       "worker": cfg.worker, "mode": cfg.mode})
        sess.append("hypothesis.progress", {"note": ce.OPEN_NOTE})
    mem = memory if memory is not None else ce.ChatMemory(writable=True)
    budget = cw.SessionBudget()
    # 拆解席回退链（本地四件套批）：deep→llm→scripted 逐跳（每跳一行如实记）；
    # 判官独立批：decomposer 非 llm 时配独立判官（缺席才退启发式，原因如实入事件）
    mids = (ce.make_seat("llm", memory=mem, budget=budget),) if cfg.decomposer == "deep" else ()
    seat_router = (router if router is not None
                   else (ce.LlmRouter(budget=budget) if cfg.decomposer != "llm" else None))
    seat = ce.DecomposerSeat(
        ce.make_seat(cfg.decomposer, memory=mem, budget=budget), ce.ScriptedDecomposer(),
        lambda text: sess.append("hypothesis.progress", {"note": text}), mids=mids,
        router=seat_router)
    sess_sid = next((str(e["payload"].get("sid", "")) for e in sess.events
                     if e["type"] == "session.opened"), "")
    if worker_seat is not None:
        wseat = worker_seat
    elif worker_seat_factory is not None:
        wseat = worker_seat_factory(sess, sess_sid)
    else:
        wseat = cw.make_worker_seat(cfg.worker,
                                    lambda text: sess.append("hypothesis.progress", {"note": text}),
                                    budget=budget,
                                    fixture_ok=(cfg.decomposer == "scripted"))
    gate = None
    if judger is None:
        kw = {"bridge": tower_bridge} if tower_bridge is not None else {}
        jb = judge_bridge if judge_bridge is not None else ce.JudgeBridge()
        kw["cross"] = jb                               # INT-07 交叉席（缺席独立降级如实记）
        kw["dual"] = mem.dual_seat
        judger = ce.TowerJudger(threshold=mem.match_threshold,
                                note_sink=lambda text: sess.append("hypothesis.progress",
                                                                   {"note": text}), **kw)
        gate = ce.GateKeeper(t_hi=mem.gate_t_hi, t_lo=mem.gate_t_lo, bridge=jb,
                             note_sink=lambda text: sess.append("hypothesis.progress",
                                                                {"note": text}))
    # chat 腿语义闸（chat 口接语义闸批 2026-11-14）：意图进拆解前过闸读数（影子模式——
    # 只落读数行，不改拆解席；切路由候读数立线后另批）。读数用同款判同塔桥打分
    # （judger.bridge——同桥同进程，不新建桥）；判同件非塔席（自测注入 CanonJudger）
    # ＝闸不在场，不落读数行（自测确定性零破）。
    chat_gate = None
    if isinstance(judger, ce.TowerJudger):
        chat_gate = ce.ChatSemanticGate(bridge=judger.bridge)
    # 答问员：llm/deep 席配真答问员（判官独立批——deep 席判 question 走答问路径也该真答；
    # scripted＝自测面保任务形不配）；预算共份
    answerer = (ce.LlmAnswerer(budget=budget)
                if cfg.decomposer in ("llm", "deep") else None)
    engine = ce.ChatEngine(sess, seat, lambda msg: None, worker=wseat,
                           root=Path(cfg.root) if cfg.root else None,
                           workspace=cfg.workspace, live=cfg.live, clock=clock,
                           judger=judger, memory=mem, mode=cfg.mode, answerer=answerer,
                           gate=gate, chat_gate=chat_gate)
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
    server_version = "chat-web/2"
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
        parts = urllib.parse.urlsplit(self.path)
        path, q = parts.path, urllib.parse.parse_qs(parts.query)
        if path == "/":
            self._send(200, PAGE.encode("utf-8"), "text/html")
        elif path == "/api/state":
            module_id = (q.get("module") or [None])[0]
            try:
                self._json({"ok": True, **json.loads(self.host.state_json_for(module_id))})
            except ModuleLookupError as e:
                self._json({"ok": False, "msg": str(e)}, 404)
        elif path == "/api/projects":
            self._json({"ok": True, **self.host.projects_face()})
        else:
            self._json({"ok": False, "msg": f"路由不在闭集：GET {path}"}, 404)

    def do_POST(self):                                  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n > 0 else b""
        try:
            req = json.loads(raw.decode("utf-8") or "{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            return self._json({"ok": False, "msg": "请求体不是 JSON"}, 400)
        if not isinstance(req, dict):
            return self._json({"ok": False, "msg": "请求体不是 JSON 对象"}, 400)
        host = self.host

        # —— 管理面（项目/模块/选择；不带模块上下文）——
        if path == "/api/projects":
            name = str(req.get("name", "")).strip()
            if not name:
                return self._json({"ok": False, "msg": "（项目名为空——不建）"}, 400)
            with host.oplock:
                pid = host.store.next_project_id()
                host.store.projects.append({"id": pid, "name": name, "modules": []})
                host.store.save()
            return self._json({"ok": True, "msg": "", "project": {"id": pid, "name": name}})
        if path == "/api/modules":
            pid, name = str(req.get("project_id", "")), str(req.get("name", "")).strip()
            if not name:
                return self._json({"ok": False, "msg": "（模块名为空——不建）"}, 400)
            with host.oplock:
                proj = next((p for p in host.store.projects if p["id"] == pid), None)
                if proj is None:
                    return self._json({"ok": False, "msg": f"项目不在册：{pid}"}, 404)
                mid = host.store.next_module_id()
                proj["modules"].append({"id": mid, "name": name, "sid": ""})
                host.store.save()
            return self._json({"ok": True, "msg": "",
                               "module": {"id": mid, "name": name, "sid": ""}})
        if path == "/api/select":
            try:
                p, m = host.resolve_module(str(req.get("module_id", "")))
            except ModuleLookupError as e:
                return self._json({"ok": False, "msg": str(e)}, 404)
            return self._json({"ok": True, "msg": "", "module": module_face(p, m),
                               "project": p["name"]})

        # —— 会话操作面（模块上下文随请求带；缺省＝默认模块）——
        try:
            _, m = host.resolve_module(req.get("module_id"))
        except ModuleLookupError as e:
            return self._json({"ok": False, "msg": str(e)}, 404)
        rt = host.runtimes[m["id"]]
        eng = rt.engine
        if path == "/api/input":
            msg = host.op(eng.submit_text, str(req.get("text", "")))
            if msg == "" and ce.ui_state(rt.sess.snapshot()) in ("staged", "running"):
                rt.wake.set()                  # auto 档意图全自主衔接：确认面已自动落账，踢循环
        elif path == "/api/anchor":
            kw = {}                                     # target 可选（live2 修复批一：
            if "target" in req:                         # 编辑面可改落点；不带则只改句子）
                kw["target"] = str(req.get("target", ""))
            msg = host.op(eng.anchor_op, str(req.get("op", "")),
                          str(req.get("id", "")), str(req.get("text", "")), **kw)
        elif path == "/api/plan":
            action = str(req.get("action", ""))
            if action == "plan":
                msg = host.op(eng.plan_build)
                if msg == "" and ce.ui_state(rt.sess.snapshot()) in ("staged", "running"):
                    rt.wake.set()              # semi 档交规划即自动确认：踢循环
            elif action == "confirm":
                busy, busy_name = host.busy_face(except_module=m["id"])
                if busy:
                    msg = (f"已有任务在跑（{busy_name}）——一次只能跑一个任务，"
                           "等它交付后再来确认")
                else:
                    msg = host.op(eng.plan_confirm)
                    if msg == "":
                        rt.wake.set()          # 确认即自动进循环（后台单飞）
            elif action == "reject":
                msg = host.op(eng.plan_reject)
            else:
                return self._json({"ok": False, "msg": f"计划动作不在闭集 [plan, confirm, reject]：{action!r}"}, 400)
        elif path == "/api/escalate":
            msg = host.op(eng.escalate_answer, str(req.get("answer", "")))
            if msg == "":
                rt.wake.set()                          # 答完回自动循环
        elif path == "/api/mode":
            msg = host.op(eng.set_mode, str(req.get("mode", "")))
        else:
            return self._json({"ok": False, "msg": f"路由不在闭集：POST {path}"}, 404)
        self._json({"ok": msg == "", "msg": msg})

    def log_message(self, fmt, *args):                 # 访问日志静默（启动行自报）
        pass


def startup_lines(cfg: ServerConfig, host: Host, port: int) -> list[str]:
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
    n_p = len(host.store.projects)
    n_m = sum(len(p["modules"]) for p in host.store.projects)
    lines.append(f"会话账 {cfg.ledger}（ui-session@3，页面＝账投影，前端 {POLL_MS}ms 轮询）")
    lines.append(f"管理面 {cfg.projects_path}（{n_p} 项目/{n_m} 模块——非账本；"
                 "左栏可建项目/模块，每模块一个独立会话）")
    return lines


def serve(cfg: ServerConfig) -> int:
    host = Host(cfg)
    srv = WebServer((cfg.host, cfg.port), host, cfg)
    port = srv.server_address[1]
    for ln in startup_lines(cfg, host, port):
        print(ln, flush=True)
    host.resume_needed()                               # 断线重启：重放＋续跑
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("", flush=True)
    finally:
        srv.server_close()
        with host.oplock:
            for rt in list(host.runtimes.values()):
                if rt.sess.events and rt.sess.events[-1]["type"] != "session.closed":
                    rt.sess.append("session.closed", {})
    print(json.dumps({"tool": TOOL, "status": "ok",
                      "detail": {"served": True, "port": port,
                                 "modules": len(host.runtimes), **cfg.to_json()},
                      "forms_pending": []}, ensure_ascii=False))
    return 0


# ═════════════════════════════════════════════════════════════════════════
# 单页前端（无构建：单 HTML 内联 CSS/JS，中文，三栏全点击；桌面宽度优先）
# ═════════════════════════════════════════════════════════════════════════
PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>聊天口 · 锚点工作台</title>
<style>
:root{--ok:#16a34a;--bad:#dc2626;--quar:#d97706;--dim:#6b7280;--line:#e5e7eb;--bg:#f4f5f7;--card:#fff;--me:#1f2937}
*{box-sizing:border-box}
html,body{height:100%}
body{margin:0;font:15px/1.6 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;background:var(--bg);color:#111827;overflow:hidden}
#app{display:flex;height:100vh;min-width:1080px}
/* 左导航 */
#left{flex:0 0 240px;background:var(--card);border-right:1px solid var(--line);display:flex;flex-direction:column;overflow-y:auto}
.brand{padding:12px 14px;font-weight:700;font-size:14px;background:#111827;color:#f9fafb}
.nav-sec{padding:12px 14px 4px;font-size:12px;color:var(--dim);font-weight:700;letter-spacing:1px}
.org{padding:0 8px 6px}
.orow{display:flex;justify-content:space-between;gap:6px;padding:3px 6px;font-size:13px}
.orow .orole{color:var(--dim)}
.orow .owho{font-weight:600;text-align:right}
.plist{padding:0 8px}
.navp{display:flex;justify-content:space-between;align-items:center;padding:4px 6px;font-weight:600}
.navm{padding:3px 6px 3px 22px;font-size:14px;color:#374151;cursor:pointer;border-radius:6px}
.navm:hover{background:#f3f4f6}
.navm.sel{background:#eef2ff;color:#1d4ed8;font-weight:700}
.inline{display:flex;gap:6px;padding:2px 6px 6px}
.inline input{flex:1;padding:4px 8px;border:1px solid var(--line);border-radius:6px;font:inherit;min-width:0}
.nav-foot{margin-top:auto;padding:10px 12px;border-top:1px solid var(--line)}
button{font:inherit;border:1px solid var(--line);background:var(--card);border-radius:8px;padding:6px 12px;cursor:pointer}
button:hover{background:#f9fafb}
button:disabled{opacity:.45;cursor:not-allowed}
button.mini{padding:2px 10px;font-size:13px}
button.ghost{background:transparent}
button.wide{width:100%}
button.primary{background:#2563eb;border-color:#2563eb;color:#fff;font-weight:700;padding:10px 16px;width:100%;margin-top:8px}
button.primary:hover{background:#1d4ed8}
button.ok{background:var(--ok);border-color:var(--ok);color:#fff}
button.bad{background:var(--bad);border-color:var(--bad);color:#fff}
button.quar{background:var(--quar);border-color:var(--quar);color:#fff}
/* 中展示框 */
#mid{flex:1;min-width:0;display:flex;flex-direction:column}
#midbar{display:flex;gap:10px;align-items:center;padding:8px 14px;background:#111827;color:#f9fafb;font-size:13px}
#midbar #crumb{font-weight:600}
#midbar .st{background:#374151;padding:1px 8px;border-radius:10px}
#midbar #modebar{margin-left:auto;display:flex;gap:4px;align-items:center}
#modebar .mlabel{color:#9ca3af;font-size:12px;margin-right:2px}
#modebar .mbtn{padding:1px 10px;font-size:12px;border-radius:10px;border:1px solid #4b5563;background:transparent;color:#d1d5db}
#modebar .mbtn:hover{background:#374151}
#modebar .mbtn.on{background:#2563eb;border-color:#2563eb;color:#fff;font-weight:700}
#midbar #busytag{background:#7f1d1d;padding:1px 8px;border-radius:10px}
#work{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:10px}
/* 右聊天侧栏 */
#right{flex:0 0 380px;background:var(--card);border-left:1px solid var(--line);display:flex;flex-direction:column;min-height:0}
#chat{flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:8px;min-height:0}
.bubble{max-width:86%;padding:8px 12px;border-radius:14px;white-space:pre-wrap;word-break:break-word}
.bubble.me{align-self:flex-end;background:var(--me);color:#f9fafb;border-bottom-right-radius:4px}
.bubble.sys{align-self:flex-start;background:var(--bg);border:1px solid var(--line);border-bottom-left-radius:4px}
.chain{font-size:13px;color:var(--dim);padding:0 4px}
.chain.me{color:#111827;font-weight:600}
.banner{text-align:center;color:var(--dim);font-size:12px}
#ctxpanel{border-top:1px solid var(--line);padding:8px 14px;font-size:13px}
.ctx-h{font-weight:700;margin-bottom:4px}
.crow{display:flex;justify-content:space-between;padding:1px 0}
.crow span{color:var(--dim)}
#hintbar{padding:0 14px 6px;font-size:12px;color:var(--dim);border-top:1px dashed var(--line)}
#right footer{display:flex;gap:8px;align-items:center;padding:10px 14px;background:var(--card);border-top:1px solid var(--line)}
#right footer #send{background:#111827;color:#fff;border-color:#111827;font-weight:700;white-space:nowrap}
input[type=text]{flex:1;padding:8px 10px;border:1px solid var(--line);border-radius:8px;font:inherit;min-width:0}
/* 卡片（承旧风格令牌） */
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px;box-shadow:0 1px 2px rgba(0,0,0,.04)}
.card .card-h{font-weight:700;margin-bottom:6px}
.card.wb{border-left:4px solid #2563eb}
.card.plan{border-left:4px solid #7c3aed}
.card.esc{border-left:4px solid var(--bad)}
.card.esc.live{box-shadow:0 0 0 3px #fecaca}
.card.deliver{border-left:4px solid var(--ok)}
.card.guide{color:#374151}
.arow{display:flex;align-items:center;gap:8px;padding:6px 4px;border-bottom:1px dashed var(--line)}
.arow:last-of-type{border-bottom:none}
.arow.gray{opacity:.55;background:#f9fafb}
.arow.gray .whyline{font-size:12px;color:var(--dim)}
.arow label{flex:1;display:flex;gap:6px;align-items:baseline;cursor:pointer;word-break:break-word}
.arow .aid{font-weight:700;color:#2563eb}
.arow .ops{white-space:nowrap}
.tau{display:inline-block;font-size:11px;line-height:1;padding:3px 7px;border-radius:8px;background:#eef2ff;color:#3730a3}
.tau-code{background:#e0f2fe;color:#075985}.tau-config{background:#fef3c7;color:#92400e}
.tau-test{background:#dcfce7;color:#166534}.tau-doc{background:#f3e8ff;color:#6b21a8}
.addrow{display:flex;gap:6px;margin-bottom:8px}
.tline{padding:2px 0}.erow{font-size:13px;color:var(--dim);padding:2px 0 2px 12px}
.btnrow{display:flex;gap:8px;margin-top:8px;flex-wrap:wrap}
.esc-detail{font-weight:600}.esc-hint{font-size:13px;color:var(--dim);margin:4px 0 2px}
.trow{color:var(--dim)}
.verdict{font-weight:600}.verdict.ok{color:var(--ok)}.verdict.bad{color:var(--bad)}
.v-accept{color:var(--ok);font-weight:600}.v-reject{color:var(--bad);font-weight:600}.v-quarantined{color:var(--quar);font-weight:600}
details.drow{border-bottom:1px dashed var(--line);padding:4px 0}
details.drow summary{cursor:pointer;list-style:none}
details.drow summary::before{content:"▸ "}
details[open].drow summary::before{content:"▾ "}
details.drow pre{background:#f9fafb;border:1px solid var(--line);border-radius:6px;padding:8px;font-size:12px;overflow-x:auto;white-space:pre-wrap;word-break:break-all}
.foot{font-size:12px;color:var(--dim);margin-top:6px}
#toast{position:fixed;left:50%;transform:translateX(-50%);bottom:86px;background:#111827;color:#fff;padding:8px 16px;border-radius:8px;font-size:13px;opacity:0;transition:opacity .2s;pointer-events:none;max-width:86vw;z-index:9}
#toast.show{opacity:.96}
</style>
</head>
<body>
<div id="app">
 <nav id="left">
  <div class="brand">聊天口 · 锚点工作台</div>
  <div id="navbody"></div>
 </nav>
 <main id="mid">
  <header id="midbar">
   <span id="crumb">…</span><span class="st" id="mstate">—</span><span id="busytag" style="display:none"></span>
   <span id="modebar" title="档位只改「问你」的次数；退人七触发任何档照停"></span>
  </header>
  <div id="work"></div>
 </main>
 <aside id="right">
  <div id="chat"></div>
  <div id="ctxpanel"><div class="ctx-h">上下文</div><div id="ctxrows"></div></div>
  <div id="hintbar"><span id="hint">连接中…</span></div>
  <footer>
   <input type="text" id="box" placeholder="输入意图或问题（如：链况）" autocomplete="off" disabled>
   <button id="send" onclick="send()">发送</button>
  </footer>
 </aside>
</div>
<div id="toast"></div>
<script>
"use strict";
var S=null, editing=null, localMarks=null, stick=true, T=null, current=null;
var KEY="chat-web.module";
var lastNav="", lastMid="", lastChat="", lastCtx="", lastMode="";
var MODES=[["guided","引导"],["semi","半自主"],["auto","全自主"]];
var WORKKINDS={workbench:1,plan:1,task:1,verdict:1,task_done:1,escalate:1,delivery:1};
var CHATKINDS={open:1,close:1,intent:1,query:1,chain:1};
try{current=window.localStorage?localStorage.getItem(KEY):null;}catch(e){current=null;}
if(!current)current=null;
function $(id){return document.getElementById(id);}
function esc(s){return String(s==null?"":s).replace(/[&<>"']/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];});}
function toast(m){var t=$("toast");t.textContent=m;t.classList.add("show");clearTimeout(T);T=setTimeout(function(){t.classList.remove("show");},3200);}
function originNote(a){var o=String(a.origin||"");
 if(o.indexOf("history:")===0)return "（"+o.split(":")[1]+"·已归一）";
 if(o.indexOf("rescued:")===0)return "（"+o.split(":")[1]+"·已救回）";
 return "";}
function sameSet(a,b){if(!Array.isArray(a)||!Array.isArray(b)||a.length!==b.length)return false;var x=a.slice().sort(),y=b.slice().sort();for(var i=0;i<x.length;i++)if(x[i]!==y[i])return false;return true;}

async function api(path,body){
  try{
    var b=Object.assign({},body||{});
    if(current&&path!=="/api/projects"&&path!=="/api/modules"&&path!=="/api/select")b.module_id=current;
    var r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b)});
    var j=await r.json();
    if(j&&j.msg)toast(j.msg);
  }catch(e){toast("请求失败（服务在吗？）");}
  poll();
}
async function poll(){
  try{
    if(current===null){
      var r0=await fetch("/api/projects");
      var j=await r0.json();
      if(j.ok)renderNavOnly(j);
    }else{
      var r=await fetch("/api/state?module="+encodeURIComponent(current));
      var st=await r.json();
      if(!st.ok){current=null;try{localStorage.removeItem(KEY);}catch(e){}
        var r2=await fetch("/api/projects");var j2=await r2.json();if(j2.ok)renderNavOnly(j2);return;}
      render(st);
    }
  }catch(e){}
}
function modeHtml(st){
  var h='<span class="mlabel">档位</span>';
  for(var i=0;i<MODES.length;i++){var m=MODES[i];
    h+='<button class="mbtn'+(st.mode===m[0]?" on":"")+'" title="'+esc(st.mode_cn||"")+'" onclick="setMode(\''+m[0]+'\')">'+m[1]+"</button>";}
  return h;
}
function setMode(m){api("/api/mode",{mode:m});}
function render(st){
  S=st;
  if(localMarks!==null&&sameSet(localMarks,st.workbench.marks))localMarks=null;
  var navJ=JSON.stringify({p:st.projects,o:st.org,c:current});
  if(navJ!==lastNav){lastNav=navJ;$("navbody").innerHTML=navHtml(st);}
  $("crumb").textContent=st.module.project_name+" › "+st.module.name;
  $("mstate").textContent=st.state_cn;
  var mo=$("modebar");
  if(mo){var mJ=JSON.stringify({m:st.mode,c:st.mode_cn});
    if(mJ!==lastMode){lastMode=mJ;mo.innerHTML=modeHtml(st);}}
  var bt=$("busytag");
  if(st.busy){bt.style.display="";bt.textContent="任务在跑："+st.busy_module;}
  else bt.style.display="none";
  var midJ=JSON.stringify({m:st.module,s:st.state,w:st.workbench,pl:st.plan,c:st.counts,
                           b:st.blocks.filter(function(x){return WORKKINDS[x.kind];}),
                           pe:st.pending_escalation,busy:st.busy});
  if(midJ!==lastMid){lastMid=midJ;$("work").innerHTML=midHtml(st);}
  var chatJ=JSON.stringify(st.blocks.filter(function(x){return CHATKINDS[x.kind];}));
  if(chatJ!==lastChat){lastChat=chatJ;$("chat").innerHTML=chatHtml(st);
    if(stick)$("chat").scrollTop=$("chat").scrollHeight;}
  var ctxJ=JSON.stringify({a:st.workbench.anchors.length,cd:st.counts,s:st.state_cn,
                           w:st.seats.worker,b:st.busy,bm:st.busy_module,x:st.ctx_chars});
  if(ctxJ!==lastCtx){lastCtx=ctxJ;$("ctxrows").innerHTML=ctxHtml(st);}
  $("hint").textContent=st.input_hint||"";
  var box=$("box");box.disabled=false;
  box.placeholder=(st.state==="escalate-wait")?"退人待答：点中间栏置顶的退人卡按钮（也可问「链况」）":"输入意图或问题（如：链况）";
  if(editing!==null){var ei=$("edit-input");if(ei){ei.focus();ei.setSelectionRange(ei.value.length,ei.value.length);}}
}
var GUIDE_MID='<div class="card guide"><div class="card-h">从这里开始</div>'
 +'<ol style="margin:6px 0;padding-left:20px">'
 +"<li>左上「项目」里点一个模块（或「＋新建项目」「＋模块」新建）</li>"
 +"<li>在右下输入框打一句你想干的事，点「发送」</li>"
 +"<li>拆出的锚点出现在这里：勾选、改、删、加</li>"
 +"<li>点「执行选中」出计划 → 「确认开工」→ 这里看进度与交付</li>"
 +"</ol></div>";
var GUIDE_CHAT='<div class="banner">（先在左侧选一个模块，这里显示该模块的对话）</div>';
function renderNavOnly(j){
  var navJ=JSON.stringify({p:j.projects,o:j.org,c:null});
  if(navJ!==lastNav){lastNav=navJ;$("navbody").innerHTML=navHtml({org:j.org,projects:j.projects});}
  if(lastMid!==GUIDE_MID){lastMid=GUIDE_MID;$("work").innerHTML=GUIDE_MID;}
  if(lastChat!==GUIDE_CHAT){lastChat=GUIDE_CHAT;$("chat").innerHTML=GUIDE_CHAT;}
  if(lastCtx!==""){lastCtx="";$("ctxrows").innerHTML="";}
  $("crumb").textContent="未选模块";
  $("mstate").textContent="—";
  var mo=$("modebar");if(mo&&lastMode!==""){lastMode="";mo.innerHTML="";}
  $("busytag").style.display="none";
  $("hint").textContent="先选一个模块";
  $("box").disabled=true;
}
function navHtml(st){
  var h='<div class="nav-sec">组织架构</div><div class="org">';
  for(var i=0;i<st.org.length;i++){var o=st.org[i];
    h+='<div class="orow"><span class="orole">'+esc(o.role)+'</span><span class="owho">'+esc(o.who)+'</span></div>';}
  h+='</div><div class="nav-sec">项目</div><div class="plist">';
  for(var j=0;j<st.projects.length;j++){var p=st.projects[j];
    h+='<div class="navp"><span>▸ '+esc(p.name)+'</span><button class="mini" onclick="toggleNewModule(\''+p.id+'\')">＋模块</button></div>';
    h+='<div class="inline" id="nm-'+p.id+'" style="display:none"><input id="nm-name-'+p.id+'" placeholder="新模块名" onkeydown="if(event.key===\'Enter\')createModule(\''+p.id+'\')"><button class="mini" onclick="createModule(\''+p.id+'\')">建</button></div>';
    for(var k=0;k<p.modules.length;k++){var m=p.modules[k];
      h+='<div class="navm'+(current===m.id?" sel":"")+'" onclick="selectModule(\''+m.id+'\')">'+esc(m.name)+'</div>';}}
  h+='</div><div class="nav-foot"><button class="ghost wide" onclick="toggleNewProject()">＋新建项目</button>'
   +'<div class="inline" id="np-row" style="display:none"><input id="np-name" placeholder="新项目名" onkeydown="if(event.key===\'Enter\')createProject()"><button class="mini" onclick="createProject()">建</button></div></div>';
  return h;
}
function midHtml(st){
  var pend=null,rest=[];
  for(var i=0;i<st.blocks.length;i++){var b=st.blocks[i];
    if(!WORKKINDS[b.kind])continue;
    if(b.kind==="escalate"&&b.pending)pend=b;else rest.push(b);}
  var h=pend?escalateHtml(pend):"";
  for(var j=0;j<rest.length;j++)h+=blockHtml(rest[j]);
  if(!h)h='<div class="card guide"><div class="card-h">这个模块还没开工</div>'
   +"<div>在右下输入框打一句意图（例：「给工具加一个导出功能」），拆出的锚点会出现在这里。</div></div>";
  return h;
}
function chatHtml(st){
  var h=[];
  for(var i=0;i<st.blocks.length;i++){var b=st.blocks[i];if(CHATKINDS[b.kind])h.push(blockHtml(b));}
  return h.join("")||'<div class="banner">（还没有对话——在下面输入一句话意图）</div>';
}
function ctxHtml(st){
  var rows=[["锚点在列",st.workbench.anchors.length],
            ["任务进度",st.counts.done+"/"+st.counts.total],
            ["当前状态",st.state_cn],
            ["干活人",st.seats.worker],
            ["全局任务",st.busy?("在跑："+st.busy_module):"空闲（一次只跑一个）"],
            ["上下文（最近装配）",st.ctx_chars==null?"—":st.ctx_chars+" 字符"]];
  var h="";
  for(var i=0;i<rows.length;i++)h+='<div class="crow"><span>'+esc(rows[i][0])+"</span><b>"+esc(rows[i][1])+"</b></div>";
  return h;
}
function blockHtml(b){
  switch(b.kind){
   case "open":return '<div class="banner">— 会话开启 ui-session@3 · sid '+esc(b.sid)+' · 拆解源 '+esc(b.source)+' · 干活 '+esc(b.worker||"—")+' · 档位 '+esc(b.mode||"guided")+' —</div>';
   case "close":return '<div class="banner">— 会话关闭（页面＝账投影，重开即重放本账）—</div>';
   case "intent":return '<div class="bubble me">'+esc(b.text)+'</div>';
   case "query":return '<div class="bubble sys">答 ▸ '+(b.llm?"（问答员）":"")+esc(b.answer)+'</div>';
   case "chain":return '<div class="chain'+(b.me?" me":"")+'">'+(b.me?"你 ▸ ":"链 ▸ ")+esc(b.text)+"</div>";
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
  h+='<div class="addrow"><input type="text" id="add-input" placeholder="＋添加锚点：一句话（类型按关键词猜）"><button onclick="addAnchor()">＋添加锚点</button></div>';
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
  var fl=(wb.flagged||[]);
  for(var g=0;g<fl.length;g++){var f=fl[g];
    h+='<div class="arow gray"><span class="aid">'+esc(f.id)+'</span><span class="tau tau-'+esc(f.tau)+'">'+esc(f.tau)+'</span><span style="flex:1">'+esc(f.text)+'<span class="whyline">（已否同案 '+esc(f.case)+'·'+esc(f.why)+'——默认剔除）</span></span>'
      +'<span class="ops"><button class="mini" onclick="rescueAnchor(\''+f.id+'\')">救回</button></span></div>';}
  h+='<button class="primary" onclick="doPlan()">'+(n>0?"执行选中 ("+n+")":"执行全部 ("+wb.anchors.length+")")+"</button></div>";
  return h;
}
function planHtml(b){
  var h='<div class="card plan"><div class="card-h">🗺 计划（'+b.tasks.length+" 任务 · "+b.edges.length+" 边）</div>";
  for(var i=0;i<b.tasks.length;i++){var t=b.tasks[i];
    h+='<div class="tline">T'+t.no+' <span class="tau tau-'+esc(t.tau)+'">'+esc(t.tau)+"</span> "+esc(t.text)+"（"+esc(t.anchor)+"）</div>";}
  for(var j=0;j<b.edges.length;j++){var e=b.edges[j];
    h+='<div class="erow">边 '+e["from"]+"→"+e.to+"（"+esc(e.pair)+"）"+esc(e.pre)+"｜"+esc(e.post)+"</div>";}
  if(b.live){
    var dis=S.busy?' disabled title="已有任务在跑（一次只跑一个任务），等它交付后再确认"':"";
    h+='<div class="btnrow"><button class="ok"'+dis+' onclick="confirmPlan()">确认开工</button><button class="ghost" onclick="rejectPlan()">打回重挑</button></div>';}
  return h+"</div>";
}
function escalateHtml(b){
  var h='<div class="card esc'+(b.pending?" live":"")+'"><div class="card-h">⚠ 退人卡（'+esc(b.trigger)+"）</div>";
  h+='<div class="esc-detail">'+esc(b.detail)+'</div><div class="esc-hint">'+esc(b.hint)+"</div>";
  if(b.pending)h+='<div class="btnrow"><button class="ok" onclick="answer(\'y\')">同意（放行）</button><button class="bad" onclick="answer(\'n\')">否决</button><button class="quar" onclick="answer(\'q\')">隔离</button></div>';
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
/* 左栏动作 */
function toggleNewProject(){var r=$("np-row");r.style.display=(r.style.display==="none"?"":"none");if(r.style.display!=="none"){var i=$("np-name");i.value="";i.focus();}}
function createProject(){var v=$("np-name").value.trim();if(!v){toast("（项目名为空——不建）");return;}$("np-row").style.display="none";api("/api/projects",{name:v});}
function toggleNewModule(pid){var r=$("nm-"+pid);r.style.display=(r.style.display==="none"?"":"none");}
function createModule(pid){var v=$("nm-name-"+pid).value.trim();if(!v){toast("（模块名为空——不建）");return;}$("nm-"+pid).style.display="none";api("/api/modules",{project_id:pid,name:v});}
function selectModule(id){if(current===id)return;current=id;try{localStorage.setItem(KEY,id);}catch(e){}
  editing=null;localMarks=null;lastNav=lastMid=lastChat=lastCtx="";
  api("/api/select",{module_id:id});}
/* 中栏动作 */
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
function rescueAnchor(id){api("/api/anchor",{op:"rescue",id:id});}
function addAnchor(){var v=$("add-input").value.trim();if(!v){toast("（新锚点句为空——不加）");return;}api("/api/anchor",{op:"add",text:v});}
function doPlan(){api("/api/plan",{action:"plan"});}
function confirmPlan(){api("/api/plan",{action:"confirm"});}
function rejectPlan(){api("/api/plan",{action:"reject"});}
function answer(a){api("/api/escalate",{answer:a});}
/* 右栏动作 */
async function send(){
  var b=$("box"),v=b.value.trim();if(!v)return;b.value="";
  await api("/api/input",{text:v});
}
$("box").addEventListener("keydown",function(ev){if(ev.key==="Enter"){ev.preventDefault();send();}});
$("chat").addEventListener("scroll",function(){var m=$("chat");stick=m.scrollHeight-m.scrollTop-m.clientHeight<60;});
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
    # 真跑修复批一（live2）顺修：自测全局隔离意图事件账——引擎流会写假设侧账，
    # 不许碰真件 core/law/intent-events.ndjson（照 chat_entry.selftest 同式隔离）。
    import os as _os
    _ie_tmp = tempfile.TemporaryDirectory()
    _prev_ie_global = _os.environ.get("SIH_INTENT_EVENTS")
    _os.environ["SIH_INTENT_EVENTS"] = str(Path(_ie_tmp.name) / "intent-events.ndjson")

    # 1) TUI 迁绿（引擎抽取不破原面——chat_entry --selftest 原样全绿；
    #    本地四件套批 74→80：deep 席两跳回退/双席位/质检闸/参数面扩项；
    #    判官独立批 80→82：deep 席判官在场 llm-solo／缺席 heuristic 带原因；
    #    后续批面 82→101；真跑修复批一 101→105：救回落点四检；
    #    真跑修复批三 105→109：三席守卫四检；
    #    chat 口接语义闸批 108→114：chat 腿语义闸六考题（读数行落账／question 不过闸／
    #    塔缺席 absent 行／政策件缺段 fail-closed／影子逐字节同／历史清单空保守））
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = ce.selftest()
    rec("TUI 迁绿·chat_entry --selftest 121 项等量全绿（ChatEngine 抽取不破原面）",
        rc == 0 and "自测 121 项：全绿" in buf.getvalue())

    # —— 测试服务器工装（每模块一引擎一循环线程；eye 探测注入「离线」保确定性；
    #    judger/memory 注入 fixture＝CanonJudger＋只读种子记忆——塔与持久面在位机上
    #    会真起，自测必须离线确定性；判官独立批：判官注入缺席 fixture——build_engine
    #    生产装配会在 scripted/deep 配真判官 LlmRouter，自测必须确定性缺席）——
    def _dead_transport(url, headers, payload, timeout):
        raise cw.cp.ProposerAbsent("端点未配置")     # fixture 判官缺席：heuristic 路径确定性

    def start(td, *, worker_seat_factory=None, ledger_name="web-session.ndjson", cfg_host=None):
        cfg = ServerConfig(host=cfg_host or "127.0.0.1", port=0,
                           ledger=Path(td) / ledger_name, root=str(td),
                           decomposer="scripted", worker="scripted")
        if worker_seat_factory is None:
            # 自测确定性夹具干活人（同 chat_entry selftest 的 _FixtureWorker）：剧本演员
            # 占位产出按 E4 一律软证降级，端到端交付题需要可过检的最小夹具产出。
            def worker_seat_factory(s, sid, module_id):    # noqa: E306
                return cw.WorkerSeat(ce._FixtureWorker(), cw.ScriptedWorker(),
                                     lambda t: s.append("hypothesis.progress", {"note": t}))
        h = Host(cfg, clock=lambda: CLOCK, worker_seat_factory=worker_seat_factory,
                 eye_probe=lambda: "离线", judger=ce.CanonJudger(),
                 memory=ce.ChatMemory(Path(td) / "mem.toml", writable=False),
                 router=ce.LlmRouter(transport=_dead_transport,
                                     recordings_dir=Path(td) / "rec"))
        srv = WebServer((cfg.host, cfg.port), h, cfg)
        threading.Thread(target=srv.serve_forever, daemon=True).start()   # 服务循环
        h.resume_needed()                                                 # 断线续跑面（新账无跑）
        return cfg, h, srv, f"http://127.0.0.1:{srv.server_address[1]}"

    def get(url):
        with urllib.request.urlopen(url, timeout=15) as r:
            return r.status, r.read()

    def post(url, obj):
        req = urllib.request.Request(url, data=json.dumps(obj).encode("utf-8"),
                                     headers={"Content-Type": "application/json"},
                                     method="POST")
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read()

    def wait_state(base, module, want, tries=160):
        for _ in range(tries):
            st = json.loads(get(base + "/api/state"
                                + (f"?module={module}" if module else ""))[1])
            if st["state"] == want:
                return st
            time.sleep(0.05)
        return st

    class _FixedWorker:
        """固定提案演员：恒返同一提案（受保护面触发用；照 3b selftest 先例）。"""
        def __init__(self, prop):
            self.prop = prop
        def work(self, task, ctx):
            return dict(self.prop)

    class _GateWorker:
        """闸门演员：先等闸开，再按剧本演员产出（全局单飞约束的确定性测桩）。"""
        def __init__(self, gate):
            self.gate = gate
            self.inner = ce._FixtureWorker()
        def work(self, task, ctx):
            self.gate.wait()
            return self.inner.work(task, ctx)

    # 2–8) 单模块全流（默认模块＝主账本会话；旧 13 项的等量面）
    with tempfile.TemporaryDirectory() as td:
        cfg, host, srv, base = start(td)
        try:
            code, page = get(base + "/")
            p = page.decode("utf-8")
            keys = ("组织架构", "项目", "＋新建项目", "＋模块", "锚点工作台", "＋添加锚点",
                    "执行选中", "确认开工", "打回重挑", "退人卡", "同意", "否决", "隔离",
                    "交付卡", "发送", "聊天", "上下文", "链况", "档位", "引导", "半自主",
                    "全自主", "setMode", "/api/mode")
            no_external = ("src=\"http" not in p and "src='http" not in p
                           and "href=\"http" not in p and "<link" not in p
                           and "import " not in p and "npm" not in p.lower())
            rec("页面·GET / 三栏关键控件全在（左导航/中工作台计划退人交付/右聊天上下文发送）",
                code == 200 and all(k in p for k in keys))
            rec("页面·零外链零构建（无 <link>/外源 src/import——内联 CSS/JS 单文件）",
                no_external and "<style>" in p and "<script>" in p)

            # state 投影确定性：同账两拉逐字节同＋块型全在闭集＋管理面/组织面在投影
            s1 = get(base + "/api/state")[1]
            s2 = get(base + "/api/state")[1]
            st = json.loads(s1)
            ok3 = (s1 == s2 and st["schema"] == STATE_SCHEMA
                   and st["state"] == "idle" and isinstance(st["blocks"], list)
                   and all(b["kind"] in BLOCK_KINDS for b in st["blocks"])
                   and st["input_hint"]
                   and st["module"]["id"] == "m1" and st["module"]["sid"]
                   and st["projects"][0]["name"] == "默认项目"
                   and len(st["org"]) == 4 and st["org"][0]["who"] == "G 席（GLM-5.3）"
                   and st["busy"] is False)
            rec("投影·GET /api/state 同账两拉逐字节同（schema chat-web@2；块型闭集；"
                "模块/项目树/组织树/单飞面在投影）", ok3)

            post(base + "/api/input", {"text": "链况"})
            post(base + "/api/input", {"text": "想给聊天口加锚点工作台"})
            evs = json.loads(get(base + "/api/state")[1])
            ok4 = (evs["state"] == "anchor-edit"
                   and [a["id"] for a in evs["workbench"]["anchors"]] == ["a1", "a2", "a3", "a6"]
                   and evs["workbench"]["anchors"][3]["origin"] == "history:h12"
                   and any(b["kind"] == "query" and "链况" in b["answer"] for b in evs["blocks"])
                   and any(b["kind"] == "workbench" and b.get("live") for b in evs["blocks"]))
            rec("输入·POST /api/input 意图→拆解四条入列＋「链况」自由问照答（走账）", ok4)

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
            st = wait_state(base, None, "delivered")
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
                    and st["ctx_chars"] is not None and st["ctx_chars"] > 0
                    and (Path(td) / ".chat-work" / st["sid"]).is_dir()
                    and (Path(td) / ".chat-work" / st["sid"] / "notes").is_dir())
            rec("计划·confirm→自动循环至交付（counts 1/1·交付卡带命令硬证·工作区镜像落地·上下文字符入面）",
                ok6c)

            f1 = get(base + "/api/state")[1]
            f2 = get(base + "/api/state")[1]
            rec("投影·全流跑毕后同账两拉仍逐字节同", f1 == f2)

            post(base + "/api/input", {"text": "再来一个意图"})
            st = json.loads(get(base + "/api/state")[1])
            rec("轮次·交付后新意图开新一轮（delivered→anchor-edit 第 2 轮）",
                st["state"] == "anchor-edit" and st["workbench"]["round"] == 2)
        finally:
            srv.server_close()

    # 8b) 救回端到端（拆解检出接线批）：已否剔除灰条进投影 → POST rescue → 入列 rescued:r1
    with tempfile.TemporaryDirectory() as td:
        _, host, srv, base = start(td)
        try:
            post(base + "/api/input", {"text": "想给聊天口加锚点工作台"})
            st = json.loads(get(base + "/api/state")[1])
            fl = st["workbench"]["flagged"]
            ok8a = (len(fl) == 1 and fl[0]["id"] == "a5" and fl[0]["case"] == "r1"
                    and fl[0]["why"])
            r = json.loads(post(base + "/api/anchor", {"op": "rescue", "id": "a5"})[1])
            r_again = json.loads(post(base + "/api/anchor", {"op": "rescue", "id": "a5"})[1])
            st = json.loads(get(base + "/api/state")[1])
            a5 = next(a for a in st["workbench"]["anchors"] if a["id"] == "a5")
            types = [e["type"] for e in ce.Session(Path(td) / "web-session.ndjson").events]
            blocks_txt = "".join(b.get("text", "") for b in st["blocks"])
            ok8b = (r["ok"] is True and r_again["ok"] is False
                    and a5["origin"] == "rescued:r1"
                    and st["workbench"]["flagged"] == []
                    and "anchor.rescued" in types
                    and "已救回 a5" in blocks_txt and "翻案入列" in blocks_txt)
            # 救回锚可规划到交付（灰条翻案全流）
            post(base + "/api/anchor", {"op": "toggle", "id": "a5"})
            post(base + "/api/plan", {"action": "plan"})
            post(base + "/api/plan", {"action": "confirm"})
            st = wait_state(base, None, "delivered")
            rec("救回·已否剔除灰条→POST rescue 入列（origin rescued:r1·重复救回拒·"
                "救回锚可规划到交付）", ok8a and ok8b and st["counts"]["accept"] == 1)
        finally:
            srv.server_close()

    # 8c) 自主档位端到端：顶栏切档走账＋auto 一句话零停到交付（工作台只读速览）＋
    #     临时档（guided 会话句首「这单直接干」→ 本单 auto；会话档不变下一条照停）
    with tempfile.TemporaryDirectory() as td:
        ledg = Path(td) / "gear.ndjson"
        _, host, srv, base = start(td, ledger_name="gear.ndjson")
        try:
            st0 = json.loads(get(base + "/api/state")[1])
            r_bad = json.loads(post(base + "/api/mode", {"mode": "vibe"})[1])
            r_same = json.loads(post(base + "/api/mode", {"mode": "guided"})[1])
            okA = (st0["mode"] == "guided" and bool(st0["mode_cn"])
                   and r_bad["ok"] is False and "档位不在闭集" in r_bad["msg"]
                   and r_same["ok"] is True)                        # 同档幂等
            r = json.loads(post(base + "/api/mode", {"mode": "auto"})[1])
            st1 = json.loads(get(base + "/api/state")[1])
            mcs = [e["payload"] for e in ce.Session(ledg).events
                   if e["type"] == "session.mode_changed"]
            okA = okA and r["ok"] is True and st1["mode"] == "auto" \
                and mcs == [{"from": "guided", "to": "auto"}] \
                and st1["blocks"][0].get("mode") == "guided"        # 开面档位进投影；切档即下笔
            post(base + "/api/input", {"text": "想给聊天口加锚点工作台"})
            st2 = wait_state(base, None, "delivered")               # 一句话 → 零停 → 交付卡
            wb_blocks = [b for b in st2["blocks"] if b["kind"] == "workbench"]
            conf = next(e["payload"] for e in ce.Session(ledg).events
                        if e["type"] == "plan.confirmed")
            okB = (st2["mode"] == "auto" and st2["counts"]["accept"] == 4
                   and conf["by"] == "auto"
                   and wb_blocks and wb_blocks[-1]["anchors"]        # 速览在投影
                   and all(not b.get("live") for b in wb_blocks))    # 不等待＝非活卡（只读）
            post(base + "/api/mode", {"mode": "guided"})
            post(base + "/api/input", {"text": "这单直接干 再来一件事"})
            st3 = None                                        # 第二轮毕＝账内第 2 张 plan.confirmed
            for _ in range(160):
                st3 = json.loads(get(base + "/api/state")[1])
                evs = ce.Session(ledg).events
                if (st3["state"] == "delivered"
                        and sum(1 for e in evs if e["type"] == "plan.confirmed") >= 2):
                    break
                time.sleep(0.05)
            evs = ce.Session(ledg).events
            ovr = [e["payload"] for e in evs if e["type"] == "intent_mode_override"]
            confs = [e["payload"] for e in evs if e["type"] == "plan.confirmed"]
            okC = (ovr and ovr[-1]["mode"] == "auto" and st3["mode"] == "guided"
                   and confs[-1]["by"] == "auto" and st3["counts"]["accept"] >= 1)
            post(base + "/api/input", {"text": "第三件事"})
            st4 = json.loads(get(base + "/api/state")[1])
            okC = okC and st4["state"] == "anchor-edit"             # 会话档 guided：下一条照停工作台
            rec("档位·顶栏切档与 auto 端到端（/api/mode 走账·越闭集拒·同档幂等；auto 一句话"
                "零停到交付卡 by=auto·工作台只读速览在投影；句首「这单直接干」临时档落账、"
                "会话档不变下一条照停）", okA and okB and okC)
        finally:
            srv.server_close()

    # 8d) 自主档位·semi 端到端（一停：输入停锚点工作台；交规划即自动确认零第二停到交付）
    with tempfile.TemporaryDirectory() as td:
        ledg = Path(td) / "gear2.ndjson"
        _, host, srv, base = start(td, ledger_name="gear2.ndjson")
        try:
            post(base + "/api/mode", {"mode": "semi"})
            post(base + "/api/input", {"text": "想给聊天口加锚点工作台"})
            st1 = json.loads(get(base + "/api/state")[1])
            okA = (st1["mode"] == "semi" and st1["state"] == "anchor-edit"
                   and any(b["kind"] == "workbench" and b.get("live") for b in st1["blocks"]))
            post(base + "/api/anchor", {"op": "toggle", "id": "a2"})   # 把把关用足：只勾一条
            post(base + "/api/plan", {"action": "plan"})               # 交规划 → 自动确认
            st2 = wait_state(base, None, "delivered")                  # 无第二停
            conf = next(e["payload"] for e in ce.Session(ledg).events
                        if e["type"] == "plan.confirmed")
            okB = (conf["by"] == "auto:semi" and st2["counts"]["total"] == 1
                   and st2["counts"]["accept"] == 1)
            rec("档位·semi 端到端（输入停工作台一停〔活卡在投影〕；交规划即自动确认"
                "by=auto:semi 零第二停到交付）", okA and okB)
        finally:
            srv.server_close()

    # 8e) 问句分流端到端（问句分流批）：scripted 面（判官不在场→句末问号启发）问句→
    #     答问路径不出任务（右栏答问卡＋分流行进流、无锚点无计划）；关键词问答照旧无分流行
    with tempfile.TemporaryDirectory() as td:
        _, host, srv, base = start(td)
        try:
            post(base + "/api/input", {"text": "你能帮我做什么？"})
            st = json.loads(get(base + "/api/state")[1])
            led = Path(td) / "web-session.ndjson"
            types = [e["type"] for e in ce.Session(led).events]
            chat_txt = "".join(b.get("text", "") + b.get("answer", "")
                               for b in st["blocks"] if b["kind"] in ("query", "chain"))
            ok8e = (st["state"] in ("idle", "answered")          # 不进流水线：态留对话/答问态
                    and "intent.routed" in types and "query.answered" in types
                    and not any(t in types for t in ("anchor.derived", "plan.built",
                                                     "task.staged"))
                    and any(b["kind"] == "query" and "问答员缺席" in b["answer"]
                            for b in st["blocks"])
                    and "意图分流：question（走答问路径·判官 heuristic·缺席 端点未配置）"
                    in chat_txt
                    and st["workbench"]["anchors"] == [])
            post(base + "/api/input", {"text": "帮助"})          # 关键词问答照旧（无分流行）
            st2 = json.loads(get(base + "/api/state")[1])
            n_route2 = sum(1 for e in ce.Session(led).events if e["type"] == "intent.routed")
            ok8e = ok8e and n_route2 == 1 and st2["state"] in ("idle", "answered")
            rec("问句分流·Web 端到端（问句→intent.routed question＋absent 答问卡进右栏·"
                "零锚点零计划态留 idle；关键词问答照旧不走分流）", ok8e)
        finally:
            srv.server_close()

    # 9) 退人卡端到端（受保护面 fixture：闯法面提案→浮卡→POST /api/escalate y 放行→续跑交付）
    with tempfile.TemporaryDirectory() as td:
        led = Path(td) / "esc.ndjson"
        sess = LockedSession(led, clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "w9", "source": "scripted", "worker": "scripted"})
        sess.append("hypothesis.progress", {"note": ce.OPEN_NOTE})

        def fac9(s, sid, module_id):
            return cw.WorkerSeat(
                _FixedWorker({"path": _wake.rel("core_law", "evil.toml"), "content": "# 占位\n",
                              "note": "试闯法面"}), cw.ScriptedWorker(),
                lambda t: s.append("hypothesis.progress", {"note": t}))

        cfg, host, srv, base = start(td, worker_seat_factory=fac9, ledger_name="esc.ndjson")
        try:
            post(base + "/api/input", {"text": "试闯法面"})
            post(base + "/api/anchor", {"op": "add", "text": "配置 core/law 试闯政策"})
            post(base + "/api/anchor", {"op": "toggle", "id": "a7"})   # τ=config
            post(base + "/api/plan", {"action": "plan"})
            st = wait_state(base, None, "plan-review")
            post(base + "/api/plan", {"action": "confirm"})
            st = wait_state(base, None, "escalate-wait")
            esc_blocks = [b for b in st["blocks"] if b["kind"] == "escalate" and b["pending"]]
            ok9a = (st["state"] == "escalate-wait" and st["pending_escalation"]
                    and st["pending_escalation"]["trigger"] == "受保护面"
                    and "core/law/evil.toml" in st["pending_escalation"]["detail"]
                    and esc_blocks)
            r_bad = json.loads(post(base + "/api/escalate", {"answer": "x"})[1])
            post(base + "/api/escalate", {"answer": "y"})
            st = wait_state(base, None, "delivered")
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
        h0 = Host(cfg0, clock=lambda: CLOCK, eye_probe=lambda: "离线")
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

    # 11) 路由闭集负例（GET/POST 越集 404）＋用法错负例＋管理面负例（空名 400／越册 404）
    with tempfile.TemporaryDirectory() as td:
        _, _, srv, base = start(td)
        try:
            code404g = code_of(lambda: get(base + "/api/nope"))
            code404p = code_of(lambda: post(base + "/api/nope", {}))
            bad_flag = usage_flag(["--vibe"])
            r400p = code_of(lambda: post(base + "/api/projects", {}))
            r404m = code_of(lambda: post(base + "/api/select", {"module_id": "m999"}))
            r404pr = code_of(lambda: post(base + "/api/modules",
                                          {"project_id": "p999", "name": "x"}))
            r404s = code_of(lambda: get(base + "/api/state?module=m999"))
            rec("闭集·路由越集 404＋未知旗用法错＋管理面负例（空名 400／项目模块越册 404）",
                code404g == 404 and code404p == 404 and bad_flag
                and r400p == 400 and r404m == 404 and r404pr == 404 and r404s == 404)
        finally:
            srv.server_close()

    # 12) 首跑初始化：projects.json 不存在→自动建「默认项目＋默认模块」（绑主账本会话）
    with tempfile.TemporaryDirectory() as td:
        _, host, srv, base = start(td)
        try:
            j = json.loads(get(base + "/api/projects")[1])
            led_sid = _ledger_sid(Path(td) / "web-session.ndjson")
            doc = json.loads((Path(td) / "web-projects.json").read_text(encoding="utf-8"))
            want = {"projects": [{"id": "p1", "name": "默认项目",
                                  "modules": [{"id": "m1", "name": "默认模块",
                                               "sid": led_sid}]}]}
            ok12 = (j["ok"] and j["default_module"] == "m1" and doc == want
                    and j["projects"][0]["modules"][0]["sid"] == led_sid
                    and led_sid == format(int(CLOCK), "x")
                    and len(j["org"]) == 4 and j["org"][3]["who"] == "c7tower·离线")
            rec("首跑·projects.json 不存在自动建默认项目＋默认模块（形状如规格；"
                "默认模块绑主账本会话 sid；组织树四席在面）", ok12)
        finally:
            srv.server_close()

    # 13–14) 项目/模块建与切换＋模块间独立＋新模块内「输入→锚点→计划」走通
    with tempfile.TemporaryDirectory() as td:
        _, host, srv, base = start(td)
        try:
            rp = json.loads(post(base + "/api/projects", {"name": "项目甲"})[1])
            rm = json.loads(post(base + "/api/modules",
                                 {"project_id": "p1", "name": "模块甲"})[1])
            mid2 = rm["module"]["id"]
            j = json.loads(get(base + "/api/projects")[1])
            m2_listed = next((m for p in j["projects"] for m in p["modules"]
                              if m["id"] == mid2), None)
            ok13a = (rp["ok"] and rp["project"]["id"] == "p2"
                     and rm["ok"] and mid2 == "m2" and rm["module"]["sid"] == ""
                     and j["projects"][1]["modules"] == []
                     and m2_listed == {"id": "m2", "name": "模块甲", "sid": ""})
            rs = json.loads(post(base + "/api/select", {"module_id": mid2})[1])
            sid2 = rs["module"]["sid"]
            ok13b = (rs["ok"] and bool(sid2)
                     and (Path(td) / f"web-{sid2}.ndjson").is_file()
                     and json.loads(get(base + "/api/state?module=" + mid2)[1])["module"]["id"] == mid2)
            rs1 = json.loads(post(base + "/api/select", {"module_id": "m1"})[1])
            doc = json.loads((Path(td) / "web-projects.json").read_text(encoding="utf-8"))
            m2_rec = next(m for p in doc["projects"] for m in p["modules"] if m["id"] == mid2)
            ok13 = (ok13a and ok13b and rs1["ok"]
                    and json.loads(get(base + "/api/state")[1])["module"]["id"] == "m1"
                    and m2_rec["sid"] == sid2)
            rec("项目·建项目/建模块/切换（api/projects、api/modules、api/select；"
                "模块首次选中绑新会话记回 json、账件 web-<sid>.ndjson 落地）", ok13)

            # 模块间独立：m1 有锚点历史；m2 空起→自己的意图；两边互不见
            post(base + "/api/input", {"module_id": "m1", "text": "想给聊天口加锚点工作台"})
            st1 = json.loads(get(base + "/api/state?module=m1")[1])
            post(base + "/api/input", {"module_id": mid2, "text": "模块甲的独立意图"})
            st2 = json.loads(get(base + "/api/state?module=" + mid2)[1])
            st1b = json.loads(get(base + "/api/state?module=m1")[1])
            txt1 = [b["text"] for b in st1b["blocks"] if b["kind"] == "intent"]
            txt2 = [b["text"] for b in st2["blocks"] if b["kind"] == "intent"]
            ok14a = (len(st1["workbench"]["anchors"]) == 4
                     and st2["state"] == "anchor-edit"
                     and len(st2["workbench"]["anchors"]) == 4
                     and txt2 == ["模块甲的独立意图"]
                     and txt1 == ["想给聊天口加锚点工作台"]
                     and st1b["workbench"]["round"] == 1 and st2["workbench"]["round"] == 1
                     and st1b["sid"] != st2["sid"])
            post(base + "/api/plan", {"module_id": mid2, "action": "plan"})
            st2 = json.loads(get(base + "/api/state?module=" + mid2)[1])
            ok14b = (st2["state"] == "plan-review"
                     and any(b["kind"] == "plan" and b.get("live") for b in st2["blocks"]))
            rec("独立·模块间聊天历史与工作台互不串台＋新模块内「输入→锚点→计划」走通（scripted）",
                ok14a and ok14b)
        finally:
            srv.server_close()

    # 15) 含 @1 老行账本重放不崩（默认模块绑旧 sid；老卡行照渲；链况照答）
    with tempfile.TemporaryDirectory() as td:
        old = Path(td) / "old.ndjson"
        old.write_text(
            '{"payload": {"sid": "old1", "source": "scripted"}, "schema": "ui-session@1", "seq": 0, "type": "session.opened"}\n'
            '{"payload": {"text": "修个词册切词的活"}, "schema": "ui-session@1", "seq": 1, "type": "intent.received"}\n'
            '{"payload": {"card": 1, "contract": ["scaffold --selftest 绿"], "proposal": "给 py/scaffold.py 加 --out 参数"}, "schema": "ui-session@1", "seq": 2, "type": "candidate.received"}\n'
            '{"payload": {"card": 1, "kind": "check", "note": "绿", "verdict": "pass"}, "schema": "ui-session@1", "seq": 3, "type": "evidence.attached"}\n'
            '{"payload": {"card": 1, "reason": "先走通道", "verdict": "rejected"}, "schema": "ui-session@1", "seq": 4, "type": "verdict.decided"}\n',
            encoding="utf-8")
        _, host, srv, base = start(td, ledger_name="old.ndjson")
        try:
            st = json.loads(get(base + "/api/state")[1])
            j = json.loads(get(base + "/api/projects")[1])
            post(base + "/api/input", {"text": "链况"})
            stq = json.loads(get(base + "/api/state")[1])
            ok15 = (st["ok"] and st["state"] == "idle"
                    and st["sid"] == "old1"
                    and any("卡#1" in b.get("text", "") for b in st["blocks"])
                    and "@1 老账" in "".join(b.get("text", "") for b in st["blocks"])
                    and j["projects"][0]["modules"][0]["sid"] == "old1"
                    and any(b["kind"] == "query" and "老账" in b["answer"] for b in stq["blocks"]))
            rec("兼容·含 @1 老行账本重放不崩（默认模块绑旧 sid、老卡行照渲、链况照答）", ok15)
        finally:
            srv.server_close()

    # 16–17) 全局单飞（并发约束）＋重启恢复（刷新重放的服务器侧面）
    with tempfile.TemporaryDirectory() as td:
        gate = threading.Event()

        def fac16(s, sid, module_id):
            if module_id == "m1":
                return cw.WorkerSeat(_GateWorker(gate), cw.ScriptedWorker(),
                                     lambda t: s.append("hypothesis.progress", {"note": t}))
            return cw.WorkerSeat(ce._FixtureWorker(), cw.ScriptedWorker(),
                                 lambda t: s.append("hypothesis.progress", {"note": t}))

        cfg, host, srv, base = start(td, worker_seat_factory=fac16)
        try:
            rm = json.loads(post(base + "/api/modules",
                                 {"project_id": "p1", "name": "模块乙"})[1])
            mid2 = rm["module"]["id"]
            # m1：意图→勾一条→计划→确认（闸门关：循环卡在干活人处＝在跑）
            post(base + "/api/input", {"module_id": "m1", "text": "想给聊天口加锚点工作台"})
            post(base + "/api/anchor", {"module_id": "m1", "op": "toggle", "id": "a2"})
            post(base + "/api/plan", {"module_id": "m1", "action": "plan"})
            post(base + "/api/plan", {"module_id": "m1", "action": "confirm"})
            st1 = json.loads(get(base + "/api/state?module=m1")[1])
            okA = st1["state"] in ("staged", "running")
            # m2：走到待确认，确认被拒（全局单飞：已有任务在跑）
            post(base + "/api/select", {"module_id": mid2})
            post(base + "/api/input", {"module_id": mid2, "text": "模块乙的独立意图"})
            post(base + "/api/plan", {"module_id": mid2, "action": "plan"})
            rb = json.loads(post(base + "/api/plan", {"module_id": mid2, "action": "confirm"})[1])
            st2 = json.loads(get(base + "/api/state?module=" + mid2)[1])
            okB = (rb["ok"] is False and "已有任务在跑" in rb["msg"]
                   and "默认项目·默认模块" in rb["msg"]
                   and st2["state"] == "plan-review" and st2["busy"] is True
                   and st2["busy_module"] == "默认项目·默认模块")
            # 放闸 → m1 交付 → m2 再确认照跑至交付
            gate.set()
            st1 = wait_state(base, "m1", "delivered")
            rc = json.loads(post(base + "/api/plan", {"module_id": mid2, "action": "confirm"})[1])
            st2 = wait_state(base, mid2, "delivered")
            okC = rc["ok"] is True and st1["counts"]["accept"] == 1 \
                and st2["counts"]["accept"] >= 1
            rec("并发·全局单飞（m1 在跑时 m2 确认被拒＋busy 面如实；放行后两模块先后各自交付）",
                okA and okB and okC)
        finally:
            srv.server_close()

        # 17) 刷新重放：重启宿主（同账同管理面）→ 项目/模块/历史全恢复
        cfg2, host2, srv2, base2 = start(td)
        try:
            j = json.loads(get(base2 + "/api/projects")[1])
            st = json.loads(get(base2 + "/api/state?module=" + mid2)[1])
            okR = (any(p["name"] == "默认项目" and any(m["name"] == "模块乙" for m in p["modules"])
                       for p in j["projects"])
                   and st["module"]["id"] == mid2 and st["module"]["sid"] == sid_of(host2, mid2)
                   and any(b["kind"] == "intent" and "模块乙的独立意图" in b["text"]
                           for b in st["blocks"])
                   and st["state"] == "delivered")
            rec("重放·重启宿主按管理面恢复（项目/模块/选中模块历史从账投影回来）", okR)
        finally:
            srv2.server_close()

    # 还原全局意图事件账隔离（进程将退，守卫不漏面）
    if _prev_ie_global is None:
        _os.environ.pop("SIH_INTENT_EVENTS", None)
    else:
        _os.environ["SIH_INTENT_EVENTS"] = _prev_ie_global
    _ie_tmp.cleanup()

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


def sid_of(host: Host, module_id: str) -> str:
    """自测辅助：宿主在册模块的会话号。"""
    with host.oplock:
        _, m = host.store.find_module(module_id)
        return str(m.get("sid", "")) if m else ""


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

#!/usr/bin/env python3
"""人机交互入口 MVP-1（chat_entry）——单列聊天流 TUI：一切皆消息、零命令必经路、窄屏三档降档、流＝会话账投影。

用法：
    python3 py/chat_entry.py [--ledger <会话账>] [--width <列宽>] [--plain] [--proposer llm|scripted]
        # 交互聊天流。会话事件落独立会话账（缺省 ./chat-session.ndjson，schema ui-session@1）；
        # 流＝该账的投影：渲染器只读账重放出全流，同账必出同流字节；断线重开＝重放。
        # --proposer 提案源：scripted＝剧本演员（缺省保底）；llm＝LLM 提案员（MVP-2 换装，
        # ANC-10 出口形——候选对象＋证据草案；端点三级解析与缺席闭集见 py/chat_proposer.py，
        # 缺席时回退剧本演员并如实记一行缺席原因进流）。
    python3 py/chat_entry.py --selftest             # 三档渲染／三键解析／非 TTY 降档／同账同流字节／隔离期限／提案员
退出码：0＝ok；1＝自测有红（或会话账红）；2＝用法错。stdout 末行恰单行 JSON。
非 TTY（管道）＝纯文本降档（测试面）：喂 stdin 行流（人话／查询／单键 y/n/q/?）出全流纯文本。

设计定稿（MVP-1，RUL chat-entry-mvp1）：
  1. 单列聊天流——人消息、链进展、提案卡、执行卡、答问卡全是流里的消息；无侧栏无分屏；
     命令式输入（/xxx）不是必经路，不做。
  2. 提案卡三档自适应：宽≥100 全卡四层（💬提案原文／🧾证据徽章＋档位／📋契约清单／底部三键）；
     70–99 紧凑三行；<70 单行（再窄也保「判定状态＋证据档＋三键提示」三要素）。
  3. 内联三键零学习：待判卡后 [y]收下 [n]退回 [q]隔离 [?]详情；按键即拍板；? 展开详情（也落账）；
     Esc/回车跳过；隔离卡带复核条件与期限文本（倒计时读系统钟、纯显示）。
  4. 自然语言查询（确定性应答，MVP-1 不接 LLM）：链况/走到哪、投射/历史、为什么退回/退因、帮助
     四类关键词匹配；应答从会话账现算渲成答问卡；识别不了答「MVP-2 将接提案员」。
  5. 流＝会话账投影：会话事件落 chat-session.ndjson；渲染器只读账重放；同账必出同流字节。
  6. 提案来源＝可插拔（RUL chat-entry-mvp1 换装点；MVP-2 已换装 LLM 提案员）：剧本演员
     （scripted，缺省保底）产 3 张卡；LlmProposer（llm，py/chat_proposer.py，ANCHOR-DESIGN
     阶段 1「提案通道」落地）LLM 只作不可信提案生成器——出口必为候选对象＋证据草案（ANC-10），
     机械收表（vet_candidate 形检＋已否复用检测）、内环照判；LLM 缺席回退剧本演员并如实记
     一行缺席原因进流。会话账 schema 与渲染器零改动（换装纪律）。
  7. emoji 可关：--plain 或环境无 UTF-8 时退纯文本标记（[待判]/[收]/[退]/[隔]）。

会话账词表（ui-session@1 闭集，本头注释冻结；UI 事件自成一套，不碰 py/tide_poc.py 的
21 型法账闭集——两账两词表零交集；改词表＝改本头注释并同批过自测）：
    session.opened / session.closed     会话开合
    intent.received                     人话入流
    hypothesis.progress                 链进展播报
    candidate.received                  提案卡到场（待判）
    evidence.attached                   证据挂卡
    verdict.decided                     三键拍板（accepted/rejected/quarantined）
    executed                            执行卡（拍板后机器动作；隔离带 deadline 定文）
    query.answered                      答问卡（含 ? 详情展开）
    retracted                           撤回（词表预留，MVP-1 剧本不发）

时钟纪律：账内时间＝拍板时刻算定的 ISO 定文（期限同理）；「剩 hh:mm:ss」倒计时只在交互面
现注钟显示、不进账——重放面（render_stream 缺省 now=None）不注钟，字节确定。
"""
from __future__ import annotations

import datetime as _dt
import json
import shutil
import sys
import time
import unicodedata
from pathlib import Path

import chat_proposer as _cp          # 提案员·LLM（MVP-2 换装件；库件无 CLI 面）

TOOL = "chat_entry"
SCHEMA = "ui-session@1"

# 词表闭集（与头注释冻结面同名绑定，改词表须贯通两处）
EVENT_TYPES = frozenset({
    "session.opened", "session.closed", "intent.received", "hypothesis.progress",
    "candidate.received", "evidence.attached", "verdict.decided", "executed",
    "query.answered", "retracted",
})

CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"
VCN = {"pass": "过", "fail": "败", "unknown": "不明"}
KEY_HINT_TTY = "[y]收下 [n]退回 [q]隔离 [?]详情"
KEY_HINT_FLAT = "按键 [y]收下 [n]退回 [q]隔离 [?]详情（Esc/回车跳过）"


class SessionError(Exception):
    """会话账红：fail-closed，不降级不猜。"""


# ─────────────────────────────────────────────────────────────────────────
# 纯显示件：宽算／截断／补齐／标记
# ─────────────────────────────────────────────────────────────────────────
def dwidth(s: str) -> int:
    """显示宽：全角/宽字符计 2，其余计 1（模糊宽〔emoji 等〕按终端近似，盒子对齐尽力）。"""
    return sum(2 if unicodedata.east_asian_width(ch) in ("F", "W") else 1 for ch in s)


def fit(s: str, w: int) -> str:
    if dwidth(s) <= w:
        return s
    out, cw = "", 0
    for ch in s:
        c = dwidth(ch)
        if cw + c > w - 1:
            break
        out += ch
        cw += c
    return out + "…"


def pad_right(s: str, w: int) -> str:
    return s + " " * max(0, w - dwidth(s))


class Marks:
    """emoji／纯文本双轨标记（--plain 或环境无 UTF-8 退纯文本）。"""

    def __init__(self, plain: bool):
        self.plain = plain
        self.pend = "[待判]" if plain else "⏳"
        self.ok = "[收]" if plain else "✅"
        self.back = "[退]" if plain else "↩️"
        self.wall = "[隔]" if plain else "🧱"
        self.talk = "[提案]" if plain else "💬"
        self.evi = "[证据]" if plain else "🧾"
        self.list = "[契约]" if plain else "📋"


def utf8_face(encoding: str | None) -> bool:
    """环境能否印 emoji：无 UTF-8 即退纯文本（MVP-1 定稿第 7 条）。"""
    return "utf8" in (encoding or "").lower().replace("-", "").replace("_", "")


def _iso(ts: float) -> str:
    return _dt.datetime.fromtimestamp(ts).isoformat(timespec="seconds")


def _ts(iso: str) -> float:
    return _dt.datetime.fromisoformat(iso).timestamp()


def fmt_remain(seconds: float) -> str:
    s = max(0, int(round(seconds)))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _cn_items(items: list[str]) -> list[str]:
    return [CIRCLED[i] + x for i, x in enumerate(items[:10])]


def _tier(evd: dict | None) -> str:
    """证据档位：check·过＝硬证；check·败＝反证；check·不明＝弱证；trace/stat＝软证；未挂＝无证。"""
    if not evd:
        return "无证"
    kind, verdict = evd.get("kind"), evd.get("verdict")
    if kind == "check":
        return {"pass": "硬证", "fail": "反证"}.get(verdict, "弱证")
    if kind in ("trace", "stat"):
        return "软证"
    return "无证"


def _misfit(evd: dict | None) -> bool:
    """证据不合形＝挂了证但不是 check 证（MVP-1 口径：收卡须带 check 证）。"""
    return evd is not None and evd.get("kind") != "check"


# ─────────────────────────────────────────────────────────────────────────
# 会话账：append-only ndjson，重放即投影源
# ─────────────────────────────────────────────────────────────────────────
def _line(ev: dict) -> str:
    return json.dumps(ev, ensure_ascii=False, sort_keys=True)


class Session:
    """会话账（chat-session.ndjson）：一行一事件、只追加、schema ui-session@1。
    重放校验 fail-closed：坏行／型越闭集／seq 断＝SessionError，不猜。"""

    def __init__(self, path: Path, *, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self.events: list[dict] = []
        if self.path.exists():
            for i, ln in enumerate(self.path.read_text(encoding="utf-8").splitlines(), start=1):
                if not ln.strip():
                    continue
                try:
                    ev = json.loads(ln)
                except json.JSONDecodeError as exc:
                    raise SessionError(f"会话账第 {i} 行不是 JSON（fail-closed）：{exc}") from exc
                if not isinstance(ev, dict) or ev.get("schema") != SCHEMA:
                    raise SessionError(f"会话账第 {i} 行 schema 不是 {SCHEMA}")
                if ev.get("type") not in EVENT_TYPES:
                    raise SessionError(f"会话账第 {i} 行事件型 {ev.get('type')!r} 越闭集（fail-closed）")
                if ev.get("seq") != len(self.events):
                    raise SessionError(f"会话账第 {i} 行 seq 断（期望 {len(self.events)}，得 {ev.get('seq')}）")
                self.events.append(ev)

    def append(self, type_: str, payload: dict) -> dict:
        if type_ not in EVENT_TYPES:
            raise SessionError(f"事件型 {type_!r} 越闭集（fail-closed，不默认）")
        ev = {"schema": SCHEMA, "seq": len(self.events), "type": type_, "payload": payload}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(_line(ev) + "\n")
        self.events.append(ev)
        return ev


def count_candidates(events: list[dict]) -> int:
    return sum(1 for e in events if e["type"] == "candidate.received")


def pending_card(events: list[dict]) -> tuple[int, dict, dict | None] | None:
    """当前待判卡：(卡号, 卡 payload, 证据 payload)；无待判＝None。一切从账现算。"""
    decided = {e["payload"]["card"] for e in events if e["type"] == "verdict.decided"}
    for e in events:
        if e["type"] == "candidate.received":
            n = e["payload"]["card"]
            if n not in decided:
                evd = next((x["payload"] for x in events
                            if x["type"] == "evidence.attached" and x["payload"].get("card") == n), None)
                return n, e["payload"], evd
    return None


def card_of(events: list[dict], n: int) -> dict:
    return next(e["payload"] for e in events
                if e["type"] == "candidate.received" and e["payload"]["card"] == n)


# ─────────────────────────────────────────────────────────────────────────
# 剧本演员（MVP-1 占位提案员）——MVP-2 换装点：同 propose/done_note 接口换 LLM 提案员
# ─────────────────────────────────────────────────────────────────────────
SCRIPT_CARDS: list[dict] = [
    {"proposal": "给 py/scaffold.py 加 --out 参数（草稿落点可指定）",
     "contract": ["scaffold --selftest 绿", "缺省输出形不变"],
     "evidence": {"kind": "check", "verdict": "pass", "note": "scaffold 自测夹具全绿"}},
    {"proposal": "把词册切词搬进 rust 内核（复用判卷机分词）",
     "contract": ["rust 面与 python 面同批改", "词册指纹零漂"],
     "evidence": {"kind": "trace", "verdict": "unknown",
                  "note": "只带一条 trace（剧本提名记录），无 check 证——证据不合形"}},
    {"proposal": "夜间自动跑全门、有红发到值班群",
     "contract": ["零未处置偏差才发", "值班群只收摘要不收正文"],
     "evidence": {"kind": "check", "verdict": "pass", "note": "gates 离线冒烟绿"},
     "quarantine": {"condition": "需人盯跑一轮＋泄流面复核后才可放行", "hours": 72}},
]


class ScriptedProposer:
    """确定性剧本源：产 3 张卡（check 证收下／证据不合形退回／隔离带期限）。"""

    def __init__(self, start: int = 0):
        self._i = start

    def propose(self) -> dict | None:
        if self._i >= len(SCRIPT_CARDS):
            return None
        card = SCRIPT_CARDS[self._i]
        self._i += 1
        return card

    def done_note(self, decided_count: int) -> str | None:
        if decided_count >= len(SCRIPT_CARDS):
            return (f"剧本演完（{len(SCRIPT_CARDS)}/{len(SCRIPT_CARDS)}）——"
                    "MVP-2 换装点：proposer 接 LLM 提案员，账与渲染零改动。")
        return None


# ─────────────────────────────────────────────────────────────────────────
# 收表执法（机械，零 LLM，ANC-10 通道收口）＋提案席（LLM 缺席回退剧本演员）
# ─────────────────────────────────────────────────────────────────────────
def rejected_cards(events: list[dict]) -> list[dict]:
    """已否卡清单（从账现算）：[{card, proposal}]——已否复用检测的签名面。"""
    by_card = {e["payload"]["card"]: e["payload"] for e in events
               if e["type"] == "candidate.received"}
    return [{"card": e["payload"]["card"],
             "proposal": str(by_card[e["payload"]["card"]].get("proposal", ""))}
            for e in events
            if e["type"] == "verdict.decided" and e["payload"].get("verdict") == "rejected"
            and e["payload"]["card"] in by_card]


def vet_candidate(card: dict, rejected: list[dict]) -> dict:
    """收表执法：候选进卡前过形检＋已否复用检测（纯函数，返回执法后的新卡，不改入参）。

    - 证据草案形检（ANC-10 出口必带证据草案）：缺草案（无 evidence 或非 dict）→ 补挂
      形检证（trace＋「证据草案缺失」注记），渲染层现成 _misfit 即标 ⚠证据不合形。
    - LLM 自报 check/proof 不认（硬证 check 只能来自机械跑门/测试，EVI-02 生产者不得
      自证先例）：llm 标记卡的证据若是 check/proof → 机械降档 trace 草案（注记自报类型
      与「不认」理由）。非 LLM 卡（剧本卡）证据面照放——剧本的 check 证来自剧本夹具非自报。
    - 已否复用检测：候选文本命中已退回卡提案文本（去空白同文）→ 提案文本尾注
      ⚠已否复用（人判照判，标记只如实提示）。
    - llm 标记不进账（会话账 schema 零改动——payload 只走 proposal/contract/quarantine）。
    """
    out = dict(card)
    evd = out.get("evidence")
    if not isinstance(evd, dict) or not evd:
        out["evidence"] = {"kind": "trace", "verdict": "unknown",
                           "note": "证据草案缺失——形检不合格（收卡须带证据草案）"}
    elif out.get("llm") and str(evd.get("kind", "")) in ("check", "proof"):
        out["evidence"] = {"kind": "trace", "verdict": "unknown",
                           "note": f"自报 {evd.get('kind')} 不认（硬证只能来自机械跑门/测试）"
                                 f"——{evd.get('note', '')}"}
    text = str(out.get("proposal", "")).strip()
    hit = next((r for r in rejected if text and str(r.get("proposal", "")).strip() == text), None)
    if hit is not None:
        out["proposal"] = f"{out['proposal']}｜⚠已否复用：与已退回卡#{hit['card']} 同案"
    out.pop("llm", None)
    return out


class ProposerSeat:
    """提案席（MVP-2 接线）：包一层缺席回退——LLM 缺席时回退剧本演员顶位，并如实记
    一行「提案员缺席原因」进流（hypothesis.progress；probe 不瘫精神）。缺席粘滞：
    首败即换席，本会话不再回 LLM。"""

    def __init__(self, primary, fallback_factory, note_sink):
        self.primary = primary
        self.active = primary
        self._fallback_factory = fallback_factory      # 延迟构造（换席时点才定 start 面）
        self._note_sink = note_sink                    # callable(str) → 落 hypothesis.progress
        self.absent_reason = ""

    def propose(self) -> dict | None:
        try:
            return self.active.propose()
        except _cp.ProposerAbsent as e:
            if self.active is self.primary:
                self.absent_reason = e.reason
                self._note_sink(f"提案员缺席（原因：{e.reason}）——回退剧本演员顶位"
                                "（缺席如实记，流不瘫）")
                self.active = self._fallback_factory()
            return self.active.propose()

    def done_note(self, decided_count: int) -> str | None:
        return self.active.done_note(decided_count)


# ─────────────────────────────────────────────────────────────────────────
# 查询面：关键词分类＋从账现算应答（MVP-1 不接 LLM）
# ─────────────────────────────────────────────────────────────────────────
def classify(text: str) -> str | None:
    t = text.strip().lower()
    if any(k in t for k in ("为什么退回", "退因", "为啥退", "为何退", "退回原因")):
        return "rejection"
    if any(k in t for k in ("投射", "历史", "会话账")):
        return "projection"
    if any(k in t for k in ("链况", "走到哪", "进展", "状态")):
        return "chain"
    if any(k in t for k in ("帮助", "怎么用", "能干啥", "help")):
        return "help"
    return None


def _stats(events: list[dict]) -> dict:
    st = {"intents": 0, "cards": 0, "accepted": 0, "rejected": 0, "quarantined": 0}
    for e in events:
        if e["type"] == "intent.received":
            st["intents"] += 1
        elif e["type"] == "candidate.received":
            st["cards"] += 1
        elif e["type"] == "verdict.decided":
            v = e["payload"]["verdict"]
            st[v] = st.get(v, 0) + 1
    st["pending"] = pending_card(events)
    return st


def _event_one_liner(e: dict) -> str:
    p = e["payload"]
    if "card" in p:
        return f"#{e['seq']} {e['type']} 卡#{p['card']}"
    if e["type"] == "intent.received":
        return f"#{e['seq']} {e['type']}「{p['text'][:10]}」"
    return f"#{e['seq']} {e['type']}"


def answer_query(kind: str, events: list[dict]) -> str:
    """确定性应答：只读会话账现算（判卷路径零 LLM）。"""
    st = _stats(events)
    src = next((str(e["payload"].get("source", "scripted")) for e in events
                if e["type"] == "session.opened"), "scripted")
    src_txt = ("LLM 提案员（MVP-2，ANC-10 出口：候选＋证据草案）" if src == "llm"
               else "剧本演员（MVP-1 占位，MVP-2 换 LLM 提案员）")
    if kind == "chain":
        cur = f"卡#{st['pending'][0]}" if st["pending"] else "无"
        return (f"链况：人话 {st['intents']} 条｜提案卡 {st['cards']} 张"
                f"（收 {st.get('accepted', 0)}／退 {st.get('rejected', 0)}／隔 {st.get('quarantined', 0)}）"
                f"｜当前待判：{cur}｜提案源＝{src_txt}")
    if kind == "projection":
        recent = "；".join(_event_one_liner(e) for e in events[-5:])
        return f"流＝会话账投影：账 {len(events)} 事件 → 本流（同账重放同流字节）。最近：{recent}"
    if kind == "rejection":
        for e in reversed(events):
            if e["type"] == "verdict.decided" and e["payload"]["verdict"] == "rejected":
                n = e["payload"]["card"]
                prop = card_of(events, n)["proposal"]
                return f"最近一次退回：卡#{n}「{prop}」——退因：{e['payload']['reason']}"
        return "本会话还没有退回的卡（待判卡按 n 即退）。"
    if kind == "help":
        return ("我能答四类：链况/走到哪、投射/历史、为什么退回/退因、帮助。"
                "待判卡后：y 收下、n 退回、q 隔离、? 详情（Esc/回车跳过）。"
                "命令式输入不设——一切皆消息。")
    return ("MVP-2 将接提案员，当前只答这几类：链况/走到哪、投射/历史、为什么退回/退因、帮助"
            "（待判卡按键 y/n/q/? 随时认）。")


def detail_answer(n: int, card: dict, evd: dict | None) -> str:
    parts = [f"卡#{n} 详情：{card['proposal']}"]
    if evd:
        parts.append(f"证据 {evd['kind']}·{VCN.get(evd['verdict'], '?')}（{_tier(evd)}）——{evd['note']}"
                     + ("｜⚠ 证据不合形：无 check 证" if _misfit(evd) else ""))
    else:
        parts.append("证据：未挂（无证）")
    parts.append("契约：" + "；".join(_cn_items(card.get("contract", []))))
    q = card.get("quarantine")
    parts.append(f"隔离条款：{q['condition']}（{q['hours']} 小时）" if q else "隔离条款：无（按 q 用缺省复核条款）")
    return "｜".join(parts)


# ─────────────────────────────────────────────────────────────────────────
# 渲染器：只读账重放出全流（同账必出同流字节；now=None 不注钟）
# ─────────────────────────────────────────────────────────────────────────
def render_card(card: dict, evd: dict | None, *, width: int, plain: bool, tty: bool) -> str:
    M = Marks(plain)
    n, prop, contract = card["card"], card["proposal"], card.get("contract", [])
    tier = _tier(evd)
    if not tty:                                   # 非 TTY＝纯文本降档（测试面）
        L = [f"卡#{n} {M.pend} {prop}"]
        if evd:
            L.append(f"  {M.evi} {evd['kind']}·{VCN.get(evd['verdict'], '?')}（{tier}）——{evd['note']}"
                     + ("  ⚠证据不合形" if _misfit(evd) else ""))
        else:
            L.append(f"  {M.evi} 未挂证（无证）")
        L.append(f"  {M.list} 契约：" + "；".join(_cn_items(contract)))
        L.append(f"  {KEY_HINT_FLAT}")
        return "\n".join(L)
    if width >= 100:                              # 全卡四层
        inner = width - 4
        title = f"卡#{n} · {M.pend}"
        top = "┌─ " + title + " " + "─" * max(1, width - 5 - dwidth(title)) + "┐"

        def row(s: str) -> str:
            return "│ " + pad_right(fit(s, inner), inner) + " │"

        if evd:
            ev = (f"{M.evi} {evd['kind']}·{VCN.get(evd['verdict'], '?')} ｜ 档位：{tier}"
                  + ("  ⚠ 证据不合形（无 check 证）" if _misfit(evd) else "")
                  + f"——{evd['note']}")
        else:
            ev = f"{M.evi} 未挂证（无证）"
        keys = KEY_HINT_TTY
        bot = "└ " + keys + " " + "─" * max(1, width - 4 - dwidth(keys)) + "┘"
        return "\n".join([top, row(f"{M.talk} {prop}"), row(ev),
                          row(f"{M.list} 契约：" + "；".join(_cn_items(contract))), bot])
    if width >= 70:                               # 紧凑三行
        L = [f"卡#{n} {M.pend} ▸ {fit(prop, width - 16)}"]
        if evd:
            L.append(f"  {M.evi} {evd['kind']}·{VCN.get(evd['verdict'], '?')}｜{tier}"
                     + ("｜⚠不合形" if _misfit(evd) else "")
                     + f" ｜ {M.list} 契约 {len(contract)} 条")
        else:
            L.append(f"  {M.evi} 未挂证（无证）｜ {M.list} 契约 {len(contract)} 条")
        L.append(f"  {KEY_HINT_TTY}")
        return "\n".join(L)
    return f"卡#{n} {M.pend}[{tier}] y收 n退 q隔"   # 窄屏单行：三要素不丢


def render_decision(vd: dict, ex: dict | None, *, plain: bool, now: float | None) -> str:
    M = Marks(plain)
    n = vd["card"]
    lines: list[str] = []
    if vd["verdict"] == "accepted":
        lines.append(f"{M.ok} 卡#{n} 已收下 —— {vd['reason']}")
    elif vd["verdict"] == "rejected":
        lines.append(f"{M.back} 卡#{n} 已退回 —— 退因：{vd['reason']}")
    else:
        tail = ""
        if ex and ex.get("deadline"):
            tail = f" ｜ 期限 {ex['deadline']}"
            if now is not None:
                tail += f"（剩 {fmt_remain(_ts(ex['deadline']) - now)}）"
        lines.append(f"{M.wall} 卡#{n} 已隔离 —— 复核条件：{vd['reason']}{tail}")
    if ex:
        lines.append(f"链 ▸ 执行：{ex.get('action', '')}")
    return "\n".join(lines)


def render_blocks(events: list[dict], *, width: int, plain: bool = False,
                  tty: bool = True, now: float | None = None) -> list[str]:
    """纯投影：事件块列表。evidence.attached 并入卡面；verdict+executed 并成执行卡。"""
    blocks: list[str] = []
    executed_by_card = {e["payload"]["card"]: e["payload"] for e in events if e["type"] == "executed"}
    for e in events:
        t, p = e["type"], e["payload"]
        if t == "session.opened":
            blocks.append(f"— 会话开启 ui-session@1 · sid {p['sid']} · 提案源 {p['source']} —")
        elif t == "session.closed":
            blocks.append("— 会话关闭（流＝账投影，断线重开即重放本账） —")
        elif t == "intent.received":
            blocks.append(f"你 ▸ {p['text']}")
        elif t == "hypothesis.progress":
            blocks.append(f"链 ▸ {p['note']}")
        elif t == "candidate.received":
            evd = next((x["payload"] for x in events
                        if x["type"] == "evidence.attached" and x["payload"].get("card") == p["card"]), None)
            blocks.append(render_card(p, evd, width=width, plain=plain, tty=tty))
        elif t == "verdict.decided":
            blocks.append(render_decision(p, executed_by_card.get(p["card"]),
                                          plain=plain, now=now))
        elif t == "query.answered":
            blocks.append(f"答 ▸ {p['answer']}")
        # evidence.attached / executed 已并入卡面与执行卡；retracted 词表预留 MVP-1 不发
    return blocks


def render_stream(events: list[dict], *, width: int, plain: bool = False,
                  tty: bool = True, now: float | None = None) -> str:
    """全流文本（重放面缺省 now=None——不注钟，同账必出同流字节）。"""
    return "\n\n".join(render_blocks(events, width=width, plain=plain, tty=tty, now=now)) + "\n"


# ─────────────────────────────────────────────────────────────────────────
# 引擎：拍板落账／上卡／派单（drive＝管道面单行派单，供交互循环与自测共用）
# ─────────────────────────────────────────────────────────────────────────
def parse_key(text: str) -> str | None:
    """单键解析：y/n/q/? 即键；空行/Esc＝skip；其余 None（当人话走）。"""
    t = text.strip()
    if t in ("", "\x1b"):
        return "skip"
    if t in ("y", "n", "q", "?"):
        return t
    return None


def _apply_key(sess: Session, pend, key: str) -> None:
    n, card, evd = pend
    at = _iso(sess.clock())
    if key == "y":
        reason = ("带 check 证收下" if evd and evd.get("kind") == "check" and evd.get("verdict") == "pass"
                  else "人判收下（注意：证据非 check·过）")
        sess.append("verdict.decided", {"card": n, "verdict": "accepted", "by": "y",
                                        "reason": reason, "at": at})
        sess.append("executed", {"card": n, "action": "补进执行工单（契约随行）"})
    elif key == "n":
        reason = f"证据不合形——{evd.get('note', '')}" if _misfit(evd) else "人判退回"
        sess.append("verdict.decided", {"card": n, "verdict": "rejected", "by": "n",
                                        "reason": reason, "at": at})
        sess.append("executed", {"card": n, "action": "退回提案员（退因随卡）"})
    else:
        q = card.get("quarantine") or {"condition": "人工复核后再议", "hours": 72}
        deadline = _iso(sess.clock() + int(q["hours"]) * 3600)
        sess.append("verdict.decided", {"card": n, "verdict": "quarantined", "by": "q",
                                        "reason": q["condition"], "at": at})
        sess.append("executed", {"card": n, "action": "入隔离区（到期提醒读系统钟，纯显示）",
                                 "deadline": deadline, "condition": q["condition"]})


def _maybe_present(sess: Session, prop) -> bool:
    if pending_card(sess.events) is not None:
        return False
    card = prop.propose()
    if card is None:
        return False
    card = vet_candidate(card, rejected_cards(sess.events))   # 收表执法（机械零 LLM）
    n = count_candidates(sess.events) + 1
    payload = {"card": n, "proposal": card["proposal"], "contract": list(card.get("contract", []))}
    if card.get("quarantine"):
        payload["quarantine"] = dict(card["quarantine"])
    sess.append("candidate.received", payload)
    sess.append("evidence.attached", {"card": n, **dict(card["evidence"])})
    return True


def _maybe_epilogue(sess: Session, prop: ScriptedProposer) -> bool:
    note = prop.done_note(count_candidates(sess.events))
    if not note:
        return False
    if any(e["type"] == "hypothesis.progress" and e["payload"]["note"] == note for e in sess.events):
        return False
    sess.append("hypothesis.progress", {"note": note})
    return True


def drive(sess: Session, prop: ScriptedProposer, line: str) -> None:
    """管道面单行派单：单键拍板／查询答问／人话入流——一切落账，流随账长。"""
    pend = pending_card(sess.events)
    key = parse_key(line)
    if pend is not None and key in ("y", "n", "q"):
        _apply_key(sess, pend, key)
        _maybe_epilogue(sess, prop)
        return
    if pend is not None and key == "?":
        n, card, evd = pend
        sess.append("query.answered", {"question": "?", "kind": "detail", "card": n,
                                       "answer": detail_answer(n, card, evd)})
        return
    if key == "skip":
        return
    text = line.strip()
    sess.append("intent.received", {"text": text})
    kind = classify(text) or "unknown"
    sess.append("query.answered", {"question": text, "kind": kind,
                                   "answer": answer_query(kind, sess.events)})


# ─────────────────────────────────────────────────────────────────────────
# 交互循环：TTY 单键（termios cbreak，纯标准库）／管道行流
# ─────────────────────────────────────────────────────────────────────────
class KeyReader:
    """TTY＝首键路由（cbreak 读一键；y/n/q/? 即拍板，其余进 cooked 读整行）；管道＝逐行。"""

    def __init__(self, interactive: bool):
        self.interactive = interactive

    def read(self) -> tuple[str, str]:
        if not self.interactive:
            ln = sys.stdin.readline()
            return ("key", "eof") if ln == "" else ("line", ln.rstrip("\n"))
        import termios
        import tty as _tty
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            _tty.setcbreak(fd)
            ch = sys.stdin.read(1)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        if ch in ("", "\x04"):
            return ("key", "eof")
        if ch in ("\r", "\n"):
            return ("key", "enter")
        if ch == "\x1b":
            return ("key", "esc")
        if ch in ("y", "n", "q", "?"):
            return ("key", ch)
        rest = sys.stdin.readline()               # 回 cooked 读完整行
        if rest == "":
            return ("key", "eof")
        return ("line", ch + rest.rstrip("\n"))


def _emit(text: str) -> None:
    print(text, flush=True)


def run_loop(ledger: Path, *, width: int | None = None, plain: bool = False,
             tty: bool | None = None, proposer: str = "scripted",
             proposer_cls=ScriptedProposer) -> int:
    if proposer not in ("scripted", "llm"):
        raise SessionError(f"提案源不在闭集 {['scripted', 'llm']}：{proposer!r}")
    is_tty = (sys.stdin.isatty() and sys.stdout.isatty()) if tty is None else tty
    if not plain and not utf8_face(sys.stdout.encoding):
        plain = True                               # 环境无 UTF-8 自动退纯文本
    if width is None:
        width = shutil.get_terminal_size(fallback=(100, 24)).columns if is_tty else 80
    sess = Session(ledger)
    if not sess.events:
        sid = format(int(sess.clock()), "x")
        sess.append("session.opened", {"sid": sid, "source": proposer})
        sess.append("hypothesis.progress", {
            "note": ("意图链就绪（ui-session@1）。提案源＝LLM 提案员（MVP-2，ANC-10 出口："
                      "候选对象＋证据草案）；流＝本会话账的投影。"
                     if proposer == "llm" else
                     "意图链就绪（ui-session@1）。提案源＝剧本演员（MVP-1 占位）；流＝本会话账的投影。")})
    if proposer == "llm":
        primary = _cp.LlmProposer(sess.events)     # 会话事件活引用：propose 时现读意图/已否/约束

        def _absent_note(text: str) -> None:
            sess.append("hypothesis.progress", {"note": text})

        prop = ProposerSeat(primary,
                            lambda: ScriptedProposer(start=count_candidates(sess.events)),
                            _absent_note)
    else:
        prop = proposer_cls(start=count_candidates(sess.events))
    cursor = 0

    def pump(now: float | None) -> None:
        nonlocal cursor
        blocks = render_blocks(sess.events[cursor:], width=width, plain=plain, tty=is_tty, now=now)
        cursor = len(sess.events)
        for b in blocks:
            _emit(b)
            if is_tty:
                _emit("")                          # TTY 空行分隔，管道面紧凑

    pump(now=None)                                 # 重放面：不注钟，字节确定
    reader = KeyReader(is_tty)
    try:
        while True:
            if _maybe_present(sess, prop):
                pump(now=sess.clock())
            kind, val = reader.read()
            if kind == "key" and val == "eof":
                break
            if kind == "key" and val in ("esc", "enter"):
                continue                           # 跳过：不动账
            if kind == "key":
                pend = pending_card(sess.events)
                if pend is None:
                    print("（现在没有待判卡——直接打字提问或聊天）", file=sys.stderr, flush=True)
                    continue
                if val == "?":
                    n, card, evd = pend
                    sess.append("query.answered", {"question": "?", "kind": "detail", "card": n,
                                                   "answer": detail_answer(n, card, evd)})
                else:
                    _apply_key(sess, pend, val)
                    _maybe_epilogue(sess, prop)
                pump(now=sess.clock())
            else:
                drive(sess, prop, val)
                pump(now=sess.clock())
    except KeyboardInterrupt:
        _emit("")
    finally:
        if sess.events and sess.events[-1]["type"] != "session.closed":
            sess.append("session.closed", {})
            pump(now=None)
    return 0


# ─────────────────────────────────────────────────────────────────────────
# 自测：三档宽度渲染／三键解析／非 TTY 降档／同账重放同流字节／隔离期限渲染／
#       提案员·LLM（缺席闭集／出口形／收表执法／录音哈希／缺席回退——全离线）
# ─────────────────────────────────────────────────────────────────────────
def _build_scenario(td: Path, clock_ts: float) -> Path:
    """确定性桩（钟固定）：全剧本走一遍（y／?／n／q＋四类查询＋未识别），返回会话账路径。"""
    led = td / "chat-session.ndjson"
    sess = Session(led, clock=lambda: clock_ts)
    sess.append("session.opened", {"sid": format(int(clock_ts), "x"), "source": "scripted"})
    sess.append("hypothesis.progress", {"note": "意图链就绪（ui-session@1）。提案源＝剧本演员（MVP-1 占位）；流＝本会话账的投影。"})
    prop = ScriptedProposer()
    for line in ("链况", "y", "?", "n", "为什么退回", "q", "投射", "帮助", "你好", "链况"):
        _maybe_present(sess, prop)
        drive(sess, prop, line)
    sess.append("session.closed", {})
    return led


def selftest() -> int:
    import tempfile

    results: list[tuple[str, bool, str]] = []

    def rec(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, bool(ok), str(detail)))

    CLOCK = 1790000000.0                          # 确定性桩：钟固定
    card = {"card": 1, "proposal": "给 py/scaffold.py 加 --out 参数（草稿落点可指定）",
            "contract": ["scaffold --selftest 绿", "缺省输出形不变"]}
    evd = {"kind": "check", "verdict": "pass", "note": "scaffold 自测夹具全绿"}

    # 1) 词表闭集：正例全在册／负例坏型必拒（fail-closed）
    with tempfile.TemporaryDirectory() as td:
        s = Session(Path(td) / "a.ndjson", clock=lambda: CLOCK)
        s.append("intent.received", {"text": "hi"})
        rec("词表闭集·落账事件全在冻结词表内",
            all(e["type"] in EVENT_TYPES for e in s.events))
        try:
            s.append("bogus.type", {})
            rec("词表闭集·坏型必拒", False, "未拒")
        except SessionError:
            rec("词表闭集·坏型必拒", True)
        bad = Path(td) / "bad.ndjson"
        bad.write_text('{"schema": "ui-session@1", "seq": 0, "type": "no-such", "payload": {}}\n',
                       encoding="utf-8")
        try:
            Session(bad)
            rec("词表闭集·坏账行重放必拒", False, "未拒")
        except SessionError:
            rec("词表闭集·坏账行重放必拒", True)

    # 2) 三档·宽≥100 全卡四层（盒＋💬/🧾/📋＋三键）
    b = render_card(card, evd, width=100, plain=False, tty=True)
    rec("三档·≥100 全卡四层（盒＋三层内容＋三键）",
        b.count("\n") == 4 and "┌" in b and "💬" in b and "🧾" in b and "📋" in b
        and "[y]收下" in b and "[q]隔离" in b and "[?]详情" in b)

    # 3) 三档·70–99 紧凑三行
    b = render_card(card, evd, width=80, plain=False, tty=True)
    rec("三档·70–99 紧凑三行（无盒、含证据档与三键）",
        b.count("\n") == 2 and "┌" not in b and b.startswith("卡#1")
        and "硬证" in b and "[y]收下" in b)

    # 4) 三档·<70 单行保三要素（状态＋证据档＋三键提示）
    b = render_card(card, evd, width=40, plain=False, tty=True)
    rec("三档·<70 单行三要素（⏳＋档位＋y收 n退 q隔）",
        "\n" not in b and "⏳" in b and "[硬证]" in b
        and "y收" in b and "n退" in b and "q隔" in b)
    b2 = render_card(card, {"kind": "trace", "verdict": "unknown", "note": "x"}, width=40,
                     plain=False, tty=True)
    rec("三档·<70 软证档随证据现算", "[软证]" in b2 and "[硬证]" not in b2)

    # 5) 非 TTY 降档＝纯文本（无盒线、四行、三键行在）
    b = render_card(card, evd, width=100, plain=False, tty=False)
    rec("非 TTY 降档＝纯文本（无盒线、三键行在）",
        all(c not in b for c in "┌│└┐┘") and b.count("\n") == 3 and "[y]收下" in b)

    # 6) --plain 退化（[待判]/[收]/[退]/[隔]、零 emoji）
    b = render_card(card, evd, width=100, plain=True, tty=True)
    vd_y = {"card": 1, "verdict": "accepted", "reason": "带 check 证收下"}
    ex_y = {"card": 1, "action": "补进执行工单"}
    b2 = render_decision(vd_y, ex_y, plain=True, now=None)
    vd_q = {"card": 3, "verdict": "quarantined", "reason": "需复核"}
    ex_q = {"card": 3, "action": "入隔离区", "deadline": "2026-10-27T00:00:00"}
    b3 = render_decision(vd_q, ex_q, plain=True, now=None)
    b4 = render_decision({"card": 2, "verdict": "rejected", "reason": "证据不合形"},
                         {"card": 2, "action": "退回提案员"}, plain=True, now=None)
    rec("--plain 退化（[待判]/[收]/[退]/[隔]、零 emoji）",
        "[待判]" in b and "⏳" not in b and "[收]" in b2 and "[退]" in b4 and "[隔]" in b3
        and not any(m in b + b2 + b3 + b4 for m in ("⏳", "✅", "🧱", "💬", "🧾", "📋")))
    rec("环境无 UTF-8 自动退纯文本", utf8_face("latin-1") is False and utf8_face("UTF-8") is True)

    # 7) 三键解析
    rec("三键解析（y/n/q/? 即键；空/Esc 跳过；多字不是键）",
        parse_key("y") == "y" and parse_key("n") == "n" and parse_key("q") == "q"
        and parse_key("?") == "?" and parse_key("") == "skip" and parse_key("\x1b") == "skip"
        and parse_key("链况") is None and parse_key(" y ") == "y")

    # 8) 隔离期限渲染（条件＋期限定文；now 注钟出「剩」；不注钟字节确定）
    dl = _iso(CLOCK + 72 * 3600)
    vd = {"card": 3, "verdict": "quarantined", "reason": "需人盯跑一轮＋泄流面复核后才可放行"}
    ex = {"card": 3, "action": "入隔离区", "deadline": dl}
    b = render_decision(vd, ex, plain=False, now=None)
    rec("隔离期限渲染（条件＋期限 ISO 定文）",
        "复核条件" in b and "需人盯跑一轮" in b and f"期限 {dl}" in b and "剩" not in b)
    b_now = render_decision(vd, ex, plain=False, now=CLOCK + 3600)
    rec("隔离倒计时（now 注钟出「剩 71:00:00」，纯显示不进账）", "剩 71:00:00" in b_now)

    # 9) 查询分类与应答（从账现算）
    rec("查询分类四类＋未识别",
        classify("链况") == "chain" and classify("现在走到哪了") == "chain"
        and classify("投射") == "projection" and classify("为什么退回") == "rejection"
        and classify("帮助") == "help" and classify("你好") is None)

    # 10/11) 全剧本走账＋同账重放同流字节（确定性桩）
    with tempfile.TemporaryDirectory() as td:
        led = _build_scenario(Path(td), CLOCK)
        evs = Session(led).events
        r1 = render_stream(evs, width=100, plain=True, tty=False)
        r2 = render_stream(Session(led).events, width=100, plain=True, tty=False)
        led2 = _build_scenario(Path(td) / "again", CLOCK)
        rec("同账重放同流字节（两渲同字节＋断线重开重放同字节）",
            r1 == r2 and r1 == render_stream(Session(led).events, width=100, plain=True, tty=False))
        rec("确定性桩·同剧本同钟两跑账文件逐字节同",
            led.read_bytes() == led2.read_bytes())
        vds = [e["payload"] for e in evs if e["type"] == "verdict.decided"]
        exs = {e["payload"]["card"]: e["payload"] for e in evs if e["type"] == "executed"}
        rec("三键全流程走账（y/n/q 各落 verdict＋executed）",
            [v["verdict"] for v in vds] == ["accepted", "rejected", "quarantined"]
            and set(exs) == {1, 2, 3})
        rec("证据不合形退因如账（卡#2 退回带不合形说明）",
            vds[1]["card"] == 2 and "证据不合形" in vds[1]["reason"])
        rec("隔离期限定文如账（拍板时刻＋72h）",
            exs[3].get("deadline") == _iso(CLOCK + 72 * 3600))
        qas = [e["payload"] for e in evs if e["type"] == "query.answered"]
        chains = [q for q in qas if q["kind"] == "chain"]
        rec("答问卡从账现算（四类＋未识别＋详情；链况随账长现算）",
            len(chains) == 2 and "提案卡 1 张" in chains[0]["answer"]
            and "提案卡 3 张" in chains[-1]["answer"] and "隔 1" in chains[-1]["answer"]
            and any(q["kind"] == "detail" for q in qas)
            and any(q["kind"] == "rejection" and "卡#2" in q["answer"] for q in qas)
            and any(q["kind"] == "unknown" and q["answer"].startswith("MVP-2 将接提案员") for q in qas))

    # 12–18) 提案员·LLM（MVP-2 换装）——全离线（SIH_EYE_OFFLINE=1：缺席闭集兜底，不烧真钱）
    import os as _os
    _offline_prev = _os.environ.get("SIH_EYE_OFFLINE")
    _os.environ["SIH_EYE_OFFLINE"] = "1"
    try:
        INTENT = [{"schema": SCHEMA, "seq": 0, "type": "intent.received",
                   "payload": {"text": "想给聊天口加会话导出功能"}}]

        def _fx_transport(url, headers, payload, timeout):
            """剧本演员 transport（代跑通路）：两条成形候选（trace 一条＋自报 check 一条）。"""
            raw = ('{"candidates": ['
                   '{"proposal": "给聊天口加 --export：会话账重放渲成 Markdown 导出", '
                   '"target": "py/chat_entry.py", "evidence_kind": "trace", '
                   '"evidence_note": "导出走重放面，同账同字节"}, '
                   '{"proposal": "夜间自动跑全门、有红发值班群", "target": "py/gates.py", '
                   '"evidence_kind": "check", "evidence_note": "自报 gates 冒烟绿"}]}')
            return {"choices": [{"message": {"content": raw}}],
                    "usage": {"total_tokens": 64}}

        with tempfile.TemporaryDirectory() as td:
            rec_dir = Path(td) / "rec"

            # 12) 缺席路径：无端点必缺席不炸（离线开关下三级解析皆空）＋缺席理由闭集
            p = _cp.LlmProposer(INTENT, recordings_dir=rec_dir)
            try:
                p.propose()
                rec("提案员·无端点必缺席不炸（端点未配置）", False, "未抛缺席")
            except _cp.ProposerAbsent as e:
                rec("提案员·无端点必缺席不炸（端点未配置）", e.reason == "端点未配置")
            try:
                _cp.ProposerAbsent("瞎编的理由")
                rec("提案员·缺席理由闭集（越集必拒）", False, "未拒")
            except _cp.ProposerError:
                rec("提案员·缺席理由闭集（越集必拒）", True)

            # 13) 出口形（ANC-10）：候选对象（一句话＋落点）＋证据草案（草案＝软证；自报 check 不认）
            p = _cp.LlmProposer(INTENT, transport=_fx_transport, recordings_dir=rec_dir)
            c1 = p.propose()
            c2 = p.propose()
            ok13 = (c1 is not None and c2 is not None and c1.get("llm") is True
                    and "（落点：py/chat_entry.py）" in c1["proposal"]
                    and c1["evidence"]["kind"] == "trace"
                    and c1["evidence"]["note"].startswith("草案：")
                    and c2["evidence"]["kind"] == "trace"
                    and "自报 check 不认" in c2["evidence"]["note"])
            rec("提案员·出口形（候选＋落点＋证据草案；自报 check 降档 trace）", ok13)
            rec("提案员·派完即 done（第三张 None＋交卷尾注）",
                p.propose() is None and p.done_note(2) is not None
                and "ANC-10 出口" in p.done_note(2) and p.done_note(1) is None)

            # 14) 解析失败/越形＝该次缺席如实记（不重试到好看）
            for name, raw in (("非 JSON", "这不是 JSON"),
                              ("缺必填", '{"candidates": [{"proposal": "缺草案的候选", "target": "py/x.py"}]}'),
                              ("类型越闭集", '{"candidates": [{"proposal": "x", "target": "y", '
                                            '"evidence_kind": "vibe", "evidence_note": "z"}]}')):
                try:
                    _cp.LlmProposer._parse(raw)
                    rec(f"提案员·越形必缺席（{name}）", False, "未拒")
                except _cp.ProposerAbsent as e:
                    rec(f"提案员·越形必缺席（{name}）", e.reason == "响应不合形")

            # 15) 录音哈希自洽（全文＋哈希落档；篡改必红）
            files = sorted(rec_dir.glob("*.json"))
            ok15 = len(files) == 1
            if ok15:
                rh = "rh:" + files[0].stem
                ok15 = (_cp.verify_recording(rh, rec_dir) == []
                        and json.loads(files[0].read_text(encoding="utf-8")).get("fixture") is True
                        and json.loads(files[0].read_text(encoding="utf-8")).get("raw"))
                doc = json.loads(files[0].read_text(encoding="utf-8"))
                doc["raw"] = doc["raw"] + "（被篡改）"
                files[0].write_text(json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                                    encoding="utf-8")
                ok15 = ok15 and _cp.verify_recording(rh, rec_dir) != []
            rec("提案员·录音哈希自洽（在场＋指纹重算＋篡改必红）", ok15)

            # 16) 收表执法·证据草案形检（带草案过／缺草案标 ⚠／自报 check 不认／剧本卡照放）
            llm_ok = {"proposal": "P", "contract": [], "llm": True,
                      "evidence": {"kind": "trace", "verdict": "unknown", "note": "草案：x"}}
            llm_no = {"proposal": "P", "contract": [], "llm": True}
            llm_chk = {"proposal": "P", "contract": [], "llm": True,
                       "evidence": {"kind": "check", "verdict": "pass", "note": "自报硬"}}
            scripted_chk = dict(SCRIPT_CARDS[0])
            v1, v2, v3, v4 = (vet_candidate(llm_ok, []), vet_candidate(llm_no, []),
                              vet_candidate(llm_chk, []), vet_candidate(scripted_chk, []))
            b_flat = render_card({"card": 9, "proposal": v2["proposal"], "contract": []},
                                 v2["evidence"], width=100, plain=True, tty=False)
            rec("收表执法·带证据草案过（trace 照放、llm 标记不进卡面）",
                v1["evidence"]["kind"] == "trace" and "llm" not in v1
                and v1["proposal"] == "P")
            rec("收表执法·缺证据草案补挂形检证（渲染现算 ⚠证据不合形）",
                v2["evidence"]["kind"] == "trace" and "草案缺失" in v2["evidence"]["note"]
                and "⚠证据不合形" in b_flat)
            rec("收表执法·自报 check 不认（机械降档 trace，渲染现算软证非硬证）",
                v3["evidence"]["kind"] == "trace" and "不认" in v3["evidence"]["note"])
            rec("收表执法·剧本卡照放（MVP-1 兼容：check 证仍在＝硬证、无 ⚠）",
                v4["evidence"]["kind"] == "check" and v4["proposal"] == SCRIPT_CARDS[0]["proposal"]
                and "硬证" in render_card({"card": 1, "proposal": v4["proposal"],
                                           "contract": []}, v4["evidence"],
                                          width=40, plain=False, tty=True))

            # 17) 收表执法·已否复用检测（命中 rejected 签名标 ⚠；不同文不标；去空白同文算命中）
            rej = [{"card": 2, "proposal": " 把词册切词搬进 rust 内核（复用判卷机分词） "}]
            hit = vet_candidate({"proposal": "把词册切词搬进 rust 内核（复用判卷机分词）",
                                 "contract": [], "llm": True,
                                 "evidence": {"kind": "trace", "verdict": "unknown", "note": "草案：x"}},
                                rej)
            miss = vet_candidate({"proposal": "完全不同的新提案", "contract": [],
                                  "evidence": {"kind": "trace", "verdict": "unknown", "note": "草案：x"}},
                                 rej)
            rec("收表执法·已否复用检测（命中标 ⚠卡#n 同案／不命中不标）",
                "⚠已否复用：与已退回卡#2 同案" in hit["proposal"]
                and "⚠已否复用" not in miss["proposal"])

            # 18) 接线·缺席回退（LLM 缺席→剧本演员顶位＋缺席原因一行进流；粘滞不重记）
            led = Path(td) / "seat-session.ndjson"
            sess = Session(led, clock=lambda: CLOCK)
            sess.append("session.opened", {"sid": "seat", "source": "llm"})
            sess.append("hypothesis.progress", {
                "note": "意图链就绪（ui-session@1）。提案源＝LLM 提案员（MVP-2，ANC-10 出口："
                        "候选对象＋证据草案）；流＝本会话账的投影。"})
            sess.append("intent.received", {"text": "想给聊天口加导出"})

            def _absent_count() -> int:
                return sum(1 for e in sess.events if e["type"] == "hypothesis.progress"
                           and "提案员缺席" in e["payload"].get("note", "")
                           and "端点未配置" in e["payload"]["note"])

            seat = ProposerSeat(_cp.LlmProposer(sess.events, recordings_dir=rec_dir),
                                lambda: ScriptedProposer(start=count_candidates(sess.events)),
                                lambda t: sess.append("hypothesis.progress", {"note": t}))
            presented = _maybe_present(sess, seat)     # LLM 缺席→回退剧本演员，卡#1 上卡
            n_absent_1 = _absent_count()
            drive(sess, seat, "y")                     # 收卡#1
            _maybe_present(sess, seat)                 # 剧本卡#2 上卡
            drive(sess, seat, "n")                     # 退卡#2（证据不合形）——已否签名面就位
            _maybe_present(sess, seat)                 # 剧本卡#3 上卡（顶位演员照跑）
            drive(sess, seat, "q")                     # 隔卡#3

            class _Stub:
                """打桩提案员：吐一张命中已否签名的 LLM 卡（无证据草案）走真实收表路径。"""

                def propose(self):
                    return {"proposal": "把词册切词搬进 rust 内核（复用判卷机分词）",
                            "contract": [], "llm": True}

                def done_note(self, n):
                    return None

            _maybe_present(sess, _Stub())              # 桩卡#4：命中已否签名＋缺证据草案
            cards = {e["payload"]["card"]: e["payload"] for e in sess.events
                     if e["type"] == "candidate.received"}
            evds = {e["payload"]["card"]: e["payload"] for e in sess.events
                    if e["type"] == "evidence.attached"}
            ok18 = (presented and seat.absent_reason == "端点未配置"
                    and n_absent_1 == 1 and _absent_count() == 1   # 粘滞：缺席只记一次
                    and cards[1]["proposal"] == SCRIPT_CARDS[0]["proposal"]
                    and "⚠已否复用：与已退回卡#2 同案" in cards[4]["proposal"]
                    and "草案缺失" in evds[4]["note"])
            rec("接线·缺席回退＋收表执法走真实路径（缺席一行进流／顶位出卡／复用标记进卡）",
                ok18)

            # 19) llm 模式链况应答如实报提案源（从账现算）
            rec("接线·链况应答随提案源现算（source=llm 如实报）",
                "LLM 提案员" in answer_query("chain", sess.events))
    finally:
        if _offline_prev is None:
            _os.environ.pop("SIH_EYE_OFFLINE", None)
        else:
            _os.environ["SIH_EYE_OFFLINE"] = _offline_prev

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


# ─────────────────────────────────────────────────────────────────────────
# 入口
# ─────────────────────────────────────────────────────────────────────────
def _usage() -> int:
    print("用法：chat_entry.py [--ledger <会话账>] [--width <列宽>] [--plain] "
          "[--proposer llm|scripted] | --selftest", file=sys.stderr)
    print(json.dumps({"tool": TOOL, "status": "usage", "detail": "chat_entry.py",
                      "forms_pending": []}, ensure_ascii=False))
    return 2


def main(argv: list[str]) -> int:
    if argv[:1] == ["--selftest"]:
        return selftest()
    ledger, width, plain, proposer = Path("chat-session.ndjson"), None, False, "scripted"
    i = 0
    try:
        while i < len(argv):
            a = argv[i]
            if a == "--plain":
                plain = True
            elif a == "--ledger":
                i += 1
                ledger = Path(argv[i])
            elif a == "--width":
                i += 1
                width = int(argv[i])
            elif a == "--proposer":
                i += 1
                proposer = argv[i].strip().lower()
                if proposer not in ("llm", "scripted"):
                    return _usage()
            else:
                return _usage()
            i += 1
    except (IndexError, ValueError):
        return _usage()
    try:
        return run_loop(ledger, width=width, plain=plain, proposer=proposer)
    except SessionError as e:
        print(json.dumps({"tool": TOOL, "status": "reject", "detail": str(e),
                          "forms_pending": []}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

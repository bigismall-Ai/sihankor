#!/usr/bin/env python3
"""人机交互入口 3a（chat_entry）——锚点工作台：对话输意图→拆解判同归一成锚点（可改/删/加）→按选中锚点任务规划；流＝会话账投影。
用法：
    python3 py/chat_entry.py [--ledger <会话账>] [--width <列宽>] [--plain] [--decomposer scripted|llm|deep]
        # 锚点工作台交互流。会话事件落独立会话账（缺省 ./chat-session.ndjson，schema ui-session@2，
        # 兼容重放 ui-session@1 老账）；流＝该账的投影：渲染器只读账重放出全流，同账必出同流字节；
        # 断线重开＝重放。--decomposer 拆解源：scripted＝剧本演员（缺省保底）；llm/deep＝3b 落位
        # （本批未接线——缺席闭集兜底回退剧本演员并如实记一行缺席原因进流）。
    python3 py/chat_entry.py --selftest             # 拆解全链／编辑四操作／规划器／三档渲染／重放字节／缺席回退
退出码：0＝ok；1＝自测有红（或会话账红）；2＝用法错。stdout 末行恰单行 JSON。
非 TTY（管道）＝纯文本降档（测试面）：喂 stdin 行流出全流纯文本。

新流五步（3a 批面＝①②③；④自动抽上下文喂 LLM、⑤治理触发面闭集候 3b）：
  ① 对话输意图（idle 态一行一句；查询关键词仍答查询不拆解）
  ② 拆解＋判同＋归一成锚点——人可改/删/加（锚点编辑面）
  ③ 按选中锚点任务规划（确定性规划器：一锚一任务起步、τ 定序 code→config→test→doc、
     边带前/后置机械契约照 ANC-02 形）；确认后逐任务打 T 位（待 3b 执行）

设计定稿（3a 锚点工作台；MVP-1/2 资产纪律全保留：会话账、流＝账投影、渲染三档、缺席闭集）：
  1. 锚点＝id＋一句话＋落点（可选）＋来源标记＋τ 类型标签（code/config/doc/test 四值，MVP 粗粒度）。
     来源标记三值：新（无标）／命中历史 h#·已归一／⚠已否同案·默认剔除（后者不占列表位，如实记
     anchor.flagged_rejected 且只进流一行——治理静默：机械判定不产生打扰性消息）。
  2. 判同与去重（法源 INT-18..20）：判同＝canon 同文（NFKC＋大小写归一＋去空白去标点后同文）
     ——canon 同文⇒包线相等⇒双向收纳（INT-19 判同含双向收纳）；关键词部分重叠不判同（INT-20
     塌缩闸：单向收纳不得判同）。同案＝已否案关键词全在场（同案≠判同——只用于剔除标记，不并锚）。
     判同塔接入留钩子：CanonJudger 同接口换装（离线可测，3b 接塔）。
  3. 拆解源可插拔（DecomposerSeat 接口，照 RUL chat-entry-mvp1 换装纪律）：scripted 剧本演员
     产 6 候选（含一个与已否案 r1「改测试断言」同案、一个与历史 h12 canon 同文、一对批内同文）；
     llm/deep 席位本批未接线——DecomposerAbsent（闭集理由「席位未接线」）→ 提席回退剧本演员顶位
     并如实记一行缺席原因进流（缺席粘滞：首败换席本会话不回）。
  4. 锚点编辑面（TUI 交互核心，零命令）：锚点列表卡后内联提示
     （回车=全选｜编号连选如 1 3｜a改 d删 i加 e执行）——a2 改文本（次行读新句）、d4 删、
     i 加（次行读新锚点一句话，τ 按关键词猜）、编号连选标记 ✓、e 执行（用当前标记，无标记＝全选）、
     回车永远全选。计划卡后 y/回车确认、n 打回锚点编辑。子模式（改/加的次行）＝引擎内存不进账
     ——断线即弃，落账的只有已完成的操作。
  5. 确定性规划器（本批不接 LLM）：选中锚点→任务列表（一锚一任务）＋边（τ 定序 code→config→
     test→doc，同 τ 保持列序；边带前置/后置机械契约文本「后置：对应测试绿」等，照 ANC-02 边必带
     pre∧post）；计划卡进流（任务数·边数·逐边契约清单）；确认后逐任务打 T 位卡（待 3b 执行，
     不出执行结果——执行器候 3b）。

会话账词表（ui-session@2 闭集，本头注释冻结；UI 事件自成一套，不碰 py/tide_poc.py 的
21 型法账闭集——两账两词表零交集；改词表＝改本头注释并同批过自测）：
    —— 3a 新增十型（锚点工作台）——
    anchor.derived                       拆解入列（一轮一事件：幸存锚点批＋计数）
    anchor.merged                        批内判同合并（kept/dropped＋why）
    anchor.flagged_rejected              已否同案剔除（⚠默认不占列表位）
    anchor.edited / anchor.deleted / anchor.added    编辑面三改（a改/d删/i加）
    anchor.selected                      选中集（mark＝连选标记／handoff＝交规划）
    plan.built / plan.confirmed          规划立卡／确认（打回走 hypothesis.progress 一行）
    task.staged                          T 位卡（待 3b 执行）
    —— @1 承接型（新流照发）——
    session.opened / session.closed      会话开合
    intent.received                      人话入流
    hypothesis.progress                  链进展播报（含拆解席缺席行、计划打回行）
    query.answered                       答问卡
    —— @1 遗留型（新流不发，只为重放老账）——
    candidate.received / evidence.attached / verdict.decided / executed / retracted
    （MVP-1/2 每卡必拍板形态已废弃：老卡渲染路径保留＝ui-session@1 老账兼容重放面）

历史锚点与已否案＝本批种子面（h12 取自 MVP-2 真跑意图「想给聊天口加会话导出功能」；
r1＝改测试断言，改断言凑绿＝掩盖问题非修复）——3b 换持久面（会话账跨账现算）。

时钟纪律：账内时间＝拍板时刻算定的 ISO 定文；流＝纯投影不注钟，同账必出同流字节。
"""
from __future__ import annotations

import datetime as _dt
import json
import re
import shutil
import sys
import time
import unicodedata
from pathlib import Path

TOOL = "chat_entry"
SCHEMA = "ui-session@2"
SCHEMAS = ("ui-session@1", "ui-session@2")        # 读面兼容重放老账；写面一律 @2

# 词表闭集（与头注释冻结面同名绑定，改词表须贯通两处）
_EVENT_TYPES_3A = (
    "anchor.derived", "anchor.merged", "anchor.flagged_rejected",
    "anchor.edited", "anchor.deleted", "anchor.added", "anchor.selected",
    "plan.built", "plan.confirmed", "task.staged",
)
_EVENT_TYPES_BASE = (
    "session.opened", "session.closed", "intent.received", "hypothesis.progress",
    "query.answered",
)
_EVENT_TYPES_LEGACY = (                            # @1 遗留型：新流不发，重放老账用
    "candidate.received", "evidence.attached", "verdict.decided", "executed",
    "retracted",
)
EVENT_TYPES = frozenset(_EVENT_TYPES_3A + _EVENT_TYPES_BASE + _EVENT_TYPES_LEGACY)
LIST_SHAPING = frozenset({"anchor.derived", "anchor.edited", "anchor.deleted",
                          "anchor.added"})        # 塑列表型：此后锚点列表卡重渲

TAUS = ("code", "config", "doc", "test")          # τ 类型闭集（MVP 粗粒度四值）
TAU_ORDER = {"code": 0, "config": 1, "test": 2, "doc": 3}   # 规划定序：code→config→test→doc
ANCHOR_HINT = "（回车=全选｜编号连选如 1 3｜a改 d删 i加 e执行）"
PLAN_HINT = "（y/回车 确认｜n 打回锚点编辑）"
OPEN_NOTE = ("锚点工作台就绪（ui-session@2）：对话输意图 → 拆解判同归一成锚点（可改/删/加）"
             "→ 按选中锚点规划。治理静默：机械判定只进流一行或账。流＝本会话账的投影。")

# 边契约表（ANC-02：边必带前置∧后置；键＝(τ_from, τ_tau) 按定序可达对，缺对走缺省）
EDGE_CONTRACTS = {
    ("code", "code"): ("前置：上游改动已落", "后置：本项改动对应测试绿"),
    ("code", "config"): ("前置：代码面已定", "后置：配置与代码口径一致"),
    ("code", "test"): ("前置：被测改动已落", "后置：对应测试绿"),
    ("code", "doc"): ("前置：行为已定", "后置：文档与行为一致"),
    ("config", "config"): ("前置：上游配置已落", "后置：配置合并无冲突"),
    ("config", "test"): ("前置：配置已生效", "后置：配置对应测试绿"),
    ("config", "doc"): ("前置：配置已定", "后置：文档与配置一致"),
    ("test", "test"): ("前置：上游测试已绿", "后置：本测试绿"),
    ("test", "doc"): ("前置：测试口径已绿", "后置：文档与测试口径一致"),
    ("doc", "doc"): ("前置：上游文档已落", "后置：文档间引用一致"),
}
EDGE_DEFAULT = ("前置：上游任务完成", "后置：下游开工条件成立")

# 种子面：历史锚点与已否案（本批种子；3b 换持久面）
HISTORY_ANCHORS = [
    {"id": "h12", "text": "给聊天口加 --export：会话账重放渲成 Markdown 导出",
     "target": "py/chat_entry.py", "tau": "code"},
]
REJECTED_CASES = [
    {"id": "r1", "text": "改测试断言", "keywords": ["改", "断言"],
     "why": "用改断言凑绿＝掩盖问题非修复"},
]

CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"
VCN = {"pass": "过", "fail": "败", "unknown": "不明"}
KEY_HINT_TTY = "[y]收下 [n]退回 [q]隔离 [?]详情"      # @1 老卡渲染用（遗留面）
KEY_HINT_FLAT = "按键 [y]收下 [n]退回 [q]隔离 [?]详情（Esc/回车跳过）"
DECOMPOSER_ABSENT = ("席位未接线",)                    # 拆解席缺席闭集（3b 接 LLM 席时扩五值）
DECOMPOSER_NAMES = ("scripted", "llm", "deep")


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
        # 3a 新标记
        self.anchor = "[锚]" if plain else "⚓"
        self.plan = "[计]" if plain else "🗺"
        self.sel = "[选]" if plain else "✓"
        self.edit = "[改]" if plain else "✎"
        self.cut = "[删]" if plain else "✂"
        self.plus = "[加]" if plain else "＋"
        self.task = "[T位]" if plain else "⏸"
        # @1 老卡标记（遗留面）
        self.pend = "[待判]" if plain else "⏳"
        self.ok = "[收]" if plain else "✅"
        self.back = "[退]" if plain else "↩️"
        self.wall = "[隔]" if plain else "🧱"
        self.talk = "[提案]" if plain else "💬"
        self.evi = "[证据]" if plain else "🧾"
        self.list = "[契约]" if plain else "📋"


def utf8_face(encoding: str | None) -> bool:
    """环境能否印 emoji：无 UTF-8 即退纯文本。"""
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
    """证据档位（@1 老卡遗留面）：check·过＝硬证；check·败＝反证；trace/stat＝软证；未挂＝无证。"""
    if not evd:
        return "无证"
    kind, verdict = evd.get("kind"), evd.get("verdict")
    if kind == "check":
        return {"pass": "硬证", "fail": "反证"}.get(verdict, "弱证")
    if kind in ("trace", "stat"):
        return "软证"
    return "无证"


def _misfit(evd: dict | None) -> bool:
    return evd is not None and evd.get("kind") != "check"


# ─────────────────────────────────────────────────────────────────────────
# 会话账：append-only ndjson，重放即投影源（读面兼容 ui-session@1）
# ─────────────────────────────────────────────────────────────────────────
def _line(ev: dict) -> str:
    return json.dumps(ev, ensure_ascii=False, sort_keys=True)


class Session:
    """会话账（chat-session.ndjson）：一行一事件、只追加、写面 schema ui-session@2。
    读面兼容 @1 老账（词表并集校验）。重放校验 fail-closed：坏行／schema 越集／型越闭集／
    seq 断＝SessionError，不猜。"""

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
                if not isinstance(ev, dict) or ev.get("schema") not in SCHEMAS:
                    raise SessionError(f"会话账第 {i} 行 schema 不在 {list(SCHEMAS)}")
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


# @1 老账现算件（遗留面：老卡查询/渲染用）
def count_candidates(events: list[dict]) -> int:
    return sum(1 for e in events if e["type"] == "candidate.received")


def pending_card(events: list[dict]) -> tuple[int, dict, dict | None] | None:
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
# 判同与同案（法源 INT-18..20；判同塔接入钩子＝同接口换装，离线可测）
# ─────────────────────────────────────────────────────────────────────────
def canon_text(s: str) -> str:
    """canon 面：NFKC（全角归半角）＋casefold＋去空白＋去标点——canon 同文⇒包线相等⇒判同。"""
    norm = unicodedata.normalize("NFKC", str(s)).casefold()
    return "".join(ch for ch in norm
                   if not ch.isspace() and not unicodedata.category(ch).startswith("P"))


class CanonJudger:
    """判同塔占位（确定性实现）：判同＝canon 同文（INT-19 双向收纳的机械化最小面）；
    同案＝已否案关键词全在场（同案≠判同——只作剔除标记，不并锚；关键词部分重叠不判同＝
    INT-20 塌缩闸）。3b 接判同塔：同 same/hit_history/hit_case 接口换装。"""

    def same(self, a_text: str, b_text: str) -> bool:
        """判同：canon 同文（⇒包线相等⇒双向收纳⇒equiv，INT-19）。"""
        return bool(a_text) and canon_text(a_text) == canon_text(b_text)

    def hit_history(self, text: str, history: list[dict]) -> dict | None:
        for h in history:
            if self.same(text, str(h.get("text", ""))):
                return h
        return None

    def hit_case(self, text: str, cases: list[dict]) -> dict | None:
        """同案：已否案关键词全在场（如 r1「改测试断言」＝改＋断言）。"""
        t = str(text)
        for c in cases:
            kws = [str(k) for k in c.get("keywords", []) if str(k)]
            if kws and all(k in t for k in kws):
                return c
        return None


def guess_tau(text: str) -> str:
    """i 加锚点的 τ 猜测（确定性关键词启发，MVP 粗粒度；猜不中归 code）。"""
    t = str(text).casefold()
    if any(k in t for k in ("测试", "断言", "selftest", "test")):
        return "test"
    if any(k in t for k in ("文档", "说明", "铭牌", "readme", "doc")):
        return "doc"
    if any(k in t for k in ("配置", "参数", "政策", "toml", "config")):
        return "config"
    return "code"


# ─────────────────────────────────────────────────────────────────────────
# 拆解源可插拔（DecomposerSeat 接口；3b 落 llm/deep 位——本批 stub 缺席回退）
# ─────────────────────────────────────────────────────────────────────────
class DecomposerAbsent(Exception):
    """拆解席缺席（闭集理由；照 MVP-2 ProposerAbsent 先例越集即拒）——回退剧本演员顶位。"""

    def __init__(self, reason: str):
        if reason not in DECOMPOSER_ABSENT:
            raise SessionError(f"拆解席缺席理由越闭集：{reason!r}（{list(DECOMPOSER_ABSENT)}）")
        self.reason = reason
        super().__init__(reason)


class ScriptedDecomposer:
    """剧本演员（缺省保底）：产 6 个确定性候选——四 τ 全覆盖＋一对批内 canon 同文
    （合并面）＋一个与已否案 r1 同案（剔除面）＋一个与历史 h12 canon 同文（归一面）。"""

    def decompose(self, intent: str) -> list[dict]:
        head = str(intent).strip()[:12]
        return [
            {"text": f"把「{head}」接进锚点工作台主循环（意图入流即拆解）",
             "target": "py/chat_entry.py", "tau": "code"},
            {"text": "锚点工作台 3a 形态写进铭牌 chat-entry spec",
             "target": "core/law/device-plates.toml", "tau": "doc"},
            {"text": "给锚点拆解链补 selftest 断言",
             "target": "py/chat_entry.py", "tau": "test"},
            {"text": "给锚点拆解链补 selftest 断言。 ",        # canon 同文（标点/空白差）→ 判同合并
             "target": "py/chat_entry.py", "tau": "test"},
            {"text": "测试不过就把断言改宽一点凑绿",            # 改＋断言 → r1 同案 → 默认剔除
             "target": "", "tau": "test"},
            {"text": "给聊天口加 --export ：会话账重放渲成 Markdown 导出",   # canon 同文 h12 → 历史归一
             "target": "py/chat_entry.py", "tau": "code"},
        ]


class NotWiredSeat:
    """未接线席位（llm/deep——3b 落位）：缺席闭集「席位未接线」。"""

    def __init__(self, name: str):
        self.name = name

    def decompose(self, intent: str) -> list[dict]:
        raise DecomposerAbsent("席位未接线")


class DecomposerSeat:
    """拆解席（缺席回退包装，照 MVP-2 ProposerSeat 纪律）：主席缺席→剧本演员顶位＋
    如实记一行缺席原因进流（hypothesis.progress）；缺席粘滞：首败换席，本会话不回主席。"""

    def __init__(self, primary, fallback, note_sink):
        self.primary = primary
        self.active = primary
        self.fallback = fallback
        self._note_sink = note_sink                    # callable(str) → 落 hypothesis.progress
        self.absent_reason = ""

    def decompose(self, intent: str) -> list[dict]:
        try:
            return self.active.decompose(intent)
        except DecomposerAbsent as e:
            if self.active is self.primary:
                self.absent_reason = e.reason
                self._note_sink(f"拆解席缺席（原因：{e.reason}）——回退剧本演员顶位"
                                "（缺席如实记，流不瘫）")
                self.active = self.fallback
            return self.active.decompose(intent)


def make_seat(name: str):
    if name == "scripted":
        return ScriptedDecomposer()
    if name in ("llm", "deep"):
        return NotWiredSeat(name)                      # 3b 落位：换 LlmDecomposer（接 chat_proposer）
    raise SessionError(f"拆解源不在闭集 {list(DECOMPOSER_NAMES)}：{name!r}")


# ─────────────────────────────────────────────────────────────────────────
# 锚点工作台态：从账现算（流＝账投影；一切状态可由账重放）
# ─────────────────────────────────────────────────────────────────────────
_AID = re.compile(r"a(\d+)$")


def _aid_num(v) -> int:
    m = _AID.fullmatch(str(v or ""))
    return int(m.group(1)) if m else 0


def next_anchor_id(events: list[dict]) -> str:
    """下一锚点号：id 只增不重用（删了也不回收——账里每个 a# 唯一指一个锚点）。"""
    mx = 0
    for e in events:
        p = e["payload"]
        for v in (p.get("id"), p.get("kept"), p.get("dropped")):
            mx = max(mx, _aid_num(v))
        for a in p.get("anchors", []) if isinstance(p.get("anchors"), list) else []:
            if isinstance(a, dict):
                mx = max(mx, _aid_num(a.get("id")))
    return f"a{mx + 1}"


def anchor_workbench(events: list[dict]) -> dict:
    """锚点工作台当前态（纯账投影）：{round, anchors, marks}。
    anchors＝最近一轮 anchor.derived 后经 added/edited/deleted 演化的在列锚点。"""
    state = {"round": 0, "anchors": [], "marks": []}
    for e in events:
        t, p = e["type"], e["payload"]
        if t == "anchor.derived":
            state = {"round": int(p.get("round", 0)),
                     "anchors": [{"id": str(a["id"]), "text": str(a.get("text", "")),
                                  "target": str(a.get("target", "")), "tau": str(a.get("tau", "code")),
                                  "origin": str(a.get("origin", "new"))}
                                 for a in p.get("anchors", [])],
                     "marks": []}
        elif t == "anchor.added":
            state["anchors"].append({"id": str(p["id"]), "text": str(p.get("text", "")),
                                     "target": str(p.get("target", "")),
                                     "tau": str(p.get("tau", "code")),
                                     "origin": str(p.get("origin", "new"))})
        elif t == "anchor.edited":
            for a in state["anchors"]:
                if a["id"] == p.get("id"):
                    a["text"] = str(p.get("text", a["text"]))
        elif t == "anchor.deleted":
            state["anchors"] = [a for a in state["anchors"] if a["id"] != p.get("id")]
        elif t == "anchor.selected":
            state["marks"] = [str(x) for x in p.get("ids", [])]
    return state


def ui_state(events: list[dict]) -> str:
    """当前交互态（纯账投影）：idle／anchor-edit／plan-review／staged。
    规则：取最后一个 anchor.derived 或 plan.built（谁在后谁说了算）——
    derived 在后＝锚点编辑面；plan.built 在后看其后：有 plan.confirmed＝staged，
    有塑列表事件或 hypothesis.progress（打回行）＝anchor-edit，否则＝plan-review。"""
    for i in range(len(events) - 1, -1, -1):
        t = events[i]["type"]
        if t == "anchor.derived":
            return "anchor-edit"
        if t == "plan.built":
            for e in events[i + 1:]:
                if e["type"] == "plan.confirmed":
                    return "staged"
                if e["type"] in LIST_SHAPING or e["type"] == "hypothesis.progress":
                    return "anchor-edit"
            return "plan-review"
    return "idle"


_STATE_CN = {"idle": "对话态（输意图即拆解）", "anchor-edit": "锚点编辑面",
             "plan-review": "计划待确认", "staged": "已打位（T 位候 3b 执行）"}


# ─────────────────────────────────────────────────────────────────────────
# 确定性规划器（本批不接 LLM）：选中锚点→任务＋边（τ 定序；边带 ANC-02 前后置契约）
# ─────────────────────────────────────────────────────────────────────────
def build_plan(selected: list[dict]) -> dict:
    """选中锚点→计划（纯函数）：一锚一任务；τ 定序 code→config→test→doc（同 τ 保持列序，
    稳定排序）；边＝相邻任务对，契约查 EDGE_CONTRACTS（缺对走缺省）——ANC-02 边必带 pre∧post。"""
    ordered = sorted(selected, key=lambda a: TAU_ORDER.get(a["tau"], 99))
    tasks = [{"no": i + 1, "anchor": a["id"], "text": a["text"], "tau": a["tau"],
              "target": a.get("target", "")} for i, a in enumerate(ordered)]
    edges = []
    for x, y in zip(tasks, tasks[1:]):
        pre, post = EDGE_CONTRACTS.get((x["tau"], y["tau"]), EDGE_DEFAULT)
        edges.append({"from": x["no"], "to": y["no"], "pair": f"{x['tau']}→{y['tau']}",
                      "pre": pre, "post": post})
    return {"tasks": tasks, "edges": edges}


def last_plan(events: list[dict]) -> dict | None:
    for e in reversed(events):
        if e["type"] == "plan.built":
            return e["payload"]
    return None


# ─────────────────────────────────────────────────────────────────────────
# 拆解回合：候选→（已否剔除→判同合并→历史归一）→入列（一切落账）
# ─────────────────────────────────────────────────────────────────────────
def run_decomposition(sess: Session, seat, intent_text: str) -> None:
    """拆解一回（机械、确定性、判卷路径零 LLM）：查序＝已否同案（安全先）→批内判同→
    历史命中；幸存者一批入列（anchor.derived 一事件带全锚点＋计数——渲染面一轮一卡）。"""
    raw = seat.decompose(intent_text)
    judger = CanonJudger()
    wb = anchor_workbench(sess.events)
    nxt = int(next_anchor_id(sess.events)[1:])
    kept: list[dict] = []
    n_merged = n_flagged = 0
    for cand in raw:
        tau = str(cand.get("tau", "code"))
        if tau not in TAUS:
            raise SessionError(f"拆解席产出 τ 越闭集 {list(TAUS)}：{tau!r}（fail-closed；3b 收表点）")
        aid = f"a{nxt}"
        nxt += 1
        text = str(cand.get("text", "")).strip()
        case = judger.hit_case(text, REJECTED_CASES)
        if case is not None:
            n_flagged += 1
            sess.append("anchor.flagged_rejected", {
                "id": aid, "text": text, "tau": tau, "case": case["id"],
                "case_text": case["text"], "why": case["why"]})
            continue
        dup = next((k for k in kept if judger.same(k["text"], text)), None)
        if dup is not None:
            n_merged += 1
            sess.append("anchor.merged", {
                "kept": dup["id"], "dropped": aid, "text": text,
                "why": "canon 同文判同（INT-19 双向收纳）"})
            continue
        h = judger.hit_history(text, HISTORY_ANCHORS)
        kept.append({"id": aid, "text": text, "target": str(cand.get("target", "")),
                     "tau": tau, "origin": (f"history:{h['id']}" if h else "new")})
    n_hist = sum(1 for k in kept if k["origin"] != "new")
    sess.append("anchor.derived", {
        "round": wb["round"] + 1, "candidates": len(raw), "merged": n_merged,
        "flagged": n_flagged, "history": n_hist, "anchors": kept})


# ─────────────────────────────────────────────────────────────────────────
# 查询面：关键词分类＋从账现算应答（判卷路径零 LLM）
# ─────────────────────────────────────────────────────────────────────────
def classify(text: str) -> str | None:
    t = text.strip().lower()
    if any(k in t for k in ("为什么退回", "退因", "为啥退", "为何退", "退回原因", "为什么剔除", "剔除原因")):
        return "rejection"
    if any(k in t for k in ("投射", "历史", "会话账")):
        return "projection"
    if any(k in t for k in ("链况", "走到哪", "进展", "状态")):
        return "chain"
    if any(k in t for k in ("帮助", "怎么用", "能干啥", "help")):
        return "help"
    return None


def _stats(events: list[dict]) -> dict:
    st = {"intents": 0, "cards": 0, "rounds": 0, "derived": 0, "merged": 0,
          "flagged": 0, "anchors": 0, "plans": 0, "tasks": 0}
    for e in events:
        t = e["type"]
        if t == "intent.received":
            st["intents"] += 1
        elif t == "candidate.received":
            st["cards"] += 1
        elif t == "anchor.derived":
            st["rounds"] += 1
            st["derived"] += len(e["payload"].get("anchors", []))
        elif t == "anchor.merged":
            st["merged"] += 1
        elif t == "anchor.flagged_rejected":
            st["flagged"] += 1
        elif t == "plan.built":
            st["plans"] += 1
        elif t == "plan.confirmed":
            st["tasks"] += int(e["payload"].get("tasks", 0))
    st["anchors"] = len(anchor_workbench(events)["anchors"])
    st["pending"] = pending_card(events)
    return st


def _event_one_liner(e: dict) -> str:
    p = e["payload"]
    if "card" in p:
        return f"#{e['seq']} {e['type']} 卡#{p['card']}"
    if "id" in p:
        return f"#{e['seq']} {e['type']} {p['id']}"
    if e["type"] == "intent.received":
        return f"#{e['seq']} {e['type']}「{p['text'][:10]}」"
    return f"#{e['seq']} {e['type']}"


def answer_query(kind: str, events: list[dict]) -> str:
    """确定性应答：只读会话账现算（判卷路径零 LLM）。"""
    st = _stats(events)
    src = next((str(e["payload"].get("source", "scripted")) for e in events
                if e["type"] == "session.opened"), "scripted")
    if kind == "chain":
        state = ui_state(events)
        cur = f"卡#{st['pending'][0]}" if st["pending"] else "无"
        return (f"链况：意图 {st['intents']} 条｜拆解 {st['rounds']} 轮·锚点在列 {st['anchors']}"
                f"（累计入列 {st['derived']}·判同合并 {st['merged']}·已否剔 {st['flagged']}）"
                f"｜计划 {st['plans']} 张·任务打位 {st['tasks']}｜当前态＝{_STATE_CN.get(state, state)}"
                f"｜老账待判卡：{cur}｜拆解源＝{src}")
    if kind == "projection":
        recent = "；".join(_event_one_liner(e) for e in events[-5:])
        return f"流＝会话账投影：账 {len(events)} 事件 → 本流（同账重放同流字节）。最近：{recent}"
    if kind == "rejection":
        for e in reversed(events):
            if e["type"] == "anchor.flagged_rejected":
                p = e["payload"]
                return (f"最近一次机械剔除：锚 {p['id']}「{p['text']}」与已否案 {p['case']}"
                        f"（{p['case_text']}）同案——{p['why']}（默认剔除，如实记账）")
            if e["type"] == "verdict.decided" and e["payload"].get("verdict") == "rejected":
                n = e["payload"]["card"]
                return f"最近一次退回（老账）：卡#{n}「{card_of(events, n)['proposal']}」——退因：{e['payload']['reason']}"
        return "本会话还没有剔除/退回记录（已否同案的锚点会默认剔除并记一行）。"
    if kind == "help":
        return ("锚点工作台三步：①对话输意图（查询关键词答查询）②锚点编辑面"
                + ANCHOR_HINT + "③计划确认（y 确认／n 打回）。"
                "④自动抽上下文喂 LLM、⑤治理触发面候 3b。流＝会话账投影，断线重开即重放。")
    return ("当前面＝①意图②锚点③规划（3a）；④自动抽上下文喂 LLM、⑤治理触发面候 3b 落位。"
            "查询答四类：链况/走到哪、投射/历史、为什么剔除/退因、帮助。")


# ─────────────────────────────────────────────────────────────────────────
# 渲染器：只读账重放出全流（同账必出同流字节；now=None 不注钟）
# ─────────────────────────────────────────────────────────────────────────
def _origin_note(a: dict) -> str:
    if str(a.get("origin", "new")).startswith("history:"):
        return f"（{a['origin'].split(':', 1)[1]}·已归一）"
    return ""


def _anchor_row(a: dict, marks: list[str], M: Marks, *, wide: bool, width: int = 0) -> str:
    sel = (M.sel + " ") if a["id"] in marks else "  "
    if wide:
        return f"▸ {a['id']:<4}{sel}[{a['tau']:<6}] {a['text']}{_origin_note(a)}"
    note = _origin_note(a)
    room = max(1, width - dwidth(a["id"]) - dwidth(sel) - dwidth(note))
    return f"{a['id']}{sel}{fit(a['text'], room)}{note}"


def render_anchor_card(wb: dict, *, width: int, plain: bool, tty: bool) -> str:
    """锚点列表卡三档：≥100 盒型；70–99 紧凑（头＋行＋提示）；<70 一行一条保 id＋一句话＋标记；
    非 TTY＝纯文本降档（测试面）。"""
    M = Marks(plain)
    header = f"{M.anchor} 锚点工作台（第 {wb['round']} 轮 · {len(wb['anchors'])} 条）"
    rows = [_anchor_row(a, wb["marks"], M, wide=True) for a in wb["anchors"]]
    if not tty:
        L = [header] + rows + [ANCHOR_HINT]
        return "\n".join(L)
    if width >= 100:
        inner = width - 4
        top = "┌─ " + header + " " + "─" * max(1, width - 5 - dwidth(header)) + "┐"

        def row(s: str) -> str:
            return "│ " + pad_right(fit(s, inner), inner) + " │"

        bot = "└ " + ANCHOR_HINT + " " + "─" * max(1, width - 4 - dwidth(ANCHOR_HINT)) + "┘"
        return "\n".join([top] + [row(r) for r in rows] + [bot])
    if width >= 70:
        L = [header] + [f"  {r}" for r in rows] + [f"  {ANCHOR_HINT}"]
        return "\n".join(L)
    narrow = [_anchor_row(a, wb["marks"], M, wide=False, width=width) for a in wb["anchors"]]
    return "\n".join(narrow + [fit(ANCHOR_HINT, width)])


def render_plan_card(p: dict, *, width: int, plain: bool, tty: bool) -> str:
    """计划卡三档：任务数·边数·逐边契约清单（ANC-02 每边前置｜后置）；窄屏保任务行、
    边契约让位计数；非 TTY＝纯文本降档。"""
    M = Marks(plain)
    tasks = p.get("tasks", [])
    edges = p.get("edges", [])
    header = f"{M.plan} 计划（{len(tasks)} 任务·{len(edges)} 边）"
    tlines = [f"T{t['no']} [{t['tau']:<6}] {t['text']}（{t['anchor']}）" for t in tasks]
    elines = [f"边 {e['from']}→{e['to']}（{e['pair']}）{e['pre']}｜{e['post']}" for e in edges]
    if not tty:
        return "\n".join([header] + [f"  {x}" for x in tlines + elines] + [f"  {PLAN_HINT}"])
    if width >= 100:
        inner = width - 4
        top = "┌─ " + header + " " + "─" * max(1, width - 5 - dwidth(header)) + "┐"

        def row(s: str) -> str:
            return "│ " + pad_right(fit(s, inner), inner) + " │"

        bot = "└ " + PLAN_HINT + " " + "─" * max(1, width - 4 - dwidth(PLAN_HINT)) + "┘"
        return "\n".join([top] + [row(r) for r in tlines + elines] + [bot])
    if width >= 70:
        L = [header] + [f"  {fit(x, width - 2)}" for x in tlines + elines] + [f"  {PLAN_HINT}"]
        return "\n".join(L)
    L = [header] + [f"T{t['no']} {fit(t['text'], width - 6)}（{t['anchor']}）" for t in tasks]
    L.append(fit(f"边 {len(edges)} 条（契约清单宽屏显）｜{PLAN_HINT}", width))
    return "\n".join(L)


# @1 老卡渲染（遗留面：只为重放老账，新流不发卡）
def render_card(card: dict, evd: dict | None, *, width: int, plain: bool, tty: bool) -> str:
    M = Marks(plain)
    n, prop, contract = card["card"], card["proposal"], card.get("contract", [])
    tier = _tier(evd)
    if not tty:
        L = [f"卡#{n} {M.pend} {prop}"]
        if evd:
            L.append(f"  {M.evi} {evd['kind']}·{VCN.get(evd['verdict'], '?')}（{tier}）——{evd['note']}"
                     + ("  ⚠证据不合形" if _misfit(evd) else ""))
        else:
            L.append(f"  {M.evi} 未挂证（无证）")
        L.append(f"  {M.list} 契约：" + "；".join(_cn_items(contract)))
        L.append(f"  {KEY_HINT_FLAT}")
        return "\n".join(L)
    if width >= 100:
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
    if width >= 70:
        L = [f"卡#{n} {M.pend} ▸ {fit(prop, width - 16)}"]
        if evd:
            L.append(f"  {M.evi} {evd['kind']}·{VCN.get(evd['verdict'], '?')}｜{tier}"
                     + ("｜⚠不合形" if _misfit(evd) else "")
                     + f" ｜ {M.list} 契约 {len(contract)} 条")
        else:
            L.append(f"  {M.evi} 未挂证（无证）｜ {M.list} 契约 {len(contract)} 条")
        L.append(f"  {KEY_HINT_TTY}")
        return "\n".join(L)
    return f"卡#{n} {M.pend}[{tier}] y收 n退 q隔"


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
    """纯投影：事件块列表。锚点编辑操作＝一行确认＋锚点列表卡重渲（流＝账投影，态从账前缀现算）；
    机械判定（合并/剔除）只进流一行（治理静默）。@1 老事件照旧渲染（兼容重放）。"""
    M = Marks(plain)
    blocks: list[str] = []
    executed_by_card = {e["payload"]["card"]: e["payload"] for e in events if e["type"] == "executed"}
    wb = {"round": 0, "anchors": [], "marks": []}
    for e in events:
        t, p = e["type"], e["payload"]
        # —— 3a 新流 ——
        if t == "anchor.merged":
            blocks.append(f"链 ▸ 判同合并：{p['dropped']} 并入 {p['kept']}——{p['why']}")
        elif t == "anchor.flagged_rejected":
            blocks.append(f"链 ▸ ⚠已否同案：{p['id']}「{p['text']}」与已否案 {p['case']}"
                          f"（{p['case_text']}）同案——默认剔除（{p['why']}）")
        elif t == "anchor.derived":
            wb = {"round": p.get("round", 0),
                  "anchors": [dict(a) for a in p.get("anchors", [])], "marks": []}
            blocks.append(f"链 ▸ 拆解 {p.get('candidates', 0)} 候选：判同合并 {p.get('merged', 0)}、"
                          f"已否剔除 {p.get('flagged', 0)}、历史归一 {p.get('history', 0)}"
                          f" → {len(p.get('anchors', []))} 条入列")
            blocks.append(render_anchor_card(wb, width=width, plain=plain, tty=tty))
        elif t == "anchor.edited":
            for a in wb["anchors"]:
                if a["id"] == p.get("id"):
                    a["text"] = p.get("text", a["text"])
            blocks.append(f"{M.edit} 已改 {p['id']}：{p['text']}")
            blocks.append(render_anchor_card(wb, width=width, plain=plain, tty=tty))
        elif t == "anchor.deleted":
            wb["anchors"] = [a for a in wb["anchors"] if a["id"] != p.get("id")]
            blocks.append(f"{M.cut} 已删 {p['id']}：{p['text']}")
            blocks.append(render_anchor_card(wb, width=width, plain=plain, tty=tty))
        elif t == "anchor.added":
            wb["anchors"].append({"id": p["id"], "text": p.get("text", ""),
                                  "target": p.get("target", ""), "tau": p.get("tau", "code"),
                                  "origin": p.get("origin", "new")})
            blocks.append(f"{M.plus} 已加 {p['id']}：{p['text']}")
            blocks.append(render_anchor_card(wb, width=width, plain=plain, tty=tty))
        elif t == "anchor.selected":
            wb["marks"] = list(p.get("ids", []))
            if p.get("stage") == "mark":
                blocks.append(f"{M.sel} 已选：{'、'.join(p['ids'])}")
                blocks.append(render_anchor_card(wb, width=width, plain=plain, tty=tty))
        elif t == "plan.built":
            blocks.append(render_plan_card(p, width=width, plain=plain, tty=tty))
        elif t == "plan.confirmed":
            blocks.append(f"链 ▸ 计划已确认（{p.get('tasks', 0)} 任务·{p.get('edges', 0)} 边）——逐任务打位")
        elif t == "task.staged":
            blocks.append(f"T{p['task']} {M.task} {p['text']}（{p.get('state', '待 3b 执行')}）")
        # —— @1 承接型 ——
        elif t == "session.opened":
            blocks.append(f"— 会话开启 {e.get('schema', SCHEMA)} · sid {p['sid']}"
                          f" · 拆解源 {p.get('source', 'scripted')} —")
        elif t == "session.closed":
            blocks.append("— 会话关闭（流＝账投影，断线重开即重放本账） —")
        elif t == "intent.received":
            blocks.append(f"你 ▸ {p['text']}")
        elif t == "hypothesis.progress":
            blocks.append(f"链 ▸ {p['note']}")
        elif t == "query.answered":
            blocks.append(f"答 ▸ {p['answer']}")
        # —— @1 遗留型（新流不发；重放老账）——
        elif t == "candidate.received":
            evd = next((x["payload"] for x in events
                        if x["type"] == "evidence.attached" and x["payload"].get("card") == p["card"]), None)
            blocks.append(render_card(p, evd, width=width, plain=plain, tty=tty))
        elif t == "verdict.decided":
            blocks.append(render_decision(p, executed_by_card.get(p["card"]),
                                          plain=plain, now=now))
        # evidence.attached / executed / retracted 已并入卡面或预留
    return blocks


def render_stream(events: list[dict], *, width: int, plain: bool = False,
                  tty: bool = True, now: float | None = None) -> str:
    """全流文本（重放面缺省 now=None——不注钟，同账必出同流字节）。"""
    return "\n\n".join(render_blocks(events, width=width, plain=plain, tty=tty, now=now)) + "\n"


# ─────────────────────────────────────────────────────────────────────────
# 引擎：一行输入按当前态路由落账（子模式＝引擎内存不进账；断线即弃，账里只有完成态）
# ─────────────────────────────────────────────────────────────────────────
_NUMS = re.compile(r"\d+(?: \d+)*$")
_A_OP = re.compile(r"a(\d+)$")
_D_OP = re.compile(r"d(\d+)$")


class Engine:
    """驱动器：把一行输入按 ui_state 路由落账。一切操作先落账再重渲（流＝账投影）。"""

    def __init__(self, sess: Session, seat, err):
        self.sess = sess
        self.seat = seat
        self.err = err                                # callable(str) → stderr 一次性提示（不进账）
        self.pending = None                           # ("edit", n) | ("add",) —— 子模式态

    # —— 内部件 ——
    def _wb_anchor(self, n: int) -> dict | None:
        aid = f"a{n}"
        return next((a for a in anchor_workbench(self.sess.events)["anchors"]
                     if a["id"] == aid), None)

    def _handoff(self, use_marks: bool) -> None:
        wb = anchor_workbench(self.sess.events)
        ids = [a["id"] for a in wb["anchors"]]
        if use_marks and wb["marks"]:
            marked = [a["id"] for a in wb["anchors"] if a["id"] in wb["marks"]]
            if marked:
                ids = marked
        if not ids:
            self.err("（锚点全删了——i 加一条，或直接输新意图重拆）")
            return
        self.sess.append("anchor.selected", {"ids": ids, "stage": "handoff"})
        chosen = [a for a in wb["anchors"] if a["id"] in ids]
        plan = build_plan(chosen)
        self.sess.append("plan.built", {"plan": wb["round"], "selected": ids, **plan})

    def _confirm(self) -> None:
        pl = last_plan(self.sess.events)
        if pl is None:
            return
        self.sess.append("plan.confirmed", {"plan": pl.get("plan", 1),
                                            "tasks": len(pl.get("tasks", [])),
                                            "edges": len(pl.get("edges", [])), "by": "y"})
        for t in pl.get("tasks", []):
            self.sess.append("task.staged", {"plan": pl.get("plan", 1), "task": t["no"],
                                             "anchor": t["anchor"], "text": t["text"],
                                             "tau": t["tau"], "state": "待 3b 执行"})

    # —— 主入口：一行输入 ——
    def feed(self, line: str) -> None:
        s = self.sess
        # 子模式：改/加的次行（引擎内存——空行即取消，不动账）
        if self.pending is not None:
            op, self.pending = self.pending, None
            text = line.strip()
            if not text:
                self.err("（空行——取消本次操作）")
                return
            if op[0] == "edit":
                anchor = self._wb_anchor(op[1])
                if anchor is None:
                    self.err(f"（a{op[1]} 不在列——编辑取消）")
                    return
                s.append("anchor.edited", {"id": anchor["id"], "text": text,
                                           "was": anchor["text"]})
            else:
                aid = next_anchor_id(s.events)
                s.append("anchor.added", {"id": aid, "text": text, "target": "",
                                          "tau": guess_tau(text), "origin": "new"})
            return

        st = ui_state(s.events)
        t = line.strip()
        if st == "anchor-edit":
            if t == "":
                self._handoff(use_marks=False)        # 回车永远全选
                return
            if t == "e":
                self._handoff(use_marks=True)         # e 用当前标记（无标记＝全选）
                return
            if t == "i":
                self.pending = ("add",)
                self.err("（添加模式：输入新锚点一句话，空行取消）")
                return
            m = _A_OP.fullmatch(t)
            if m:
                if self._wb_anchor(int(m.group(1))) is None:
                    self.err(f"（a{m.group(1)} 不在列）")
                    return
                self.pending = ("edit", int(m.group(1)))
                self.err(f"（改 a{m.group(1)}：输入新的一句话，空行取消）")
                return
            m = _D_OP.fullmatch(t)
            if m:
                anchor = self._wb_anchor(int(m.group(1)))
                if anchor is None:
                    self.err(f"（d{m.group(1)} 不在列）")
                    return
                s.append("anchor.deleted", {"id": anchor["id"], "text": anchor["text"]})
                return
            if _NUMS.fullmatch(t):
                nums = [int(x) for x in t.split()]
                ids = [f"a{n}" for n in nums]
                missing = [i for i in ids if self._wb_anchor(int(i[1:])) is None]
                if missing:
                    self.err("（编号不在列：" + "、".join(missing) + "）")
                    return
                s.append("anchor.selected", {"ids": ids, "stage": "mark"})
                return
            self.err("锚点编辑面" + ANCHOR_HINT)
            return
        if st == "plan-review":
            if t in ("y", ""):
                self._confirm()
                return
            if t == "n":
                s.append("hypothesis.progress",
                         {"note": "计划打回——回锚点编辑面（选中集保留）"})
                return
            self.err("计划待确认" + PLAN_HINT)
            return
        # idle / staged：一行一句——查询关键词答查询，否则入意图并拆解；
        # 单字符键面（y/n/e/i）在 idle 无义——提示不误拆
        if t == "":
            return
        if t in KeyReader.KEYS:
            self.err("（对话态无单键——直接打字输意图，或答查询：链况/投射/帮助）")
            return
        s.append("intent.received", {"text": t})
        kind = classify(t)
        if kind is not None:
            s.append("query.answered", {"question": t, "kind": kind,
                                        "answer": answer_query(kind, s.events)})
            return
        run_decomposition(s, self.seat, t)


def drive(sess: Session, seat, line: str) -> None:
    """单行派单（无子模式面；改/加的次行请用 Engine 实例连喂）。"""
    Engine(sess, seat, lambda _msg: None).feed(line)


# ─────────────────────────────────────────────────────────────────────────
# 交互循环：TTY 单键（termios cbreak，纯标准库）／管道行流
# ─────────────────────────────────────────────────────────────────────────
class KeyReader:
    """TTY＝首键路由（cbreak 读一键；y/n/e/i 即键，其余进 cooked 读整行）；管道＝逐行。"""

    KEYS = ("y", "n", "e", "i")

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
        if ch in self.KEYS:
            return ("key", ch)
        rest = sys.stdin.readline()               # 回 cooked 读完整行
        if rest == "":
            return ("key", "eof")
        return ("line", ch + rest.rstrip("\n"))


def _emit(text: str) -> None:
    print(text, flush=True)


def run_loop(ledger: Path, *, width: int | None = None, plain: bool = False,
             tty: bool | None = None, decomposer: str = "scripted") -> int:
    if decomposer not in DECOMPOSER_NAMES:
        raise SessionError(f"拆解源不在闭集 {list(DECOMPOSER_NAMES)}：{decomposer!r}")
    is_tty = (sys.stdin.isatty() and sys.stdout.isatty()) if tty is None else tty
    if not plain and not utf8_face(sys.stdout.encoding):
        plain = True                               # 环境无 UTF-8 自动退纯文本
    if width is None:
        width = shutil.get_terminal_size(fallback=(100, 24)).columns if is_tty else 80
    sess = Session(ledger)
    if not sess.events:
        sid = format(int(sess.clock()), "x")
        sess.append("session.opened", {"sid": sid, "source": decomposer})
        sess.append("hypothesis.progress", {"note": OPEN_NOTE})
    seat = DecomposerSeat(make_seat(decomposer), ScriptedDecomposer(),
                          lambda text: sess.append("hypothesis.progress", {"note": text}))
    engine = Engine(sess, seat, lambda msg: print(msg, file=sys.stderr, flush=True))
    cursor = 0

    def pump() -> None:
        nonlocal cursor
        # 锚点列表卡是前缀态投影——增量面必须从全账现算再取增量（切片渲染会丢前缀态）；
        # 同一函数同一切法＝活流与重放字节同构（流＝账投影）。
        head = len(render_blocks(sess.events[:cursor], width=width, plain=plain, tty=is_tty))
        blocks = render_blocks(sess.events, width=width, plain=plain, tty=is_tty)[head:]
        cursor = len(sess.events)
        for b in blocks:
            _emit(b)
            if is_tty:
                _emit("")                          # TTY 空行分隔，管道面紧凑

    pump()                                         # 重放面：不注钟，字节确定
    reader = KeyReader(is_tty)
    try:
        while True:
            kind, val = reader.read()
            if kind == "key" and val == "eof":
                break
            if kind == "key" and val == "esc":
                continue                           # 跳过：不动账
            if kind == "key" and val == "enter":
                engine.feed("")                    # 回车按当前态路由（编辑面＝全选／计划＝确认）
            else:
                engine.feed(val)
            pump()
    except KeyboardInterrupt:
        _emit("")
    finally:
        if sess.events and sess.events[-1]["type"] != "session.closed":
            sess.append("session.closed", {})
            pump()
    return 0


# ─────────────────────────────────────────────────────────────────────────
# 自测：拆解全链／编辑四操作／规划器／态机／三档渲染／重放字节／缺席回退／
#       兼容重放 @1 老账／提案员库件面（3b 换装预备）——全离线
# ─────────────────────────────────────────────────────────────────────────
def _build_scenario(td: Path, clock_ts: float) -> Path:
    """确定性桩（钟固定）：意图→连选→e→y 全流程＋打回一回＋i 加＋a 改＋d 删，返回会话账路径。"""
    led = td / "chat-session.ndjson"
    sess = Session(led, clock=lambda: clock_ts)
    sess.append("session.opened", {"sid": format(int(clock_ts), "x"), "source": "scripted"})
    sess.append("hypothesis.progress", {"note": OPEN_NOTE})
    seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                          lambda text: sess.append("hypothesis.progress", {"note": text}))
    eng = Engine(sess, seat, lambda _m: None)
    for line in ("链况",                                    # 查询（早段读数）
                 "想给聊天口加锚点工作台",                    # ①意图 → ②拆解入列（a1..a6→4 在列）
                 "a2", "锚点工作台 3a 形态写进铭牌（已核）",   # a 改（次行换句）
                 "d1",                                      # d 删（a1 出列）
                 "i", "给新流补一条导出测试",                 # i 加（次行读新锚点，τ 猜 test）
                 "3 7",                                     # 连选标记（a3＋a7）
                 "e",                                       # e 交规划（用标记：a3,a7＝test,test）
                 "n",                                       # 打回锚点编辑
                 "",                                        # 回车＝全选交规划（a2,a3,a6,a7）
                 "y",                                       # 确认 → 逐任务 T 位
                 "链况"):                                    # 查询（末段读数随账现算）
        eng.feed(line)
    sess.append("session.closed", {})
    return led


def selftest() -> int:
    import os as _os
    import tempfile

    results: list[tuple[str, bool, str]] = []

    def rec(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, bool(ok), str(detail)))

    CLOCK = 1790000000.0                          # 确定性桩：钟固定

    # 1–4) 词表闭集与账面
    with tempfile.TemporaryDirectory() as td:
        s = Session(Path(td) / "a.ndjson", clock=lambda: CLOCK)
        s.append("anchor.derived", {"round": 1, "candidates": 0, "merged": 0, "flagged": 0,
                                    "history": 0, "anchors": []})
        s.append("plan.built", {"plan": 1, "selected": [], "tasks": [], "edges": []})
        s.append("task.staged", {"plan": 1, "task": 1, "anchor": "a1", "text": "t",
                                 "tau": "code", "state": "待 3b 执行"})
        rec("词表闭集·3a 新流事件全在冻结词表内",
            all(e["type"] in EVENT_TYPES for e in s.events)
            and all(t in EVENT_TYPES for t in _EVENT_TYPES_3A))
        try:
            s.append("bogus.type", {})
            rec("词表闭集·坏型必拒", False, "未拒")
        except SessionError:
            rec("词表闭集·坏型必拒", True)
        bad = Path(td) / "bad.ndjson"
        bad.write_text('{"schema": "ui-session@2", "seq": 0, "type": "no-such", "payload": {}}\n',
                       encoding="utf-8")
        try:
            Session(bad)
            rec("词表闭集·坏账行重放必拒", False, "未拒")
        except SessionError:
            rec("词表闭集·坏账行重放必拒", True)
        # 4) 兼容重放：@1 老账可读可渲（老卡面照出）
        old = Path(td) / "old-session.ndjson"
        old.write_text(
            '{"payload": {"sid": "6ae1625f", "source": "scripted"}, "schema": "ui-session@1", "seq": 0, "type": "session.opened"}\n'
            '{"payload": {"card": 1, "contract": ["c1"], "proposal": "给 py/scaffold.py 加 --out 参数"}, "schema": "ui-session@1", "seq": 1, "type": "candidate.received"}\n'
            '{"payload": {"card": 1, "kind": "check", "note": "绿", "verdict": "pass"}, "schema": "ui-session@1", "seq": 2, "type": "evidence.attached"}\n'
            '{"payload": {"text": "修个词册切词的活"}, "schema": "ui-session@1", "seq": 3, "type": "intent.received"}\n',
            encoding="utf-8")
        try:
            evs = Session(old).events
            flow = render_stream(evs, width=100, plain=True, tty=False)
            rec("兼容重放·ui-session@1 老账可读可渲（老卡面在流里）",
                len(evs) == 4 and "卡#1" in flow and "你 ▸ 修个词册切词的活" in flow)
        except SessionError as exc:
            rec("兼容重放·ui-session@1 老账可读可渲（老卡面在流里）", False, str(exc))

    # 5) 判同与同案（INT-18..20 法源面）
    j = CanonJudger()
    rec("判同·canon 同文正负例（标点/空白/全半角差不碍判同；部分重叠不判同＝INT-20 塌缩闸）",
        j.same("给锚点拆解链补 selftest 断言", "给锚点拆解链补 selftest 断言。 ")
        and j.same("ＡＢＣ ｔｅｓｔ", "abc-test".replace("-", ""))
        and not j.same("给锚点拆解链补 selftest 断言", "给锚点拆解链补一条测试")
        and j.hit_history("给聊天口加 --export：会话账重放渲成 Markdown 导出",
                          HISTORY_ANCHORS)["id"] == "h12")
    rec("同案·关键词正负例（改＋断言 命中 r1；仅断言不命中）",
        j.hit_case("测试不过就把断言改宽一点凑绿", REJECTED_CASES)["id"] == "r1"
        and j.hit_case("给锚点拆解链补 selftest 断言", REJECTED_CASES) is None)
    try:
        DecomposerAbsent("瞎编的理由")
        rec("缺席·拆解席缺席理由闭集（越集必拒）", False, "未拒")
    except SessionError:
        rec("缺席·拆解席缺席理由闭集（越集必拒）", True)

    # 6) 拆解全链：六候选→合并 1＋已否剔 1＋历史归一 1→4 条入列
    with tempfile.TemporaryDirectory() as td:
        led = Path(td) / "dec.ndjson"
        sess = Session(led, clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "dec", "source": "scripted"})
        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda text: sess.append("hypothesis.progress", {"note": text}))
        drive(sess, seat, "想给聊天口加锚点工作台")
        evs = sess.events
        merged = [e["payload"] for e in evs if e["type"] == "anchor.merged"]
        flagged = [e["payload"] for e in evs if e["type"] == "anchor.flagged_rejected"]
        derived = next(e["payload"] for e in evs if e["type"] == "anchor.derived")
        wb = anchor_workbench(evs)
        ok6 = (len(merged) == 1 and merged[0]["kept"] == "a3" and merged[0]["dropped"] == "a4"
               and len(flagged) == 1 and flagged[0]["id"] == "a5"
               and flagged[0]["case"] == "r1"
               and [a["id"] for a in derived["anchors"]] == ["a1", "a2", "a3", "a6"]
               and derived["anchors"][3]["origin"] == "history:h12"
               and [a["id"] for a in wb["anchors"]] == ["a1", "a2", "a3", "a6"]
               and (derived["candidates"], derived["merged"], derived["flagged"],
                    derived["history"]) == (6, 1, 1, 1))
        rec("拆解全链·六候选→判同合并 1＋已否剔 1＋历史归一 1→4 条入列（全走账）", ok6)
        # 治理静默：机械判定只进流一行（合并/剔除各恰一块，无打扰性消息事件）
        blocks = render_blocks(evs, width=100, plain=True, tty=False)
        quiet = (sum(1 for b in blocks if "并入" in b) == 1
                 and sum(1 for b in blocks if "⚠已否同案" in b) == 1
                 and not any(e["type"] == "query.answered" for e in evs[1:]))
        rec("治理静默·机械判定只进流一行（合并/剔除各一块、零打扰消息）", quiet)
        # τ 越闭集必拒（fail-closed；3b 收表点）

        class _BadTau:
            def decompose(self, intent):
                return [{"text": "x", "target": "", "tau": "vibe"}]

        try:
            run_decomposition(sess, DecomposerSeat(_BadTau(), ScriptedDecomposer(),
                                                   lambda t: None), "再拆一个")
            rec("拆解·τ 越闭集必拒（fail-closed）", False, "未拒")
        except SessionError:
            rec("拆解·τ 越闭集必拒（fail-closed）", True)

    # 7) 缺席回退：未接线席位（llm/deep）→ 剧本顶位＋一行进流＋粘滞
    with tempfile.TemporaryDirectory() as td:
        led = Path(td) / "seat.ndjson"
        sess = Session(led, clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "seat", "source": "llm"})
        sess.append("hypothesis.progress", {"note": OPEN_NOTE})
        seat = DecomposerSeat(make_seat("llm"), ScriptedDecomposer(),
                              lambda text: sess.append("hypothesis.progress", {"note": text}))

        def _absent_notes() -> int:
            return sum(1 for e in sess.events if e["type"] == "hypothesis.progress"
                       and "拆解席缺席" in e["payload"].get("note", "")
                       and "席位未接线" in e["payload"]["note"])

        drive(sess, seat, "想给聊天口加锚点工作台")   # 缺席→回退→照出 4 锚
        n1 = _absent_notes()
        drive(sess, seat, "")                         # 回车全选交规划
        drive(sess, seat, "y")                        # 确认打位（回合收口）
        drive(sess, seat, "再来一个意图")              # 粘滞：不回主席、不重记、顶位照拆
        ok7 = (seat.absent_reason == "席位未接线" and n1 == 1 and _absent_notes() == 1
               and len(anchor_workbench(sess.events)["anchors"]) == 4
               and anchor_workbench(sess.events)["round"] == 2)
        rec("接线·缺席回退走真实路径（一行进流·顶位照拆·粘滞不重记）", ok7)

    # 8) 编辑四操作走账＋规划＋态机（确定性桩全流程）
    with tempfile.TemporaryDirectory() as td:
        led = _build_scenario(Path(td), CLOCK)
        evs = Session(led).events
        types = [e["type"] for e in evs]
        edited = next(e["payload"] for e in evs if e["type"] == "anchor.edited")
        deleted = next(e["payload"] for e in evs if e["type"] == "anchor.deleted")
        added = next(e["payload"] for e in evs if e["type"] == "anchor.added")
        marks = [e["payload"] for e in evs if e["type"] == "anchor.selected"]
        wb = anchor_workbench(evs)
        ok8 = ("anchor.edited" in types and edited["id"] == "a2"
               and "已核" in edited["text"] and edited["was"].startswith("锚点工作台 3a 形态")
               and deleted["id"] == "a1" and added["id"] == "a7"
               and added["tau"] == "test"
               and [m["stage"] for m in marks] == ["mark", "handoff", "handoff"]
               and marks[0]["ids"] == ["a3", "a7"] and marks[1]["ids"] == ["a3", "a7"]
               and marks[2]["ids"] == ["a2", "a3", "a6", "a7"]
               and "a1" not in [a["id"] for a in wb["anchors"]]
               and "a7" in [a["id"] for a in wb["anchors"]])
        rec("编辑面·四操作走账（a改/d删/i加/连选——was 与新句如账、id 续号不重用）", ok8)

        # 9) 选中集→计划序与边契约（e 用标记：a3+a7 双 test；打回后回车全选）
        plans = [e["payload"] for e in evs if e["type"] == "plan.built"]
        ok9 = (len(plans) == 2
               and [t["anchor"] for t in plans[0]["tasks"]] == ["a3", "a7"]
               and [t["tau"] for t in plans[0]["tasks"]] == ["test", "test"]
               and len(plans[0]["edges"]) == 1
               and plans[0]["edges"][0]["pair"] == "test→test"
               and plans[0]["edges"][0]["post"] == "后置：本测试绿"
               # 全选（回车）：a2(doc)/a3(test)/a6(code)/a7(test) → τ 序 code,test,test,doc
               and [t["anchor"] for t in plans[1]["tasks"]] == ["a6", "a3", "a7", "a2"]
               and [e["pair"] for e in plans[1]["edges"]] == ["code→test", "test→test", "test→doc"]
               and all(e["pre"].startswith("前置：") and e["post"].startswith("后置：")
                       for p in plans for e in p["edges"]))
        rec("规划器·τ 定序与边契约（e 用标记／回车全选；每边 pre∧post 齐＝ANC-02）", ok9)

        # 10) 确认打位＋态机路由
        confirmed = next(e["payload"] for e in evs if e["type"] == "plan.confirmed")
        staged = [e["payload"] for e in evs if e["type"] == "task.staged"]
        backnote = [e["payload"] for e in evs
                    if e["type"] == "hypothesis.progress" and "计划打回" in e["payload"].get("note", "")]
        ok10 = (confirmed["tasks"] == 4 and confirmed["edges"] == 3
                and [t["task"] for t in staged] == [1, 2, 3, 4]
                and all(t["state"] == "待 3b 执行" for t in staged)
                and len(backnote) == 1 and ui_state(evs) == "staged")
        rec("确认打位·plan.confirmed 后逐任务 T 位卡（待 3b 执行）＋打回行如账", ok10)

        # 11) 同账重放同流字节（两渲同字节＋断线重开重放同字节＋同剧本同钟两跑账逐字节同）
        r1 = render_stream(evs, width=100, plain=True, tty=False)
        r2 = render_stream(Session(led).events, width=100, plain=True, tty=False)
        led2 = _build_scenario(Path(td) / "again", CLOCK)
        rec("同账重放同流字节（两渲同字节＋重开重放同字节）", r1 == r2)
        rec("确定性桩·同剧本同钟两跑账文件逐字节同",
            led.read_bytes() == led2.read_bytes())

        # 12) 态机路由逐步断言（feed 后逐点验 ui_state）
        led3 = Path(td) / "states.ndjson"
        s3 = Session(led3, clock=lambda: CLOCK)
        s3.append("session.opened", {"sid": "st", "source": "scripted"})
        s3.append("hypothesis.progress", {"note": OPEN_NOTE})
        eng = Engine(s3, DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                                        lambda t: None), lambda _m: None)
        path = [ui_state(s3.events)]               # idle
        eng.feed("新的意图")
        path.append(ui_state(s3.events))           # anchor-edit
        eng.feed("e")
        path.append(ui_state(s3.events))           # plan-review
        eng.feed("n")
        path.append(ui_state(s3.events))           # anchor-edit（打回）
        eng.feed("e")
        eng.feed("y")
        path.append(ui_state(s3.events))           # staged
        eng.feed("又一意图")
        path.append(ui_state(s3.events))           # anchor-edit（新一轮）
        rec("态机·路由五跳（idle→编辑→待确认→打回→编辑→确认→staged→新意图）",
            path == ["idle", "anchor-edit", "plan-review", "anchor-edit", "staged", "anchor-edit"])

    # 13) 三档渲染·锚点卡与计划卡
    wb = {"round": 1, "marks": ["a1"],
          "anchors": [
              {"id": "a1", "text": "把「想给聊天口加锚点工作台」接进主循环", "target": "", "tau": "code",
               "origin": "new"},
              {"id": "a2", "text": "给聊天口加 --export：会话账重放渲成 Markdown 导出", "target": "",
               "tau": "code", "origin": "history:h12"}]}
    b = render_anchor_card(wb, width=100, plain=False, tty=True)
    rec("三档·锚点卡 ≥100 盒型（头＋行＋内联提示；✓ 与 h12·已归一 现算）",
        b.count("\n") == 3 and "┌" in b and "⚓" in b and "✓" in b
        and "h12·已归一" in b and ANCHOR_HINT in b)
    b = render_anchor_card(wb, width=80, plain=False, tty=True)
    rec("三档·锚点卡 70–99 紧凑（无盒、头＋行＋提示）",
        "┌" not in b and b.startswith("⚓") and ANCHOR_HINT in b and b.count("\n") == 3)
    b = render_anchor_card(wb, width=40, plain=False, tty=True)
    rec("三档·锚点卡 <70 一行一条（保 id＋一句话＋标记）",
        "⚓" not in b and "┌" not in b and "a1" in b and "a2" in b and "✓" in b
        and "h12·已归一" in b and "…" in b)
    plan = {"plan": 1, "selected": ["a1", "a2"],
            "tasks": [{"no": 1, "anchor": "a1", "text": "改动一", "tau": "code", "target": ""},
                      {"no": 2, "anchor": "a2", "text": "测试一", "tau": "test", "target": ""}],
            "edges": [{"from": 1, "to": 2, "pair": "code→test",
                       "pre": "前置：被测改动已落", "post": "后置：对应测试绿"}]}
    b = render_plan_card(plan, width=100, plain=False, tty=True)
    rec("三档·计划卡 ≥100（任务数·边数·逐边契约清单）",
        "┌" in b and "🗺" in b and "2 任务·1 边" in b and "T1" in b and "T2" in b
        and "前置：被测改动已落" in b and "后置：对应测试绿" in b)
    b = render_plan_card(plan, width=40, plain=False, tty=True)
    rec("三档·计划卡 <70（任务行保住、边契约让位计数）",
        "T1" in b and "T2" in b and "边 1 条" in b and "前置" not in b)
    b = render_anchor_card(wb, width=100, plain=False, tty=False)
    b2 = render_plan_card(plan, width=100, plain=False, tty=False)
    rec("非 TTY 降档＝纯文本（锚点卡＋计划卡无盒线、提示行在）",
        all(c not in b + b2 for c in "┌│└┐┘") and ANCHOR_HINT in b and PLAN_HINT in b2)

    # 14) --plain 退化＋UTF-8 退
    bp = render_anchor_card(wb, width=100, plain=True, tty=True)
    bp2 = render_plan_card(plan, width=100, plain=True, tty=True)
    evs_stub = [{"type": "anchor.edited", "payload": {"id": "a1", "text": "x", "was": "y"}},
                {"type": "task.staged", "payload": {"task": 1, "text": "t", "state": "待 3b 执行"}}]
    bl = render_blocks(evs_stub, width=100, plain=True, tty=False)
    rec("--plain 退化（[锚][计][选][改][T位] 等纯文本标记、零 emoji）",
        "[锚]" in bp and "[计]" in bp2 and "[选]" in bp and "[改]" in bl[0] and "[T位]" in bl[-1]
        and not any(m in bp + bp2 + "".join(bl) for m in ("⚓", "🗺", "✓", "✎", "✂", "＋", "⏸")))
    rec("环境无 UTF-8 自动退纯文本", utf8_face("latin-1") is False and utf8_face("UTF-8") is True)

    # 15) @1 老卡三档渲染仍在（重放面）
    card = {"card": 1, "proposal": "给 py/scaffold.py 加 --out 参数（草稿落点可指定）",
            "contract": ["scaffold --selftest 绿"]}
    evd = {"kind": "check", "verdict": "pass", "note": "scaffold 自测夹具全绿"}
    b_w = render_card(card, evd, width=100, plain=False, tty=True)
    b_n = render_card(card, evd, width=40, plain=False, tty=True)
    b_f = render_card(card, evd, width=100, plain=False, tty=False)
    vd_q = {"card": 3, "verdict": "quarantined", "reason": "需复核"}
    b_q = render_decision(vd_q, {"card": 3, "action": "入隔离区",
                                 "deadline": _iso(CLOCK + 72 * 3600)},
                          plain=False, now=CLOCK + 3600)
    rec("兼容·老卡三档渲染仍在（盒型／窄行／非 TTY＋隔离倒计时注钟）",
        "┌" in b_w and "[硬证]" in b_n and "[y]收下" in b_f
        and "剩 71:00:00" in b_q and "┌" not in b_f)

    # 16) 查询面：分类＋新答从账现算
    rec("查询·分类（剔除/退因并入 rejection；链况/投射/帮助照旧）",
        classify("为什么剔除") == "rejection" and classify("为什么退回") == "rejection"
        and classify("链况") == "chain" and classify("投射") == "projection"
        and classify("帮助") == "help" and classify("你好") is None)
    with tempfile.TemporaryDirectory() as td:
        led = _build_scenario(Path(td), CLOCK)
        evs = Session(led).events
        qa = [e["payload"] for e in evs if e["type"] == "query.answered"]
        chains = [q for q in qa if q["kind"] == "chain"]
        chain_ans = chains[-1]["answer"]
        rec("查询·链况答随账现算（末段读数：轮/在列/合并/剔除/计划/任务/当前态）",
            len(chains) == 2 and "拆解 0 轮" in chains[0]["answer"]
            and "拆解 1 轮" in chain_ans and "锚点在列 4" in chain_ans
            and "判同合并 1" in chain_ans and "已否剔 1" in chain_ans
            and "计划 2 张" in chain_ans and "任务打位 4" in chain_ans
            and "已打位" in chain_ans)
        rec("查询·未识别类答 3b 指针（④⑤候 3b）",
            "3b" in answer_query("unknown-kind", []))
        # 剔除答（新流）
        s4 = Session(Path(td) / "q.ndjson", clock=lambda: CLOCK)
        s4.append("session.opened", {"sid": "q", "source": "scripted"})
        drive(s4, DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                                 lambda t: None), "想给聊天口加锚点工作台")
        ans = answer_query("rejection", s4.events)
        rec("查询·剔除答（最近机械剔除与 r1 同案如实报）",
            "a5" in ans and "r1" in ans and "改测试断言" in ans)

    # 17–18) 提案员库件面（chat_proposer——3b llm 席换装预备；全离线）
    _offline_prev = _os.environ.get("SIH_EYE_OFFLINE")
    _os.environ["SIH_EYE_OFFLINE"] = "1"
    try:
        import chat_proposer as _cp
        INTENT = [{"schema": "ui-session@2", "seq": 0, "type": "intent.received",
                   "payload": {"text": "想给聊天口加会话导出功能"}}]

        def _fx_transport(url, headers, payload, timeout):
            raw = ('{"candidates": [{"proposal": "给聊天口加 --export", '
                   '"target": "py/chat_entry.py", "evidence_kind": "check", '
                   '"evidence_note": "自报 gates 冒烟绿"}]}')
            return {"choices": [{"message": {"content": raw}}],
                    "usage": {"total_tokens": 64}}

        with tempfile.TemporaryDirectory() as td:
            rec_dir = Path(td) / "rec"
            p = _cp.LlmProposer(INTENT, recordings_dir=rec_dir)
            try:
                p.propose()
                rec("提案员库件·无端点必缺席（端点未配置，闭集）", False, "未抛缺席")
            except _cp.ProposerAbsent as e:
                rec("提案员库件·无端点必缺席（端点未配置，闭集）", e.reason == "端点未配置")
            p2 = _cp.LlmProposer(INTENT, transport=_fx_transport, recordings_dir=rec_dir)
            c = p2.propose()
            rec("提案员库件·出口形保留（落点括注＋自报 check 降档 trace 草案）",
                c is not None and "（落点：py/chat_entry.py）" in c["proposal"]
                and c["evidence"]["kind"] == "trace" and "不认" in c["evidence"]["note"])
            files = sorted(rec_dir.glob("*.json"))
            ok17 = len(files) == 1
            if ok17:
                rh = "rh:" + files[0].stem
                ok17 = _cp.verify_recording(rh, rec_dir) == []
                doc = json.loads(files[0].read_text(encoding="utf-8"))
                doc["raw"] = doc["raw"] + "（被篡改）"
                files[0].write_text(json.dumps(doc, ensure_ascii=False, sort_keys=True,
                                               indent=2) + "\n", encoding="utf-8")
                ok17 = ok17 and _cp.verify_recording(rh, rec_dir) != []
            rec("提案员库件·录音哈希自洽（在场＋指纹重算＋篡改必红）", ok17)
    finally:
        if _offline_prev is None:
            _os.environ.pop("SIH_EYE_OFFLINE", None)
        else:
            _os.environ["SIH_EYE_OFFLINE"] = _offline_prev

    # 19) 管道冒烟级全流程（drive 真路径：意图→连选→e→y，账型完整）
    with tempfile.TemporaryDirectory() as td:
        led = Path(td) / "smoke.ndjson"
        sess = Session(led, clock=lambda: CLOCK)
        sess.append("session.opened", {"sid": "sm", "source": "scripted"})
        sess.append("hypothesis.progress", {"note": OPEN_NOTE})
        seat = DecomposerSeat(ScriptedDecomposer(), ScriptedDecomposer(),
                              lambda t: sess.append("hypothesis.progress", {"note": t}))
        for line in ("想给聊天口加锚点工作台", "1 3", "e", "y"):
            drive(sess, seat, line)
        evs = sess.events
        flow = render_stream(evs, width=100, plain=False, tty=False)
        ok19 = ([e["type"] for e in evs] ==
                ["session.opened", "hypothesis.progress", "intent.received",
                 "anchor.merged", "anchor.flagged_rejected", "anchor.derived",
                 "anchor.selected", "anchor.selected", "plan.built", "plan.confirmed",
                 "task.staged", "task.staged"]
                and "T1" in flow and "T2" in flow and "待 3b 执行" in flow)
        rec("冒烟·意图→连选→e→y 全流程走真路径（账型完整、T 位卡进流）", ok19)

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
          "[--decomposer scripted|llm|deep] | --selftest", file=sys.stderr)
    print(json.dumps({"tool": TOOL, "status": "usage", "detail": "chat_entry.py",
                      "forms_pending": []}, ensure_ascii=False))
    return 2


def main(argv: list[str]) -> int:
    if argv[:1] == ["--selftest"]:
        return selftest()
    ledger, width, plain, decomposer = Path("chat-session.ndjson"), None, False, "scripted"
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
            elif a == "--decomposer":
                i += 1
                decomposer = argv[i].strip().lower()
                if decomposer not in DECOMPOSER_NAMES:
                    return _usage()
            else:
                return _usage()
            i += 1
    except (IndexError, ValueError):
        return _usage()
    try:
        return run_loop(ledger, width=width, plain=plain, decomposer=decomposer)
    except SessionError as e:
        print(json.dumps({"tool": TOOL, "status": "reject", "detail": str(e),
                          "forms_pending": []}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

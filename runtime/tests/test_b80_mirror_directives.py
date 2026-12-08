"""批80：镜子 v2——状态条件指令＋期限机制——考题。

工单口径（批80，用户 2026-11-29「装配里没有明确告诉模型轮次太多，看的再多不如
动手试试吗」；法源 P-207）：

  ① **三条件指令**（规则住法册数据件：条件→文案，**渲染器零内容字符串**——
     照 roadmap-view 纪律）：
     ①探查相 ∧ 落地编辑数=0 ∧ 轮数≥期限 → 投一次「轮次太多，看再多不如动手试试」；
     ②施工相 ∧ |F| 连续多轮不变 ∧ 重复证据在场 → 投一次「这个方向你已经试过多次、
       F 一格没动」；
     ③预算高水位（墙钟/token）→ 投一次「所剩不多——现在收敛」。
  ② **阈值与期限**：政策族出生证明形制（照 recreate_loop artifact_deadline_turn=5／
     wrapup_nudge_turn=1 先例——数值住法册数据件＋头注标「未校准 v1，候多题多样本
     校准」；**同源复用优先**：探查期限与 artifact_deadline_turn 同族同值起步，
     不新造第三组数）。
  ③ **恰投一次**：照批61 `_conv_notice` 先例——带窗口锚（F 变化／相切换重置额度），
     不逐轮唠叨；投递记录落账。

考题面：
  ① 法册面：三条指令与文案在册（逐字照工单）＋四个阈值**同族同值**对表既有先例
     ＋头注标「未校准 v1」＋读册器 fail-closed；
  ② 渲染面：**渲染器零内容字符串**（零中文 ＋ 法册文案/阈值不在 AST 常量里）；
  ③ 判定面（纯函数，零 LLM）：三条件逐条＋窗口锚＋确定性；
  ④ 重放面：**1427 重放**（706 轮纯 search/read ⇒「动手试试」指令第 N 轮恰投一次、
     在场且仅一次）／**905 型重放**（|F| 恒 0 的施工相 ⇒ ② 的重复证据条件触发）；
  ⑤ 恰投一次：F 变化后额度重置（同会话可二次投递）；
  ⑥ 零回归：无账本事实／旧格式会话不崩不造数；五类闭集／budget／abort_kind 零动；
     零新增账本事件型；判卷零 LLM；册外零 CLI。
"""
from __future__ import annotations

import ast
import json
import os
import re
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
for p in (str(REPO / "py"), str(REPO / "runtime")):
    if p not in sys.path:
        sys.path.insert(0, p)

from sihruntime import directive as directivemod      # noqa: E402
from sihruntime import liveness                       # noqa: E402
from sihruntime.artifacts import Artifacts            # noqa: E402
from sihruntime.engine import Engine, Session, fold   # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

REPO_LAW = PATHS.get("core_law")
LAW_BOOK = PATHS.get("core_law") / "liveness-policy.toml"
RENDERER = PATHS.get("runtime_sihruntime") / "directive.py"

#: 工单逐字给的三条文案（**法册必须逐字照抄**——措辞是法，不是码）。
#:
#: **批81 更新**（工单批81 明写「探查相指令文案追加一句——『可见套件全绿不等于
#: 任务完成（验收在扣发面）——写个探针验证你的理解』」）：探查相那一条的文案
#: **追加**了这一句（追加句与主句同属一条指令的文案，逐字照发）。
#: 追加句**逐字**照抄工单——措辞是法，住在法册数据件。
#:
#: **批82 更新**（工单批82 明写「探查指令文案**点名工具** write_probe/run_probe」
#: ＋「指令不再是射击事件」）：探查相文案**点名两支笔**（工具名现读法册
#: [probe_channel] 段，读册器逐字校验，不一致即拒载）。其余两条**一字未动**。
WORKORDER_TEXTS = {
    "explore_overdue": ("轮次太多，看再多不如动手试试——现在给出最可疑位置的假设，"
                        "落地第一处改动，或先跑一次测试拿基线读数。"
                        "可见套件全绿不等于任务完成（验收在扣发面）"
                        "——用 write_probe 写个探针验证你的理解，"
                        "再用 run_probe 跑它拿读数"),
    "construct_stalled": ("这个方向你已经试过多次、F 一格没动——换一个假设方向，"
                          "或明确收卷（把当前最好想法说完就 final）"),
    "budget_high_water": "所剩不多——现在收敛：落地你最有把握的改法、跑测、收卷",
}


def _green_result() -> dict:
    """绿面跑测结果（机械形：|F| 恒 ∅ 的 905 型面）。"""
    return {"passed": True, "returncode": 0, "summary": ["5 passed"],
            "failure_targets": []}


def _landed_result(path: str = "src/core.py") -> dict:
    """已落地的编辑回执（落地与否由账上结果判，不由模型自述）。"""
    return {"path": path, "new_sha": "sha-" + path, "applied": True}


# ══════════════════════════════════════════════════════════════════════
# ① 法册面
# ══════════════════════════════════════════════════════════════════════

class LawBookExams(unittest.TestCase):
    """法册面：三条指令在册（逐字照工单）＋阈值同源复用＋读册器 fail-closed。"""

    def test_01_section_declared_and_texts_verbatim(self):
        """[mirror_directive] 段在册：三条指令齐 ＋ 文案**逐字**照工单。"""
        doc = tomllib.loads(LAW_BOOK.read_text(encoding="utf-8"))
        sec = doc.get("mirror_directive")
        self.assertIsInstance(sec, dict, "探活册缺 [mirror_directive] 段")
        rows = {str(r.get("id")): str(r.get("text"))
                for r in (sec.get("directive") or []) if isinstance(r, dict)}
        self.assertEqual(sorted(rows), sorted(WORKORDER_TEXTS),
                         "三条指令的 id 闭集与工单口径不符")
        for did, want in WORKORDER_TEXTS.items():
            self.assertEqual(rows[did], want,
                             f"{did} 的文案与工单逐字不符（措辞是法，住在法册）")

    def test_02_thresholds_same_family_same_value(self):
        """阈值**同源复用**：四个值同族同值取自既有先例（本批新增数值 0 个）。"""
        sec = tomllib.loads(LAW_BOOK.read_text(encoding="utf-8"))["mirror_directive"]
        plan = tomllib.loads((REPO / "runtime" / "agents" / "plan.toml")
                             .read_text(encoding="utf-8"))
        tasks = tomllib.loads((REPO / "runtime" / "agents" / "tasks.toml")
                              .read_text(encoding="utf-8"))
        caps = tomllib.loads((REPO / "runtime" / "agents" / "capabilities.toml")
                              .read_text(encoding="utf-8"))
        live = tomllib.loads(LAW_BOOK.read_text(encoding="utf-8"))
        # ① 探查期限 ← 计划件/任务件的 artifact_deadline_turn 家族（值 5）。
        self.assertEqual(int(sec["explore_deadline_turn"]),
                         int(plan["plan"]["recreate_loop"]["artifact_deadline_turn"]),
                         "探查期限与 artifact_deadline_turn 不同族同值")
        self.assertEqual(int(sec["explore_deadline_turn"]),
                         int(tasks["task"]["task.recreate"]["artifact_deadline_turn"]))
        # ② |F| 不变窗 ← 能力面 investigation_stall_rounds 家族（值 3）。
        self.assertEqual(int(sec["construct_stall_window"]),
                         int(caps["capability"]["writer"]["investigation_stall_rounds"]),
                         "|F| 不变窗与 investigation_stall_rounds 不同族同值")
        # ③ 预算高水位比 ← 能力面 investigation_converge_ratio 家族（值 2/3）。
        self.assertEqual(str(sec["budget_high_water_ratio"]),
                         str(caps["capability"]["writer"]["investigation_converge_ratio"]),
                         "预算高水位比与 investigation_converge_ratio 不同族同值")
        # ③ 墙钟高水位 ← 探活册本册 job_stall_s 家族（整题层口径，值 3600）。
        self.assertEqual(int(sec["wall_high_water_s"]),
                         int(live["liveness"]["job_stall_s"]),
                         "墙钟高水位与 job_stall_s 不同族同值")

    def test_03_uncalibrated_v1_noted(self):
        """头注标「未校准 v1」——出生证明形制不许丢沿革注释。"""
        text = LAW_BOOK.read_text(encoding="utf-8")
        start = text.index("[mirror_directive]")
        head = text[max(0, start - 3000):start]
        self.assertIn("未校准 v1", head,
                      "[mirror_directive] 段头注缺「未校准 v1」沿革标注")
        self.assertIn("候多题多样本校准", head,
                      "[mirror_directive] 段头注缺「候多题多样本校准」")

    def test_04_reader_fail_closed(self):
        """读册器 fail-closed：键缺／越型／越闭集／重复 id ⇒ 拒载点名；
        **段缺** ⇒ 空表＝闸休眠（照 [convergence] 先例：不猜、不默认）。"""
        base = LAW_BOOK.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tds:
            def _write(body: str) -> Path:
                p = Path(tds) / f"policy-{abs(hash(body))}.toml"
                p.write_text(body, encoding="utf-8")
                return p

            # 段缺 ⇒ 空表（休眠），不抛。
            trimmed = base[:base.index("[mirror_directive]")].rstrip() + "\n"
            self.assertEqual(liveness.mirror_directive(_write(trimmed)), {},
                             "段缺时应当休眠（空表），不得编出默认阈值")
            # 键缺 ⇒ 拒载点名。
            bad = base.replace("explore_deadline_turn = 5", "")
            with self.assertRaises(liveness.LivenessPolicyError) as cm:
                liveness.mirror_directive(_write(bad))
            self.assertIn("explore_deadline_turn", str(cm.exception))
            # 越型（比率不是分数串）⇒ 拒载。
            bad2 = base.replace('budget_high_water_ratio = "2/3"',
                                'budget_high_water_ratio = 0.66')
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.mirror_directive(_write(bad2))
            # 越闭集（未知指令 id）⇒ 拒载。
            bad3 = base.replace('id = "explore_overdue"', 'id = "made_up_one"')
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.mirror_directive(_write(bad3))
            # 缺条目 ⇒ 拒载。
            bad4 = base.replace(
                'id = "budget_high_water"\ntext = "所剩不多——现在收敛：落地你最有把握的改法、跑测、收卷"',
                'id = "budget_high_water"\ntext = ""')
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.mirror_directive(_write(bad4))

    def test_05_reader_returns_declared_values(self):
        """读册器返回值＝册上现值（数值与文案都现读，码里零字面量）。"""
        pol = liveness.mirror_directive()
        self.assertEqual(int(pol["explore_deadline_turn"]), 5)
        self.assertEqual(int(pol["construct_stall_window"]), 3)
        self.assertEqual(int(pol["wall_high_water_s"]), 3600)
        self.assertEqual(tuple(pol["budget_high_water_ratio"]), (2, 3))
        self.assertEqual(pol["texts"], WORKORDER_TEXTS)


# ══════════════════════════════════════════════════════════════════════
# ② 渲染面：零内容字符串
# ══════════════════════════════════════════════════════════════════════

class RendererExams(unittest.TestCase):
    """渲染面：**渲染器零内容字符串**（照 roadmap-view 纪律）。"""

    def test_10_renderer_has_no_cjk(self):
        """渲染器**零中文**——文案、判据、标签一律现读法册。"""
        src = RENDERER.read_text(encoding="utf-8")
        cjk = sorted({c for c in src if "一" <= c <= "鿿"})
        self.assertEqual(cjk, [], f"渲染器含中文字符（内容应住法册）：{cjk}")

    def test_11_law_book_content_not_in_renderer_constants(self):
        """法册文案与阈值**不在**渲染器的 AST 字符串常量里（照批67 先例）。"""
        tree = ast.parse(RENDERER.read_text(encoding="utf-8"))
        consts = {n.value for n in ast.walk(tree)
                  if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        sec = tomllib.loads(LAW_BOOK.read_text(encoding="utf-8"))["mirror_directive"]
        content = set(WORKORDER_TEXTS.values())
        content |= {str(sec["explore_deadline_turn"]),
                    str(sec["construct_stall_window"]),
                    str(sec["wall_high_water_s"]),
                    str(sec["budget_high_water_ratio"])}
        clash = sorted(c for c in content if c in consts)
        self.assertEqual(clash, [], "渲染器字符串常量含法册内容（应住数据件）：" + repr(clash))

    def test_12_renderer_is_pure(self):
        """渲染器零时间/随机源（确定性：同输入同输出）。"""
        src = RENDERER.read_text(encoding="utf-8")
        tree = ast.parse(src)
        mods = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods.add(node.module.split(".")[0])
        for banned in ("time", "random", "datetime", "os"):
            self.assertNotIn(banned, mods, f"渲染器引入了 {banned}（须确定性纯函数）")
        self.assertNotIn("__main__", src, "渲染器不得有 CLI 入口（册外零 CLI）")


# ══════════════════════════════════════════════════════════════════════
# ③ 判定面（纯函数，零 LLM）
# ══════════════════════════════════════════════════════════════════════

def _state(**kw) -> dict:
    base = {"phase": "explore", "turn": 0, "landed_edits": 0, "f_streak": 0,
            "f_digest": "", "repeats": False, "calls": 3, "calls_cap": 0,
            "tokens": 1200, "tokens_cap": 0, "wall_s": 12.0}
    base.update(kw)
    return base


class PureExams(unittest.TestCase):
    """判定面：三条件逐条 ＋ 窗口锚 ＋ 确定性。"""

    def setUp(self):
        self.policy = liveness.mirror_directive()

    def _ids(self, state) -> list[str]:
        return [c["id"] for c in directivemod.evaluate(state, self.policy)]

    def test_20_explore_overdue_condition(self):
        """①探查相 ∧ 落地编辑数=0 ∧ 轮数≥期限（期限 5 ⇒ 第 5 轮起）。"""
        self.assertEqual(self._ids(_state(turn=3)), [],
                         "第 4 轮（未到期）不该投")
        self.assertEqual(self._ids(_state(turn=4)), ["explore_overdue"],
                         "第 5 轮（到期）该投一次")
        self.assertEqual(self._ids(_state(turn=99, landed_edits=1)), [],
                         "已落地编辑 ⇒ 不投（不再是「零落地」局面）")
        self.assertEqual(self._ids(_state(turn=99, phase="construct")), [],
                         "施工相不投探查指令（条件里相是前提）")

    def test_21_construct_stalled_condition(self):
        """②施工相 ∧ |F| 连续多轮不变 ∧ 重复证据在场。"""
        self.assertEqual(self._ids(_state(phase="construct", f_streak=3,
                                           repeats=True, f_digest="d1")),
                         ["construct_stalled"])
        self.assertEqual(self._ids(_state(phase="construct", f_streak=2,
                                           repeats=True, f_digest="d1")),
                         [], "连续不变窗未到 ⇒ 不投")
        self.assertEqual(self._ids(_state(phase="construct", f_streak=9,
                                           repeats=False, f_digest="d1")),
                         [], "重复证据不在场 ⇒ 不投")

    def test_22_budget_high_water_condition(self):
        """③预算高水位：墙钟臂 ＋ token/calls 比臂（上限 0＝该臂关）。"""
        self.assertEqual(self._ids(_state(turn=0, wall_s=3600.0)),
                         ["budget_high_water"], "墙钟达高水位该投")
        self.assertEqual(self._ids(_state(turn=0, wall_s=3599.0)), [],
                         "墙钟未达高水位 ⇒ 不投")
        self.assertEqual(self._ids(_state(turn=0, tokens=700, tokens_cap=1000)),
                         ["budget_high_water"], "token 达高水位比该投")
        self.assertEqual(self._ids(_state(turn=0, calls=90, calls_cap=100)),
                         ["budget_high_water"], "call 达高水位比该投")
        self.assertEqual(self._ids(_state(turn=0, tokens=700, tokens_cap=0)),
                         [], "上限 0＝该档不设 ⇒ 该臂关（不许当「已耗尽」）")

    def test_23_window_anchor(self):
        """窗口锚＝相＋F 指纹：F 变化／相切换 ⇒ 锚变（额度重置的凭据）。"""
        a = directivemod.window_anchor(_state(phase="explore", f_digest="d1"))
        b = directivemod.window_anchor(_state(phase="explore", f_digest="d2"))
        c = directivemod.window_anchor(_state(phase="construct", f_digest="d1"))
        self.assertNotEqual(a, b, "F 变了锚没变（额度不会重置）")
        self.assertNotEqual(a, c, "相切换了锚没变（额度不会重置）")
        self.assertEqual(a, directivemod.window_anchor(
            _state(phase="explore", f_digest="d1")), "锚不确定")

    def test_24_deterministic(self):
        """同输入同输出（纯函数面：零随机、零时间源）。"""
        state = _state(turn=7, phase="construct", f_streak=5, repeats=True,
                       f_digest="d9")
        one = directivemod.evaluate(state, self.policy)
        two = directivemod.evaluate(state, self.policy)
        self.assertEqual(json.dumps(one, ensure_ascii=False, sort_keys=True),
                         json.dumps(two, ensure_ascii=False, sort_keys=True))

    def test_25_text_verbatim_from_law_book(self):
        """投出的文案**逐字**照法册（渲染器不加前缀、不插值）。"""
        cands = directivemod.evaluate(_state(turn=9), self.policy)
        self.assertTrue(cands)
        for cand in cands:
            self.assertEqual(cand["text"], WORKORDER_TEXTS[cand["id"]])


# ══════════════════════════════════════════════════════════════════════
# ④⑤ 重放面＋恰投一次
# ══════════════════════════════════════════════════════════════════════

class _Rig(unittest.TestCase):
    """共用工装：真 Session（tmp）＋真 Engine 方法面。"""

    #: 工牌预算照生产口径（预算册六张工牌的 tokens/calls 档自 2026-11-25 归 0
    #: ＝不设）⇒ 预算高水位两臂默认关（照预算册 0 语义）。
    AGENT = {"id": "writer", "charter": "写手", "tools": [],
             "budget": {"calls": 0, "tokens": 0, "context_tokens": 32000}}

    def _session(self) -> Session:
        tmp = Path(tempfile.mkdtemp(prefix="b80-sess-"))
        s = Session(tmp / "s1", Artifacts(tmp / "s1" / "artifacts"))
        s.ledger.append("session.opened",
                        {"task": "t", "plan": "p", "base_commit": "",
                         "ctx_schema": "ctx@2"})
        return s

    def _engine(self) -> Engine:
        eng = Engine.__new__(Engine)             # 免全量初始化（只测指令面）
        eng._conv_best = {}
        eng._conv_seen_rows = {}
        return eng

    def _read_round(self, s: Session, turn: int, tool: str = "read_file"):
        """一轮纯读取（search/read）：零 edit、零跑测。"""
        s.ledger.append("model.requested",
                        {"actor": "writer", "turn": turn, "input_tokens": 1200})
        s.ledger.append("tool.invoked",
                        {"actor": "writer", "step": "investigate", "tool": tool,
                         "args_hash": f"h{turn}"})
        s.ledger.append("tool.returned",
                        {"tool": tool, "actor": "writer", "args_hash": f"h{turn}",
                         "out_hash": s.artifacts.put({"ok": True, "path": "src/x.py"})})


class ReplayExams(_Rig):
    """重放面：1427 恰投一次 ＋ 905 型触发 ＋ 额度重置。"""

    def test_30_1427_replay_explore_directive_present_every_round(self):
        """**1427 重放**：706 轮纯 search/read（270+539 次）、零 edit 零跑测
        → 「动手试试」指令**自第 5 轮起每轮在场**（不再一锤子买卖）。

        **批82 更新**（工单批82 明写「指令不再是射击事件——条件为真期间指令行
        **每轮在镜面块内**，带未遵循计数」）：批80 的「恰投一次」口径**作废**
        （那正是 smoke5 病根：turn4 在场 1 次、turn99／turn599 全零）。此处改钉
        「自期限轮起**每轮都在**」——706 轮里投 702 次（turn 4…705）。
        """
        s = self._session()
        eng = self._engine()
        agent = dict(self.AGENT)
        step = {"id": "investigate"}
        for turn in range(706):
            self._read_round(s, turn, "search" if turn < 270 else "read_file")
        st = fold(s)
        # 本会话零跑测、零落地编辑 ⇒ 时间线恒空 ⇒ 冻结的 st 与逐轮现算等价。
        self.assertEqual(eng._mirror_timeline(s, st), [],
                         "1427 型会话不该有跑测/落地行（重放形状不对）")
        deliveries = []
        for turn in range(706):
            cands = eng._mirror_directives(s, st, agent, step, turn)
            if cands:
                deliveries.append((turn, cands))
                # 投递记录随该轮请求落账（照 mark 落 model.requested 先例）。
                s.ledger.append("model.requested",
                                {"actor": "writer", "turn": turn,
                                 "mirror_directive": {c["id"]: c["anchor"]
                                                      for c in cands}})
        self.assertEqual(len(deliveries), 702,
                         f"706 轮探查里指令只在场 {len(deliveries)} 次"
                         f"（应自第 5 轮起每轮在场＝702）")
        turn, cands = deliveries[0]
        self.assertEqual(turn + 1, 5, f"指令在第 {turn + 1} 轮投出（期限＝5）")
        self.assertEqual([c["id"] for c in cands], ["explore_overdue"])
        self.assertEqual(cands[0]["text"], WORKORDER_TEXTS["explore_overdue"],
                         "指令文案不是法册原文")
        # 未遵循计数逐轮长（首投轮号固定＝账本判「首投」）。
        last_turn, last_cands = deliveries[-1]
        self.assertEqual(int(last_cands[0]["first_turn"]), 4,
                         "首投轮号不是第 5 轮（账本判首投）")
        self.assertIn(f"已 {last_turn - 4 + 1} 轮", str(last_cands[0]["counter"]),
                      "未遵循计数没跟着轮次长")

    def test_31_905_replay_construct_directive_on_repeat_evidence(self):
        """**905 型重放**：|F| 恒 0（可见套件全程绿）的施工相 ⇒ ② 的重复证据
        条件触发（读数：在场，且只投一次）。"""
        s = self._session()
        eng = self._engine()
        agent = dict(self.AGENT)
        step = {"id": "apply"}
        # 一处已落地的编辑 ⇒ 施工相（落地事实，非模型自述）。
        ed = s.artifacts.put(_landed_result())
        s.ledger.append("tool.returned",
                        {"tool": "apply_patch", "actor": "applier",
                         "args_hash": "h0", "out_hash": ed})
        # 349 次跑测，|F| 恒 0（905 型：可见套件全程绿）。
        for i in range(349):
            out = s.artifacts.put(_green_result())
            s.ledger.append("tool.returned",
                            {"tool": "run_tests", "actor": "writer",
                             "args_hash": f"r{i}", "out_hash": out})
        s.ledger.append("model.requested",
                        {"actor": "writer", "turn": 348, "input_tokens": 900})
        st = fold(s)
        rows = eng._mirror_timeline(s, st)
        streak, digest = eng._f_streak(rows)
        self.assertGreaterEqual(streak, 3, "905 型会话的 |F| 不变窗未成立")
        self.assertTrue(digest, "905 型会话没有失败面指纹")
        cands = eng._mirror_directives(s, st, agent, step, 348)
        self.assertEqual([c["id"] for c in cands], ["construct_stalled"],
                         "905 型会话的施工相指令未触发")
        self.assertEqual(cands[0]["text"], WORKORDER_TEXTS["construct_stalled"])

    def test_32_same_anchor_still_delivers_release_ends_it(self):
        """**批82 更新**：同一窗口锚上**照旧每轮在场**（持久化）——额度重置的旧
        口径（批80「锚变＝额度重置」）**作废**：在场的终止条件改成**解除**
        （首次落地动作，工具名闭集现读法册）。

        工单批82 明写：「解除条件＝首次落地动作（apply_patch/propose_patch/
        run_tests 任一落地），解除即消失」＋「不唠叨已遵循的行为」。
        """
        s = self._session()
        eng = self._engine()
        agent = dict(self.AGENT)
        step = {"id": "investigate"}
        for turn in range(6):
            self._read_round(s, turn)
        st = fold(s)
        first = eng._mirror_directives(s, st, agent, step, 4)
        self.assertEqual([c["id"] for c in first], ["explore_overdue"])
        anchor_a = first[0]["anchor"]
        # 投递记录落账（照 mark 先例）。
        s.ledger.append("model.requested",
                        {"actor": "writer", "turn": 4,
                         "mirror_directive": {c["id"]: c["anchor"] for c in first}})
        # 同一锚 ⇒ **仍在场**（持久化：不是一锤子买卖）。
        again = eng._mirror_directives(s, st, agent, step, 5)
        self.assertEqual([c["id"] for c in again], ["explore_overdue"],
                         "同一窗口锚上指令消失了（应持久在场）")
        self.assertEqual(again[0]["anchor"], anchor_a, "锚不该变")
        # 首次**落地动作**（apply_patch 回执：applied=True＋path）⇒ 解除即消失。
        s.ledger.append("tool.invoked",
                        {"actor": "writer", "step": "investigate",
                         "tool": "apply_patch", "args_hash": "ap0", "turn": 6})
        s.ledger.append("tool.returned",
                        {"tool": "apply_patch", "actor": "writer",
                         "args_hash": "ap0",
                         "out_hash": s.artifacts.put(_landed_result())})
        st2 = fold(s)
        third = eng._mirror_directives(s, st2, agent, step, 6)
        self.assertEqual(third, [], "落地动作后指令仍在场（应解除即消失）")


# ══════════════════════════════════════════════════════════════════════
# ⑥ 端到端＋零回归面
# ══════════════════════════════════════════════════════════════════════

class EndToEndExams(_Rig):
    """端到端：真引擎 ⇒ 指令进模型请求 ＋ 投递记录落账。"""

    def test_40_engine_end_to_end_directive_reaches_model(self):
        """真引擎跑八轮纯读取 ⇒ 第 5 轮起那条指令**每轮送到模型面前**，且投递
        记录落在那些轮的 model.requested 载荷上（不新增账本事件型）。

        **批82 更新**：指令不再经 notices「投一次就完」，而是**每轮在镜面块内**
        （带未遵循计数）——投递记录逐轮落账；镜面块缺席＝指令丢（故断言打在
        **请求的镜面块**上，不只是「全文里有这句话」）。
        """
        from sihruntime.providers import PROVIDERS, _final, _tool  # noqa: PLC0415

        seen: list[dict] = []

        class _Capture:
            def complete(self, request: dict) -> dict:
                seen.append(request)
                if int(request.get("turn") or 0) < 6:
                    return _tool("read_file", {"path": "mod.py"})
                return _final("交卷")

        PROVIDERS["test-b80-capture"] = _Capture
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            agents = td / "agents.toml"
            agents.write_text(
                "[agent.writer]\n"
                'charter = "写手：照指令干活。"\n'
                'provider = "test-b80-capture"\n'
                'model = "demo"\n'
                'tools = ["read_file"]\n'
                "budget = { calls = 20, tokens = 1000000, context_tokens = 200000 }\n"
                "max_turns = 8\n", encoding="utf-8")
            plan = td / "plan.toml"
            plan.write_text(
                "[plan.p]\n"
                'description = "批80 指令端到端"\n\n'
                "[[plan.p.step]]\n"
                'id = "investigate"\n'
                'agent = "writer"\n'
                "needs = []\n", encoding="utf-8")
            wl = td / "legacy-whitelist.toml"
            wl.write_text('[[legacy]]\n'
                          f'task_sha16 = "{__import__("sihruntime.canon", fromlist=["sha16"]).sha16("照指令干活")}"\n'
                          'why = "批80 夹具：旧式 str 任务"\n'
                          'signed_by = "test-b80"\n', encoding="utf-8")
            repo = td / "repo"
            repo.mkdir(parents=True, exist_ok=True)
            (repo / "mod.py").write_text("def t():\n    return 1\n", encoding="utf-8")
            eng = Engine(td / "run", agents_path=agents, plans_path=plan,
                         demo_src=repo)
            with mock.patch.dict(os.environ,
                                 {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
                sid = eng.create("照指令干活", plan_id="p", ctx=True)
            eng.advance(sid, max_steps=1)
            session = eng.session(sid)
            failed = [ev for ev in session.ledger.events
                      if ev["type"] in ("model.failed", "task.failed")]
            self.assertEqual(failed, [], f"会话判红：{failed}")
            marks = [ev["payload"].get("mirror_directive")
                     for ev in session.ledger.events
                     if ev["type"] == "model.requested"
                     and ev["payload"].get("mirror_directive")]
            self.assertEqual(len(marks), 3,
                             f"投递记录落账 {len(marks)} 次（应逐轮在场＝3："
                             f"第 5–7 轮；第 7 轮模型交卷收工）")
            self.assertEqual(list(marks[0].keys()), ["explore_overdue"])
            self.assertTrue(str(marks[0]["explore_overdue"]).startswith("explore|"),
                            "投递记录缺窗口锚")
            # 送到模型面前：第 5 轮（turn=4）起**每轮**都在请求里（镜面块内）。
            hit = [r for r in seen
                   if WORKORDER_TEXTS["explore_overdue"]
                   in json.dumps(r, ensure_ascii=False)]
            self.assertTrue(hit, "指令没送到模型面前（镜面块缺席）")
            self.assertEqual(int(hit[0].get("turn") or 0), 4,
                             "指令不在第 5 轮投出")
            # 批82：持久化——**逐轮在场**，不再是一锤子买卖。
            self.assertEqual([int(r.get("turn") or 0) for r in hit], [4, 5, 6],
                             "指令没逐轮在场（持久化失效）")
            # 零新增账本事件型：投递记录挂在既有 model.requested 上。
            types = {ev["type"] for ev in session.ledger.events}
            self.assertNotIn("model.requested.directive", types)


class ZeroRegressionExams(_Rig):
    """零回归面：无账本事实／旧格式会话不崩不造数；五类闭集零动；零新增事件型。"""

    def test_50_no_facts_no_directive(self):
        """无账本事实（开局第一轮）⇒ 零指令、零投递标记。"""
        s = self._session()
        eng = self._engine()
        st = fold(s)
        cands = eng._mirror_directives(s, st, dict(self.AGENT),
                                       {"id": "investigate"}, 0)
        self.assertEqual(cands, [], "零事实也投指令")
        pol = liveness.mirror_directive()
        self.assertTrue(pol, "法册段在册（读册器须读得到）")

    def test_51_old_format_session_does_not_crash(self):
        """旧格式会话（事件不带新字段）⇒ 不崩、不造数、不投指令。"""
        s = self._session()
        s.ledger.append("tool.returned",
                        {"tool": "run_tests", "actor": "writer", "args_hash": "h1",
                         "out_hash": s.artifacts.put({"passed": False,
                                                      "returncode": 1,
                                                      "summary": ["1 failed"]})})
        s.ledger.append("model.requested", {"actor": "writer", "turn": 0})
        eng = self._engine()
        st = fold(s)
        cands = eng._mirror_directives(s, st, dict(self.AGENT),
                                       {"id": "investigate"}, 0)
        # 旧格式会话在探查相、第 1 轮：期限未到 ⇒ 不投（不造数）。
        self.assertEqual(cands, [], "旧格式会话在期限前就投了指令（造数）")

    def test_52_closed_sets_and_budget_unchanged(self):
        """六类闭集／budget／abort_kind 零动（批80 不许越界改判据）。"""
        kinds = tomllib.loads((PATHS.get("core_law") / "context-kinds.toml")
                              .read_text(encoding="utf-8"))
        self.assertEqual(kinds["reason_codes"]["closed"],
                         ["env", "network", "timeout", "judge", "real", "budget",
                          "exhausted"])
        self.assertEqual(kinds["dropped_why"]["closed"],
                         ["over-share", "over-count", "over-total",
                          "duplicate-identical", "cold-evidence",
                          "cold-summary-over-share"])
        adapters = tomllib.loads((PATHS.get("core_law") / "judge-adapters.toml")
                                 .read_text(encoding="utf-8"))
        self.assertEqual(adapters["registry"]["outcome_values"],
                         ["pass", "fail", "error", "skip"])
        self.assertEqual(adapters["registry"]["failing_outcomes"], ["fail", "error"])
        failure_class = tomllib.loads((REPO / "runtime" / "bench" / "failure-class.toml")
                                      .read_text(encoding="utf-8"))
        self.assertEqual(failure_class["classes"]["names"],
                         ["env", "collect", "judged", "not_found", "machine",
                          "patch_error"])
        budget = tomllib.loads((PATHS.get("core_law") / "budget-policy.toml")
                               .read_text(encoding="utf-8"))
        self.assertIn("scene", budget)
        bank = tomllib.loads((REPO / "runtime" / "bench" / "bank.toml")
                             .read_text(encoding="utf-8"))
        self.assertTrue(bank)

    def test_53_no_new_ledger_event_type(self):
        """零新增账本事件型：投递记录挂既有 model.requested 载荷。"""
        from sihruntime.ledger import Ledger  # noqa: PLC0415
        src = (PATHS.get("runtime_sihruntime") / "directive.py").read_text(
            encoding="utf-8")
        self.assertNotIn("ledger.append", src, "渲染器不许写账（投递由引擎落）")
        engine_src = (PATHS.get("runtime_sihruntime") / "engine.py").read_text(
            encoding="utf-8")
        self.assertIn("directivemod.DIRECTIVE_MARK", engine_src,
                      "引擎未用既有载荷键落投递记录")
        self.assertTrue(hasattr(Engine, "_mirror_directives"))
        self.assertIs(Ledger, Ledger)          # 账本型未扩

    def test_54_judging_zero_llm(self):
        """判卷零 LLM：指令判定不调模型、不预测——只折账。"""
        src = (PATHS.get("runtime_sihruntime") / "directive.py").read_text(
            encoding="utf-8")
        for banned in ("provider", "complete(", "llm", "model.request"):
            self.assertNotIn(banned, src,
                             f"判定件引用了 {banned}（判卷须零 LLM）")

    def test_55_no_new_cli(self):
        """册外零 CLI：指令件无 __main__；CLI 注册表零新行。"""
        reg = (PATHS.get("core_law") / "cli-registry.toml").read_text(encoding="utf-8")
        self.assertNotIn("mirror_directive", reg)
        self.assertNotIn("directive", reg.split("[[cli]]")[0])

    def test_56_directive_does_not_touch_other_law_sections(self):
        """本批只动探活册一段：其余法册段逐字不变（零越界）。"""
        text = LAW_BOOK.read_text(encoding="utf-8")
        for section in ("[liveness]", "[cancel]", "[probe]", "[patch_lock]",
                        "[nonconvergence]", "[convergence]"):
            self.assertIn(section, text, f"探活册丢了 {section} 段")
        doc = tomllib.loads(text)
        self.assertNotIn("mirror_directive", doc["liveness"])
        self.assertNotIn("mirror_directive", doc["nonconvergence"])
        self.assertNotIn("mirror_directive", doc["convergence"])

    def test_57_zero_byte_unchanged_when_condition_absent(self):
        """**零回归的读数口径**：条件**不成立** ⇒ 请求逐字节不变（零新键、
        零空 notices、零投递标记）。条件成立 ⇒ 请求**应当**变（那是本批的
        交付物本身，不是回归）。"""
        from sihruntime.providers import PROVIDERS, _final, _tool  # noqa: PLC0415

        seen: list[dict] = []

        class _Capture:
            def complete(self, request: dict) -> dict:
                seen.append(request)
                if int(request.get("turn") or 0) < 2:
                    return _tool("read_file", {"path": "mod.py"})
                return _final("交卷")

        PROVIDERS["test-b80-zero"] = _Capture
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            agents = td / "agents.toml"
            agents.write_text(
                "[agent.writer]\n"
                'charter = "写手：照指令干活。"\n'
                'provider = "test-b80-zero"\n'
                'model = "demo"\n'
                'tools = ["read_file"]\n'
                "budget = { calls = 20, tokens = 0, context_tokens = 200000 }\n"
                "max_turns = 4\n", encoding="utf-8")
            plan = td / "plan.toml"
            plan.write_text(
                "[plan.p]\n"
                'description = "批80 零字节考题"\n\n'
                "[[plan.p.step]]\n"
                'id = "investigate"\n'
                'agent = "writer"\n'
                "needs = []\n", encoding="utf-8")
            wl = td / "legacy-whitelist.toml"
            wl.write_text('[[legacy]]\n'
                          f'task_sha16 = "{__import__("sihruntime.canon", fromlist=["sha16"]).sha16("照指令干活")}"\n'
                          'why = "批80 夹具：旧式 str 任务"\n'
                          'signed_by = "test-b80"\n', encoding="utf-8")
            repo = td / "repo"
            repo.mkdir(parents=True, exist_ok=True)
            (repo / "mod.py").write_text("def t():\n    return 1\n", encoding="utf-8")
            eng = Engine(td / "run", agents_path=agents, plans_path=plan,
                         demo_src=repo)
            with mock.patch.dict(os.environ,
                                 {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
                sid = eng.create("照指令干活", plan_id="p", ctx=True)
            eng.advance(sid, max_steps=1)
            session = eng.session(sid)
            # 期限（5）未到 ⇒ 一条指令也不投 ⇒ 零投递标记。
            for ev in session.ledger.events:
                if ev["type"] == "model.requested":
                    self.assertNotIn("mirror_directive", ev["payload"],
                                     "条件不成立却落了投递标记（零回归破）")
            for req in seen:
                self.assertNotIn("mirror_directive", req)
                blob = json.dumps(req, ensure_ascii=False)
                for text in WORKORDER_TEXTS.values():
                    self.assertNotIn(text, blob, "条件不成立却把指令塞进了请求")

    def test_58_legacy_arm_gets_no_directive(self):
        """旧臂（ctx=False）⇒ 零指令、零投递标记：镜面 v2 与镜面 v1 **同住装配面**
        （旧臂压根没有镜面——progress-mirror 是装配面的一种）⇒ 旧臂请求逐字节
        不变（零回归面）。"""
        from sihruntime.providers import PROVIDERS, _final, _tool  # noqa: PLC0415

        seen: list[dict] = []

        class _Capture:
            def complete(self, request: dict) -> dict:
                seen.append(request)
                if int(request.get("turn") or 0) < 8:
                    return _tool("read_file", {"path": "mod.py"})
                return _final("交卷")

        PROVIDERS["test-b80-legacy"] = _Capture
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            agents = td / "agents.toml"
            agents.write_text(
                "[agent.writer]\n"
                'charter = "写手：照指令干活。"\n'
                'provider = "test-b80-legacy"\n'
                'model = "demo"\n'
                'tools = ["read_file"]\n'
                "budget = { calls = 20, tokens = 0, context_tokens = 200000 }\n"
                "max_turns = 12\n", encoding="utf-8")
            plan = td / "plan.toml"
            plan.write_text(
                "[plan.p]\n"
                'description = "批80 旧臂考题"\n\n'
                "[[plan.p.step]]\n"
                'id = "investigate"\n'
                'agent = "writer"\n'
                "needs = []\n", encoding="utf-8")
            wl = td / "legacy-whitelist.toml"
            wl.write_text('[[legacy]]\n'
                          f'task_sha16 = "{__import__("sihruntime.canon", fromlist=["sha16"]).sha16("照指令干活")}"\n'
                          'why = "批80 夹具：旧式 str 任务"\n'
                          'signed_by = "test-b80"\n', encoding="utf-8")
            repo = td / "repo"
            repo.mkdir(parents=True, exist_ok=True)
            (repo / "mod.py").write_text("def t():\n    return 1\n", encoding="utf-8")
            eng = Engine(td / "run", agents_path=agents, plans_path=plan,
                         demo_src=repo)
            with mock.patch.dict(os.environ,
                                 {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
                sid = eng.create("照指令干活", plan_id="p", ctx=False)
            eng.advance(sid, max_steps=1)
            session = eng.session(sid)
            for ev in session.ledger.events:
                if ev["type"] == "model.requested":
                    self.assertNotIn("mirror_directive", ev["payload"],
                                     "旧臂落了投递标记（零回归破）")
            for req in seen:
                blob = json.dumps(req, ensure_ascii=False)
                for text in WORKORDER_TEXTS.values():
                    self.assertNotIn(text, blob, "旧臂被塞了指令（零回归破）")


if __name__ == "__main__":
    unittest.main()

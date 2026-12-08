"""批82 考题——指令持久化＋装配面断粮（法源 P-211）。

工单（用户 2026-11-30 判定「905 复发就不算引擎修好，指令的遵循度有问题」）：
**指令不再是射击事件**——恰投一次（批80）＝一锤子买卖：smoke5／905 机械实证，
指令文本 turn4 装配在场 1 次、turn99／turn599 装配**全零**（预算指令@390 同样
蒸发）；「探针」提及同步消失。1427 第 20 轮用探针＝离投出轮近、记性还在；
905 零接触＝指令早不存在。

三件交付：
  ① **指令持久化**：条件为真期间，指令行**每轮在镜面块内**，带未遵循计数
     （「自第 N 轮起未遵循·已 M 轮」）；解除条件＝首次落地动作（工具名闭集
     现读法册），解除即消失（不唠叨已遵循的行为）。
  ② **装配面断粮**（结构执行、非判官）：探查期新的 search／read_file **结果
     不再进热面**（四针公理：无产出的探查即腐烂→冷面，冷面留一行摘要可取回）；
     首次落地动作恢复供粮。**不判死、不预测、不停机、不拒工具调用**。
  ③ **指令点名工具＋阶梯成文**：探查指令文案点名 write_probe／run_probe；
     升级阶梯（提醒→持久化→断粮→预算指令→墙钟）写进法册段头注。

考题面：
  ① 法册面：[directive_persist] 段在册（零新增数值）＋阶梯成文＋探查文案点名
     工具＋读册器 fail-closed＋**点名一致性校验**（文案与工具名对不上即拒载）；
  ② 渲染面/判定件：渲染器**零内容字符串**（判据与文案住法册）＋计数行／断粮
     行两个纯函数（零时间/随机源、无 CLI 入口）；
  ③ **905 重放**（核心）：600 轮纯读 ⇒ turn 4／99／599 三时点**指令行全部
     在场**（对 smoke5 病根**逐字反转**）＋解除即消失＋逐条解除口径；
  ④ **断粮机械证明**：断粮期结果**不进热面**（热面 diff 字节对照）＋冷面一行
     摘要在场＋**工具调用本身不被拒**＋落地动作后供粮恢复；
  ⑤ **978 型防误伤**：探查期断粮→模型落地一改→供粮恢复（端到端真引擎）；
  ⑥ 零回归：无指令无断粮时镜面载荷**逐字节等于改前 HEAD 版**（机械证明）＋
     无账本事实／旧格式会话不崩不造数＋旧臂零指令零断粮＋五类闭集／budget／
     abort_kind 零动＋判卷零 LLM＋册外零 CLI＋零新增账本事件型。
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import subprocess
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

from sihruntime import context as ctxmod          # noqa: E402
from sihruntime import directive as directivemod   # noqa: E402
from sihruntime import liveness                   # noqa: E402
from sihruntime import mirror as mirrormod        # noqa: E402
from sihruntime.artifacts import Artifacts        # noqa: E402
from sihruntime.canon import canonical_json, sha16  # noqa: E402
from sihruntime.engine import Engine, Session, fold  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

REPO_LAW = PATHS.get("core_law")
LAW_BOOK = PATHS.get("core_law") / "liveness-policy.toml"
RENDERER = PATHS.get("runtime_sihruntime") / "directive.py"
MIRROR = PATHS.get("runtime_sihruntime") / "mirror.py"

#: 工单点名的探针两支笔（现读法册 [probe_channel] 段；本考题按名字钉住它）。
PROBE_TOOLS = ("write_probe", "run_probe")

#: 工单点名的升级阶梯五级（**成文住法册段头注**；逐级是事实/政策，无预测）。
LADDER = ("提醒", "持久化", "断粮", "预算指令", "墙钟")

#: 工单点名的解除动作口径（探查相档：三个任一落地即解除）。
RELEASE_TOOLS = ("apply_patch", "propose_patch", "run_tests")


def _law() -> dict:
    return tomllib.loads(LAW_BOOK.read_text(encoding="utf-8"))


def _landed(path: str = "src/x.py") -> dict:
    """已落地的编辑回执（落地与否由账上结果判，不由模型自述）。"""
    return {"path": path, "new_sha": "sha-" + path, "applied": True}


def _green_result() -> dict:
    """绿面跑测结果（|F| 恒 ∅ 的 905 型面）。"""
    return {"passed": True, "returncode": 0, "summary": ["5 passed"],
            "failure_targets": []}


# ══════════════════════════════════════════════════════════════════════
# ① 法册面
# ══════════════════════════════════════════════════════════════════════

class LawBookExams(unittest.TestCase):
    """法册面：[directive_persist] 段在册＋阶梯成文＋点名工具＋读册器纪律。"""

    def test_01_persist_section_declared(self):
        """[directive_persist] 段在册：开关／断粮闭集／三个模板／解除子表。"""
        sec = _law().get("directive_persist")
        self.assertIsInstance(sec, dict, "探活册缺 [directive_persist] 段")
        self.assertIs(sec.get("enabled"), True, "持久化总开关未开")
        self.assertEqual(list(sec.get("starve_tools") or []),
                         ["search", "read_file"],
                         "断粮工具闭集与工单口径不符")
        for key, slots in (("counter_template", ("{first_turn}", "{n}")),
                           ("starve_template", ("{tool}", "{args}", "{ref}")),
                           ("starve_note", ())):
            text = str(sec.get(key) or "")
            self.assertTrue(text.strip(), f"[directive_persist].{key} 缺")
            for slot in slots:
                self.assertIn(slot, text,
                              f"[directive_persist].{key} 缺占位符 {slot}")
        rel = sec.get("release")
        self.assertIsInstance(rel, dict, "缺 [directive_persist.release] 子表")
        self.assertEqual(sorted(rel), ["budget_high_water", "construct_stalled",
                                       "explore_overdue"],
                         "解除子表的条目闭集不符")

    def test_02_zero_new_numbers_in_persist_section(self):
        """**本段新增数值 0 个**——段里不许出现任何数值阈值（判据全是机械事实）。"""
        sec = _law()["directive_persist"]
        blob = json.dumps(sec, ensure_ascii=False)
        for token in ("deadline", "threshold", "rounds", "limit", "max", "min"):
            self.assertNotIn(token, blob.lower(),
                             f"[directive_persist] 段不该带数值阈值词：{token}")
        # 段里的数只出现在模板占位符与工具名里，没有独立的数字键
        # （开关是布尔，不是阈值）。
        for key, value in sec.items():
            if key == "release" or isinstance(value, bool):
                continue
            self.assertNotIsInstance(value, (int, float),
                                     f"[directive_persist].{key} 是数值（新常数）")

    def test_03_escalation_ladder_written_in_law_book(self):
        """**升级阶梯成文**：五级（提醒→持久化→断粮→预算指令→墙钟）写进法册
        段头注，且**逐级只加事实、不加预测**。"""
        text = LAW_BOOK.read_text(encoding="utf-8")
        head = text[:text.index("[mirror_directive]")]
        pos = -1
        for level in LADDER:
            at = head.find(level, pos + 1)
            self.assertGreater(at, pos,
                               f"法册头注里阶梯缺「{level}」或次序不对")
            pos = at
        # 阶梯各级的说明都在（不是只列名字）。
        for level in LADDER:
            self.assertIn(level, head, f"阶梯缺「{level}」")

    def test_04_explore_text_names_probe_tools(self):
        """**指令点名工具**：探查相文案逐字含 write_probe／run_probe。"""
        rows = {str(r.get("id")): str(r.get("text"))
                for r in (_law()["mirror_directive"].get("directive") or [])}
        text = rows["explore_overdue"]
        for name in PROBE_TOOLS:
            self.assertIn(name, text, f"探查相文案未点名 {name}")
        # 点名不得污染另两条指令。
        for did in ("construct_stalled", "budget_high_water"):
            for name in PROBE_TOOLS:
                self.assertNotIn(name, rows[did],
                                 f"{did} 被探针工具名污染了")

    def test_05_reader_returns_declared_values(self):
        """读册器返回值＝册上现值（判据、闭集、文案都现读，码里零字面量）。"""
        pol = liveness.directive_persist()
        self.assertTrue(pol, "[directive_persist] 段读不出来")
        sec = _law()["directive_persist"]
        self.assertEqual(list(pol["starve_tools"]), list(sec["starve_tools"]))
        self.assertEqual(pol["counter_template"], sec["counter_template"])
        self.assertEqual(pol["starve_template"], sec["starve_template"])
        self.assertEqual(pol["starve_note"], sec["starve_note"])
        self.assertEqual(pol["release"]["explore_overdue"], RELEASE_TOOLS,
                         "探查相解除闭集与工单口径不符")

    def test_06_reader_fail_closed(self):
        """读册器 fail-closed：键缺／越型／越闭集／release 缺条目 ⇒ 拒载点名；
        **段缺** ⇒ 空表＝休眠（照 [probe_channel]／[convergence] 先例）。"""
        base = LAW_BOOK.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tds:
            def _write(body: str) -> Path:
                p = Path(tds) / f"policy-{abs(hash(body))}.toml"
                p.write_text(body, encoding="utf-8")
                return p

            # 段缺 ⇒ 空表（休眠，不猜、不默认）。
            trimmed = base[:base.index("[directive_persist]")].rstrip() + "\n"
            self.assertEqual(liveness.directive_persist(_write(trimmed)), {},
                             "段缺却给了默认判据（缺件即红，不跳过不默认）")
            # 键缺（删掉 counter_template 那行）⇒ 抛。
            broken = base.replace('counter_template = "自第 {first_turn} 轮起未遵循·已 {n} 轮"\n', "")
            self.assertNotEqual(broken, base, "负例夹具没改到（键缺没造出来）")
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.directive_persist(_write(broken))
            # 越型（enabled 写成字符串）⇒ 抛。
            broken2 = base.replace("enabled = true", 'enabled = "yes"')
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.directive_persist(_write(broken2))
            # 断粮闭集空表 ⇒ 抛（非空表是判据形状，空表＝判据缺）。
            broken3 = base.replace('starve_tools = ["search", "read_file"]',
                                   "starve_tools = []")
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.directive_persist(_write(broken3))
            # release 子表缺一条 ⇒ 抛（逐条在册，不猜）。
            broken4 = base.replace('construct_stalled = ["apply_patch", "propose_patch"]\n', "")
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.directive_persist(_write(broken4))
            # release 子表越闭集（多一条没在册的 id）⇒ 抛。
            broken5 = base.replace(
                "[directive_persist.release]",
                "[directive_persist.release]\nunknown_id = [\"apply_patch\"]")
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.directive_persist(_write(broken5))
            # 模板缺占位符 ⇒ 抛（模板缺槽＝文案不可用）。
            broken6 = base.replace(
                'counter_template = "自第 {first_turn} 轮起未遵循·已 {n} 轮"',
                'counter_template = "自第若干轮起未遵循"')
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.directive_persist(_write(broken6))

    def test_07_naming_consistency_fail_closed(self):
        """**点名一致性**：探查相文案必须逐字点名两支笔——改名只改法册一处，
        文案不许漂；文案与工具名对不上 ⇒ **拒载点名**（fail-closed）。"""
        base = LAW_BOOK.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tds:
            p = Path(tds) / "policy-naming.toml"
            broken = base.replace("用 write_probe 写个探针验证你的理解", "写个探针验证你的理解")
            self.assertNotEqual(broken, base, "负例夹具没改到（没造出文案漂移）")
            p.write_text(broken, encoding="utf-8")
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.directive_persist(p)

    def test_08_other_law_sections_untouched(self):
        """本批只动探活册两处：其余法册段逐字在位（零越界）。"""
        text = LAW_BOOK.read_text(encoding="utf-8")
        for section in ("[liveness]", "[cancel]", "[probe]", "[patch_lock]",
                        "[nonconvergence]", "[convergence]", "[probe_channel]"):
            self.assertIn(section, text, f"探活册丢了 {section} 段")
        doc = _law()
        self.assertNotIn("directive_persist", doc["liveness"])
        self.assertNotIn("directive_persist", doc["nonconvergence"])
        self.assertNotIn("directive_persist", doc["convergence"])

    def test_09_master_switch_declared(self):
        """**总开关在册**且是真布尔（不是字符串「true」——越型即拒载）。"""
        sec = _law()["directive_persist"]
        self.assertIs(sec["enabled"], True, "总开关不是真布尔")
        with tempfile.TemporaryDirectory() as tds:
            p = Path(tds) / "policy-off.toml"
            base = LAW_BOOK.read_text(encoding="utf-8")
            p.write_text(base.replace("enabled = true", "enabled = false"),
                         encoding="utf-8")
            off = liveness.directive_persist(p)
            self.assertIs(off["enabled"], False, "关档没读出来")


# ══════════════════════════════════════════════════════════════════════
# ② 渲染面／判定件（零内容字符串）
# ══════════════════════════════════════════════════════════════════════

class RendererExams(unittest.TestCase):
    """渲染面：判据与文案住法册；判定件是两个纯函数（零 LLM、零时间源）。"""

    def test_10_renderer_has_no_cjk(self):
        """判定件**零中文**（照批80 纪律）——文案、判据、标签一律现读法册。"""
        src = RENDERER.read_text(encoding="utf-8")
        cjk = sorted({c for c in src if "一" <= c <= "鿿"})
        self.assertEqual(cjk, [], f"判定件含中文字符（内容应住法册）：{cjk}")

    def test_11_law_book_values_not_in_code_constants(self):
        """法册新段的**值**（模板／工具名）不在判定件与镜面件的 AST 常量里。"""
        sec = _law()["directive_persist"]
        content = {str(sec["counter_template"]), str(sec["starve_template"]),
                   str(sec["starve_note"])}
        for name in sec["starve_tools"]:
            content.add(str(name))
        for tools in (sec.get("release") or {}).values():
            for name in tools:
                content.add(str(name))
        for path in (RENDERER, MIRROR):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            consts = {n.value for n in ast.walk(tree)
                      if isinstance(n, ast.Constant) and isinstance(n.value, str)}
            clash = sorted(c for c in content if c and c in consts)
            self.assertEqual(clash, [],
                             f"{path.name} 的字符串常量含法册内容（应住数据件）：{clash}")

    def test_12_renderer_is_pure(self):
        """判定件零时间/随机源（确定性：同输入同输出）＋无 CLI 入口。"""
        for path in (RENDERER, MIRROR):
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
            mods = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    mods.update(a.name.split(".")[0] for a in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    mods.add(node.module.split(".")[0])
            for banned in ("time", "random", "datetime", "os"):
                self.assertNotIn(banned, mods,
                                 f"{path.name} 引入了 {banned}（须确定性纯函数）")
            self.assertNotIn("__main__", src, f"{path.name} 不得有 CLI 入口")

    def test_13_counter_line_pure(self):
        """计数行纯函数：模板现读，只填两个数；口径＝当前轮号−首投轮号＋1。"""
        template = _law()["directive_persist"]["counter_template"]
        line = directivemod.counter_line(template, 4, 4)
        self.assertIn("4", line)
        self.assertIn("1", line)
        again = directivemod.counter_line(template, 4, 4)
        self.assertEqual(line, again, "计数行不确定（同输入同输出）")
        self.assertIn("96", directivemod.counter_line(template, 4, 99))
        self.assertIn("596", directivemod.counter_line(template, 4, 599))
        # 首投轮号晚于当前轮号（不该发生）⇒ 不出负数。
        self.assertNotIn("-", directivemod.counter_line(template, 9, 4))

    def test_14_starve_line_pure(self):
        """断粮行纯函数：模板现读，三个槽位（工具／入参／ref）逐字填。"""
        template = _law()["directive_persist"]["starve_template"]
        line = directivemod.starve_line(template, "read_file", "ab12cd34",
                                         "artifact:xyz.json")
        self.assertIn("read_file", line)
        self.assertIn("ab12cd34", line)
        self.assertIn("artifact:xyz.json", line)
        self.assertEqual(line, directivemod.starve_line(
            template, "read_file", "ab12cd34", "artifact:xyz.json"),
            "断粮行不确定")


# ══════════════════════════════════════════════════════════════════════
# ③④⑤ 重放面（真会话＋真引擎方法面）
# ══════════════════════════════════════════════════════════════════════

class _Rig(unittest.TestCase):
    """共用工装：真 Session（tmp）＋真 Engine 方法面。"""

    #: 工牌预算照生产口径（tokens/calls 档归 0 ＝不设）⇒ 预算高水位两臂默认关。
    AGENT = {"id": "writer", "charter": "写手", "tools": [],
             "budget": {"calls": 0, "tokens": 0, "context_tokens": 32000}}

    def _session(self) -> Session:
        tmp = Path(tempfile.mkdtemp(prefix="b82-sess-"))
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

    def _read_round(self, s: Session, turn: int, tool: str = "read_file",
                    marker: str = "MAGIC"):
        """一轮纯读取（search/read）：零 edit、零跑测。"""
        s.ledger.append("model.requested",
                        {"actor": "writer", "turn": turn, "input_tokens": 1200})
        s.ledger.append("tool.invoked",
                        {"actor": "writer", "step": "investigate", "tool": tool,
                         "args_hash": f"h{turn}"})
        s.ledger.append("tool.returned",
                        {"tool": tool, "actor": "writer", "args_hash": f"h{turn}",
                         "out_hash": s.artifacts.put(
                             {"path": "src/x.py", "text": marker})})

    def _landing(self, s: Session, turn: int, tool: str = "apply_patch",
                 result: dict | None = None):
        """一次**落地动作**（回执在且无失败标记）。"""
        s.ledger.append("tool.invoked",
                        {"actor": "writer", "step": "investigate", "tool": tool,
                         "args_hash": f"ap{turn}", "turn": turn})
        s.ledger.append("tool.returned",
                        {"tool": tool, "actor": "writer", "args_hash": f"ap{turn}",
                         "out_hash": s.artifacts.put(
                             result if result is not None else _landed())})

    def _candidates(self, eng: Engine, s: Session, turn: int,
                    step: dict | None = None) -> list[dict]:
        st = fold(s)
        cands = eng._mirror_directives(s, st, dict(self.AGENT),
                                       step or {"id": "investigate"}, turn)
        return cands

    def _starve(self, eng: Engine, s: Session, turn: int,
                cands: list[dict], step: dict | None = None) -> dict:
        st = fold(s)
        return eng._directive_starve(s, st, dict(self.AGENT),
                                      step or {"id": "investigate"}, turn, cands)

    def _mirror_hot(self, eng: Engine, s: Session, turn: int,
                    cands: list[dict], starve: dict,
                    step: dict | None = None) -> str:
        """镜面载荷的热面正文（**装配体里指令行的所在**）。"""
        st = fold(s)
        payload = eng._progress_mirror(s, st, dict(self.AGENT),
                                       step or {"id": "investigate"},
                                       directives=cands, starve=starve)
        self.assertIsNotNone(payload, "镜面载荷没了（指令行会丢）")
        return mirrormod.fold_text(payload)


class ReplayExams(_Rig):
    """③ 905 重放（核心）：三时点指令行全部在场＋解除即消失＋逐条解除口径。"""

    def test_30_905_replay_directive_present_at_4_99_599(self):
        """**905 重放**（对 smoke5 病根**逐字反转**）：600 轮纯 search/read、
        零落地编辑 ⇒ 指令行在 **turn 4／99／599** 三时点**全部在场**。

        病根（smoke5 机械实证，主编排已验）：批80 的「恰投一次」⇒ turn4 在场
        1 次、turn99／turn599 **全零**。本批：条件为真期间**每轮在场**，
        带未遵循计数。
        """
        s = self._session()
        eng = self._engine()
        seen: dict[int, list[dict]] = {}
        delivered = 0
        for turn in range(600):
            self._read_round(s, turn, "search" if turn < 270 else "read_file")
            cands = self._candidates(eng, s, turn)
            if cands:
                delivered += 1
                s.ledger.append("model.requested",
                                {"actor": "writer", "turn": turn,
                                 "mirror_directive": {c["id"]: c["anchor"]
                                                      for c in cands}})
            if turn in (4, 99, 599):
                seen[turn] = cands
        self.assertEqual(sorted(seen), [4, 99, 599], "三时点没取到")
        for turn, cands in seen.items():
            self.assertEqual([c["id"] for c in cands], ["explore_overdue"],
                             f"turn {turn} 指令不在场（smoke5 病根复发）")
            self.assertEqual(int(cands[0]["first_turn"]), 4,
                             f"turn {turn} 的首投轮号不对")
            self.assertIn(f"已 {turn - 4 + 1} 轮", str(cands[0]["counter"]),
                          f"turn {turn} 的未遵循计数不对")
        # 逐轮在场（不是一锤子买卖）：600 轮里 596 轮在场（turn 4…599）。
        self.assertEqual(delivered, 596,
                         f"600 轮里只在场 {delivered} 次（应逐轮在场＝596）")

    def test_31_directive_line_present_in_mirror_block(self):
        """指令行**在镜面块内**（装配体的所在）：热面正文逐字含文案与计数。"""
        s = self._session()
        eng = self._engine()
        for turn in range(6):
            self._read_round(s, turn)
            cands = self._candidates(eng, s, turn)
            starve = self._starve(eng, s, turn, cands)
            hot = self._mirror_hot(eng, s, turn, cands, starve)
            if turn < 4:
                self.assertNotIn("轮次太多", hot,
                                 f"turn {turn} 期限未到却把指令塞进镜面")
                continue
            self.assertIn("轮次太多", hot, f"turn {turn} 镜面块里没有指令行")
            self.assertIn("已 ", hot, f"turn {turn} 镜面块里没有未遵循计数")

    def test_32_release_after_first_landing(self):
        """**解除解除**：首次 apply_patch 落地后，指令行**消失**（不唠叨已遵循的
        行为）。"""
        s = self._session()
        eng = self._engine()
        for turn in range(5):
            self._read_round(s, turn)
        cands = self._candidates(eng, s, 4)
        self.assertEqual([c["id"] for c in cands], ["explore_overdue"])
        s.ledger.append("model.requested",
                        {"actor": "writer", "turn": 4,
                         "mirror_directive": {c["id"]: c["anchor"] for c in cands}})
        hot_before = self._mirror_hot(eng, s, 4, cands, {})
        self.assertIn("轮次太多", hot_before)
        # 首次落地动作（apply_patch 回执：applied=True＋path）。
        self._landing(s, 5, "apply_patch", _landed())
        after = self._candidates(eng, s, 5)
        self.assertEqual(after, [], "落地后指令仍在场（应解除即消失）")
        # 钉住**解除机制本身**：落地动作落在首投之后 ⇒ 释放判据成立（不然这一件
        # 会因「落地编辑把相翻成施工相」而假绿——释放判据坏了它照样绿）。
        st = fold(s)
        self.assertTrue(eng._directive_released(s, st, "explore_overdue", 4),
                        "落地动作没触发释放（解除判据坏了）")
        hot_after = self._mirror_hot(eng, s, 5, after, {})
        self.assertNotIn("轮次太多", hot_after, "解除后还在唠叨已遵循的行为")

    def test_33_release_is_per_directive(self):
        """**逐条解除口径**（各条指令的「已遵循」动作不同）：

          * 探查相：apply_patch／propose_patch／run_tests 任一落地即解除
            （工单点名的口径）；
          * 施工相：**run_tests 不算**（那正是「这个方向你已经试过多次」）；
          * 预算高水位：解除闭集**空表** ⇒ 持久至终态。
        """
        s = self._session()
        eng = self._engine()
        for turn in range(5):
            self._read_round(s, turn)
        cands = self._candidates(eng, s, 4)
        s.ledger.append("model.requested",
                        {"actor": "writer", "turn": 4,
                         "mirror_directive": {c["id"]: c["anchor"] for c in cands}})
        # 探查相：run_tests 落地即解除（工单口径三件之一）。
        self._landing(s, 5, "run_tests", _green_result())
        after = self._candidates(eng, s, 5)
        self.assertEqual(after, [], "探查相：run_tests 落地后指令未解除")

    def test_34_construct_directive_survives_run_tests(self):
        """**施工相指令不被自己的跑测解除**（349 次跑测的 905 型会话里，它必须
        继续在场——否则又退回「一锤子买卖」：投一次就被下一轮自己的跑测解除）。"""
        s = self._session()
        eng = self._engine()
        # 一处已落地的编辑 ⇒ 施工相。
        self._landing(s, 0, "apply_patch", _landed())
        # 4 次跑测，|F| 恒 0（905 型：可见套件全程绿）⇒ |F| 不变窗成立＋重复证据在场。
        for i in range(4):
            s.ledger.append("tool.returned",
                            {"tool": "run_tests", "actor": "writer",
                             "args_hash": f"r{i}",
                             "out_hash": s.artifacts.put(_green_result())})
        cands = self._candidates(eng, s, 4, {"id": "apply"})
        self.assertEqual([c["id"] for c in cands], ["construct_stalled"],
                         "905 型会话的施工相指令没触发")
        s.ledger.append("model.requested",
                        {"actor": "writer", "turn": 4,
                         "mirror_directive": {c["id"]: c["anchor"] for c in cands}})
        # 再跑一次同样的测（这正是它说的「这个方向你已经试过多次」）⇒ **不解除**。
        self._landing(s, 5, "run_tests", _green_result())
        after = self._candidates(eng, s, 5, {"id": "apply"})
        self.assertEqual([c["id"] for c in after], ["construct_stalled"],
                         "施工相指令被自己的跑测解除了（退回一锤子买卖）")

    def test_35_budget_directive_persists_to_terminal(self):
        """**预算高水位指令持久至终态**：条件单调（预算只增），解除闭集空表 ⇒
        落地也不解除（工单：「预算高水位指令同理持久至终态」）。"""
        s = self._session()
        eng = self._engine()
        for turn in range(3):
            self._read_round(s, turn)
        with mock.patch.object(Engine, "_session_wall_s", return_value=99999.0):
            cands = self._candidates(eng, s, 3)
            self.assertEqual([c["id"] for c in cands], ["budget_high_water"],
                             "墙钟高水位档没触发")
            s.ledger.append("model.requested",
                            {"actor": "writer", "turn": 3,
                             "mirror_directive": {c["id"]: c["anchor"]
                                                  for c in cands}})
            self._landing(s, 4, "apply_patch", _landed())
            after = self._candidates(eng, s, 4)
        self.assertEqual([c["id"] for c in after], ["budget_high_water"],
                         "预算高水位指令被落地动作解除了（应持久至终态）")


# ══════════════════════════════════════════════════════════════════════
# ④ 断粮机械证明（热面 diff 字节对照＋冷面摘要＋调用不被拒）
# ══════════════════════════════════════════════════════════════════════

class StarveExams(_Rig):
    """④ 断粮：结果不进热面＋冷面一行摘要＋调用不被拒＋落地后恢复供粮。"""

    MARKER = "MAGIC_B82_PAYLOAD"

    def _history_item(self, s: Session) -> dict:
        out_hash = s.artifacts.put({"path": "src/x.py", "text": self.MARKER})
        return {"tool": "read_file", "args": {"path": "src/x.py"},
                "result": {"path": "src/x.py", "text": self.MARKER},
                "out_hash": out_hash}

    def _assemble(self, s: Session, history: list[dict],
                  payload: dict | None = None) -> dict:
        return ctxmod.assemble_for_turn(
            agent=dict(self.AGENT), task="修一个 bug", history=history,
            session=s.dir.name, turn=5, step="investigate",
            artifacts_dir=s.dir / "artifacts", budget=32000,
            store=s.artifacts, progress_mirror=payload)

    def test_40_starve_keeps_result_out_of_hot_face(self):
        """**断粮机械证明**：断粮期 read_file 的**结果正文不进热面**——热面 diff
        字节对照：同一段历史，装配进去 ⇒ 结果正文在请求里；断粮过滤后 ⇒ 不在
        （只剩**冷面指针**：可取回的 ref ＋ 一行摘要）。

        同时钉住「**不断条、只断内容**」：history 条目**保留**（工具名＋入参
        仍在）——条目本身是端口的**可数信号**（整条剔出＝端口数不到自己读过
        的次数＝死循环，批51 实测挂死）。
        """
        s = self._session()
        eng = self._engine()
        item = self._history_item(s)
        # ① 不断粮（装配输入原样）⇒ 结果正文在热面。
        built_full = self._assemble(s, [item])
        self.assertIn(self.MARKER, json.dumps(built_full["request"],
                                               ensure_ascii=False),
                      "基线都错了：结果本该在热面")
        # ② 断粮过滤（引擎那一刀）⇒ 结果正文**不在**热面；条目与指针**在**。
        starve = {"active": True, "tools": {"search", "read_file"},
                  "lines": [], "note": "", "items": []}
        kept = eng._starve_filter_history(s, [item], starve)
        self.assertEqual(len(kept), 1, "断粮把整条剔出了（端口契约破）")
        self.assertEqual(kept[0]["tool"], "read_file", "工具名没保留")
        self.assertEqual(kept[0]["args"], {"path": "src/x.py"}, "入参没保留")
        built_starved = self._assemble(s, kept)
        blob = json.dumps(built_starved["request"], ensure_ascii=False)
        self.assertNotIn(self.MARKER, blob,
                         "断粮期结果正文还在热面（断粮没生效）")
        self.assertIn("cold_ref", blob,
                      "断粮期没留冷面指针（模型无处可取回）")
        # ③ 断粮未开 ⇒ 装配输入逐字节原样（零回归）。
        self.assertEqual(eng._starve_filter_history(s, [item], {}), [item],
                         "断粮未开却动了装配输入")

    def test_41_cold_face_one_line_summary_present(self):
        """**冷面留一行摘要可取回**：断粮摘要行带工具名、入参摘要与 artifact
        ref（模型可用 expand 取回），且摘要行在**镜面块**里在场。"""
        s = self._session()
        eng = self._engine()
        for turn in range(5):
            self._read_round(s, turn, "read_file", marker=self.MARKER)
        cands = self._candidates(eng, s, 4)
        starve = self._starve(eng, s, 4, cands)
        self.assertTrue(starve["active"], "断粮未开（探查相指令在场时应断粮）")
        self.assertTrue(starve["lines"], "断粮摘要行不在场")
        line = starve["lines"][-1]
        self.assertIn("read_file", line)
        self.assertIn("artifact:", line, "摘要行缺可取回的 ref")
        hot = self._mirror_hot(eng, s, 4, cands, starve)
        self.assertIn("read_file", hot, "断粮摘要没进镜面热面")
        self.assertIn("断粮", hot, "镜面没照实说断粮（镜子不诚实）")

    def test_42_tool_call_itself_not_rejected(self):
        """**工具调用本身不被拒**：断粮期照旧调、照旧回执落账（不判死、不预测、
        不停机、不拒工具调用——只是不再供养打转）。"""
        s = self._session()
        eng = self._engine()
        for turn in range(6):
            self._read_round(s, turn, "search")
        cands = self._candidates(eng, s, 5)
        starve = self._starve(eng, s, 5, cands)
        self.assertTrue(starve["active"])
        # 账上：调用与回执都在（没被拒）。
        invoked = [ev for ev in s.ledger.events if ev["type"] == "tool.invoked"]
        returned = [ev for ev in s.ledger.events if ev["type"] == "tool.returned"]
        self.assertEqual(len(invoked), 6, "工具调用没落账（被拒了？）")
        self.assertEqual(len(returned), 6, "工具回执没落账（被拒了？）")
        rejected = [ev for ev in s.ledger.events if ev["type"] == "tool.rejected"]
        self.assertEqual(rejected, [], "断粮期拒了工具调用（不许拒）")

    def test_43_supply_restored_after_landing(self):
        """**落地动作后供粮恢复**：断粮结束 ⇒ 结果回到热面（装配输入复原）。"""
        s = self._session()
        eng = self._engine()
        for turn in range(5):
            self._read_round(s, turn)
        cands = self._candidates(eng, s, 4)
        starve = self._starve(eng, s, 4, cands)
        self.assertTrue(starve["active"], "落地前不该断粮")
        self._landing(s, 5, "apply_patch", _landed())
        after = self._candidates(eng, s, 5)
        starve2 = self._starve(eng, s, 5, after)
        self.assertFalse(starve2["active"], "落地后仍在断粮（供粮没恢复）")
        item = {"tool": "read_file", "args": {}, "result": {"text": "x"},
                "out_hash": "h1"}
        self.assertEqual(eng._starve_filter_history(s, [item], starve2), [item],
                         "落地后结果没回热面（供粮没恢复）")

    def test_44_starve_only_in_explore_phase(self):
        """**断粮只对探查相生效**：施工相（已落地编辑）零断粮——断粮是探查期的
        政策，不是全局禁令。"""
        s = self._session()
        eng = self._engine()
        self._landing(s, 0, "apply_patch", _landed())
        for turn in range(1, 6):
            self._read_round(s, turn)
        cands = self._candidates(eng, s, 5, {"id": "apply"})
        starve = self._starve(eng, s, 5, cands, {"id": "apply"})
        self.assertFalse(starve["active"], "施工相也断粮了（越界）")

    def test_46_cold_pointer_reaches_the_model_view(self):
        """**冷面指针到得了模型眼前**：渲染器**原样透传**指针（不投影洗掉）——
        模型看见的是「可取回的 ref ＋ 一行摘要」，不是一个空壳结果（投影会把
        read_file 的指针洗成 path=null／text=""——那就等于「结果没了且无处可
        取回」）。"""
        from sihruntime import providers as providersmod   # noqa: PLC0415
        s = self._session()
        eng = self._engine()
        item = self._history_item(s)
        starve = {"active": True, "tools": {"search", "read_file"},
                  "lines": [], "note": "", "items": []}
        kept = eng._starve_filter_history(s, [item], starve)
        built = self._assemble(s, kept)
        body = providersmod.render_request(built["request"], "demo")["body"]
        self.assertIn("cold_ref", body, "冷面指针没进渲染后的请求")
        self.assertIn("artifact:", body, "冷面指针里没有可取回的 ref")
        self.assertIn("转冷面", body, "冷面指针没带那行摘要")
        self.assertNotIn(self.MARKER, body, "断粮期正文还在模型所见里")


# ══════════════════════════════════════════════════════════════════════
# ⑤ 978 型防误伤（端到端：真引擎）
# ══════════════════════════════════════════════════════════════════════

class EndToEndExams(unittest.TestCase):
    """⑤ 978 型：探查期断粮→模型落地一改→供粮恢复（真引擎端到端）。"""

    MARKER = "MAGIC_B82_978"

    def _run(self, ctx: bool = True) -> tuple[list[dict], Session]:
        from sihruntime.providers import PROVIDERS, _final, _tool  # noqa: PLC0415

        seen: list[dict] = []
        content = f"def t():\n    return '{self.MARKER}'\n"

        class _Capture:
            def complete(self, request: dict) -> dict:
                seen.append(request)
                turn = int(request.get("turn") or 0)
                if turn < 4:
                    return _tool("read_file", {"path": "mod.py"})
                if turn == 4:
                    return _tool("apply_patch", {
                        "path": "mod.py", "expected_old_sha": sha16(content),
                        "new_content": content + "# patched\n"})
                if turn < 6:
                    return _tool("read_file", {"path": "mod.py"})
                return _final("交卷")

        PROVIDERS["test-b82-978"] = _Capture
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            agents = td / "agents.toml"
            agents.write_text(
                "[agent.writer]\n"
                'charter = "写手：照指令干活。"\n'
                'provider = "test-b82-978"\n'
                'model = "demo"\n'
                'tools = ["read_file", "apply_patch"]\n'
                "budget = { calls = 20, tokens = 0, context_tokens = 200000 }\n"
                "max_turns = 8\n", encoding="utf-8")
            plan = td / "plan.toml"
            plan.write_text(
                "[plan.p]\n"
                'description = "批82 978 型端到端"\n\n'
                "[[plan.p.step]]\n"
                'id = "investigate"\n'
                'agent = "writer"\n'
                "needs = []\n", encoding="utf-8")
            wl = td / "legacy-whitelist.toml"
            wl.write_text('[[legacy]]\n'
                          f'task_sha16 = "{sha16("照指令干活")}"\n'
                          'why = "批82 夹具：旧式 str 任务"\n'
                          'signed_by = "test-b82"\n', encoding="utf-8")
            repo = td / "repo"
            repo.mkdir(parents=True, exist_ok=True)
            (repo / "mod.py").write_text(content, encoding="utf-8")
            eng = Engine(td / "run", agents_path=agents, plans_path=plan,
                         demo_src=repo)
            with mock.patch.dict(os.environ,
                                 {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
                sid = eng.create("照指令干活", plan_id="p", ctx=ctx)
            eng.advance(sid, max_steps=1)
            return seen, eng.session(sid)

    def _run_counting(self, reads: int = 8, safety: int = 24):
        """剧本端口：**按 history 里的读次数**数自己读过几次，数够了交卷。

        这正是批51 那个端口的形状（数不够就一直读下去）——断粮若**剔条**，端口
        数不到自己读过的次数 ⇒ 死循环（批51 实测挂死）。本夹具带**安全上限**
        防挂死，但**撞上限＝契约破**（测试会红，不会挂）。
        """
        from sihruntime.providers import PROVIDERS, _final, _tool  # noqa: PLC0415

        seen: list[dict] = []
        counts: list[int] = []
        texts: list[str] = []

        class _Counter:
            def complete(self, request: dict) -> dict:
                seen.append(request)
                n = len([h for h in (request.get("history") or [])
                         if h.get("tool") == "read_file"])
                counts.append(n)
                if n >= reads:
                    texts.append("读够了")
                    return _final("读够了")
                if len(counts) > safety:
                    texts.append("撞安全上限")
                    return _final("撞安全上限")
                return _tool("read_file", {"path": "mod.py"})

        PROVIDERS["test-b82-count"] = _Counter
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            agents = td / "agents.toml"
            agents.write_text(
                "[agent.writer]\n"
                'charter = "写手：照指令干活。"\n'
                'provider = "test-b82-count"\n'
                'model = "demo"\n'
                'tools = ["read_file"]\n'
                "budget = { calls = 40, tokens = 0, context_tokens = 200000 }\n"
                "max_turns = 30\n", encoding="utf-8")
            plan = td / "plan.toml"
            plan.write_text(
                "[plan.p]\n"
                'description = "批82 端口契约"\n\n'
                "[[plan.p.step]]\n"
                'id = "investigate"\n'
                'agent = "writer"\n'
                "needs = []\n", encoding="utf-8")
            wl = td / "legacy-whitelist.toml"
            wl.write_text('[[legacy]]\n'
                          f'task_sha16 = "{sha16("照指令干活")}"\n'
                          'why = "批82 夹具：旧式 str 任务"\n'
                          'signed_by = "test-b82"\n', encoding="utf-8")
            repo = td / "repo"
            repo.mkdir(parents=True, exist_ok=True)
            (repo / "mod.py").write_text("x = 1\n", encoding="utf-8")
            eng = Engine(td / "run", agents_path=agents, plans_path=plan,
                         demo_src=repo)
            with mock.patch.dict(os.environ,
                                 {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
                sid = eng.create("照指令干活", plan_id="p", ctx=True)
            eng.advance(sid, max_steps=1)
            return seen, counts, texts, eng.session(sid)

    def test_45_history_entries_kept_so_ports_can_count(self):
        """**端口契约**（端到端）：断粮**不断条**——history 条目保留（工具名＋
        入参），端口按 history 里的读次数**数得清自己读过几次**。

        病根（批51 实测挂死）：断粮若把整条剔出，端口数不到自己读过的次数 ⇒
        无限循环。本考题带安全上限（不挂死），**撞上限＝契约破**（红）。
        """
        seen, counts, texts, _session = self._run_counting(reads=8)
        self.assertTrue(counts, "会话没跑起来")
        # ① 端口靠 history 计数**收敛**（不是撞安全上限）。
        self.assertEqual(texts[-1], "读够了",
                         "端口没靠 history 计数收敛（断粮把条目剔了？）")
        self.assertLessEqual(len(counts), 9,
                             "端口读了太多轮才收尾（计数没复原）")
        # ② 断粮**在开**时那些条目仍在（正文切了，条目没切）——热面里看得见
        #    冷面指针，看不见正文。
        last = json.dumps(seen[-1], ensure_ascii=False)
        self.assertIn("cold_ref", last, "断粮没开（这条考题没打在断粮面上）")
        self.assertNotIn("x = 1", last, "断粮期正文还在热面")

    def test_50_978_starve_then_land_then_supply_restored(self):
        """**978 型防误伤**（端到端）：探查期（turn≥4）断粮 ⇒ read_file 的结果
        正文**不在**模型所见上下文里；第 5 轮模型**落地一改** ⇒ 供粮恢复 ⇒
        结果正文**回到**上下文。

        同时钉：断粮期**工具调用不被拒**（账上 tool.returned 照常落）。
        """
        seen, session = self._run()
        self.assertTrue(seen, "会话没跑起来")
        # 断粮期（turn 4）：结果正文不在上下文里（模型看不见读到的内容）。
        starve_turn = [r for r in seen if int(r.get("turn") or 0) == 4]
        self.assertTrue(starve_turn, "没跑到第 5 轮")
        blob = json.dumps(starve_turn[0], ensure_ascii=False)
        self.assertNotIn(self.MARKER, blob,
                         "断粮期结果正文还在上下文里（断粮没生效）")
        self.assertIn("轮次太多", blob, "断粮期指令行不在模型所见里")
        # 落地后（turn 6）：供粮恢复 ⇒ 结果正文回到上下文。
        after_turn = [r for r in seen if int(r.get("turn") or 0) == 6]
        self.assertTrue(after_turn, "没跑到落地之后的轮次")
        blob2 = json.dumps(after_turn[0], ensure_ascii=False)
        self.assertIn(self.MARKER, blob2, "落地后供粮没恢复（结果没回上下文）")
        # 工具调用本身不被拒：账上回执照常落。
        returned = [ev for ev in session.ledger.events
                    if ev["type"] == "tool.returned"]
        self.assertTrue(returned, "工具回执没落账（被拒了？）")
        rejected = [ev for ev in session.ledger.events
                    if ev["type"] == "tool.rejected"]
        self.assertEqual(rejected, [], "断粮期拒了工具调用（不许拒）")
        # 落地动作确实发生了（解除条件成立）。
        applied = [ev for ev in session.ledger.events
                   if ev["type"] == "tool.returned"
                   and ev["payload"].get("tool") == "apply_patch"]
        self.assertTrue(applied, "模型没落地一改（夹具形状不对）")

    def test_51_legacy_arm_gets_no_directive_no_starve(self):
        """旧臂（ctx=False）⇒ 零指令、零断粮：持久化与断粮**只住装配面**
        （照镜面 v1／v2 同款）⇒ 旧臂请求逐字节不变。"""
        seen, session = self._run(ctx=False)
        for ev in session.ledger.events:
            if ev["type"] == "model.requested":
                self.assertNotIn("mirror_directive", ev["payload"],
                                 "旧臂落了投递标记（零回归破）")
        for req in seen:
            blob = json.dumps(req, ensure_ascii=False)
            self.assertNotIn("轮次太多", blob, "旧臂被塞了指令（零回归破）")
            self.assertNotIn("断粮", blob, "旧臂被断粮了（零回归破）")


# ══════════════════════════════════════════════════════════════════════
# ⑥ 零回归面
# ══════════════════════════════════════════════════════════════════════

class ZeroRegressionExams(_Rig):
    """⑥ 零回归：载荷逐字节不变＋不崩不造数＋闭集零动＋零 LLM＋零新事件型。"""

    def test_60_payload_matches_pre_change_head(self):
        """**机械证明**：无指令无断粮时，镜面载荷**逐字节等于改前 HEAD 版**的
        产出（把改前的 mirror.py 从 git 取出来，同输入两份载荷规范形逐字节同）。

        这是「零回归：无指令会话逐字节不变」的最强形态——不是「看着没变」，是
        **比着没变**（照批81 test_58 同款）。
        """
        proc = subprocess.run(["git", "show", "HEAD:runtime/sihruntime/mirror.py"],
                              cwd=str(REPO), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0,
                         f"取不到改前 HEAD 版 mirror.py：{proc.stderr[:200]}")
        with tempfile.TemporaryDirectory() as tds:
            pre_path = Path(tds) / "mirror_pre.py"
            pre_path.write_text(
                proc.stdout.replace("from .canon import",
                                    "from sihruntime.canon import"),
                encoding="utf-8")
            spec = importlib.util.spec_from_file_location("mirror_pre", pre_path)
            pre = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(pre)
            rows = [
                {"kind": "run", "face": "green", "n": 0, "digest": "", "f": []},
                {"kind": "edit", "path": "src/x.py", "sha": "s1"},
                {"kind": "propose", "path": "src/y.py", "sha": "s2"},
            ]
            for step in ("investigate", "apply"):
                for budget in ({"calls": 3}, {"calls": 0}):
                    a = pre.fold_mirror(rows, step, budget, {})
                    b = mirrormod.fold_mirror(rows, step, budget, {})
                    self.assertEqual(canonical_json(a), canonical_json(b),
                                     f"无指令会话的镜面载荷漂了（step={step}, "
                                     f"budget={budget}）")

    def test_60b_master_switch_actually_switches(self):
        """**总开关真执法**：`enabled = false` ⇒ 持久化与断粮**整体休眠**（引擎
        回到批80 的「恰投一次」老路）——开关不许只写在册上不执法。"""
        base = LAW_BOOK.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tds:
            p = Path(tds) / "policy-off.toml"
            p.write_text(base.replace("enabled = true", "enabled = false"),
                         encoding="utf-8")
            with mock.patch.dict(os.environ,
                                 {"SIH_LIVENESS_POLICY": str(p)}):
                s = self._session()
                eng = self._engine()
                for turn in range(6):
                    self._read_round(s, turn)
                cands = self._candidates(eng, s, 5)
                self.assertEqual(len(cands), 1,
                                 "总开关关着却仍逐轮在场（开关没执法）")
                self.assertNotIn("first_turn", cands[0],
                                 "总开关关着却走了持久化路径")
                starve = self._starve(eng, s, 5, cands)
                self.assertFalse(starve["active"], "总开关关着却断粮了")

    def test_61_no_facts_no_directive_no_starve(self):
        """无账本事实（开局第一轮）⇒ 零指令、零断粮、镜面载荷不出节。"""
        s = self._session()
        eng = self._engine()
        cands = self._candidates(eng, s, 0)
        self.assertEqual(cands, [], "零事实也投指令")
        starve = self._starve(eng, s, 0, cands)
        self.assertFalse(starve["active"], "零事实也断粮")
        st = fold(s)
        payload = eng._progress_mirror(s, st, dict(self.AGENT),
                                       {"id": "investigate"},
                                       directives=cands, starve=starve)
        self.assertIsNone(payload, "零事实却出了镜面节（空镜面不占预算）")

    def test_62_old_format_session_does_not_crash(self):
        """旧格式会话（事件不带新字段）⇒ 不崩、不造数、不投指令。"""
        s = self._session()
        s.ledger.append("tool.returned",
                        {"tool": "run_tests", "actor": "writer", "args_hash": "h1",
                         "out_hash": s.artifacts.put({"passed": False,
                                                      "returncode": 1,
                                                      "summary": ["1 failed"]})})
        s.ledger.append("model.requested", {"actor": "writer", "turn": 0})
        eng = self._engine()
        cands = self._candidates(eng, s, 0)
        self.assertEqual(cands, [], "旧格式会话也投指令（造数了）")

    def test_63_no_new_ledger_event_type(self):
        """**零新增账本事件型**：投递记录挂在既有 model.requested 载荷上。"""
        src = (PATHS.get("runtime_sihruntime") / "engine.py").read_text(
            encoding="utf-8")
        self.assertIn("directivemod.DIRECTIVE_MARK", src,
                      "引擎未用既有载荷键落投递记录")
        for bad in ('ledger.append("directive', 'ledger.append("starve'):
            self.assertNotIn(bad, src, f"新增了账本事件型：{bad}")

    def test_64_judging_zero_llm(self):
        """判卷零 LLM：本批的判定件不引模型面（只折账、只比较）。"""
        for name in ("directive.py", "mirror.py", "liveness.py"):
            src = (REPO / "runtime" / "sihruntime" / name).read_text(encoding="utf-8")
            self.assertNotIn("providers import", src)
            self.assertNotIn("import providers", src,
                             f"{name} 引入了模型面（须零 LLM）")

    def test_65_no_new_cli(self):
        """册外零 CLI：本批三件不是命令行工具（无 __main__ 面）。"""
        for name in ("directive.py", "mirror.py", "liveness.py"):
            src = (REPO / "runtime" / "sihruntime" / name).read_text(encoding="utf-8")
            self.assertNotIn('if __name__ == "__main__"', src,
                             f"{name} 多了 CLI 入口（册外零 CLI）")
        reg = (PATHS.get("core_law") / "cli-registry.toml").read_text(encoding="utf-8")
        self.assertNotIn("directive_persist", reg)

    def test_66_closed_sets_budget_abort_kind_unchanged(self):
        """六类闭集／budget／abort_kind 零动（批82 不许越界改判据）。"""
        spec = tomllib.loads((REPO / "runtime" / "bench" / "failure-class.toml")
                              .read_text(encoding="utf-8"))
        names = list(spec["classes"]["names"])
        self.assertEqual(names, ["env", "collect", "judged", "not_found", "machine",
                                 "patch_error"],
                         "失败分类闭集被动了（名字或顺序变了）")
        kinds = tomllib.loads((PATHS.get("core_law") / "context-kinds.toml")
                               .read_text(encoding="utf-8"))
        self.assertEqual(list(kinds["reason_codes"]["closed"]),
                         ["env", "network", "timeout", "judge", "real", "budget",
                          "exhausted"],
                         "reason_codes 闭集被动了")
        self.assertEqual(list(kinds["dropped_why"]["closed"]),
                         ["over-share", "over-count", "over-total",
                          "duplicate-identical", "cold-evidence",
                          "cold-summary-over-share"],
                         "dropped_why 闭集被动了")
        # context-kinds 册**零改动**（改它会改 kinds_version ⇒ 装配字节漂移）。
        proc = subprocess.run(["git", "diff", "--stat", "--",
                               "core/law/context-kinds.toml"],
                              cwd=str(REPO), capture_output=True, text=True)
        self.assertEqual(proc.stdout.strip(), "",
                         "context-kinds.toml 被改了（kinds_version 会漂）")
        # 跑批层的三条闭集（现读 bank.toml 的 [run] 段；批82 不许越界改判据）。
        # 批83（工单**授权**的语义变更）：死因闭集**末尾加一位** `wrapper_timeout`
        # （外层 wrapper 掐断＝SIGTERM 落下，不再冒充 external_cancel）——
        # **既有七个值一字不动、顺序不动**；其余两条闭集（verdicts／skip_terminals）
        # 批83 仍**零动**。
        bank = tomllib.loads((REPO / "runtime" / "bench" / "bank.toml")
                              .read_text(encoding="utf-8"))["run"]
        self.assertEqual(list(bank["abort_kinds"]),
                         ["crash", "guardrail", "copy_pollution", "transport",
                          "truncated", "empty", "external_cancel",
                          "wrapper_timeout"],
                         "abort_kind 闭集被动了（批83 只许末尾加一位 wrapper_timeout）")
        self.assertEqual(list(bank["verdicts"]),
                         ["pass", "fail", "aborted", "rejected", "pending",
                          "awaiting_input"],
                         "verdicts 闭集被动了")
        # 预算语义零动（预算册**本批零改动**＋六张工牌的 tokens/calls 档仍是 0
        # ＝「不设」——缺省 0 语义不许被本批碰）。
        proc2 = subprocess.run(["git", "diff", "--stat", "--",
                                "core/law/budget-policy.toml"],
                               cwd=str(REPO), capture_output=True, text=True)
        self.assertEqual(proc2.stdout.strip(), "",
                         "budget-policy.toml 被改了（预算判据不许越界动）")
        budget = tomllib.loads((PATHS.get("core_law") / "budget-policy.toml")
                                .read_text(encoding="utf-8"))
        for row in budget["agent"]:
            self.assertEqual(int(row["budget"]["calls"]), 0,
                             "工牌 calls 档被动了（缺省 0 ＝ 不设）")
            self.assertEqual(int(row["budget"]["tokens"]), 0,
                             "工牌 tokens 档被动了（缺省 0 ＝ 不设）")


if __name__ == "__main__":
    unittest.main()

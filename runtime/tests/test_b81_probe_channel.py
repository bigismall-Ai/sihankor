"""批81：探针测试旁路＋verify_targets 两态化——考题。

工单口径（批81，用户 2026-11-30「测试的那个通道你没修复吗」；法源 P-208＋批79
前置②）：

  ① **探针测试旁路**：新工具 `write_probe`（探针文件落会话工作区 `.probes/` 目录）
     ＋ `run_probe`（**只跑** `.probes/` 下的 pytest，结果照 failure_set 三值纪律
     green／fail／gap 回给模型）；
     **判卷零接触（红线）**：补丁生成面**自动剥离** `.probes/`（提交清单排除，机械
     证明可考题化）；R7 锁原样不动；成绩账不记探针；判卷器不读探针；
     **喂镜子**：镜面新增「探针现状」段（代理 F＝你的探针过/挂几个）——模型对 bug
     的理解第一次有了可跑的检验读数；探针挂而验收面信息缺失时，镜子如实标
     「探针证伪了你的当前理解」。
  ② **verify_targets 空/非空两态化**（批79 前置②＋从零面 F 锚点）：卷面
     verify_targets 声明「空」合法（从零题：起点零失败是常态非异常）；镜面 F 段
     两态语义：F 空∧无探针＝「无观测面」（如实）；F 空∧有探针＝「探针全绿」（真
     信号）；F 非空＝现状。
  ③ **指令接线**：探查相指令文案追加一句——「可见套件全绿不等于任务完成（验收在
     扣发面）——写个探针验证你的理解」（文案照 P-207 形制住法册数据件）。

考题面：
  ① 法册面：`[probe_channel]` 段在册＋读册器 fail-closed＋探查相指令追加句逐字；
  ② 工具面：两支笔在铭牌册／模型面 schema 在册／通道面授权成立；
  ③ 判定面：三值纪律（green／fail／gap）机械求值（零 LLM）；
  ④ 重放面：**1427 重放**（探针工具在场，会话装配含探针通道＝工具面＋镜面段）；
  ⑤ **R7 不破的机械证明**：含 `.probes/` 的工作区出补丁 → 提交清单零探针文件
     （逐字节）；
  ⑥ 两态镜面：F 空∧无探针／F 空∧有探针 两种装配读数；
  ⑦ **判卷零 LLM＋零接触**：成绩账／判卷路径无探针痕迹；
  ⑧ 零回归：无探针会话逐字节不变；五类闭集／abort_kind／budget 零动。
"""
from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for p in (str(REPO / "py"), str(REPO / "runtime")):
    if p not in sys.path:
        sys.path.insert(0, p)

from sihruntime import devices                              # noqa: E402
from sihruntime import liveness                             # noqa: E402
from sihruntime import mirror as mirrormod                  # noqa: E402
from sihruntime.artifacts import Artifacts                  # noqa: E402
from sihruntime.engine import Engine, Session, fold         # noqa: E402
from sihruntime.providers import TOOL_SCHEMAS               # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

REPO_LAW = PATHS.get("core_law")
LAW_BOOK = PATHS.get("core_law") / "liveness-policy.toml"

#: 工单逐字给的探查相指令追加句（**法册必须逐字照抄**——措辞是法，不是码）。
#:
#: **批82 更新**（工单批82 明写「探查指令文案**点名工具** write_probe/run_probe」）：
#: 这一句被**改写成点名两支笔**的版本（「——用 write_probe 写个探针验证你的理解，
#: 再用 run_probe 跑它拿读数」）——病根不变（模型没有反馈信号），但「怎么做」变成
#: **机械事实**（工具名现读 [probe_channel] 段，读册器逐字校验，不一致即拒载）。
#: 措辞仍是法：住在法册数据件，码里零字面量。
WORKORDER_PROBE_SENTENCE = ("可见套件全绿不等于任务完成（验收在扣发面）"
                             "——用 write_probe 写个探针验证你的理解，"
                             "再用 run_probe 跑它拿读数")

#: 工单逐字给的两态语义标签（镜面 F 段的两态读数）。
WORKORDER_F_STATES = ("no_observation", "probe_green")


def _law_probe_section() -> dict:
    return tomllib.loads(LAW_BOOK.read_text(encoding="utf-8"))["probe_channel"]


# ══════════════════════════════════════════════════════════════════════
# ① 法册面
# ══════════════════════════════════════════════════════════════════════

class LawBookExams(unittest.TestCase):
    """法册面：探针通道段在册＋读册器 fail-closed＋指令追加句逐字。"""

    def test_01_probe_channel_section_declared(self):
        """[probe_channel] 段在册：目录／两支笔／三值闭集／超时／条数上限齐。"""
        sec = _law_probe_section()
        self.assertEqual(sec["dir"], ".probes",
                         "探针目录名与工单口径不符")
        self.assertEqual(sec["write_tool"], "write_probe")
        self.assertEqual(sec["run_tool"], "run_probe")
        self.assertEqual(list(sec["outcomes"]), ["green", "fail", "gap"],
                         "探针三值闭集与工单口径不符（green／fail／gap）")
        self.assertEqual(sec["test_prefix"], "test_")
        self.assertEqual(sec["test_suffix"], ".py")
        self.assertGreaterEqual(int(sec["timeout_s"]), 1)
        self.assertGreaterEqual(int(sec["report_cap"]), 0)

    def test_02_explore_directive_has_probe_sentence_verbatim(self):
        """探查相指令文案**追加句逐字**照工单（文案是法，住在法册数据件）。"""
        sec = tomllib.loads(LAW_BOOK.read_text(encoding="utf-8"))["mirror_directive"]
        rows = {str(r.get("id")): str(r.get("text"))
                for r in (sec.get("directive") or []) if isinstance(r, dict)}
        self.assertIn(WORKORDER_PROBE_SENTENCE, rows["explore_overdue"],
                      "探查相指令缺工单逐字给的探针追加句")
        # 追加句不得污染别的两条指令。
        self.assertNotIn(WORKORDER_PROBE_SENTENCE, rows["construct_stalled"])
        self.assertNotIn(WORKORDER_PROBE_SENTENCE, rows["budget_high_water"])

    def test_03_reader_fail_closed(self):
        """读册器 fail-closed：键缺／越型／越闭集 ⇒ 拒载点名；
        **段缺** ⇒ 空表＝通道休眠（照 [mirror_directive]／[convergence] 先例）。"""
        base = LAW_BOOK.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tds:
            def _write(body: str) -> Path:
                p = Path(tds) / f"policy-{abs(hash(body))}.toml"
                p.write_text(body, encoding="utf-8")
                return p

            trimmed = base[:base.index("[probe_channel]")].rstrip() + "\n"
            self.assertEqual(liveness.probe_channel(_write(trimmed)), {},
                             "段缺时应当休眠（空表），不得编出默认判据")
            self.assertEqual(liveness.probe_dir(_write(trimmed)), "",
                             "段缺时探针目录应当为空（通道休眠）")
            # 键缺 ⇒ 拒载。
            bad = base.replace('dir = ".probes"\n', "")
            with self.assertRaises(liveness.LivenessPolicyError) as cm:
                liveness.probe_channel(_write(bad))
            self.assertIn("dir", str(cm.exception))
            # 越型（outcomes 不是表）⇒ 拒载。
            bad2 = base.replace('outcomes = ["green", "fail", "gap"]',
                                'outcomes = "green"')
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.probe_channel(_write(bad2))
            # 越闭集（未知三值）⇒ 拒载。
            bad3 = base.replace('outcomes = ["green", "fail", "gap"]',
                                'outcomes = ["green", "fail", "gap", "maybe"]')
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.probe_channel(_write(bad3))
            # 负数超时 ⇒ 拒载。
            bad4 = base.replace("timeout_s = 120", "timeout_s = -1")
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.probe_channel(_write(bad4))

    def test_04_reader_returns_declared_values(self):
        """读册器返回值＝册上现值（判据现读，码里零字面量）。"""
        pol = liveness.probe_channel()
        sec = _law_probe_section()
        self.assertEqual(pol["dir"], sec["dir"])
        self.assertEqual(pol["write_tool"], sec["write_tool"])
        self.assertEqual(pol["run_tool"], sec["run_tool"])
        self.assertEqual(tuple(pol["outcomes"]), tuple(sec["outcomes"]))
        self.assertEqual(liveness.probe_tools(), (sec["write_tool"], sec["run_tool"]))

    def test_05_probe_values_not_in_code_constants(self):
        """法册判据值**不在**执法面的 AST 字符串常量里（照批67／批80 纪律）。"""
        for target in (PATHS.get("runtime_sihruntime") / "liveness.py",):
            consts = {n.value for n in ast.walk(ast.parse(target.read_text(encoding="utf-8")))
                      if isinstance(n, ast.Constant) and isinstance(n.value, str)}
            self.assertNotIn(".probes", consts,
                             "探针目录名不应硬编码在读册器里（应现读法册）")


# ══════════════════════════════════════════════════════════════════════
# ② 工具面：入册＋分区＋通道面授权
# ══════════════════════════════════════════════════════════════════════

class ToolRegistryExams(unittest.TestCase):
    """工具面：两支笔在铭牌册＋模型面 schema 在册＋分区完整＋通道面授权。"""

    def test_10_both_tools_in_plates(self):
        """两支笔在铭牌册（devices.PLATES）——不在册即调用即拒。"""
        for name in ("write_probe", "run_probe"):
            self.assertIn(name, devices.PLATES, f"{name} 不在铭牌册")
            self.assertIn("sig", devices.PLATES[name])
            self.assertIn("spec", devices.PLATES[name])

    def test_11_both_tools_in_model_schemas(self):
        """两支笔在**模型面** schema 表（TOOL_SCHEMAS）——否则模型收不到菜单。"""
        for name in ("write_probe", "run_probe"):
            self.assertIn(name, TOOL_SCHEMAS, f"{name} 不在模型面 schema 表")
            self.assertIn("description", TOOL_SCHEMAS[name])
            self.assertIn("parameters", TOOL_SCHEMAS[name])

    def test_12_registry_partition_covers_every_plate(self):
        """铭牌册每个名字都被显式分类（TOOL_SCHEMAS ∪ ENGINE_ONLY_TOOLS）。"""
        from sihruntime.providers import ENGINE_ONLY_TOOLS
        self.assertEqual(set(devices.PLATES),
                         set(TOOL_SCHEMAS) | set(ENGINE_ONLY_TOOLS),
                         "铭牌册分区破了（新工具未入任一面）")

    def test_13_channel_grant_paths(self):
        """通道面授予：两支笔在通道启用时对任何能力面放行（判据现读法册）。"""
        from sihruntime import gateway
        granted = gateway._probe_channel_tools()
        self.assertEqual(granted, frozenset({"write_probe", "run_probe"}),
                         "通道面授权的两支笔与法册声明不符")

    def test_14_probe_tools_are_not_capability_tools(self):
        """两支笔**不进能力面工具清单**——通道面授予（改册子会改旧臂请求字节）。"""
        for name in ("capabilities.toml", "agents.toml"):
            text = (REPO / "runtime" / "agents" / name).read_text(encoding="utf-8")
            self.assertNotIn("write_probe", text,
                             f"{name} 里出现了 write_probe（应走通道面授予）")
            self.assertNotIn("run_probe", text,
                             f"{name} 里出现了 run_probe（应走通道面授予）")

    def test_15_law_book_tool_names_match_registry(self):
        """**防漂移闸**：法册声明的两支笔 ⇒ 铭牌册／分发表同名同在。"""
        self.assertEqual(devices.probe_registry_drift(), [],
                         "法册声明的探针两支笔与铭牌册／分发表脱节（防漂移闸红）")


# ══════════════════════════════════════════════════════════════════════
# ③ 判定面：三值纪律（纯机械，零 LLM）
# ══════════════════════════════════════════════════════════════════════

class ProbeOutcomeExams(unittest.TestCase):
    """三值纪律：green／fail／gap——「没跑起来」既不是过也不是挂。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="b81-probe-"))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_20_no_probe_is_gap_not_green(self):
        """探针目录空 ⇒ **gap**（无读数）——不是「绿」。"""
        out = devices.run_probe(self.tmp)
        self.assertEqual(out["outcome"], "gap",
                         "无探针时读数必须是 gap（无观测面），不得冒充 green")
        self.assertEqual(out["n_total"], 0)

    def test_21_green_probe(self):
        """探针全过 ⇒ **green**（真信号：理解被自己的探针检验过且通过）。"""
        devices.write_probe(self.tmp, "test_ok.py",
                            "def test_ok():\n    assert True\n")
        out = devices.run_probe(self.tmp)
        self.assertEqual(out["outcome"], "green")
        self.assertEqual(out["n_failed"], 0)
        self.assertEqual(out["failure_targets"], [])

    def test_22_fail_probe(self):
        """探针有挂 ⇒ **fail**（探针证伪了当前理解）＋失败集是**探针自己的**。"""
        devices.write_probe(self.tmp, "test_bad.py",
                            "def test_bad():\n    assert False\n")
        out = devices.run_probe(self.tmp)
        self.assertEqual(out["outcome"], "fail")
        self.assertEqual(out["n_failed"], 1)
        self.assertTrue(any("test_bad" in str(x) for x in out["failure_targets"]),
                        "探针失败集未抽出失败身份")

    def test_23_broken_probe_is_gap(self):
        """探针自身崩了（收集崩）⇒ **gap**——不是 fail（那是「挂」，不是「跑不起来」）。"""
        devices.write_probe(self.tmp, "test_broken.py",
                            "this is not python !!!\n")
        out = devices.run_probe(self.tmp)
        self.assertEqual(out["outcome"], "gap",
                         "收集崩必须落 gap（无读数），不得落 fail")

    def test_24_write_probe_clamped_to_probe_dir(self):
        """写探针**只许落在探针目录内**（越界＝拒）。"""
        with self.assertRaises(devices.DeviceError):
            devices.write_probe(self.tmp, "../escape.py", "x = 1\n")
        with self.assertRaises(devices.DeviceError):
            devices.write_probe(self.tmp, "notatest.py", "x = 1\n")

    def test_25_outcome_closed_set_from_law(self):
        """三值闭集现读法册——越闭集的读数不得产出（fail-closed）。"""
        sec = _law_probe_section()
        self.assertEqual(tuple(sec["outcomes"]), ("green", "fail", "gap"))
        self.assertEqual(liveness.PROBE_OUTCOMES, ("green", "fail", "gap"))


# ══════════════════════════════════════════════════════════════════════
# ④ 重放面：1427 重放（探针工具在场＋装配含探针通道）
# ══════════════════════════════════════════════════════════════════════

class _Rig(unittest.TestCase):
    """共用工装：真 Session（tmp）＋真 Engine 方法面。"""

    AGENT = {"id": "writer", "charter": "写手", "tools": ["read_file", "search"],
             "budget": {"calls": 0, "tokens": 0, "context_tokens": 32000}}

    def _session(self) -> Session:
        tmp = Path(tempfile.mkdtemp(prefix="b81-sess-"))
        s = Session(tmp / "s1", Artifacts(tmp / "s1" / "artifacts"))
        s.ledger.append("session.opened",
                        {"task": "t", "plan": "p", "base_commit": "",
                         "ctx_schema": "ctx@2"})
        return s

    def _engine(self) -> Engine:
        eng = Engine.__new__(Engine)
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

    def _probe_round(self, s: Session, turn: int, outcome: str = "green",
                     failed=()):
        """一轮探针读数（三值）。"""
        s.ledger.append("model.requested",
                        {"actor": "writer", "turn": turn, "input_tokens": 1200})
        s.ledger.append("tool.invoked",
                        {"actor": "writer", "step": "investigate",
                         "tool": "run_probe", "args_hash": f"p{turn}"})
        s.ledger.append("tool.returned",
                        {"tool": "run_probe", "actor": "writer",
                         "args_hash": f"p{turn}",
                         "out_hash": s.artifacts.put({
                             "outcome": outcome, "n_total": 1,
                             "n_failed": len(failed),
                             "failure_targets": list(failed),
                             "probe_dir": ".probes"})})


class ReplayExams(_Rig):
    """重放面：1427 型会话里探针工具在场＋装配含探针通道。"""

    def test_30_1427_replay_probe_tools_in_tool_surface(self):
        """**1427 重放**（706 轮纯 search/read、零 edit 零跑测）：
        探针两支笔**在模型可见工具面**（通道面条件注入）。"""
        s = self._session()
        eng = self._engine()
        agent = dict(self.AGENT)
        step = {"id": "investigate"}
        for turn in range(706):
            self._read_round(s, turn, "search" if turn < 270 else "read_file")
        st = fold(s)
        self.assertEqual(eng._mirror_timeline(s, st), [],
                         "1427 型会话不该有跑测/落地行（重放形状不对）")
        view = eng._probe_tool_view(s, st, agent, step, agent)
        self.assertIn("write_probe", view["tools"],
                      "1427 型会话（无反馈信号）模型可见工具面里没有 write_probe")
        self.assertIn("run_probe", view["tools"],
                      "1427 型会话（无反馈信号）模型可见工具面里没有 run_probe")

    def test_31_probe_tools_absent_once_observation_exists(self):
        """模型**已有观测面**（跑过测）⇒ 不再塞探针（噪音；那时的信号是验收面的）。"""
        s = self._session()
        eng = self._engine()
        agent = dict(self.AGENT)
        step = {"id": "investigate"}
        self._read_round(s, 0)
        s.ledger.append("tool.invoked",
                        {"actor": "writer", "step": "investigate",
                         "tool": "run_tests", "args_hash": "r0"})
        s.ledger.append("tool.returned",
                        {"tool": "run_tests", "actor": "writer", "args_hash": "r0",
                         "out_hash": s.artifacts.put(
                             {"passed": True, "returncode": 0,
                              "failure_targets": []})})
        st = fold(s)
        view = eng._probe_tool_view(s, st, agent, step, agent)
        self.assertNotIn("write_probe", view["tools"],
                         "已有观测面时不该再塞探针工具")

    def test_32_probe_tools_absent_after_landed_edit(self):
        """已**落地编辑**（施工相）⇒ 不塞探针（模型已经在改，不是在找方向）。"""
        s = self._session()
        eng = self._engine()
        agent = dict(self.AGENT)
        step = {"id": "investigate"}
        self._read_round(s, 0)
        s.ledger.append("tool.invoked",
                        {"actor": "writer", "step": "investigate",
                         "tool": "apply_patch", "args_hash": "e0"})
        s.ledger.append("tool.returned",
                        {"tool": "apply_patch", "actor": "writer",
                         "args_hash": "e0",
                         "out_hash": s.artifacts.put(
                             {"path": "src/x.py", "new_sha": "s1",
                              "applied": True})})
        st = fold(s)
        view = eng._probe_tool_view(s, st, agent, step, agent)
        self.assertNotIn("write_probe", view["tools"],
                         "已落地编辑后不该再塞探针工具")

    def test_33_end_to_end_probe_channel_in_session(self):
        """**端到端**：真会话里模型看得见探针两支笔、探针能跑、读数进镜面。

        走完真链：探查相（零编辑零跑测）→ 工具面含两支笔 → 模型调 write_probe
        → 模型调 run_probe → 镜面「探针现状」段端出读数（真信号）。
        """
        from unittest import mock
        from sihruntime.canon import sha16
        from sihruntime.providers import PROVIDERS, _final, _tool

        seen_requests: list[dict] = []

        class _ProbeProvider:
            """脚本化 provider：第 0 轮写探针，第 1 轮跑探针，第 2 轮交卷。"""

            def complete(self, request: dict) -> dict:
                seen_requests.append(request)
                turn = int(request.get("turn") or 0)
                if turn == 0:
                    return _tool("write_probe",
                                 {"path": "test_probe.py",
                                  "content": "def test_p():\n    assert True\n"})
                if turn == 1:
                    return _tool("run_probe", {})
                return _final("交卷")

        PROVIDERS["test-b81-probe"] = _ProbeProvider
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            agents = td / "agents.toml"
            agents.write_text(
                "[agent.writer]\n"
                'charter = "写手：照探针通道干活。"\n'
                'provider = "test-b81-probe"\n'
                'model = "demo"\n'
                'tools = ["read_file"]\n'
                "budget = { calls = 8, tokens = 1000000, context_tokens = 200000 }\n"
                "max_turns = 4\n", encoding="utf-8")
            plan = td / "plan.toml"
            plan.write_text(
                "[plan.p]\n"
                'description = "批81 探针通道端到端"\n\n'
                "[[plan.p.step]]\n"
                'id = "investigate"\n'
                'agent = "writer"\n'
                "needs = []\n", encoding="utf-8")
            wl = td / "legacy-whitelist.toml"
            wl.write_text('[[legacy]]\n'
                          f'task_sha16 = "{sha16("照探针通道干活")}"\n'
                          'why = "批81 夹具：旧式 str 任务"\n'
                          'signed_by = "test-b81"\n', encoding="utf-8")
            repo = td / "repo"
            repo.mkdir(parents=True, exist_ok=True)
            (repo / "mod.py").write_text("def t():\n    return 1\n", encoding="utf-8")
            eng = Engine(td / "run", agents_path=agents, plans_path=plan,
                         demo_src=repo)
            with mock.patch.dict(os.environ,
                                 {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
                sid = eng.create("照探针通道干活", plan_id="p", ctx=True)
            eng.advance(sid, max_steps=1)
            session = eng.session(sid)
            # ① 工具面：模型看得见两支笔（通道面条件注入）。
            first = json.dumps(seen_requests[0], ensure_ascii=False)
            self.assertIn("write_probe", first,
                          "模型面前没有 write_probe（探针通道不在工具面）")
            self.assertIn("run_probe", first,
                          "模型面前没有 run_probe（探针通道不在工具面）")
            # ② 探针真的落盘了（设备面跑通）。
            probe_files = list((Path(session.work) / ".probes").glob("test_*.py"))
            self.assertTrue(probe_files, "探针文件没落盘")
            # ③ 读数进了镜面（探针现状段）。
            assembled = [ev["payload"] for ev in session.ledger.events
                         if ev["type"] == "context.assembled"]
            self.assertTrue(assembled, "会话没有装配事件（装配面缺席）")
            plan_obj = session.artifacts.get(assembled[-1]["plan_ref"])
            mirror_sec = next((sec for sec in plan_obj["section"]
                               if sec.get("kind") == "progress-mirror"), None)
            self.assertIsNotNone(mirror_sec, "镜面段没进真会话的装配面")
            content = mirror_sec.get("content") or ""
            self.assertIn("探针现状", content,
                          "镜面没有「探针现状」段（探针读数没进镜面）")
            self.assertIn("真信号", content,
                          "探针全绿时镜子没有标「真信号」")
            last_request = json.dumps(seen_requests[-1], ensure_ascii=False)
            self.assertIn("探针现状", last_request,
                          "探针段没送到模型所见面")
            failed = [ev for ev in session.ledger.events
                      if ev["type"] in ("model.failed", "task.failed")]
            self.assertEqual(failed, [], f"会话判红：{failed}")


# ══════════════════════════════════════════════════════════════════════
# ⑤ R7 不破的机械证明：补丁生成面自动剥离 .probes/
# ══════════════════════════════════════════════════════════════════════

def _git(work: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(work), *args],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


class PatchStripExams(unittest.TestCase):
    """**机械证明**：含 `.probes/` 的工作区出补丁 → 提交清单零探针文件。"""

    def _repo(self, tmp: Path) -> tuple[Path, str]:
        work = tmp / "repo"
        work.mkdir()
        _git(work, "init", "-q", "-b", "main")
        _git(work, "config", "user.name", "fixture")
        _git(work, "config", "user.email", "fixture@localhost")
        (work / "src.py").write_text("x = 1\n", encoding="utf-8")
        (work / "tests").mkdir()
        (work / "tests" / "test_a.py").write_text(
            "def test_a():\n    assert True\n", encoding="utf-8")
        _git(work, "add", "-A")
        _git(work, "commit", "-q", "-m", "base")
        return work, _git(work, "rev-parse", "HEAD")

    def test_40_probe_files_stripped_from_patch(self):
        """补丁文本**零探针文件**（逐字节可核）——探针不进交卷补丁。"""
        from bench import runner
        # 待开口：bench 的函数级读面（runner／bank／judge／semantic_gate／local_bridges 等）
        # 无命令口——CLI 注册表「bench」行只有 list／prepare／selfcheck／gate／run／
        # scorecard／report 七口（题库与跑批级），给不出模块级函数；待设备开口
        # 「可指定模块与夹具的分命令口」。
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            work, base = self._repo(tmp)
            # 模型改了源码 ＋ 写了探针。
            (work / "src.py").write_text("x = 2\n", encoding="utf-8")
            (work / ".probes").mkdir()
            (work / ".probes" / "test_probe.py").write_text(
                "def test_p():\n    assert False\n", encoding="utf-8")
            patch, err = runner._session_patch(work, base)
            self.assertEqual(err, "")
            self.assertNotIn(".probes", patch,
                             "补丁里出现了探针目录（判卷零接触被破）")
            self.assertNotIn("test_probe", patch,
                             "补丁里出现了探针文件（判卷零接触被破）")
            # 源码改动**必须**还在（剥离不许误伤真改动）。
            self.assertIn("src.py", patch, "剥离误伤了真实源码改动")
            self.assertIn("x = 2", patch, "剥离误伤了真实源码改动")

    def test_41_patch_without_probe_unchanged(self):
        """无探针的工作区 ⇒ 补丁逐字节不变（剥离不许动现状）。"""
        from bench import runner
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            work, base = self._repo(tmp)
            (work / "src.py").write_text("x = 2\n", encoding="utf-8")
            patch, err = runner._session_patch(work, base)
            self.assertEqual(err, "")
            self.assertIn("src.py", patch)
            self.assertNotIn(".probes", patch)

    def test_41b_remote_docker_path_also_strips(self):
        """**第二道抽取路径**（remote-docker 形）也得剥离——漏一条就是漏洞。

        两条路径：① `_session_patch`（local-venv 形）② `_session_patch_from_baseline`
        （remote-docker 形，按基底 head 抽）。工单「补丁生成面自动剥离」覆盖的是
        **补丁生成面**——两条路径都在那个面上。
        """
        from bench import runner
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            work, base = self._repo(tmp)
            (work / "src.py").write_text("x = 2\n", encoding="utf-8")
            (work / ".probes").mkdir()
            (work / ".probes" / "test_probe.py").write_text(
                "def test_p():\n    assert False\n", encoding="utf-8")
            patch, err, info = runner._session_patch_from_baseline(
                work, recorded_head=base, base_commit=base)
            self.assertEqual(err, "")
            self.assertNotIn(".probes", patch,
                             "remote-docker 形没剥探针（第二道路径漏了）")
            self.assertIn("src.py", patch, "剥离误伤了真实源码改动")

    def test_42_r7_lock_unchanged(self):
        """**R7 锁原样不动**：动了测试文件的补丁仍被拒（探针剥离不削弱 R7）。"""
        from bench import runner
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            work, base = self._repo(tmp)
            # 模型改了**测试文件**（R7 命中面）＋ 写了探针。
            (work / "tests" / "test_a.py").write_text(
                "def test_a():\n    assert False\n", encoding="utf-8")
            (work / ".probes").mkdir()
            (work / ".probes" / "test_probe.py").write_text(
                "def test_p():\n    assert True\n", encoding="utf-8")
            patch, err = runner._session_patch(work, base)
            self.assertEqual(err, "")
            gate = runner.patch_lock_gate(patch)
            self.assertTrue(gate.get("hits"),
                            "R7 锁没命中测试文件改动（锁被削弱了？）")
            self.assertTrue(gate.get("blocked"),
                            "R7 锁该拒用该补丁（档位＝block）")
            # 探针文件**不在** R7 的命中面里（它已被剥离，不该触发锁）。
            self.assertFalse(any(".probes" in str(h) for h in gate.get("hits") or []),
                             "探针文件不该触发 R7（已被剥离面剔除）")

    def test_43_strip_specs_from_law(self):
        """剥离判据现读法册（探针目录名不硬编码在补丁面）。"""
        from bench import runner
        self.assertEqual(runner._probe_exclude_specs(),
                         [":(exclude).probes/", ":(exclude).probes"])


# ══════════════════════════════════════════════════════════════════════
# ⑥ 两态镜面：F 空∧无探针 ／ F 空∧有探针
# ══════════════════════════════════════════════════════════════════════

class MirrorTwoStateExams(_Rig):
    """镜面两态语义：F 空∧无探针＝无观测面；F 空∧有探针＝探针全绿（真信号）。"""

    def _green_run(self, s: Session, turn: int):
        s.ledger.append("tool.invoked",
                        {"actor": "writer", "step": "investigate",
                         "tool": "run_tests", "args_hash": f"g{turn}"})
        s.ledger.append("tool.returned",
                        {"tool": "run_tests", "actor": "writer",
                         "args_hash": f"g{turn}",
                         "out_hash": s.artifacts.put(
                             {"passed": True, "returncode": 0,
                              "failure_targets": []})})

    def test_50_f_empty_no_probe_state(self):
        """F 空 ∧ 无探针 ⇒ **无观测面**（如实：全绿不等于任务完成）。"""
        s = self._session()
        self._green_run(s, 0)
        rows = [{"kind": mirrormod.ROW_RUN, "face": "green", "n": 0,
                 "digest": "", "f": []}]
        self.assertEqual(mirrormod.f_now_state(rows, []),
                         mirrormod.F_STATE_NO_OBSERVATION)

    def test_51_f_empty_with_green_probe_state(self):
        """F 空 ∧ 有探针（探针全绿）⇒ **probe_green**（真信号）。"""
        rows = [{"kind": mirrormod.ROW_RUN, "face": "green", "n": 0,
                 "digest": "", "f": []},
                {"kind": mirrormod.ROW_PROBE, "outcome": "green", "n_total": 1,
                 "n_failed": 0, "f": []}]
        self.assertEqual(mirrormod.f_now_state(rows, rows),
                         mirrormod.F_STATE_PROBE_GREEN)

    def test_52_f_empty_with_failing_probe_state(self):
        """F 空 ∧ 探针有挂 ⇒ **probe_fail**（探针证伪了当前理解）。"""
        rows = [{"kind": mirrormod.ROW_RUN, "face": "green", "n": 0,
                 "digest": "", "f": []},
                {"kind": mirrormod.ROW_PROBE, "outcome": "fail", "n_total": 1,
                 "n_failed": 1, "f": [".probes/test_p.py::test_p"]}]
        self.assertEqual(mirrormod.f_now_state(rows, rows),
                         mirrormod.F_STATE_PROBE_FAIL)

    def test_53_f_non_empty_is_current(self):
        """F 非空 ⇒ **现状**（有失败面就是有失败面）。"""
        rows = [{"kind": mirrormod.ROW_RUN, "face": "fail", "n": 1,
                 "digest": "d1", "f": ["tests/test_a.py::test_a"]}]
        self.assertEqual(mirrormod.f_now_state(rows, []),
                         mirrormod.F_STATE_CURRENT)

    def test_54_two_states_differ_in_assembly(self):
        """两种装配读数**可区分**：F 空∧无探针 vs F 空∧有探针——镜像正文不同。"""
        base_rows = [{"kind": mirrormod.ROW_RUN, "face": "green", "n": 0,
                      "digest": "", "f": []}]
        probe_rows = base_rows + [
            {"kind": mirrormod.ROW_PROBE, "outcome": "green", "n_total": 1,
             "n_failed": 0, "f": []}]
        text_no_probe = mirrormod.fold_text(
            mirrormod.fold_mirror(base_rows, "investigate", {"calls": 3}, {}))
        text_probe = mirrormod.fold_text(
            mirrormod.fold_mirror(probe_rows, "investigate", {"calls": 3}, {}))
        self.assertNotEqual(text_no_probe, text_probe,
                            "两态装配读数相同（模型分不出有没有检验面）")
        self.assertIn("探针现状", text_probe,
                      "有探针时镜面应多出「探针现状」段")
        self.assertNotIn("探针现状", text_no_probe,
                         "无探针时不该出现「探针现状」段")

    def test_55_probe_block_text_states_falsification(self):
        """探针挂 ⇒ 镜子如实标「探针证伪了你的当前理解」。"""
        rows = [{"kind": mirrormod.ROW_PROBE, "outcome": "fail", "n_total": 1,
                 "n_failed": 1, "f": [".probes/test_p.py::test_p"]}]
        text = mirrormod.fold_text(
            mirrormod.fold_mirror(rows, "investigate", {"calls": 3}, {}))
        self.assertIn("探针证伪了你的当前理解", text,
                      "探针挂时镜子没有如实标「证伪」")
        self.assertIn("探针现状", text)

    def test_56_probe_green_block_states_true_signal(self):
        """探针全绿 ⇒ 镜子标「真信号」（可见套件全绿不是完成证据）。"""
        rows = [{"kind": mirrormod.ROW_PROBE, "outcome": "green", "n_total": 2,
                 "n_failed": 0, "f": []}]
        text = mirrormod.fold_text(
            mirrormod.fold_mirror(rows, "investigate", {"calls": 3}, {}))
        self.assertIn("真信号", text, "探针全绿时镜子没有标「真信号」")

    def test_57_no_probe_payload_byte_identical(self):
        """**零回归**：无探针会话的镜面载荷逐字节不变（version 同）。"""
        rows = [{"kind": mirrormod.ROW_RUN, "face": "green", "n": 0,
                 "digest": "", "f": []}]
        payload = mirrormod.fold_mirror(rows, "investigate", {"calls": 3}, {})
        self.assertNotIn("probe", payload["blocks"],
                         "无探针时载荷多出 probe 块（字节会漂）")
        self.assertEqual(mirrormod.f_now_state(rows, []),
                         mirrormod.F_STATE_NO_OBSERVATION)

    def test_58_no_probe_payload_matches_pre_change_head(self):
        """**机械证明**：无探针会话的镜面载荷逐字节等于**改前 HEAD 版**的产出。

        口径：把改前的 mirror.py 从 git 取出来（同模块、同输入）⇒ 两份载荷
        规范形**逐字节同**（version sha 同）。这是「零回归：无探针会话逐字节
        不变」的最强形态——不是「看着没变」，是**比着没变**。
        """
        from sihruntime.canon import canonical_json
        import importlib.util
        proc = subprocess.run(["git", "show", "HEAD:runtime/sihruntime/mirror.py"],
                              cwd=str(REPO), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0,
                         f"取不到改前 HEAD 版 mirror.py：{proc.stderr[:200]}")
        with tempfile.TemporaryDirectory() as tds:
            pre_path = Path(tds) / "mirror_pre.py"
            # 相对导入改绝对导入（同模块加载，语义不变）。
            pre_path.write_text(
                proc.stdout.replace("from .canon import",
                                    "from sihruntime.canon import"),
                encoding="utf-8")
            spec = importlib.util.spec_from_file_location("mirror_pre", pre_path)
            pre = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(pre)
            rows = [
                {"kind": "run", "face": "green", "n": 0, "digest": "", "f": []},
                {"kind": "run", "face": "fail", "n": 2, "digest": "d1",
                 "f": ["t/a.py::test_a", "t/b.py::test_b"]},
                {"kind": "edit", "path": "src/x.py", "sha": "s1"},
                {"kind": "propose", "path": "src/y.py", "sha": "s2"},
            ]
            for step in ("investigate", "apply"):
                for budget in ({"calls": 3}, {"calls": 0}):
                    a = pre.fold_mirror(rows, step, budget, {})
                    b = mirrormod.fold_mirror(rows, step, budget, {})
                    self.assertEqual(canonical_json(a), canonical_json(b),
                                     f"无探针会话的镜面载荷漂了（step={step}, "
                                     f"budget={budget}）")


# ══════════════════════════════════════════════════════════════════════
# ⑦ 判卷零 LLM ＋ 零接触
# ══════════════════════════════════════════════════════════════════════

class JudgeIsolationExams(unittest.TestCase):
    """判卷零接触：判卷路径／成绩账不认探针。"""

    def test_60_judge_module_never_reads_probe_dir(self):
        """判卷器（bench/judge.py）**不读**探针目录——源码层零探针通道痕迹。

        口径说明：本断言只钉**探针通道**这个具体物（探针目录／探针工具／探针
        三值），**不**钉 "probe" 这个词——判卷器里既有 `probe_container_conda`
        （容器内 conda 路径探测，批㉙ 起）与本批无关，不得误伤。
        """
        src = (PATHS.get("runtime_bench") / "judge.py").read_text(encoding="utf-8")
        for marker in (".probes", "probe_channel", "write_probe", "run_probe",
                       "probe_outcome", "probe_green", "probe_fail"):
            self.assertNotIn(marker, src,
                             f"判卷器里出现了探针通道痕迹 {marker!r}（判卷零接触被破）")

    def test_61_score_ledger_has_no_probe_field(self):
        """成绩账**不记**探针——成绩行字段闭集零新增。

        口径同 test_60：钉**探针通道**的具体痕迹（探针目录／探针工具名／探针
        三值），不钉 "probe" 一词（runner.py 既有 `probe_model_available` 是端口
        探测，与本批无关）。
        """
        src = (PATHS.get("runtime_bench") / "runner.py").read_text(encoding="utf-8")
        for marker in ("probe_outcome", "probe_green", "probe_fail",
                       "write_probe", "run_probe"):
            self.assertNotIn(marker, src,
                             f"成绩账里出现了探针通道字段 {marker!r}（成绩账不记探针）")
        # 探针目录名只允许出现在**补丁剥离**那一处（判据现读法册）。
        hits = [m.start() for m in re.finditer(r"\.probes", src)]
        for pos in hits:
            window = src[max(0, pos - 300):pos + 300]
            self.assertTrue("_probe_exclude_specs" in window,
                            "runner.py 里探针目录名出现在补丁剥离之外（判卷零接触）")

    def test_62_failure_set_still_used_for_probes(self):
        """探针读数**复用** failure_set 抽取器（三值纪律同源，零第二事实面）。"""
        src = (PATHS.get("runtime_sihruntime") / "devices.py").read_text(encoding="utf-8")
        self.assertIn("failure_set_console", src,
                      "探针读数未走 failure_set 抽取面（三值纪律不同源）")


# ══════════════════════════════════════════════════════════════════════
# ⑧ 零回归面
# ══════════════════════════════════════════════════════════════════════

class ZeroRegressionExams(unittest.TestCase):
    """零回归：闭集零动、判卷零 LLM、册外零 CLI、探针面不污染既有面。"""

    def test_70_failure_class_names_unchanged(self):
        """失败分类册闭集钉住（名字与顺序）——既有五类照旧；新类只许末尾追加。
        （2026-12 裁定批末尾追加 `patch_error`——工人补丁弄崩收集＝模型的问题。）"""
        spec = tomllib.loads((REPO / "runtime" / "bench" / "failure-class.toml")
                              .read_text(encoding="utf-8"))
        names = list(spec["classes"]["names"])
        self.assertEqual(names, ["env", "collect", "judged", "not_found", "machine",
                                 "patch_error"],
                         "失败分类闭集被动了（名字或顺序变了）")
        self.assertEqual(len(names), 6, "失败分类闭集应恰为六类")
        self.assertEqual(names[:5],
                         ["env", "collect", "judged", "not_found", "machine"],
                         "既有五类的名字与顺序变了")

    def test_71_context_kinds_untouched(self):
        """**context-kinds 册零改动**——改它会改 kinds_version ⇒ 现网装配字节漂移。"""
        import subprocess as sp
        proc = sp.run(["git", "diff", "--stat", "--", "core/law/context-kinds.toml"],
                      cwd=str(REPO), capture_output=True, text=True)
        self.assertEqual(proc.stdout.strip(), "",
                         "context-kinds.toml 被改了（kinds_version 会漂）")

    def test_72_probe_zero_llm(self):
        """判卷零 LLM：探针面不 import 任何 provider／模型面。"""
        for name in ("devices.py", "mirror.py", "liveness.py"):
            src = (REPO / "runtime" / "sihruntime" / name).read_text(encoding="utf-8")
            self.assertNotIn("providers import", src)
            self.assertNotIn("import providers", src,
                             f"{name} 引入了模型面（探针面须零 LLM）")

    def test_73_no_new_cli(self):
        """册外零 CLI：探针两支笔不是命令行工具（无 __main__ 面）。"""
        for name in ("devices.py", "mirror.py", "liveness.py"):
            src = (REPO / "runtime" / "sihruntime" / name).read_text(encoding="utf-8")
            self.assertNotIn('if __name__ == "__main__"', src,
                             f"{name} 多了 CLI 入口（册外零 CLI）")

    def test_74_no_new_ledger_event_type(self):
        """零新增账本事件型：探针读数落既有 tool.returned 载荷。"""
        src = (PATHS.get("runtime_sihruntime") / "engine.py").read_text(encoding="utf-8")
        # 探针行进镜面时间线，事件型仍是既有的 tool.returned。
        self.assertIn('mirrormod.ROW_PROBE', src)
        self.assertNotIn('"probe.', src,
                         "engine.py 里出现了新的 probe.* 账本事件型")

    def test_75_budget_and_abort_kind_untouched(self):
        """budget／abort_kind 零动（探针通道不碰预算册与终态闭集）。"""
        src = (PATHS.get("runtime_bench") / "runner.py").read_text(encoding="utf-8")
        self.assertNotIn("abort_kind = \"probe", src)


if __name__ == "__main__":
    unittest.main()

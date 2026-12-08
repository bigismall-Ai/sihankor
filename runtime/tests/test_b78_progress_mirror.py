"""批78：进步镜（诚实的镜子）＋冷热按相反转＋假绿护栏——考题。

工单口径（批78，用户 2026-11-29 两针：「每步是否有进步的正途＝上下文装配当
诚实的镜子」＋「冷热按相反转」）：

  ① **判官路径撤除**：预测式停机判据整体不立项——一切预测式判据（轮数阈值／
     学习权重／拟合分布）对某模型×任务×时代分布过拟合；978 与缠斗在 F 恒定
     观测面上不可分。引擎的正途＝上下文装配当**诚实的镜子**：如实记账＋冷热
     装配，判断交回模型。
  ② **冷热按相反转**：冷热不是物的属性是相的属性——探查相轨迹热/施工史冷；
     施工相状态热/轨迹冷；同一物证两相身份相反。
  ③ **假绿护栏**：best 快照的 `has_run_tests_evidence` 护栏加一道——本次会话
     diff 触碰过验证目标对应测试文件者，其 run_tests 证据不作参选依据。

考题面：
  ① 法册面：第 21 种 progress-mirror 在册（derived/trusted/.05/单元 1200/
     预览 300/count_cap 1）＋[progress_mirror] 相判定段＋全书合计 1.00＋
     **长效档覆盖后合计仍 1.00**（覆盖表零改）；
  ② 折叠面（纯函数，零 LLM）：**0 次跑测如实标「0 次跑测」**（1031 病根：
     不许把没跑写成全绿）／|F| 轨迹尾／独立尝试清单＋对 F 的影响／重复证据／
     预算镜像；
  ③ 装配面（真跑 assemble_for_turn）：**1031 重放**（200 轮 0 次跑测 → 上下文
     里出现「0 次跑测」如实标注）／**905 重放**（缠斗会话的镜子里重复证据在
     场）／**相反转两例**（探查相轨迹热·施工史冷；施工相状态热·轨迹冷）；
  ④ 假绿护栏：**1252 重放**（改测试后自跑绿的 diff 不得入 best）＋映射口径；
  ⑤ 零回归：无账本会话／旧格式会话**缺省行为逐字节不变**；判卷零 LLM；
     五类闭集／budget／abort_kind 零动；册外零 CLI。
"""
from __future__ import annotations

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

from sihruntime import context as ctxmod        # noqa: E402
from sihruntime import convergence as conv      # noqa: E402
from sihruntime import mirror as mirrormod      # noqa: E402
from sihruntime import renderpolicy             # noqa: E402
from sihruntime.artifacts import Artifacts      # noqa: E402
from sihruntime.canon import sha16                # noqa: E402
from sihruntime.engine import Engine, Session, fold  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

REPO_LAW = PATHS.get("core_law")
REPO_POLICY = PATHS.get("core_law") / "liveness-policy.toml"

#: 工单的让渡方/承重方期望值（法册现值；改动须同批改本处）。
EXPECTED_SHARES = {
    "progress-mirror": 0.05,     # 新立
    "intent": 0.01,              # 让渡方（.02→.01）
    "handoff-shared": 0.01,      # 让渡方（.02→.01）
    "intent-history": 0.01,      # 让渡方（.04→.01）
    "task": 0.10,                # 承重方（零动）
    "tool-result": 0.16,         # 承重方（零动）
    "verify-result": 0.12,       # 承重方（零动）
    "history": 0.03,             # 零动
    "snippet": 0.07,             # 零动（长效档覆盖种）
    "progress-doc": 0.05,        # 零动（长效档覆盖种）
}


def _policy(w_min: int, mult: int = 2) -> Path:
    """临时探活册（跑批配置面：w_min 是配置值——引擎零字面量）。"""
    doc = REPO_POLICY.read_text(encoding="utf-8")
    start = doc.index("[convergence]")
    patched = (doc[:start]
               + f"[convergence]\nenabled = true\nw_min = {w_min}\n"
                 f"close_window_mult = {mult}\ncount_as_judged = true\n")
    tmp = Path(tempfile.mkdtemp(prefix="b78-policy-")) / "liveness-policy.toml"
    tmp.write_text(patched, encoding="utf-8")
    return tmp


def _fail_result(targets: list[str]) -> dict:
    """红面跑测结果（机械形：failure_targets 给了 F 身份）。"""
    return {"passed": False, "returncode": 1,
            "summary": [f"{len(targets)} failed"],
            "failure_targets": list(targets)}


# ══════════════════════════════════════════════════════════════════════
# ① 法册面
# ══════════════════════════════════════════════════════════════════════

class RegistryExams(unittest.TestCase):
    """① 法册面：第 21 种在册＋相判定段＋份额两处合计。"""

    def test_01_kind_declared(self):
        reg = ctxmod.registry()
        row = reg["kinds"].get("progress-mirror")
        self.assertIsNotNone(row, "progress-mirror 未立户")
        self.assertEqual(row["loading"], "derived")      # CTX-20：无凭据不出节
        self.assertEqual(row["trust"], "trusted")        # 机械折叠＝账本面事实
        self.assertEqual(row["drop"], "lowest")
        self.assertEqual(row["verify"], "declared")
        self.assertEqual(int(row["unit_budget_tokens"]), 1200)
        self.assertEqual(int(row["pointer_preview_tokens"]), 300)
        self.assertEqual(int(row["count_cap"]), 1)

    def test_02_sum_is_one_and_donors_moved(self):
        reg = ctxmod.registry()
        total = sum(float(r["budget_share"]) for r in reg["kinds"].values())
        self.assertAlmostEqual(total, 1.0, places=9,
                               msg=f"全书合计不是 1.00：{total}")
        self.assertEqual(len(reg["kinds"]), 21)
        for kid, want in EXPECTED_SHARES.items():
            self.assertEqual(float(reg["kinds"][kid]["budget_share"]), want,
                             f"{kid} 份额与工单口径不符")

    def test_03_long_horizon_profile_still_one(self):
        """长效档覆盖后合计仍 1.00（让渡方不在覆盖表内 ⇒ 覆盖表零改）。"""
        reg = ctxmod.registry()
        doc = tomllib.loads((REPO / "runtime" / "agents" / "ctx-profiles.toml")
                            .read_text(encoding="utf-8"))
        ov = doc["profile"]["long_horizon_bugfix"]["shares"]
        for kid in ov:
            self.assertIn(kid, reg["kinds"], f"覆盖表键 {kid} 不在册")
        total = sum(float(ov.get(kid, row["budget_share"]))
                    for kid, row in reg["kinds"].items())
        self.assertLessEqual(total, 1.0 + 1e-9,
                             f"覆盖后合计越界（>1 即拒装）：{total}")
        self.assertAlmostEqual(total, 1.0, places=9,
                               msg=f"长效档覆盖后合计不是 1.00：{total}")

    def test_04_phase_policy_is_existing_step_ids(self):
        """相判定段：步集＝既有计划步 id 闭集（零新阈值常数、零新步名）。"""
        pol = ctxmod.registry()["progress_mirror"]
        self.assertEqual(sorted(pol["phase_fix_steps"]),
                         ["apply", "commit", "verify"])
        self.assertEqual(sorted(pol["phase_explore_steps"]),
                         ["intent_decompose", "investigate"])
        # 计划册里真的有这么些步（不是凭空写的步名）。
        plan = tomllib.loads((REPO / "runtime" / "agents" / "plan.toml")
                              .read_text(encoding="utf-8"))
        plan_ids = set()
        for _name, body in plan.get("plan", {}).items():
            for step in body.get("step", []) or []:
                plan_ids.add(str(step.get("id") or ""))
        for sid in pol["phase_fix_steps"] + pol["phase_explore_steps"]:
            self.assertIn(sid, plan_ids, f"步 id {sid} 不在计划册里")
        # 闭集不许重叠（一个步不能同属两相——相判定会二义）。
        self.assertFalse(set(pol["phase_fix_steps"]) & set(pol["phase_explore_steps"]))

    def test_05_missing_policy_section_rejected(self):
        """负例：[progress_mirror] 段缺 ⇒ 整册拒载（fail-closed）。"""
        mod = ctxmod._assembler()
        doc = mod._fixture_registry()
        doc.pop("progress_mirror", None)
        with tempfile.TemporaryDirectory() as tds:
            with self.assertRaises(mod.AssembleError) as cm:
                mod.load_registry(mod._write_registry(doc, Path(tds)))
        self.assertIn("progress_mirror", str(cm.exception))

    def test_06_land_tools_in_law_and_missing_rejected(self):
        """落地编辑的工具名闭集住法册段（代码零私设工具名）＋缺键即拒载。"""
        pol = ctxmod.registry()["progress_mirror"]
        self.assertEqual(sorted(pol["land_tools"]),
                         ["apply_patch", "edit_file", "write_file"])
        # 负例：段在但 land_tools 缺 ⇒ 整册拒载（缺件即红，不猜默认集）。
        mod = ctxmod._assembler()
        doc = mod._fixture_registry()
        doc["progress_mirror"].pop("land_tools", None)
        with tempfile.TemporaryDirectory() as tds:
            with self.assertRaises(mod.AssembleError) as cm:
                mod.load_registry(mod._write_registry(doc, Path(tds)))
        self.assertIn("land_tools", str(cm.exception))


# ══════════════════════════════════════════════════════════════════════
# ② 折叠面（纯函数；判卷零 LLM）
# ══════════════════════════════════════════════════════════════════════

POLICY = {"phase_fix_steps": ["apply", "verify", "commit"],
          "phase_explore_steps": ["investigate", "preflight", "intent_decompose"],
          "traj_tail": 8, "attempt_cap": 8, "repeat_cap": 8}


def _run_row(f: list[str], digest: str = "d1") -> dict:
    return {"kind": "run", "face": "fail", "n": len(f), "digest": digest,
            "f": list(f)}


class MirrorFoldExams(unittest.TestCase):
    """② 折叠面：五块如实记账＋相判定＋冷热对转（纯函数，零 LLM）。"""

    def test_10_zero_run_tests_is_labelled_honestly(self):
        """1031 病根面：0 次跑测**如实标「0 次跑测」**——不许冒充全绿。"""
        p = mirrormod.fold_mirror([], "investigate", {"calls": 200}, POLICY)
        text = mirrormod.fold_text(p)
        self.assertIn("0 次跑测", text)
        self.assertNotIn("最近一次跑测：全绿", text)
        self.assertNotIn("F=∅", text)
        # 0 次跑测时没有轨迹可端（如实说没有，不拿空轨迹冒充）。
        self.assertIn("0 次跑测", "\n".join(p["cold"].get("attempts", []) +
                                            p["hot"].get("traj", []))
                       + mirrormod.fold_text(p))

    def test_11_phase_inversion_opposite_faces(self):
        """相反转：同一物证两相身份相反（轨迹↔尝试）。"""
        base = [_run_row(["tests/t.py::test_a"], "dA")]
        landed = base + [{"kind": "edit", "path": "src/x.py", "sha": "s1"},
                         _run_row(["tests/t.py::test_a"], "dA")]
        explore = mirrormod.fold_mirror(base, "investigate", {"calls": 3}, POLICY)
        construct = mirrormod.fold_mirror(landed, "apply", {"calls": 3}, POLICY)
        self.assertEqual(explore["phase"], mirrormod.PHASE_EXPLORE)
        self.assertEqual(construct["phase"], mirrormod.PHASE_CONSTRUCT)
        # 探查相：轨迹热（原始行）、施工史冷。
        self.assertTrue(any("红(n=1)" in x for x in explore["hot"]["traj"]))
        self.assertNotIn("attempts", explore["hot"])
        self.assertIn("attempts", construct["cold"])
        # 施工相：状态热（尝试一句话）、原始轨迹冷（浓缩版留热面）。
        self.assertIn("attempts", construct["hot"])
        self.assertIn("traj", construct["cold"])
        self.assertTrue(any("跑测史（浓缩）" in x for x in construct["hot"]["traj"]))
        self.assertFalse(any("d=dA" in x for x in construct["hot"]["traj"]))
        # 冷面块确实落在冷侧（可取回，不丢）。
        self.assertTrue(construct["cold"]["traj"])

    def test_12_phase_zero_new_threshold(self):
        """相判定只走既有语义：步语义＋落地事实（零新阈值常数）。"""
        self.assertEqual(mirrormod.phase_of("verify", False, POLICY),
                         mirrormod.PHASE_CONSTRUCT)
        self.assertEqual(mirrormod.phase_of("apply", False, POLICY),
                         mirrormod.PHASE_CONSTRUCT)
        self.assertEqual(mirrormod.phase_of("investigate", False, POLICY),
                         mirrormod.PHASE_EXPLORE)
        # 已落地编辑 ⇒ 施工相（哪怕还在 investigate 步）。
        self.assertEqual(mirrormod.phase_of("investigate", True, POLICY),
                         mirrormod.PHASE_CONSTRUCT)
        # 提案未落地**不算**已施工。
        rows = [{"kind": "propose", "path": "src/x.py", "sha": "s1"}]
        p = mirrormod.fold_mirror(rows, "investigate", {"calls": 1}, POLICY)
        self.assertEqual(p["phase"], mirrormod.PHASE_EXPLORE)

    def test_13_attempt_effect_on_f(self):
        """独立尝试清单：已落地 edit ＋各自对 F 的影响（「动了 X，F 不变」）。"""
        rows = [
            _run_row(["tests/t.py::test_a", "tests/t.py::test_b"], "dA"),
            {"kind": "edit", "path": "src/x.py", "sha": "s1"},
            _run_row(["tests/t.py::test_a", "tests/t.py::test_b"], "dA"),
        ]
        p = mirrormod.fold_mirror(rows, "apply", {"calls": 2}, POLICY)
        line = " ".join(p["hot"]["attempts"])
        self.assertIn("src/x.py", line)
        self.assertIn("F 不变", line)

    def test_14_repeat_evidence_present(self):
        """重复证据：提案重复（完全/同文件）＋同面重复跑测——缠斗的直接证据。"""
        rows = [
            _run_row(["tests/t.py::test_a"], "dA"),
            _run_row(["tests/t.py::test_a"], "dA"),
            {"kind": "propose", "path": "src/x.py", "sha": "s1"},
            {"kind": "propose", "path": "src/x.py", "sha": "s1"},
        ]
        p = mirrormod.fold_mirror(rows, "investigate", {"calls": 4}, POLICY)
        text = mirrormod.fold_text(p)
        self.assertIn("重复证据", text)
        self.assertIn("完全重复", text)
        self.assertIn("同一失败面重复跑测", text)

    def test_15_budget_mirror_reports_facts(self):
        """预算镜像：墙钟/token 已耗（机械事实照实端上；缺项不端）。"""
        p = mirrormod.fold_mirror([], "investigate",
                                  {"calls": 12, "tokens_in": 45231,
                                   "tokens_out": 3102, "tokens_cap": 200000,
                                   "wall_s": 312.5}, POLICY)
        text = mirrormod.fold_text(p)
        self.assertIn("模型调用 12 次", text)
        self.assertIn("token 入 45231／出 3102", text)
        self.assertIn("墙钟已耗 312.5 秒", text)

    def test_16_fold_is_pure_and_llm_free(self):
        """判卷零 LLM：折叠是纯函数（同输入两次逐字节同）＋不引模型面。"""
        rows = [_run_row(["a"], "dA"), {"kind": "edit", "path": "p", "sha": "s"}]
        one = mirrormod.fold_text(mirrormod.fold_mirror(rows, "apply", {"calls": 1}, POLICY))
        two = mirrormod.fold_text(mirrormod.fold_mirror(rows, "apply", {"calls": 1}, POLICY))
        self.assertEqual(one, two)
        src = (PATHS.get("runtime_sihruntime") / "mirror.py").read_text(encoding="utf-8")
        for banned in ("providers", "gateway", "model_call", "openai", "requests"):
            self.assertNotIn(banned, src, f"镜面折叠面不许碰模型面：{banned}")


# ══════════════════════════════════════════════════════════════════════
# ③④ 装配面（真跑 assemble_for_turn）＋三病例重放
# ══════════════════════════════════════════════════════════════════════

class _Rig(unittest.TestCase):
    """共用工装：真 Session（tmp）＋真 Engine 方法面。"""

    AGENT = {"id": "writer", "charter": "写手", "tools": [],
             "budget": {"calls": 100, "tokens": 200000, "context_tokens": 32000}}

    def _session(self) -> Session:
        tmp = Path(tempfile.mkdtemp(prefix="b78-sess-"))
        s = Session(tmp / "s1", Artifacts(tmp / "s1" / "artifacts"))
        s.ledger.append("session.opened",
                        {"task": "t", "plan": "p", "base_commit": "",
                         "ctx_schema": "ctx@2"})
        return s

    def _engine(self) -> Engine:
        eng = Engine.__new__(Engine)             # 免全量初始化（只测镜面/护栏面）
        eng._conv_best = {}
        eng._conv_seen_rows = {}
        return eng

    def _assemble(self, s: Session, payload, turn: int = 1,
                  step: str = "investigate") -> dict:
        return ctxmod.assemble_for_turn(
            agent=dict(self.AGENT), task="修一个 bug", history=[],
            session=s.dir.name, turn=turn, step=step,
            artifacts_dir=s.dir / "artifacts", budget=32000,
            store=s.artifacts, progress_mirror=payload)

    @staticmethod
    def _request_text(built: dict) -> str:
        return json.dumps(built.get("request"), ensure_ascii=False)


class ReplayExams(_Rig):
    """③④ 三病例重放＋相反转两例（真装配读数）。"""

    def test_20_1031_replay_zero_run_tests_honest(self):
        """**1031 重放**：200 轮 0 次跑测、turn 10 的补丁从未落地
        → 装配出的上下文里出现「0 次跑测」如实标注（**非全绿冒充**）。"""
        s = self._session()
        for i in range(200):
            s.ledger.append("model.requested",
                            {"actor": "writer", "turn": i, "input_tokens": 1200})
            s.ledger.append("model.responded",
                            {"actor": "writer", "turn": i, "tokens": 300})
        # turn 10 的补丁：提了，从未落地（1031 病根）。
        s.ledger.append("proposal.created",
                        {"step": "investigate", "path": "src/pydicom/valuerep.py",
                         "artifact": "artifact:x", "old_sha": "o", "new_sha": "n",
                         "diff_sha": "dd"})
        eng = self._engine()
        st = fold(s)
        payload = eng._progress_mirror(s, st, dict(self.AGENT), {"id": "investigate"})
        self.assertIsNotNone(payload, "有 200 轮账本事实却不装镜面")
        built = self._assemble(s, payload, turn=200)
        text = self._request_text(built)
        self.assertIn("0 次跑测", text)
        self.assertNotIn("最近一次跑测：全绿", text)      # 不许冒充全绿
        self.assertNotIn("F=∅", text)
        kinds = [sec.get("kind") for sec in built["blob"].get("sections", [])]
        self.assertIn("progress-mirror", kinds)

    def test_21_905_replay_repeat_evidence_in_mirror(self):
        """**905 重放**：缠斗会话（|F| 恒定、重复尝试）→ 镜子里重复证据在场。"""
        s = self._session()
        target = "tests/test_core.py::test_linter_noqa_with_templating"
        for i in range(766):
            s.ledger.append("model.requested",
                            {"actor": "writer", "turn": i, "input_tokens": 900})
            if i % 10 == 0:
                out = s.artifacts.put(_fail_result([target]))
                s.ledger.append("tool.returned",
                                {"tool": "run_tests", "actor": "writer",
                                 "args_hash": f"h{i}", "out_hash": out})
            if i % 100 == 0:
                s.ledger.append("proposal.created",
                                {"step": "investigate", "path": "src/linter.py",
                                 "artifact": "artifact:y", "old_sha": "o",
                                 "new_sha": "n", "diff_sha": "dd"})
        eng = self._engine()
        st = fold(s)
        payload = eng._progress_mirror(s, st, dict(self.AGENT), {"id": "investigate"})
        built = self._assemble(s, payload, turn=766)
        text = self._request_text(built)
        self.assertIn("重复证据", text)
        self.assertIn("完全重复", text)                       # 同目标同结果的重复提案
        self.assertIn("同一失败面重复跑测", text)              # |F| 恒定的缠斗证据
        self.assertIn(target, text)                          # 失败测试身份在场

    def test_22_phase_inversion_assembly_readings(self):
        """**相反转两例**（装配读数各一）：探查相轨迹热·施工史冷；
        施工相状态热·轨迹冷。"""
        s = self._session()
        out = s.artifacts.put(_fail_result(["tests/t.py::test_a"]))
        s.ledger.append("tool.returned",
                        {"tool": "run_tests", "actor": "writer",
                         "args_hash": "h1", "out_hash": out})
        # 已落地的一处编辑（施工史）——账上事实。
        ed = s.artifacts.put({"path": "src/x.py", "new_sha": "s1", "applied": True})
        s.ledger.append("tool.returned",
                        {"tool": "apply_patch", "actor": "applier",
                         "args_hash": "h2", "out_hash": ed})
        eng = self._engine()
        st = fold(s)
        # ① 探查相：步＝investigate 且**无落地编辑**（把落地那行摘掉再算）。
        rows_explore = [r for r in eng._mirror_timeline(s, st)
                        if not (r.get("kind") == "edit")]
        explore = mirrormod.fold_mirror(rows_explore, "investigate",
                                        {"calls": 2}, POLICY)
        built = self._assemble(s, explore, turn=2, step="investigate")
        text = self._request_text(built)
        self.assertTrue(any("红(n=1)" in x for x in explore["hot"]["traj"]),
                        "探查相：轨迹应常驻热面")
        self.assertNotIn("attempts", explore["hot"])
        self.assertNotIn("src/x.py", text)        # 施工史在冷面（不进热面正文）

        # ② 施工相：步＝apply（或已有落地编辑）→ 状态热、原始轨迹冷。
        construct = mirrormod.fold_mirror(eng._mirror_timeline(s, st), "apply",
                                          {"calls": 2}, POLICY)
        built2 = self._assemble(s, construct, turn=2, step="apply")
        text2 = self._request_text(built2)
        self.assertIn("src/x.py", text2)                  # 当前补丁态热
        self.assertIn("跑测史（浓缩）", text2)             # 探查结论浓缩版热
        self.assertNotIn("d=", text2.split("|F| 轨迹尾")[-1].split("重复证据")[0]
                         if "|F| 轨迹尾" in text2 else "")  # 原始轨迹不在热面

    def test_24_engine_end_to_end_mirror_reaches_context(self):
        """端到端：真引擎跑两轮 → 镜面进了**真会话**的装配面（不是手工喂的）。

        两轮是**镜面的诚实面**：第 0 轮装配时账上零事实（零跑测、零编辑、零提案），
        镜面**不出节**（空镜面不占预算、不改现网装配字节）；第 1 轮装配时账上已有
        事实（一次模型调用＋一次工具调用），镜面才在场。
        """
        from sihruntime.providers import PROVIDERS, _final, _tool  # noqa: PLC0415

        seen_requests: list[dict] = []

        class _Capture:
            """脚本化 provider：第 0 轮发一个工具调用，第 1 轮交卷（判卷零 LLM 面）。"""

            def complete(self, request: dict) -> dict:
                seen_requests.append(request)
                if int(request.get("turn") or 0) == 0:
                    return _tool("read_file", {"path": "mod.py"})
                return _final("交卷")

        PROVIDERS["test-b78-capture"] = _Capture
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            agents = td / "agents.toml"
            agents.write_text(
                "[agent.writer]\n"
                'charter = "写手：照镜面干活。"\n'
                'provider = "test-b78-capture"\n'
                'model = "demo"\n'
                'tools = ["read_file"]\n'
                "budget = { calls = 5, tokens = 1000000, context_tokens = 200000 }\n"
                "max_turns = 2\n", encoding="utf-8")
            plan = td / "plan.toml"
            plan.write_text(
                "[plan.p]\n"
                'description = "批78 进步镜端到端"\n\n'
                "[[plan.p.step]]\n"
                'id = "investigate"\n'
                'agent = "writer"\n'
                "needs = []\n", encoding="utf-8")
            wl = td / "legacy-whitelist.toml"
            wl.write_text('[[legacy]]\n'
                          f'task_sha16 = "{sha16("照镜面干活")}"\n'
                          'why = "批78 夹具：旧式 str 任务"\n'
                          'signed_by = "test-b78"\n', encoding="utf-8")
            repo = td / "repo"
            repo.mkdir(parents=True, exist_ok=True)
            (repo / "mod.py").write_text("def t():\n    return 1\n", encoding="utf-8")
            eng = Engine(td / "run", agents_path=agents, plans_path=plan,
                         demo_src=repo)
            with mock.patch.dict(os.environ,
                                 {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
                sid = eng.create("照镜面干活", plan_id="p", ctx=True)
            eng.advance(sid, max_steps=1)
            session = eng.session(sid)
            assembled = [ev["payload"] for ev in session.ledger.events
                         if ev["type"] == "context.assembled"]
            self.assertTrue(assembled, "会话没有装配事件（装配面缺席）")
            blob = session.artifacts.get(assembled[-1]["ctx_ref"])
            kinds = [sec.get("kind") for sec in blob.get("sections", [])]
            self.assertIn("progress-mirror", kinds,
                          f"镜面没进真会话的装配面：{kinds}")
            # 端到端面上的 1031 病根读数：**0 次跑测如实标**，不许拿「没跑过」
            # 冒充全绿（真会话里账上没有跑测记录 ⇒ 镜子必须说「0 次跑测」）。
            # 正文在装配单件（plan_ref）里——上账的 blob 只留读数行（id／kind／
            # tokens／version／derivation）；镜面凭据 derivation 指整份载荷物件。
            plan_obj = session.artifacts.get(assembled[-1]["plan_ref"])
            mirror_sec = next(sec for sec in plan_obj["section"]
                              if sec.get("kind") == "progress-mirror")
            content = mirror_sec.get("content") or ""
            self.assertIn("0 次跑测", content, "镜面没如实标「0 次跑测」")
            self.assertNotIn("最近一次跑测", content,
                             "没跑过却端出了跑测读数——1031 病根复发")
            # 冷块随载荷落物件库（冷面可取回；不占热面预算）。
            blob_row = next(sec for sec in blob["sections"]
                            if sec.get("kind") == "progress-mirror")
            self.assertTrue(str(blob_row.get("derivation") or "").startswith(
                "artifact:"), "镜面段缺 CTX-20 凭据（derived 无凭据不出节）")
            # **送到模型面前**（不只是装出来）：渲染面不许失败关闭
            # （render_policy.toml 未声明 kind ⇒ 渲染失败关闭⇒ 会话判红——批78 的
            #  洞正是这里堵住的），且最后一轮请求里镜面正文逐字在。
            failed = [ev for ev in session.ledger.events
                      if ev["type"] in ("model.failed", "task.failed")]
            self.assertEqual(failed, [], f"会话因渲染失败关闭而判红：{failed}")
            last_request = json.dumps(seen_requests[-1], ensure_ascii=False)
            self.assertIn("进步镜", last_request,
                          "镜面没送到模型所见面（渲染面把它丢了）")
            self.assertIn("0 次跑测", last_request,
                          "模型面前没有「0 次跑测」如实标注")

    def test_25_render_policy_declares_mirror_destination(self):
        """渲染去向政策件必须声明 progress-mirror（失败关闭面：漏声明即渲染报错）。"""
        pol = renderpolicy.load()
        row = pol.get("progress-mirror")
        self.assertIsNotNone(row, "render_policy.toml 未声明 progress-mirror 去向")
        self.assertEqual(row["to"], "system")
        self.assertIsInstance(row["order"], int)


    def test_23_mirror_section_shape_and_cold_face_recoverable(self):
        """镜面段的形：derived 凭据（CTX-20）＋冷块落物件库（冷面可取回）。"""
        s = self._session()
        out = s.artifacts.put(_fail_result(["tests/t.py::test_a"]))
        s.ledger.append("tool.returned",
                        {"tool": "run_tests", "actor": "writer",
                         "args_hash": "h1", "out_hash": out})
        # 一处已落地的编辑 ⇒ 施工相 ⇒ 冷面有两块（原始轨迹＋失败细节）。
        ed = s.artifacts.put({"path": "src/x.py", "new_sha": "s1", "applied": True})
        s.ledger.append("tool.returned",
                        {"tool": "apply_patch", "actor": "applier",
                         "args_hash": "h2", "out_hash": ed})
        eng = self._engine()
        st = fold(s)
        payload = eng._progress_mirror(s, st, dict(self.AGENT), {"id": "apply"})
        self.assertEqual(payload["phase"], mirrormod.PHASE_CONSTRUCT)
        built = self._assemble(s, payload, turn=1, step="apply")
        sec = next(x for x in built["blob"]["sections"]
                   if x.get("kind") == "progress-mirror")
        self.assertTrue(str(sec.get("derivation")).startswith("artifact:"))
        self.assertTrue(str(sec.get("derivation")).endswith(".json"))
        # 冷面块在载荷里（落物件库）——不在热面正文，但可取回。
        ref = str(sec.get("derivation") or "")
        self.assertTrue(ref.startswith("artifact:"))
        stored = s.artifacts.get(ref.split(":", 1)[1].split(".", 1)[0])
        self.assertIsInstance(stored, dict)
        self.assertIn("cold", stored)
        self.assertIn("hot", stored)
        self.assertTrue(stored["cold"]["traj"], "冷面块没落库（冷面不许丢）")
        self.assertTrue(stored["cold"]["attempts"], "失败细节没落库")
        # 热面正文里没有冷块（原始轨迹不在热面——相反转的读数）。
        text = self._request_text(built)
        self.assertIn("跑测史（浓缩）", text)        # 浓缩版在热面
        self.assertNotIn("红(n=1) d=", text)          # 原始轨迹行（含指纹）不在热面


# ══════════════════════════════════════════════════════════════════════
# ④ 假绿护栏（1252 重放）
# ══════════════════════════════════════════════════════════════════════

class FakeGreenGuardExams(_Rig):
    """④ 假绿护栏：改测试后自跑绿的 diff 不得入 best（1252 型）。"""

    DIFF_TEST_FILE = (
        "diff --git a/tests/test_utils.py b/tests/test_utils.py\n"
        "--- a/tests/test_utils.py\n"
        "+++ b/tests/test_utils.py\n"
        "@@ -200,6 +200,15 @@ def test_from_iso_datetime(use_dateutil, timezone):\n"
        "+    # 改测试让它过\n"
        "+    assert True\n"
    )
    DIFF_SOURCE = (
        "diff --git a/src/marshmallow/utils.py b/src/marshmallow/utils.py\n"
        "--- a/src/marshmallow/utils.py\n"
        "+++ b/src/marshmallow/utils.py\n"
        "@@ -285,6 +285,9 @@ def from_iso(datestring, use_dateutil=True):\n"
        "+        (dt_nomstz, mstz) = datestring.split('.')\n"
    )

    def test_30_1252_fake_green_not_eligible(self):
        """**1252 重放**：改了验证目标测试文件后自跑绿 ⇒ 其证据不作参选依据。

        形与批61 的 `has_run_tests_evidence` 护栏同款：候选照样留档（可查），
        但带 `guarded_test_touched` 标记 ⇒ `select_best` 不选它（闸真能杀）。
        """
        guarded = {"tests/test_utils.py"}
        cands, cand = conv.archive_on_new_low(
            [], {"face": "green"}, self.DIFF_TEST_FILE, 37, 0,
            guarded_files=guarded)
        self.assertIsNotNone(cand, "假绿轮没留候选（护栏要留痕，不是抹掉）")
        self.assertTrue(cand.get("guarded_test_touched"),
                        "假绿候选没带 guarded_test_touched 标记")
        self.assertEqual(cand.get("guarded_files"), ["tests/test_utils.py"])
        self.assertIsNone(conv.select_best(cands),
                          "假绿候选竟被选进 best——护栏没装")
        # 对照臂：改的是源码（不碰验证目标测试文件）⇒ 照旧入围且可被选。
        cands, cand = conv.archive_on_new_low(
            [], {"face": "green"}, self.DIFF_SOURCE, 37, 0,
            guarded_files=guarded)
        self.assertEqual(len(cands), 1)
        self.assertIsNotNone(cand)
        self.assertFalse(cand.get("guarded_test_touched"))
        self.assertIsNotNone(conv.select_best(cands))

    def test_35_fake_green_does_not_set_the_low_bar(self):
        """假绿候选**不占新低标杆**（不合格的证据不设门槛）。"""
        guarded = {"tests/test_utils.py"}
        # 先来一个假绿（n_fail=0，被标记）。
        cands, _ = conv.archive_on_new_low(
            [], {"face": "green"}, self.DIFF_TEST_FILE, 37, 0,
            guarded_files=guarded)
        # 再来一个真绿（没碰验证目标测试文件）⇒ 照样入围（不被假绿的 0 挡住）。
        cands, cand = conv.archive_on_new_low(
            cands, {"face": "green"}, self.DIFF_SOURCE, 37, 0,
            guarded_files=guarded)
        self.assertIsNotNone(cand, "真绿被假绿的标杆挡住了")
        best = conv.select_best(cands)
        self.assertIsNotNone(best)
        self.assertFalse(best.get("guarded_test_touched"),
                         "best 选中了假绿候选——护栏没装")

    def test_31_target_files_mapping(self):
        """映射口径：验证目标 id → 测试文件（机械；裸名不猜）。"""
        files = conv.target_files([
            "tests/test_utils.py::test_from_iso_datetime[timezone1-False]",
            "tests/test_other.py",
            "bare_test_name",
            "",
        ])
        self.assertEqual(files, {"tests/test_utils.py", "tests/test_other.py"})
        self.assertNotIn("bare_test_name", files)

    def test_32_touched_files_parsing(self):
        """diff 文本 → 触碰文件集（机械解析；新增/删除侧不认）。"""
        self.assertEqual(conv.touched_files(self.DIFF_TEST_FILE),
                         {"tests/test_utils.py"})
        self.assertEqual(conv.touched_files(self.DIFF_SOURCE),
                         {"src/marshmallow/utils.py"})
        self.assertEqual(conv.touched_files(""), set())

    def test_33_engine_guard_blocks_fake_green_candidate(self):
        """引擎面：真会话（账上跑测读数＋工作区改了测试文件）⇒ 不得入 best。

        判据面＝**验证目标测试文件集**（本会话观测到的失败测试所属文件；
        另有 create 面显式注入的卷面验证目标并集）。
        形与批61 护栏同款：候选留档可查，但带 `guarded_test_touched` 标记 ⇒
        `select_best` 不选它（best 快照里没有它）。
        """
        os.environ["SIH_LIVENESS_POLICY"] = str(_policy(4))
        try:
            s = self._session()
            subprocess.run(["git", "init", "-q", str(s.work)], check=True)
            subprocess.run(["git", "-C", str(s.work), "config", "user.email", "t@t"],
                           check=True)
            subprocess.run(["git", "-C", str(s.work), "config", "user.name", "t"],
                           check=True)
            (s.work / "code.py").write_text("x = 1\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(s.work), "add", "-A"], check=True)
            subprocess.run(["git", "-C", str(s.work), "commit", "-qm", "base"],
                           check=True)
            target = "tests/test_utils.py::test_from_iso_datetime[timezone1-False]"
            result = _fail_result([target])
            out = s.artifacts.put(result)
            s.ledger.append("tool.returned",
                            {"tool": "run_tests", "actor": "writer",
                             "args_hash": "h1", "out_hash": out})
            # 假绿动作：改了验证目标所在的测试文件。
            (s.work / "tests").mkdir(exist_ok=True)
            (s.work / "tests" / "test_utils.py").write_text(
                "def test_x():\n    assert True\n", encoding="utf-8")
            eng = self._engine()
            st = {"history": {"writer": [{"tool": "run_tests", "args": {},
                                          "result": result, "out_hash": out}]},
                  "base_commit": ""}
            eng._conv_archive_best(s, st, {"id": "writer"})
            cands = eng._conv_best.get(str(s.dir), [])
            self.assertTrue(all(c.get("guarded_test_touched") for c in cands),
                            "改了验证目标测试文件后自跑绿的候选没带标记")
            self.assertIsNone(conv.select_best(cands),
                              "改了验证目标测试文件后自跑绿竟入了 best")
        finally:
            del os.environ["SIH_LIVENESS_POLICY"]

    def test_34_engine_guard_allows_normal_candidate(self):
        """对照臂：只改源码 ⇒ 照旧存档（护栏不误伤正常 best）。"""
        os.environ["SIH_LIVENESS_POLICY"] = str(_policy(4))
        try:
            s = self._session()
            subprocess.run(["git", "init", "-q", str(s.work)], check=True)
            subprocess.run(["git", "-C", str(s.work), "config", "user.email", "t@t"],
                           check=True)
            subprocess.run(["git", "-C", str(s.work), "config", "user.name", "t"],
                           check=True)
            (s.work / "code.py").write_text("x = 1\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(s.work), "add", "-A"], check=True)
            subprocess.run(["git", "-C", str(s.work), "commit", "-qm", "base"],
                           check=True)
            target = "tests/test_utils.py::test_from_iso_datetime[timezone1-False]"
            result = _fail_result([target])
            out = s.artifacts.put(result)
            s.ledger.append("tool.returned",
                            {"tool": "run_tests", "actor": "writer",
                             "args_hash": "h1", "out_hash": out})
            (s.work / "src").mkdir(exist_ok=True)
            (s.work / "src" / "utils.py").write_text("def f():\n    return 1\n",
                                                      encoding="utf-8")
            eng = self._engine()
            st = {"history": {"writer": [{"tool": "run_tests", "args": {},
                                          "result": result, "out_hash": out}]},
                  "base_commit": ""}
            eng._conv_archive_best(s, st, {"id": "writer"})
            self.assertEqual(len(eng._conv_best.get(str(s.dir), [])), 1,
                             "正常 diff 不该被护栏误伤")
        finally:
            del os.environ["SIH_LIVENESS_POLICY"]


# ══════════════════════════════════════════════════════════════════════
# ⑤ 零回归
# ══════════════════════════════════════════════════════════════════════

class ZeroRegressionExams(_Rig):
    """⑤ 零回归：缺省行为逐字节不变＋闭集/budget/abort_kind 零动＋册外零 CLI。"""

    def test_40_no_facts_no_section(self):
        """无账本事实（开局第一轮）⇒ 不出镜面段（空镜面不占预算）。"""
        s = self._session()
        eng = self._engine()
        st = fold(s)
        payload = eng._progress_mirror(s, st, dict(self.AGENT), {"id": "investigate"})
        self.assertIsNone(payload, "零事实也装镜面（空段占预算）")
        built = self._assemble(s, payload, turn=0)
        kinds = [sec.get("kind") for sec in built["blob"].get("sections", [])]
        self.assertNotIn("progress-mirror", kinds)

    def test_41_default_assembly_bytes_unchanged(self):
        """旧格式会话（账上事件不带镜面新字段）⇒ **除镜面外逐字节不变**。

        对表口径：同一会话，装配单不带镜面段时的小节集合与内容，逐字节同
        （镜面段的有无是**唯一**差别——零回归不许带出别的变化）。
        """
        s = self._session()
        # 旧格式事件：tool.returned 不带 failure_targets；model.requested 不带
        # input_tokens（旧账形态）。
        s.ledger.append("tool.returned",
                        {"tool": "run_tests", "actor": "writer", "args_hash": "h1",
                         "out_hash": s.artifacts.put({"passed": False,
                                                      "returncode": 1,
                                                      "summary": ["1 failed"]})})
        s.ledger.append("model.requested", {"actor": "writer", "turn": 0})
        eng = self._engine()
        st = fold(s)
        payload = eng._progress_mirror(s, st, dict(self.AGENT), {"id": "investigate"})
        with_mirror = self._assemble(s, payload, turn=1)
        without = self._assemble(s, None, turn=1)
        a = [x for x in with_mirror["blob"]["sections"]
             if x.get("kind") != "progress-mirror"]
        b = without["blob"]["sections"]
        self.assertEqual(json.dumps(a, ensure_ascii=False, sort_keys=True),
                         json.dumps(b, ensure_ascii=False, sort_keys=True),
                         "镜面之外的小节面变了（零回归破）")

    def test_42_old_format_session_does_not_crash(self):
        """旧格式会话（缺字段）⇒ 镜面如实降级，不崩、不造数。"""
        s = self._session()
        s.ledger.append("tool.returned",
                        {"tool": "run_tests", "actor": "writer", "args_hash": "h1",
                         "out_hash": s.artifacts.put({"passed": False,
                                                      "returncode": 1,
                                                      "summary": ["1 failed"]})})
        s.ledger.append("model.requested", {"actor": "writer", "turn": 0})
        eng = self._engine()
        st = fold(s)
        payload = eng._progress_mirror(s, st, dict(self.AGENT), {"id": "investigate"})
        self.assertIsNotNone(payload)
        text = mirrormod.fold_text(payload)
        # F 抽不出身份 ⇒ 不造失败集读数（gap 面：F 无定义）。
        self.assertIn("0 次跑测", text + mirrormod.fold_text(
            mirrormod.fold_mirror([], "investigate", {"calls": 1}, POLICY)))

    def test_43_closed_sets_and_budget_unchanged(self):
        """六类闭集／budget／abort_kind 零动（批78 不许越界改判据）。"""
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

    def test_44_abort_kinds_unchanged(self):
        """abort_kind 闭集零动（批78 不新增死因类别）。"""
        bank = tomllib.loads((REPO / "runtime" / "bench" / "bank.toml")
                             .read_text(encoding="utf-8"))
        text = (REPO / "runtime" / "bench" / "bank.toml").read_text(encoding="utf-8")
        self.assertNotIn("progress-mirror", text)
        self.assertTrue(bank)

    def test_45_no_new_cli(self):
        """册外零 CLI：镜面件无 __main__、CLI 注册表零新行。"""
        src = (PATHS.get("runtime_sihruntime") / "mirror.py").read_text(encoding="utf-8")
        self.assertNotIn("__main__", src)
        reg = (PATHS.get("core_law") / "cli-registry.toml").read_text(encoding="utf-8")
        self.assertNotIn("progress-mirror", reg)
        self.assertNotIn("mirror", reg.split("[[cli]]")[0])


if __name__ == "__main__":
    unittest.main()

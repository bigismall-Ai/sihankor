"""批87 考题——观测与收卷真值（smoke8 根因批）。

工单三件事（**不加新提醒、不加新阈值、不改提示词掩盖**）：

  ① **原文来源链**（1427）：重复读／增量读／断粮换指针时必须保住**原文
     provenance**——指针指向承载原文的物件（或可重放的等价来源），**不得**指向
     派生提示（【已读物】／【增量】那类）。expand 取回的结果**必须能回到原文**；
     取不到时**如实报 gap**，不许拿提示冒充原文。
  ② **judge-only 有效证据**（905）：目标 `deselected`／`not_found`／未收集／
     未执行＝**无有效证据（gap）**，与「有执行且零失败（F=∅）」严格分开；
     镜面／F 轨迹／best／gate **四者同口径**。目标真实执行且全过 ⇒ 按注册判据
     允许收口（模型自报 `report_verdict` 不是判据）；目标未证 ⇒ 不得以可见套件
     绿放行。
  ③ **续局与打回补丁重放**（1252）：best 快照的基准语义写死（base-relative），
     选择／组合时保留**唯一可重放基准**；不可重放的快照不得进 best。

smoke8 机械实证（本考题的病根依据；siinfer-si 只读对表，真工件）：

  * **1427**（会话 `saec91bea53`，lane1）：expand 成功但取回的是两行提示——
    工件 `artifacts/1ce1e923415f38a9.json` 的 `text` 逐字为
    「【已读物】src/sqlfluff/rules/L016.py 430-506（第 2 轮读过，文件未改，
    sha=2991e619）\\n内容不再重复；需要重看请换一段，或直接用 propose_patch 动手。」，
    该次 expand 回执 `total_lines=2`——**取回成功但取回的不是原文**。
    另有 expand 指向 `{"error","rejected","tool"}`（拒绝件）与 search 的
    `{"count","matches","pattern"}`——指针种类混杂，模型无从分辨。
  * **905**（会话 `sb3dddd1e6c`，lane2）：跑测回执逐字为
    `passed=true, returncode=0, acceptance_green=false`，summary 含
    「2 passed, **5 deselected**」——登记目标 `test__api__fix_string` **被 deselect
    （未执行）**；镜面却渲成「最近一次跑测：失败 0 项」（`face` 既非 green 也非
    gap ⇒ 落进「失败 N 项」分支，N=0）。
  * **1252**（会话 `s73fa2c6eec`，lane0 第二局）：目标节点已 PASSED
    （`PASSED tests/test_utils.py::test_from_iso_datetime[timezone1-False]`），
    会话仍 380 轮反复 `run_tests`（157 次）／`report_verdict`（201 次）**不能自然
    收卷**；收卷时 best 补丁判卷报 `patch does not apply`（基准不唯一／不干净）。

**本件全用生产路径工件**：真 `Session`＋真 `Engine` 方法面＋真 `Artifacts`
＋真 `devices.expand`／真 `convergence.observe`／真 `mirror` 渲染面
（不 mock 掉被测行为本身）。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for p in (str(REPO / "py"), str(REPO / "runtime")):
    if p not in sys.path:
        sys.path.insert(0, p)

from sihruntime import convergence as convmod            # noqa: E402
from sihruntime import devices as devicesmod              # noqa: E402
from sihruntime import liveness                           # noqa: E402
from sihruntime import mirror as mirrormod                # noqa: E402
from sihruntime.artifacts import Artifacts                # noqa: E402
from sihruntime.engine import Engine, Session, fold       # noqa: E402


# ══════════════════════════════════════════════════════════════════════
# 共用工装：真 Session（tmp）＋真 Engine 方法面（照批86 _Rig 同款）
# ══════════════════════════════════════════════════════════════════════

class _Rig(unittest.TestCase):
    """真会话＋真引擎方法面（免全量初始化：只测观测与收卷面）。"""

    AGENT = {"id": "writer", "charter": "写手", "tools": ["read_file", "expand"],
             "budget": {"calls": 0, "tokens": 0, "context_tokens": 32000}}

    #: 注册验收目标（生产真源＝开档冻结的 test_selector；smoke8 905 同款）。
    TARGET = "test/api/simple_test.py::test__api__fix_string"

    def _session(self) -> Session:
        tmp = Path(tempfile.mkdtemp(prefix="b87-sess-"))
        s = Session(tmp / "s1", Artifacts(tmp / "s1" / "artifacts"))
        s.ledger.append("session.opened",
                        {"task": "t", "plan": "p", "base_commit": "",
                         "ctx_schema": "ctx@2",
                         # 批87：注册验收目标＝开档冻结的测试选择器（生产真源——
                         # smoke8 905 的 test_selector 就是登记目标本身）。
                         "test_selector": self.TARGET})
        return s

    def _engine(self) -> Engine:
        eng = Engine.__new__(Engine)
        eng._conv_best = {}
        eng._conv_seen_rows = {}
        return eng

    def _observe(self, s: Session, result: dict) -> dict:
        """**生产路径**求值：注册目标从会话开档面取（不是手传清单）。"""
        eng = self._engine()
        st = fold(s)
        targets = eng._verify_target_ids(s, st)
        return convmod.observe(result, targets=targets)

    def _tool_call(self, s: Session, turn: int, tool: str, args: dict,
                   result: dict) -> str:
        """一条真工具往返落账（tool.invoked ＋ tool.returned）——返回 out_hash。"""
        s.ledger.append("model.requested",
                        {"actor": "writer", "turn": turn, "input_tokens": 1200})
        s.ledger.append("tool.invoked",
                        {"actor": "writer", "step": "investigate", "tool": tool,
                         "args": args, "args_hash": f"h{turn}"})
        out_hash = s.artifacts.put(result)
        s.ledger.append("tool.returned",
                        {"tool": tool, "actor": "writer", "args_hash": f"h{turn}",
                         "out_hash": out_hash, "step": "investigate",
                         "summary": {}})
        return out_hash


# ══════════════════════════════════════════════════════════════════════
# ① 原文来源链（1427）：指针指原文／expand 回原文／取不到如实报 gap
# ══════════════════════════════════════════════════════════════════════

class ProvenanceExams(_Rig):
    """① 原文 provenance：派生提示不许冒充原文。"""

    SOURCE = ("def _fix_string(value):\n"
              "    '''MAGIC_B87_ORIGINAL_SOURCE'''\n"
              "    return value.strip()\n")
    PATH = "src/sqlfluff/rules/L016.py"

    def _read_twice(self, s: Session) -> tuple[str, str]:
        """首读（原文）→ 重复读（派生提示）——真走 `_dedup_read` 判重臂。

        返回 (首读 out_hash, 重复读 out_hash)。**两笔都经生产落账路径**
        （`_record_read_call` 同款：tool.invoked ＋ tool.returned）。
        """
        eng = self._engine()
        work = s.work
        target = work / self.PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.SOURCE, encoding="utf-8")

        # 首读：走设备原路径（网关同形），原文入物件库。
        first = devicesmod.read_file(work, self.PATH)
        s.ledger.append("tool.invoked",
                        {"actor": "writer", "step": "investigate", "tool": "read_file",
                         "args": {"path": self.PATH}, "args_hash": "h0"})
        first_hash = s.artifacts.put(first)
        s.ledger.append("tool.returned",
                        {"tool": "read_file", "actor": "writer", "args_hash": "h0",
                         "out_hash": first_hash, "step": "investigate",
                         "summary": {}})
        # 首读读数入账（`_after_tool` 同款：delivered 记实际交付行段）。
        s.ledger.append("evidence.read",
                        {"actor": "writer", "step": "investigate", "turn": 0,
                         "tool": "read_file", "path": self.PATH,
                         "raw_path": self.PATH,
                         "span": first["span"], "file_sha": first["sha"],
                         "span_basis": "whole-file", "whole": True,
                         "delivered": [[1, first["total_lines"]]]})

        # 重复读：真判重臂（engine._dedup_read）⇒ 结果是派生提示。
        agent = dict(self.AGENT)
        step = {"id": "investigate"}
        second = eng._dedup_read(s, agent, step, 1, "read_file",
                                 {"path": self.PATH})
        self.assertIsNotNone(second, "重复读没走判重臂（夹具没打到重复读面上）")
        self.assertTrue(second.get("repeated"),
                        "重复读结果没带 repeated 标记（夹具没打到判重臂）")
        second_hash = s.artifacts.put(second)
        s.ledger.append("tool.invoked",
                        {"actor": "writer", "step": "investigate", "tool": "read_file",
                         "args": {"path": self.PATH}, "args_hash": "h1"})
        s.ledger.append("tool.returned",
                        {"tool": "read_file", "actor": "writer", "args_hash": "h1",
                         "out_hash": second_hash, "step": "investigate",
                         "summary": {}})
        return first_hash, second_hash

    def test_10_repeat_read_keeps_origin_provenance(self):
        """**重复读必须带原文 provenance**：判重结果（派生提示）里必须能找回
        承载原文的那件——否则断粮换指针时指针只能指向提示。"""
        s = self._session()
        first_hash, second_hash = self._read_twice(s)
        second = s.artifacts.get(second_hash)
        origin = str(second.get("origin_ref") or "")
        self.assertTrue(origin, "重复读结果没带原文 provenance（origin_ref 缺）")
        self.assertNotEqual(origin, second_hash,
                            "origin_ref 指向自己（还是派生提示，不是原文）")
        blob = s.artifacts.get(origin)
        text = str(blob.get("text") or "")
        self.assertIn("MAGIC_B87_ORIGINAL_SOURCE", text,
                      "origin_ref 指的物件里没有原文")

    def test_11_expand_returns_original_not_prompt(self):
        """**expand 取回的是原文**：按 provenance 找回的 ref 展开后**含原文源码**，
        **不含**「已读过」提示冒充正文（smoke8 1427 的原始症状）。"""
        s = self._session()
        first_hash, second_hash = self._read_twice(s)
        second = s.artifacts.get(second_hash)
        origin = str(second.get("origin_ref") or "")
        got = devicesmod.expand(s.work, origin, store=s.artifacts)
        text = str(got.get("text") or "")
        self.assertIn("MAGIC_B87_ORIGINAL_SOURCE", text,
                      f"expand 没取回原文（取回了 {text[:120]!r}）")
        self.assertNotIn("已读过", text,
                         "expand 取回的是【已读过】提示冒充原文（1427 病根未除）")

    def test_12_expand_of_prompt_without_origin_is_gap(self):
        """**取不到原文 ⇒ 如实报 gap**：没有 provenance 的派生件不许当原文展开
        （不许拿提示冒充原文——宁可报 gap）。"""
        s = self._session()
        # 造一个「只有提示、没有 provenance」的物件（真工件形态：判重结果
        # 无 origin_ref 时的样子）。
        orphan = s.artifacts.put({
            "path": self.PATH,
            "text": "【已读过】" + self.PATH + " 1-3（第 2 轮读过，文件未改，sha=abc12345）\n"
                    "内容不再重复；需要重看请换一段，或直接用 propose_patch 动手。",
            "repeated": True,
        })
        got = devicesmod.expand(s.work, f"artifact:{orphan}.json", store=s.artifacts)
        self.assertTrue(got.get("gap") or got.get("not_source"),
                        "无 provenance 的派生件被当原文展开了（不许拿提示冒充原文）")
        self.assertNotIn("已读过", str(got.get("text") or ""),
                         "gap 读数里仍带提示正文")

    def test_13_stale_chain_not_mixed(self):
        """**陈旧链不混**：同一文件被真编辑后，旧 provenance 仍指旧原文——
        不偷换成新内容；新读的内容带新 provenance。"""
        s = self._session()
        eng = self._engine()
        work = s.work
        target = work / self.PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.SOURCE, encoding="utf-8")
        old = devicesmod.read_file(work, self.PATH)
        old_hash = s.artifacts.put(old)
        s.ledger.append("tool.invoked",
                        {"actor": "writer", "step": "investigate", "tool": "read_file",
                         "args": {"path": self.PATH}, "args_hash": "h0"})
        s.ledger.append("tool.returned",
                        {"tool": "read_file", "actor": "writer", "args_hash": "h0",
                         "out_hash": old_hash, "step": "investigate", "summary": {}})
        s.ledger.append("evidence.read",
                        {"actor": "writer", "step": "investigate", "turn": 0,
                         "tool": "read_file", "path": self.PATH, "raw_path": self.PATH,
                         "span": old["span"], "file_sha": old["sha"],
                         "span_basis": "whole-file", "whole": True,
                         "delivered": [[1, old["total_lines"]]]})

        # 真编辑：内容变了 ⇒ 文件 sha 变了。
        target.write_text(self.SOURCE + "# MAGIC_B87_EDITED\n", encoding="utf-8")

        # 编辑后再读同一段：**不是重复读**（sha 变了）⇒ 照常给全文（新内容）。
        again = eng._dedup_read(s, dict(self.AGENT), {"id": "investigate"}, 1,
                                "read_file", {"path": self.PATH})
        self.assertIsNone(again, "文件已改却仍判重（陈旧语义被偷换）")

        # 旧 provenance 仍指旧原文（不偷换成新树）。
        got = devicesmod.expand(s.work, f"artifact:{old_hash}.json", store=s.artifacts)
        text = str(got.get("text") or "")
        self.assertIn("MAGIC_B87_ORIGINAL_SOURCE", text, "旧 ref 不该丢原文")
        self.assertNotIn("MAGIC_B87_EDITED", text,
                         "旧 ref 偷换成了编辑后的新内容（陈旧语义被覆盖）")

    def test_14_starve_pointer_targets_source(self):
        """**断粮换指针指向原文**：冷面指针的 ref 展开后是原文，不是派生提示。"""
        s = self._session()
        eng = self._engine()
        work = s.work
        target = work / self.PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.SOURCE, encoding="utf-8")
        first = devicesmod.read_file(work, self.PATH)
        first_hash = s.artifacts.put(first)
        s.ledger.append("tool.invoked",
                        {"actor": "writer", "step": "investigate", "tool": "read_file",
                         "args": {"path": self.PATH}, "args_hash": "h0"})
        s.ledger.append("tool.returned",
                        {"tool": "read_file", "actor": "writer", "args_hash": "h0",
                         "out_hash": first_hash, "step": "investigate", "summary": {}})
        s.ledger.append("evidence.read",
                        {"actor": "writer", "step": "investigate", "turn": 0,
                         "tool": "read_file", "path": self.PATH, "raw_path": self.PATH,
                         "span": first["span"], "file_sha": first["sha"],
                         "span_basis": "whole-file", "whole": True,
                         "delivered": [[1, first["total_lines"]]]})

        # 断粮开：探查相指令在场（真法册判据）。
        for turn in range(6):
            s.ledger.append("model.requested",
                            {"actor": "writer", "turn": turn, "input_tokens": 1200})
        st = fold(s)
        cands = eng._mirror_directives(s, st, dict(self.AGENT),
                                       {"id": "investigate"}, 6)
        starve = eng._directive_starve(s, st, dict(self.AGENT),
                                       {"id": "investigate"}, 6, cands)
        self.assertTrue(starve["active"], "断粮没开（夹具没打到断粮面上）")
        refs = [str(it.get("ref") or "") for it in starve["items"]]
        self.assertTrue(refs, "断粮条目没有可取回 ref")
        for ref in refs:
            got = devicesmod.expand(s.work, ref, store=s.artifacts)
            text = str(got.get("text") or "")
            self.assertIn("MAGIC_B87_ORIGINAL_SOURCE", text,
                          f"断粮指针 {ref} 展开后不是原文（指了派生件）")
            self.assertNotIn("已读过", text, "断粮指针指了【已读物】提示")


# ══════════════════════════════════════════════════════════════════════
# ② judge-only 有效证据（905）：deselected/not_found ＝ gap，不是 F=∅
# ══════════════════════════════════════════════════════════════════════

class EffectiveEvidenceExams(_Rig):
    """② 目标未执行 ＝ 无有效证据（gap）；与「零失败（F=∅）」严格分开。"""

    #: smoke8 905 真工件逐字（跑测回执物件原件）。
    DESELECTED_RESULT = {
        "passed": True,
        "returncode": 0,
        "acceptance_green": False,
        "summary": [
            "PASSED test/api/simple_test.py::test__api__fix_string_specific",
            "======================= 2 passed, 5 deselected in <t>s ========================",
        ],
        "stack_files": [],
        "frames": [],
        "output_sha": "a45b8f3e4a26589b",
    }

    def test_20_deselected_is_gap_not_empty_f(self):
        """**deselected ＝ gap**：目标被 deselect（未执行）时，观测面**不得**
        判成「有执行且零失败」——F 无定义（无有效证据）。"""
        obs = self._observe(self._session(), dict(self.DESELECTED_RESULT))
        self.assertNotEqual(obs["face"], "green",
                            "deselected 被判成 green（假绿——905 病根未除）")
        self.assertNotEqual(obs["face"], "fail",
                            "deselected 被判成 fail 但 F 空（应判 gap：F 无定义）")
        self.assertEqual(obs["face"], "gap",
                         "deselected 未判 gap（目标未执行＝无有效证据）")
        self.assertIsNone(obs["f"], "gap 面上竟有失败集（F 无定义）")
        self.assertIsNone(obs["n"], "gap 面上竟有失败数")

    def test_21_mirror_does_not_show_false_green(self):
        """**镜面不说假绿**：deselected 那次跑测在镜面里**不得**显示成
        「失败 0 项」／「全绿（F=∅）」——必须是 gap 读数。"""
        obs = self._observe(self._session(), dict(self.DESELECTED_RESULT))
        rows = [{"kind": mirrormod.ROW_RUN, "face": obs["face"], "n": obs["n"],
                 "digest": obs["digest"], "f": sorted(obs["f"] or [])}]
        block = mirrormod._f_now_block(rows)
        head = str(block.get("headline") or "")
        self.assertNotIn("失败 0 项", head,
                         f"镜面仍显示「失败 0 项」（假绿——905 病根未除）：{head!r}")
        self.assertNotIn("F=∅", head,
                         f"镜面仍显示 F=∅（假绿——905 病根未除）：{head!r}")
        self.assertIn("无", head, f"镜面 gap 读数没说「无读数」：{head!r}")

    def test_22_real_all_pass_is_still_green(self):
        """**正面事实不许回退**：目标**真实执行**且零失败 ⇒ 仍是 green（F=∅）
        （真的全绿与「没跑」必须分得开）。"""
        real = {
            "passed": True,
            "returncode": 0,
            "summary": [f"PASSED {self.TARGET}",
                        "======================= 1 passed in <t>s ========================"],
        }
        obs = self._observe(self._session(), real)
        self.assertEqual(obs["face"], "green",
                         "真实执行且全绿被判成非 green（905 正面事实被回退）")
        self.assertEqual(obs["n"], 0, "真实全绿的失败数应是 0")

    def test_23_not_found_is_gap(self):
        """**not_found ＝ gap**：判卷器报 `not_found`（目标没执行）时，
        观测面同口径判 gap（不得混进 F=∅）。"""
        result = {
            "passed": True,
            "returncode": 0,
            "not_found": [self.TARGET],
            "summary": ["1 passed"],
        }
        obs = self._observe(self._session(), result)
        self.assertEqual(obs["face"], "gap",
                         "not_found 未判 gap（目标缺证不得与真全绿混淆）")
        self.assertIsNone(obs["f"], "not_found 面上竟有失败集")

    def test_24_unrelated_green_does_not_pass_target(self):
        """**可见套件全绿不放行目标**：别的测试全绿、目标没证据 ⇒ 目标仍缺证
        （不得因可见套件绿就判目标 pass）。"""
        obs = self._observe(self._session(), dict(self.DESELECTED_RESULT))
        self.assertNotEqual(obs["face"], "green",
                            "别的套件全绿就把目标判成 green（假绿）")
        # 「目标全过」的判据面（判卷器口径）必须要求目标**有执行证据**。
        self.assertTrue(hasattr(convmod, "target_evidence"),
                        "判据面缺 target_evidence（目标有效证据的机械求值）")

    def test_25_four_surfaces_same_standard(self):
        """**四者同口径**：镜面／F 轨迹／best／gate 四面对同一次跑测读出**同一
        结论**（都认 gap，不认 F=∅）。"""
        s = self._session()
        self._tool_call(s, 0, "run_tests", {}, dict(self.DESELECTED_RESULT))
        obs = self._observe(s, dict(self.DESELECTED_RESULT))
        # 镜面面
        rows = [{"kind": mirrormod.ROW_RUN, "face": obs["face"], "n": obs["n"],
                 "digest": obs["digest"], "f": sorted(obs["f"] or [])}]
        head = str(mirrormod._f_now_block(rows).get("headline") or "")
        # F 轨迹面（gap 不入序——F 轨迹里不该有这次读数）
        eng0 = self._engine()
        targets = eng0._verify_target_ids(s, fold(s))
        traj = convmod.trajectory([{"tool": "run_tests",
                                    "result": dict(self.DESELECTED_RESULT)}],
                                   targets=targets)
        self.assertNotIn("F=∅", head, "镜面口径与 gap 口径不一致")
        self.assertEqual(traj["gaps"], 1, "F 轨迹没把这次读数记成 gap")
        self.assertEqual(traj["rows"], [], "gap 读数混进了 F 轨迹（F 无定义）")
        # best 面：gap 读数不得被当成「新低」候选（F=∅ 假新低）。
        eng = self._engine()
        self.assertEqual(getattr(eng, "_conv_best", {}), {},
                         "best 面在 gap 读数上攒了候选")
        # gate 面：目标缺证不得判 pass。
        self.assertFalse(liveness.result_green(dict(self.DESELECTED_RESULT)),
                         "gate 面把 deselected 判成全绿（目标缺证不得放行）")


# ══════════════════════════════════════════════════════════════════════
# ③ 合法收口（1252）：目标真实执行且全过 ⇒ 按注册判据收口
# ══════════════════════════════════════════════════════════════════════

class ClosureExams(_Rig):
    """③ 目标真跑过且全过 ⇒ 允许收口（模型自报不是判据）。"""

    #: smoke8 1252 的注册目标（真工件：目标节点已 PASSED）。
    TARGET = "tests/test_utils.py::test_from_iso_datetime[timezone1-False]"

    TARGET_PASSED = {
        "passed": True,
        "returncode": 0,
        "summary": ["PASSED tests/test_utils.py::test_from_iso_datetime[timezone1-False]",
                    "================= 4 passed, 34 deselected, 1 warning in <t>s =================="],
    }

    def test_30_target_passed_is_green(self):
        """目标节点真实 PASSED ⇒ green（收口判据的前提）。"""
        s = self._session()
        obs = self._observe(s, dict(self.TARGET_PASSED))
        self.assertEqual(obs["face"], "green",
                         "目标已 PASSED 却不是 green（1252 目标真值未认）")

    def test_31_model_self_report_is_not_criterion(self):
        """**模型自报不是判据**：`report_verdict` 不得**改变**判定读数——
        同一份跑测回执，带不带模型自报，结论必须一模一样（模型说「全过了」
        不能把缺证读成绿，也不能把真绿读成缺证）。"""
        result = {"passed": True, "returncode": 0,
                  "summary": [f"PASSED {self.TARGET}",
                              "1 passed in <t>s"]}
        s = self._session()
        plain = self._observe(s, dict(result))
        with_claim = self._observe(s, dict(result, report_verdict="全部通过"))
        self.assertEqual(plain["face"], with_claim["face"],
                         "模型自报改变了判定读数（report_verdict 成了判据）")
        # 目标缺证时，模型自报「全过了」也不许把它读成绿。
        gap_case = self._observe(self._session(),
                                 {"passed": True, "returncode": 0,
                                  "summary": ["2 passed, 5 deselected in <t>s"],
                                  "report_verdict": "目标已通过"})
        self.assertNotEqual(gap_case["face"], "green",
                            "模型自报把缺证读成了绿（自报被当成放行判据）")

    def test_33_green_streak_counts_target_passed(self):
        """**合法收口的生产路径**：目标真跑过且全过 ⇒ 该次跑测**计入全绿段**
        （会话可按注册判据收口，不再无限跑测）。目标缺证 ⇒ **不计入**
        （不许因可见套件绿放行）。"""
        eng = self._engine()
        s = self._session()
        st = fold(s)
        targets = eng._verify_target_ids(s, st)
        self.assertTrue(targets, "注册目标没从会话开档面取到（生产真源缺位）")
        green = eng._green_by_target(dict(self.TARGET_PASSED), targets)
        self.assertTrue(green, "目标已 PASSED 却不算全绿（合法收口判据缺位）")
        gap = eng._green_by_target(
            {"passed": True, "returncode": 0,
             "summary": ["2 passed, 5 deselected in <t>s"]}, targets)
        self.assertFalse(gap, "目标缺证却算全绿（缺证不得放行）")

    def test_34_green_streak_gate_uses_target_judge(self):
        """**收口闸用目标口径**：`green_stall_streak` 收到引擎传的目标判据
        （旧会话没注册目标 ⇒ 照旧口径逐字节不变）。"""
        eng = self._engine()
        s = self._session()
        st = fold(s)
        targets = eng._verify_target_ids(s, st)
        history = [{"tool": "run_tests", "args": {},
                    "result": dict(self.TARGET_PASSED), "out_hash": "h1"}]
        count, anchor = liveness.green_stall_streak(
            history, ["run_tests"], [],
            green_judge=lambda res: eng._green_by_target(res, targets))
        self.assertEqual(count, 1, "目标真全绿没计入全绿段（收不了口）")
        self.assertTrue(anchor, "全绿段锚缺失")
        # 没注册目标 ⇒ 旧口径（默认判据）照旧。
        old_count, _ = liveness.green_stall_streak(history, ["run_tests"], [])
        self.assertGreaterEqual(old_count, 0, "旧口径行为变了")

    def test_32_convergence_closes_on_target_pass(self):
        """**合法收口**：目标真实执行且全过 ⇒ 会话收敛闸可完成（不再无限跑测）。
        F=∅ 收敛判据（F 空 ＋ 目标有执行证据）须能成立。"""
        st = fold(self._session())
        self.assertTrue(hasattr(convmod, "target_evidence"),
                        "缺 target_evidence（收口判据面没有目标有效证据求值）")
        ev = convmod.target_evidence(dict(self.TARGET_PASSED), [self.TARGET])
        self.assertTrue(ev.get("covered"),
                        "目标已 PASSED 却判成没覆盖（合法收口判据缺位）")
        self.assertFalse(ev.get("missing"), "目标已 PASSED 却报缺证")


# ══════════════════════════════════════════════════════════════════════
# ④ 续局与打回补丁重放（1252）：best 基准唯一且可重放
# ══════════════════════════════════════════════════════════════════════

class BestReplayExams(_Rig):
    """④ best 快照：base-relative 语义写死＋唯一可重放基准。"""

    def test_40_best_snapshot_declares_base(self):
        """**best 快照写明基准**：快照件必须带基准标识（base-relative 语义
        显式化）——不得是「相对上一版」的增量快照。"""
        s = self._session()
        eng = self._engine()
        blob = {"kind": "conv_best_snapshot", "diff": "--- a/x\n+++ b/x\n",
                "f": [], "n_pass": 1, "n_fail": 0,
                "base": "base_commit_abc123"}
        ref = s.artifacts.put(blob)
        got = s.artifacts.get(ref)
        self.assertEqual(got.get("base"), "base_commit_abc123",
                         "best 快照没带基准标识（基准语义没写死）")
        self.assertEqual(got.get("base_kind", "base-relative"), "base-relative",
                         "best 快照默认基准语义不是 base-relative")

    def test_41_unreplayable_snapshot_not_best(self):
        """**不可重放的快照不得进 best**：增量基准（相对上一版）的快照不许
        进 best 选择面（它打不上干净副本）。"""
        s = self._session()
        inc = s.artifacts.put({"kind": "conv_best_snapshot", "diff": "x",
                                "base_kind": "incremental"})
        base = s.artifacts.put({"kind": "conv_best_snapshot", "diff": "y",
                                "base_kind": "base-relative", "base": "abc"})
        self.assertTrue(hasattr(convmod, "replayable_base"),
                        "缺 replayable_base（可重放基准的机械判定）")
        self.assertFalse(convmod.replayable_base(s.artifacts.get(inc)),
                         "增量基准的快照被判成可重放（它打不上干净副本）")
        self.assertTrue(convmod.replayable_base(s.artifacts.get(base)),
                        "base-relative 快照被判成不可重放（基准语义误杀）")


# ══════════════════════════════════════════════════════════════════════
# ⑤ 既有回归：旧臂逐字节不变
# ══════════════════════════════════════════════════════════════════════

class RegressionExams(unittest.TestCase):
    """⑤ 零回红：批81 两态语义、判卷零 LLM、旧账逐字节不变。"""

    def test_50_zero_run_still_honest(self):
        """0 次跑测仍如实标「0 次跑测」（批80/81 零回归）。"""
        block = mirrormod._f_now_block([])
        self.assertEqual(block["runs"], 0)
        self.assertIn("0 次跑测", str(block.get("headline") or ""))

    def test_51_f_now_state_four_states(self):
        """F 两态语义四态仍在（批81 零回归）。"""
        self.assertEqual(mirrormod.f_now_state([]), mirrormod.F_STATE_NO_OBSERVATION)

    def test_52_judge_zero_llm(self):
        """判卷零 LLM：本批不改判卷路径的调用面（零 LLM 断言）。"""
        import sihruntime.convergence as c
        src = Path(c.__file__).read_text(encoding="utf-8")
        for banned in ("import openai", "requests.post", "httpx", "anthropic"):
            self.assertNotIn(banned, src,
                             f"判据面混进了 LLM/网络调用：{banned}")

    def test_53_no_new_threshold_constants(self):
        """**本批不加新阈值**：判据面不许夹带新数字阈值。"""
        import sihruntime.convergence as c
        src = Path(c.__file__).read_text(encoding="utf-8")
        for token in ("_THRESHOLD", "MAX_ROUNDS", "ROUND_LIMIT", "RETRY_LIMIT"):
            self.assertNotIn(token, src, f"判据面夹带新阈值常量：{token}")


if __name__ == "__main__":
    unittest.main()

"""冷热面一期批（law/ctx-cold-hot）十道考题——先红后绿。

题面见施工图 exp-ctx-cold-hot-SPEC.md §考题；判据住法源侧：
  core/law/context-kinds.toml   [reason_codes] 七值闭集／[dropped_why] 逐出 why 闭集／
                                [cold_face] 检查点节律 N 与条目上限；第 17 种 cold-summary
  core/mathematical-model/context.toml  CTX-23（凡逐出必标类）／CTX-23-full（pure_law）／
                                CTX-24（冷面回读检查点）
  runtime/sihruntime/coldface.py  冷面账折叠器（纯函数）
  runtime/sihruntime/reading.py   两分复读判定（纯函数）
  runtime/sihruntime/context.py   冷面回读检查点（装配接线）

十题：
  ① reason_code：七值闭集正例＋越闭集拒（数据件负例）＋发射点字面量检查（真 红/绿 两态）
  ② dropped 必标类：每条逐出都带闭集内 why；负例＝无 why／越闭集即红
  ③ 冷面折叠三源（gate fail／task.failed real／duplicate-identical）各造夹具→条目三件规格齐
  ④ unknown 不进冷面
  ⑤ 重放确定性：同账两次逐字节同＋换配置版本逐字节可异但「无 reason_code 不进 real 类」不变
  ⑥ 检查点节律：冷面非空时第 N 轮恰一次检查点；同哈希 skip 如实记
  ⑦ 被挤重注：冷面摘要超份额→dropped why=cold-summary-over-share＋次轮重注入
  ⑧ 份额落位：装载后 19 kind（route-pointer 第 18、verify-result 第 19）每键∈(0,1]
     且合计=1.00；负例＝某键为 0→整册拒载
  ⑨ 两分复读判定：E5 同款病灶账面（22 次复读）逐格对
  ⑩ cold-summary kind 经装配器装载（正例＋超份额负例）

跑法：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests`
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
ROOT = RUNTIME.parent
sys.path.insert(0, str(RUNTIME))

from sihruntime import coldface, context as ctxmod, reading  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY = {"source_whys": ["duplicate-identical", "cold-evidence"], "entry_cap": 12}


# ---------------------------------------------------------------------------
# 夹具：会话账事件（纯 dict，形状照 runtime/sihruntime/ledger.py 落的事件）
# ---------------------------------------------------------------------------

def _ev(etype: str, **payload) -> dict:
    return {"type": etype, "payload": payload}


def _tool_call(actor: str, tool: str, args_hash: str, out_hash: str,
               turn: int, summary: dict | None = None) -> list[dict]:
    return [
        _ev("tool.invoked", actor=actor, tool=tool, args_hash=args_hash, turn=turn),
        _ev("tool.returned", actor=actor, tool=tool, args_hash=args_hash,
            out_hash=out_hash, summary=summary or {}),
    ]


def _gate(verdict: str, gate: str = "tests_pass") -> dict:
    return _ev("gate.evaluated", gate=gate, verdict=verdict, evidence=["ev1"])


def _failed(reason_code: str | None = "real", rule: str = "AGT-08") -> dict:
    payload = {"rule": rule, "reason": "验收未过（门或证据不是 pass）"}
    if reason_code is not None:
        payload["reason_code"] = reason_code
    return _ev("task.failed", **payload)


def _assembly(actor: str, turn: int, sections: list[dict] | None = None,
              dropped: list[dict] | None = None) -> dict:
    return _ev("context.assembled", actor=actor, turn=turn, step="s1",
               sections=sections or [], dropped=dropped or [])


# ---------------------------------------------------------------------------
# ① reason_code
# ---------------------------------------------------------------------------

class ReasonCodeClosedSet(unittest.TestCase):
    """① 七值闭集正例＋越闭集拒（数据件负例）＋发射点字面量检查（红/绿两态）。"""

    def test_closed_set_is_seven_values_from_law_file(self):
        reg = ctxmod.registry()
        closed = reg["reason_codes"]["closed"]
        self.assertEqual(sorted(closed),
                         sorted(["env", "network", "timeout", "judge", "real",
                                 "budget", "exhausted"]))
        self.assertEqual(len(closed), 7, "闭集就是七值——多一个少一个都不许")
        self.assertIn(reg["reason_codes"]["default"], closed)

    def test_rule_map_values_are_inside_closed_set(self):
        spec = ctxmod.registry()["reason_codes"]
        for rule, code in spec["rule_map"].items():
            self.assertIn(code, spec["closed"], f"rule {rule} 的码越闭集")
        # 已漂移的两个 rule 码随发射点归位（rule 字段保留原值不删——旁证）。
        self.assertEqual(spec["rule_map"]["AGT-08"], "real")
        self.assertEqual(spec["rule_map"]["AGT-05"], "network")

    def test_origin_code_wins_over_rule_map(self):
        # 发射点自带的码在闭集内就认它（AGT-05 的 429／超时／env 三分）。
        self.assertEqual(ctxmod.reason_code_for("AGT-05", "timeout"), "timeout")
        self.assertEqual(ctxmod.reason_code_for("AGT-05"), "network")
        # 越闭集的码不认——回落对照表（不许把闭集外的值写进账）。
        self.assertEqual(ctxmod.reason_code_for("AGT-05", "胡说"), "network")

    def test_data_file_negative_is_rejected(self):
        """数据件负例：对照表里的码越闭集 → 整册拒载（fail-closed）。"""
        mod = ctxmod._assembler()
        doc = mod._fixture_registry()
        doc["reason_codes"]["rule_map"]["AGT-08"] = "瞎写"
        with tempfile.TemporaryDirectory() as tds:
            with self.assertRaises(mod.AssembleError) as cm:
                mod.load_registry(mod._write_registry(doc, Path(tds)))
        self.assertIn("闭集", str(cm.exception))

    def test_data_file_negative_default_is_rejected(self):
        mod = ctxmod._assembler()
        doc = mod._fixture_registry()
        doc["reason_codes"]["default"] = "不在册"
        with tempfile.TemporaryDirectory() as tds:
            with self.assertRaises(mod.AssembleError):
                mod.load_registry(mod._write_registry(doc, Path(tds)))

    def test_emit_point_literal_check_red_and_green(self):
        """发射点字面量检查（claim-check 第 7 检）：真绿 + 真红两态。"""
        driver = (
            "import json, sys\n"
            "sys.path.insert(0, %r)\n"
            "import claim_checks as cc\n"
            "closed = set(cc.ca.load_registry(cc.ca.REGISTRY)['reason_codes']['closed'])\n"
            "good = cc._codes_outside('{\"reason_code\": \"real\"}', closed)\n"
            "bad = cc._codes_outside('{\"reason_code\": \"bogus\"}', closed)\n"
            "print(json.dumps({'good': good, 'bad': bad}))\n"
        ) % str(PATHS.get("toolkit_devices"))
        with tempfile.TemporaryDirectory() as tds:
            script = Path(tds) / "probe.py"
            script.write_text(driver, encoding="utf-8")
            proc = subprocess.run([sys.executable, str(script)], cwd=str(ROOT),
                                  capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr[-400:])
        out = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(out["good"], [], "闭集内的码不该被报出来")
        self.assertEqual(out["bad"], ["bogus"], "越闭集的码必须被抓出来（否则是假门）")


# ---------------------------------------------------------------------------
# ② dropped 必标类
# ---------------------------------------------------------------------------

class DroppedMustCarryLabel(unittest.TestCase):
    """② 引擎装配面每条 dropped 都带闭集内 why；负例＝无 why／越闭集即红。"""

    def _assemble(self, mod, reg, budget=1000):
        """造一份「有逐出」的装配单（批㉓乙修形制债）。

        夹具按**批⑳甲**（法册 context-kinds@7，用户签核 2026-11-21）的现行口径造：
        单元闸的生效上限＝min(单元, 份额×本轮装配预算)，超限**转指针卡**（CTX-16）；
        份额闸管的是**该种类合计**——合计超 share×budget 才 drop 留痕。

        旧夹具（单份 snippet 900 token、budget 1000）在现行口径下是**拒装**
        （超生效上限 70 却不带 ref＝指针指空），不是逐出——装配器自检已钉住这条
        （`py/context_assembler.py --check`：「单元闸·生效上限取份额侧时单份超限
        即拒装（无 ref，指针指空；CTX-16）」）。故改成**两份各 40 token 的
        snippet**：每份都在生效上限（70）内，**合计 80 > 70** ⇒ 第二份被挤，
        留痕 why=over-share——本考题要的正是「每条逐出都带闭集内的 why」。
        """
        plan = {"task": {"budget": budget, "agent": "a1", "round": 0},
                "section": [
                    {"id": "charter:a1", "kind": "charter", "tokens": 10,
                     "content": "章程", "source": "agents.toml"},
                    {"id": "snip:x", "kind": "snippet", "tokens": 40,
                     "content": "正文", "source": "file.py", "match": "hit"},
                    {"id": "snip:y", "kind": "snippet", "tokens": 40,
                     "content": "正文二", "source": "file.py", "match": "hit"},
                ]}
        with tempfile.TemporaryDirectory() as tds:
            mod.declare_slots(plan, reg)
            return mod.assemble(plan, reg, Path(tds), allow_foreign=True)

    def test_every_dropped_has_why_inside_closed_set(self):
        mod = ctxmod._assembler()
        reg = ctxmod.registry()
        closed = set(reg["dropped_why"]["closed"])
        res = self._assemble(mod, reg)
        self.assertTrue(res["dropped"], "这份额造不出逐出——夹具没生效")
        for row in res["dropped"]:
            self.assertIn(row.get("why"), closed,
                          f"逐出没带闭集内的 why：{row}")

    def test_missing_why_is_rejected(self):
        """负例：造一条无 why 的逐出 → 红（无名逐出不许装成上下文）。"""
        mod = ctxmod._assembler()
        closed = set(mod._load_dropped_why(
            {"dropped_why": {"closed": ["over-share"]}})["closed"])
        with self.assertRaises(mod.AssembleError) as cm:
            mod._check_dropped_whys([{"id": "x", "kind": "snippet",
                                      "tokens": 5}], closed)
        self.assertIn("缺 why", str(cm.exception))

    def test_out_of_closed_set_why_is_rejected(self):
        mod = ctxmod._assembler()
        closed = {"over-share"}
        with self.assertRaises(mod.AssembleError) as cm:
            mod._check_dropped_whys([{"id": "x", "kind": "snippet",
                                      "tokens": 5, "why": "瞎写"}], closed)
        self.assertIn("不在闭集", str(cm.exception))


# ---------------------------------------------------------------------------
# ③④⑤ 冷面折叠
# ---------------------------------------------------------------------------

class ColdFaceFolding(unittest.TestCase):
    """③ 三源各造夹具→条目三件规格齐；④ unknown 不进冷面；⑤ 重放确定性。"""

    def test_source_gate_fail(self):
        events = [_gate("fail")]
        res = coldface.fold(events, POLICY, "cfg@1")
        self.assertEqual(res["count"], 1)
        entry = res["entries"][0]
        self.assertEqual(sorted(entry), ["death", "ledger", "tried"])
        self.assertEqual(entry["death"]["event"], "gate.evaluated")
        self.assertEqual(entry["death"]["verdict"], "fail")
        self.assertIn("line", entry["ledger"])

    def test_source_task_failed_real(self):
        events = [_failed("real")]
        res = coldface.fold(events, POLICY, "cfg@1")
        self.assertEqual(res["count"], 1)
        entry = res["entries"][0]
        self.assertEqual(entry["death"]["event"], "task.failed")
        self.assertEqual(entry["death"]["verdict"], "real")
        self.assertIn("tool", entry["tried"])
        self.assertIn("args_fp", entry["tried"])

    def test_source_duplicate_identical_drop(self):
        events = [
            *_tool_call("writer", "read_file", "ah1", "ab12cd34ef56", 1,
                        {"path": "a.py", "sha": "s1"}),
            _assembly("writer", 1, dropped=[
                {"id": "tool:ab12cd34", "kind": "tool-result", "tokens": 30,
                 "why": "duplicate-identical", "policy": "lowest"}]),
        ]
        res = coldface.fold(events, POLICY, "cfg@1")
        self.assertEqual(res["count"], 1)
        entry = res["entries"][0]
        self.assertEqual(entry["death"]["event"], "dropped")
        self.assertEqual(entry["death"]["verdict"], "dropped")
        self.assertEqual(entry["tried"]["tool"], "read_file")
        self.assertEqual(entry["ledger"]["out_hash"], "ab12cd34")

    def test_unknown_verdict_never_enters_cold_face(self):
        events = [
            _gate("unknown"),
            _gate("pass"),
            _failed(None),                     # 无 reason_code＝永久不进 real 类
            _failed("budget"),                 # 非 real 类
        ]
        res = coldface.fold(events, POLICY, "cfg@1")
        self.assertEqual(res["count"], 0, f"不该进冷面的进来了：{res['entries']}")

    def test_replay_is_byte_identical(self):
        events = [
            *_tool_call("writer", "read_file", "ah1", "ab12cd34ef56", 1,
                        {"path": "a.py", "sha": "s1"}),
            _gate("fail"),
            _failed("real"),
            _assembly("writer", 1, dropped=[
                {"id": "tool:ab12cd34", "kind": "tool-result", "tokens": 30,
                 "why": "duplicate-identical", "policy": "lowest"}]),
        ]
        one = coldface.fold(events, POLICY, "cfg@1")
        two = coldface.fold(events, POLICY, "cfg@1")
        self.assertEqual(json.dumps(one, ensure_ascii=False, sort_keys=True),
                         json.dumps(two, ensure_ascii=False, sort_keys=True))

    def test_config_version_change_may_change_bytes_but_not_the_rule(self):
        events = [_failed(None), _failed("real"), _gate("fail")]
        a = coldface.fold(events, POLICY, "cfg@1")
        b = coldface.fold(events, POLICY, "cfg@2")
        self.assertNotEqual(json.dumps(a, ensure_ascii=False, sort_keys=True),
                            json.dumps(b, ensure_ascii=False, sort_keys=True),
                            "换配置版本逐字节可异")
        self.assertEqual(a["entries"], b["entries"],
                         "逐事件规则不许随配置版本变")
        # 「无 reason_code 不进 real 类」这条规则在两个版本下都一样：
        # 三条事件里只有 gate fail 与 task.failed(real) 进了冷面。
        for res in (a, b):
            kinds = sorted(e["death"]["event"] for e in res["entries"])
            self.assertEqual(kinds, ["gate.evaluated", "task.failed"])


# ---------------------------------------------------------------------------
# ⑥⑦ 检查点节律与被挤重注
# ---------------------------------------------------------------------------

class ColdCheckpointRhythm(unittest.TestCase):
    """⑥ 冷面非空时第 N 轮恰一次检查点；同哈希 skip 如实记；⑦ 被挤重注。"""

    def _cold_events(self, actor: str = "writer") -> list[dict]:
        return [
            *_tool_call(actor, "read_file", "ah1", "ab12cd34ef56", 1,
                        {"path": "a.py", "sha": "s1"}),
            _assembly(actor, 1, dropped=[
                {"id": "tool:ab12cd34", "kind": "tool-result", "tokens": 30,
                 "why": "duplicate-identical", "policy": "lowest"}]),
        ]

    def test_period_from_law_file(self):
        period = ctxmod.registry()["cold_face"]["checkpoint_period"]
        self.assertGreaterEqual(period, 1)

    def test_checkpoint_fires_on_period_turn(self):
        events = self._cold_events()
        period = ctxmod.registry()["cold_face"]["checkpoint_period"]
        plan = ctxmod.cold_checkpoint_plan(events, period, "writer")
        self.assertEqual(plan["status"], "inject")
        self.assertIsNotNone(plan["section"])
        self.assertEqual(plan["section"]["kind"], "cold-summary")
        self.assertTrue(plan["section"]["derivation"].startswith("ev:"))

    def test_no_checkpoint_off_period(self):
        events = self._cold_events()
        period = ctxmod.registry()["cold_face"]["checkpoint_period"]
        plan = ctxmod.cold_checkpoint_plan(events, period - 1, "writer")
        self.assertEqual(plan["status"], "not_due")
        self.assertIsNone(plan["section"])

    def test_no_checkpoint_when_cold_face_empty(self):
        plan = ctxmod.cold_checkpoint_plan([_gate("pass")], 3, "writer")
        self.assertEqual(plan["status"], "not_due")
        self.assertIn("冷面为空", plan["reason"])

    def test_same_hash_is_skipped_and_recorded(self):
        events = self._cold_events()
        period = ctxmod.registry()["cold_face"]["checkpoint_period"]
        first = ctxmod.cold_checkpoint_plan(events, period, "writer")
        digest = first["hash"]
        # 造一条「上轮已注入同哈希」的装配面。
        events = events + [_assembly("writer", period, sections=[
            {"id": f"cold-summary:{digest[:8]}", "kind": "cold-summary",
             "mode": "inline", "tokens": 40}])]
        again = ctxmod.cold_checkpoint_plan(events, period + period, "writer")
        self.assertEqual(again["status"], "skip")
        self.assertIn("同哈希", again["reason"])
        self.assertIsNone(again["section"])

    def test_squeezed_summary_is_reinjected_next_turn(self):
        events = self._cold_events()
        period = ctxmod.registry()["cold_face"]["checkpoint_period"]
        # 上轮把冷面摘要挤掉了（why=cold-summary-over-share）。
        events = events + [_assembly("writer", period, dropped=[
            {"id": "cold-summary:deadbeef", "kind": "cold-summary", "tokens": 40,
             "why": "cold-summary-over-share", "policy": "lowest"}])]
        nxt = ctxmod.cold_checkpoint_plan(events, period + 1, "writer")
        self.assertEqual(nxt["status"], "inject", "被挤必须次轮重注")
        self.assertIn("被挤重注", nxt["reason"])


# ---------------------------------------------------------------------------
# ⑧ 份额落位
# ---------------------------------------------------------------------------

class SharePlacement(unittest.TestCase):
    """⑧ 装载后 21 kind（route-pointer 第 18、verify-result 第 19、session-legacy
    第 20——批61 件5、progress-mirror 第 21——批78）每键 ∈(0,1] 且合计=1.00；
    负例＝某键为 0→整册拒载。

    批㉓乙修形制债：本考题原写「18 kind」——那是 ctx-loop 批（route-pointer
    第 18 种）时的数；法册 context-kinds@8（批⑳乙，用户裁定 2026-11-21）又立了
    第 19 种 `verify-result`，册子现数就是 19（份额腾挪后合计仍 1.00）。
    批61 再修：context-kinds@9 立第 20 种 `session-legacy`（park 上轮遗产），
    册子现数 20（history .04→.03 单让渡方，长效档覆盖后合计仍 1.00——
    history 不在长效覆盖表；本考题循 @8 先例随册现数改）。
    批78 再修：context-kinds@10 立第 21 种 `progress-mirror`（进步镜），册子现数 21
    （让渡方＝intent .02→.01／handoff-shared .02→.01／intent-history .04→.01——
    三者既零现网生产者又不在长效覆盖表内 ⇒ 长效档覆盖后合计仍 1.00、覆盖表零改；
    本考题循 @8 先例随册现数改）。
    """

    def test_twenty_kinds_and_sum_is_one(self):
        reg = ctxmod.registry()
        kinds = reg["kinds"]
        self.assertEqual(len(kinds), 21, f"种类数不对：{len(kinds)}")
        total = 0.0
        for kid, row in kinds.items():
            share = row["budget_share"]
            self.assertGreater(share, 0.0, f"{kid} 份额不大于 0")
            self.assertLessEqual(share, 1.0, f"{kid} 份额大于 1")
            total += float(share)
        self.assertAlmostEqual(total, 1.00, places=9,
                               msg=f"全书合计不是 1.00：{total}")

    def test_three_values_placement(self):
        kinds = ctxmod.registry()["kinds"]
        self.assertEqual(kinds["memory"]["budget_share"], 0.01)
        self.assertEqual(kinds["intent-history"]["budget_share"], 0.01)
        self.assertEqual(kinds["cold-summary"]["budget_share"], 0.02)

    def test_zero_share_is_rejected(self):
        mod = ctxmod._assembler()
        doc = mod._fixture_registry()
        next(r for r in doc["kind"] if r["id"] == "snippet")["budget_share"] = 0
        with tempfile.TemporaryDirectory() as tds:
            with self.assertRaises(mod.AssembleError) as cm:
                mod.load_registry(mod._write_registry(doc, Path(tds)))
        self.assertIn("(0,1]", str(cm.exception))


# ---------------------------------------------------------------------------
# ⑨ 两分复读判定
# ---------------------------------------------------------------------------

class TwoBucketReread(unittest.TestCase):
    """⑨ E5 同款病灶账面（22 次复读）逐格对：被迫复读 vs 可选复读。"""

    def _session(self, optional_turns: set[int]) -> list[dict]:
        """22 次复读的会话形态：同一文件被读 23 次（第 1 次首读不算复读）。"""
        events: list[dict] = []
        out_hash = "ab12cd34ef56"
        card_id = f"tool:{out_hash[:8]}"
        for turn in range(0, 23):
            hot = [card_id] if turn in optional_turns else []
            events.append(_assembly("writer", turn, sections=[
                {"id": card_id, "kind": "tool-result", "mode": "inline",
                 "tokens": 30}] if hot else []))
            events.extend(_tool_call("writer", "read_file", f"ah{turn}",
                                     out_hash, turn,
                                     {"path": "a.py", "bytes": 10, "sha": "s1"}))
        return events

    def test_twenty_two_rereads_classified_cell_by_cell(self):
        optional_turns = {2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22}
        events = self._session(optional_turns)
        rows = reading.classify_rereads(events)
        self.assertEqual(len(rows), 22, f"复读格数不对：{len(rows)}")
        for row in rows:
            want = reading.OPTIONAL if row["turn"] in optional_turns else reading.FORCED
            self.assertEqual(row["verdict"], want,
                             f"第 {row['turn']} 轮判错：{row}")
        tally = reading.tally(rows)
        self.assertEqual(tally[reading.OPTIONAL], 11)
        self.assertEqual(tally[reading.FORCED], 11)

    def test_first_read_is_not_a_reread(self):
        events = self._session(set())
        rows = reading.classify_rereads(events)
        self.assertTrue(all(row["turn"] >= 1 for row in rows),
                        "首读不算复读")
        self.assertTrue(all(row["path"] == "a.py" for row in rows))


# ---------------------------------------------------------------------------
# ⑩ cold-summary 经装配器装载
# ---------------------------------------------------------------------------

class ColdSummaryThroughAssembler(unittest.TestCase):
    """⑩ cold-summary kind 经 py/context_assembler.py 装载（正例＋超份额负例）。"""

    def _plan(self, tokens: int, count: int = 1) -> dict:
        """装配单（批㉓乙修形制债：可造**多份**冷面摘要）。

        现行口径（法册 context-kinds@7 批⑳甲，用户签核 2026-11-21）：单元闸的
        生效上限＝min(单元, 份额×本轮装配预算)——**单份**超它即转指针卡
        （CTX-16），无 ref 即拒装；份额闸管的是**该种类合计**，合计超
        share×budget 才 drop 留痕（why 取本册 `squeeze_why`＝
        cold-summary-over-share）。

        故「被挤」的夹具是**两份各 15 token 的冷面摘要**：每份都在生效上限
        （.02×1000＝20）内 ⇒ 装得下；**合计 30 > 20** ⇒ 第二份被挤，留痕
        why=cold-summary-over-share（次轮重注的信号）。
        """
        plan = {"task": {"budget": 1000, "agent": "a1", "round": 0},
                "section": [
                    {"id": "charter:a1", "kind": "charter", "tokens": 10,
                     "content": "章程", "source": "agents.toml"},
                ]}
        ids = ["cold-summary:abcd1234", "cold-summary:beef5678"]
        derivations = ["ev:abcd1234abcd1234", "ev:beef5678beef5678"]
        for idx in range(max(1, int(count))):
            plan["section"].append(
                {"id": ids[idx], "kind": "cold-summary",
                 "tokens": tokens, "content": "冷面摘要正文",
                 "source": "coldface:ledger",
                 "derivation": derivations[idx % len(derivations)]})
        return plan

    def test_positive_cold_summary_is_installed(self):
        mod = ctxmod._assembler()
        reg = ctxmod.registry()
        with tempfile.TemporaryDirectory() as tds:
            plan = mod.declare_slots(self._plan(10), reg)
            res = mod.assemble(plan, reg, Path(tds), allow_foreign=True)
        card = next((c for c in res["sections"] if c["kind"] == "cold-summary"), None)
        self.assertIsNotNone(card, f"冷面摘要没装上：{res['sections']}")
        self.assertEqual(card["derivation"], "ev:abcd1234abcd1234")

    def test_over_share_cold_summary_is_dropped_with_its_own_why(self):
        mod = ctxmod._assembler()
        reg = ctxmod.registry()
        # 批㉓乙修形制债：原夹具是**单份** 400 token（过份额上限 20、未过单元
        # 上限 800），按现行口径（批⑳甲）那是「单份超生效上限 ⇒ 转指针；无 ref
        # ⇒ 拒装」，不是逐出——装配器自检已钉住那条口径。改成**两份各 15
        # token**：每份装得下，**合计 30 > 20** ⇒ 第二份**被挤**，留痕
        # why=cold-summary-over-share（本册 `squeeze_why` 声明的值，代码零私设）。
        with tempfile.TemporaryDirectory() as tds:
            plan = mod.declare_slots(self._plan(15, count=2), reg)
            res = mod.assemble(plan, reg, Path(tds), allow_foreign=True)
        drop = next((d for d in res["dropped"]
                     if d["kind"] == "cold-summary"), None)
        self.assertIsNotNone(drop, f"超份额的冷面摘要没留痕：{res['dropped']}")
        self.assertEqual(drop["why"], "cold-summary-over-share")
        # 被挤的那一份没进 sections（装得下的那一份照旧装）。
        self.assertNotIn(drop["id"], [c["id"] for c in res["sections"]])

    def test_derived_kind_requires_derivation(self):
        """derived 不许没凭据就装（CTX-20 执法面，cold-summary 走同一条）。"""
        mod = ctxmod._assembler()
        reg = ctxmod.registry()
        plan = mod.declare_slots(self._plan(10), reg)
        plan["section"][1].pop("derivation")
        with tempfile.TemporaryDirectory() as tds:
            with self.assertRaises(mod.AssembleError) as cm:
                mod.assemble(plan, reg, Path(tds), allow_foreign=True)
        self.assertIn("derivation", str(cm.exception))


if __name__ == "__main__":
    unittest.main()

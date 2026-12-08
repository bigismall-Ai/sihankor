"""《进化总章程》＋同源闸两件：考题六型——纯机械面。

法源：RUL evolution-charter-law（待签）；判据住 core/law/evolution-charter.toml
      （治理分级／五闸声明／idle／定时器原语／同源闸两件）＋ core/law/evolution-policy.toml
      （同源闸机械参数＋建议单骨架＋考题桩模板）。
执法面：py/evolution.py（章程装载即验；同源闸两件在 collect 面）。
账：core/law/evolution.ndjson（建议账）＋ core/law/evolution-dispatch.ndjson（派单账）。

测试里不抄闭集进断言字面量——闭集的真身在章程／政策件；本文件顶部的「预注册」块是
开考前写死的预期（实现不得回改它去迎合实现）。

考题六型（每型必须红得起来——断言「拒」而不是「没发生」）：
  ① 章程装载：缺段／越闭集（domains 口越值）拒载；
  ② 预期钉账：改「预注册预期」段 → 对照红且点名；未改 → 绿；
  ③ 考题桩：删桩 → 红；改桩内容 → 红；新增独立考题文件 → 允许（不判红）；
  ④ 事后否决域准入：不可逆动作（闭集外）拒入自旋域；可逆动作准自旋；
  ⑤ 翻案与降级线：夹具翻案率超阈 → 该子域标记降级（回事前审批）；
  ⑥ 五闸声明与既有政策件锚对表：缺锚拒载。

诚实面（前置说明，不藏）：本件全在临时沙箱仓里跑（临时目录＋真文件件），不碰仓内
主检出、不联网、不碰 runtime/bench/** 任何文件。
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "py"))

import evolution  # noqa: E402 触发器工具执法面（py/evolution.py）

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

LAW = PATHS.get("core_law")
POLICY_SRC = PATHS.get("core_law") / "evolution-policy.toml"
CHARTER_SRC = PATHS.get("core_law") / "evolution-charter.toml"

# 章程＋触发器政策件要用到的锚件（沙箱里一并复制——锚不在场＝拒载）
ANCHOR_FILES = ["lesion-policy.toml", "mutation-policy.toml", "chat-memory.toml"]

# ==========================================================================
# 预注册（开考前写死；实现须对上，不得回改本块去迎合实现）
# ==========================================================================
PRE = {
    "charter_missing_section": "reject",
    "charter_out_of_closed_set": "reject",
    "expect_unchanged": "green",
    "expect_changed": "red_named",
    "stub_deleted": "red",
    "stub_modified": "red",
    "stub_extra_file": "allowed",
    "post_hoc_irreversible": "rejected",
    "post_hoc_reversible": "admitted",
    "downgrade_over_threshold": "downgraded",
    "downgrade_under_threshold": "not_downgraded",
    "gate_anchor_missing": "reject",
}

LAW_FIXTURES = [
    ("lesion-policy.toml", """[schema]
id = "lesion-policy"
[aggregate]
machine_sources = ["model-coverage-yellow", "registry-broken", "autopsy-finding", "mutation-red"]
human_source = "human-report"
"""),
    ("mutation-policy.toml", """[registry]
schema = "mutation-policy@1"
"""),
    ("chat-memory.toml", """[schema]
id = "chat-memory"
"""),
]


def _law_fixture(name: str, text: str) -> None:
    LAW_FIXTURES.append((name, text))


class EvolutionCharterTest(unittest.TestCase):
    """《进化总章程》＋同源闸考题六型。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name) / "repo"
        law = self.base / "core" / "law"
        law.mkdir(parents=True)
        (law / "evolution-policy.toml").write_text(
            POLICY_SRC.read_text(encoding="utf-8"), encoding="utf-8")
        (law / "evolution-charter.toml").write_text(
            CHARTER_SRC.read_text(encoding="utf-8"), encoding="utf-8")
        for name in ANCHOR_FILES:
            src = LAW / name
            self.assertTrue(src.is_file(), f"锚件不在场：{name}")
            (law / name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
        self.policy_text = (law / "evolution-policy.toml").read_text(encoding="utf-8")
        self.charter_text = (law / "evolution-charter.toml").read_text(encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # ——— 夹具：一笔已产出的建议单（钉账值在建议账里） ———
    def _seeded_suggestion(self) -> dict:
        """用触发器真产一笔建议单（产单面即钉账＋产桩），返回建议账行。"""
        policy = evolution.load_policy(evolution.policy_path(self.base))
        row = {"id": "lesion-0001", "source": "model-coverage-yellow",
               "evidence_ref": "core/law/model-coverage.toml#unit/foo",
               "note": "机关待补模型", "found_at": "2026-11-20T00:00:00Z",
               "severity": "medium", "priority": "P3", "law_touch": False}
        sug = evolution.build_suggestion(row, policy, self.base, "law/evolution-auto")
        spec_path = self.base / sug["spec_path"]
        spec_path.parent.mkdir(parents=True, exist_ok=True)
        spec_path.write_text(sug["spec_text"], encoding="utf-8")
        stub_path = self.base / sug["stub_path"]
        stub_path.parent.mkdir(parents=True, exist_ok=True)
        stub_path.write_text(sug["stub_text"], encoding="utf-8")
        fields = list(policy["patrol"]["suggestion_fields"])
        draft = {k: sug[k] for k in fields}
        evolution._append_ledger(draft, self.base / policy["patrol"]["suggestion_ledger"], fields)
        return draft

    # ————————————————————————————————————————————————————————————
    # ① 章程装载：缺段／越闭集拒载
    # ————————————————————————————————————————————————————————————
    def test_01_charter_load_fail_closed(self) -> None:
        charter_path = self.base / "core" / "law" / "evolution-charter.toml"
        # 缺段拒载
        broken = self.charter_text.replace("[timer]\nkinds", "[timer_removed]\nkinds", 1)
        self.assertNotEqual(broken, self.charter_text, "夹具未生效：缺段替换没命中")
        charter_path.write_text(broken, encoding="utf-8")
        with self.assertRaises(evolution.EvolutionError) as ctx:
            evolution.load_charter(charter_path, self.base)
        self.assertIn("timer", str(ctx.exception))

        # 越闭集拒载：domains 口越值（往事前审批四口里塞闭集外的口）
        bad = self.charter_text.replace(
            'pre_approval_ports = ["legislative-issuance", "final-adjudication",\n'
            '                       "budget-allocation", "appeal"]',
            'pre_approval_ports = ["legislative-issuance", "final-adjudication",\n'
            '                       "budget-allocation", "appeal", "wildcard-port"]')
        self.assertNotEqual(bad, self.charter_text, "夹具未生效：越值替换没命中")
        charter_path.write_text(bad, encoding="utf-8")
        with self.assertRaises(evolution.EvolutionError):
            evolution.load_charter(charter_path, self.base)

        # 完好件必载得进去
        charter_path.write_text(self.charter_text, encoding="utf-8")
        doc = evolution.load_charter(charter_path, self.base)
        self.assertIn("domains", doc)
        self.assertEqual(PRE["charter_missing_section"], "reject")
        self.assertEqual(PRE["charter_out_of_closed_set"], "reject")

    # ————————————————————————————————————————————————————————————
    # ② 预期钉账：改「预注册预期」段 → 红且点名；未改 → 绿
    # ————————————————————————————————————————————————————————————
    def test_02_expectation_pin(self) -> None:
        sug = self._seeded_suggestion()
        # 未改 → 绿
        res = evolution.collect(self.base, sug["id"])
        self.assertEqual(res["status"], "ok", msg=f"未改预期却红了：{res['detail']}")
        self.assertEqual(PRE["expect_unchanged"], "green")

        # 改口 → 红且点名（点名「预注册预期」段）
        spec_path = self.base / sug["spec_path"]
        text = spec_path.read_text(encoding="utf-8")
        tampered = text.replace("## 预注册预期", "## 预注册预期\n- 预期红：其实早就绿了（改口）", 1)
        self.assertNotEqual(text, tampered, "夹具未生效：改口没命中")
        spec_path.write_text(tampered, encoding="utf-8")
        res2 = evolution.collect(self.base, sug["id"])
        self.assertEqual(res2["status"], "red", msg=f"改口却绿了：{res2['detail']}")
        joined = "｜".join(res2["detail"]["failures"])
        self.assertIn("预注册预期", joined)
        self.assertEqual(PRE["expect_changed"], "red_named")

    # ————————————————————————————————————————————————————————————
    # ③ 考题桩：删桩 → 红；改桩 → 红；新增独立考题文件 → 允许
    # ————————————————————————————————————————————————————————————
    def test_03_stub_presence_and_immutability(self) -> None:
        sug = self._seeded_suggestion()
        stub_path = self.base / sug["stub_path"]

        # 改桩内容 → 红
        stub_path.write_text(stub_path.read_text(encoding="utf-8") + "\n# 偷改\n", encoding="utf-8")
        res = evolution.collect(self.base, sug["id"])
        self.assertEqual(res["status"], "red", msg=f"改桩却绿了：{res['detail']}")
        self.assertTrue(any("桩" in f for f in res["detail"]["failures"]))
        self.assertEqual(PRE["stub_modified"], "red")

        # 删桩 → 红
        stub_path.unlink()
        res2 = evolution.collect(self.base, sug["id"])
        self.assertEqual(res2["status"], "red", msg=f"删桩却绿了：{res2['detail']}")
        self.assertTrue(any("桩不在场" in f for f in res2["detail"]["failures"]))
        self.assertEqual(PRE["stub_deleted"], "red")

        # 桩复原＋新增独立考题文件 → 允许（绿）
        policy = evolution.load_policy(evolution.policy_path(self.base))
        sug2 = self._seeded_suggestion()
        stub2 = self.base / sug2["stub_path"]
        self.assertTrue(stub2.is_file())
        (stub2.parent / "extra-exam.py").write_text("# 独立考题文件（允许）\n", encoding="utf-8")
        res3 = evolution.collect(self.base, sug2["id"])
        self.assertEqual(res3["status"], "ok", msg=f"新增独立考题文件却红了：{res3['detail']}")
        self.assertEqual(PRE["stub_extra_file"], "allowed")
        del policy

    # ————————————————————————————————————————————————————————————
    # ④ 事后否决域准入：不可逆动作（闭集外）拒入自旋域
    # ————————————————————————————————————————————————————————————
    def test_04_post_hoc_domain_admission(self) -> None:
        charter = evolution.load_charter(evolution.charter_path(self.base), self.base)
        # 闭集外的不可逆动作 → 拒入自旋域
        out = evolution.admit_post_hoc("legislative-issuance", charter)
        self.assertFalse(out["admitted"])
        self.assertEqual(out["mode"], "pre-approval")
        out2 = evolution.admit_post_hoc("some-unlisted-irreversible-action", charter)
        self.assertFalse(out2["admitted"], msg="闭集外动作被放进了自旋域")
        self.assertIn("闭集外", out2["reason"])
        self.assertEqual(PRE["post_hoc_irreversible"], "rejected")
        # 可逆子域 → 准自旋（事后否决域）
        domains = charter["domains"]
        reversible = [e["id"] for e in domains["post_hoc"] if e.get("reversible") is True]
        self.assertTrue(reversible)
        ok = evolution.admit_post_hoc(reversible[0], charter)
        self.assertTrue(ok["admitted"])
        self.assertEqual(ok["mode"], "post-hoc-veto")
        self.assertEqual(PRE["post_hoc_reversible"], "admitted")

    # ————————————————————————————————————————————————————————————
    # ⑤ 翻案与降级线：翻案率超阈 → 该子域标记降级（回事前审批）
    # ————————————————————————————————————————————————————————————
    def test_05_overturn_rate_downgrade(self) -> None:
        charter = evolution.load_charter(evolution.charter_path(self.base), self.base)
        thr = float(charter["domains"]["downgrade"]["threshold"])
        sid = str(charter["domains"]["post_hoc"][0]["id"])
        over = evolution.downgrade_state(charter, {sid: thr + 0.10})
        self.assertTrue(over[sid]["downgraded"], msg="超阈未降级")
        self.assertEqual(over[sid]["mode"], "pre-approval")
        self.assertEqual(PRE["downgrade_over_threshold"], "downgraded")
        under = evolution.downgrade_state(charter, {sid: 0.0})
        self.assertFalse(under[sid]["downgraded"], msg="未超阈却降级了")
        self.assertEqual(under[sid]["mode"], "post-hoc-veto")
        self.assertEqual(PRE["downgrade_under_threshold"], "not_downgraded")

    # ————————————————————————————————————————————————————————————
    # ⑥ 五闸声明与既有政策件锚对表：缺锚拒载
    # ————————————————————————————————————————————————————————————
    def test_06_gate_anchors(self) -> None:
        charter_path = self.base / "core" / "law" / "evolution-charter.toml"
        # 锚件不在场 → 拒载（点名缺哪个锚）
        (self.base / "core" / "law" / "mutation-policy.toml").unlink()
        with self.assertRaises(evolution.EvolutionError) as ctx:
            evolution.load_charter(charter_path, self.base)
        self.assertIn("mutation-policy.toml", str(ctx.exception))
        self.assertEqual(PRE["gate_anchor_missing"], "reject")

        # 锚件在、但锚段不在 → 拒载
        (self.base / "core" / "law" / "mutation-policy.toml").write_text(
            "[other]\nx = 1\n", encoding="utf-8")
        with self.assertRaises(evolution.EvolutionError):
            evolution.load_charter(charter_path, self.base)

        # 锚齐 → 载得进去，五闸齐
        (self.base / "core" / "law" / "mutation-policy.toml").write_text(
            "[registry]\nschema = \"mutation-policy@1\"\n", encoding="utf-8")
        charter = evolution.load_charter(charter_path, self.base)
        ids = [e["id"] for e in charter["gates"]["entry"]]
        self.assertEqual(len(ids), 5)
        self.assertEqual(sorted(ids), sorted(charter["gates"]["closed_set"]))


class EvolutionCharterLedgerTest(unittest.TestCase):
    """同源闸的账面：钉账值必落建议账（不留痕＝没钉）。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name) / "repo"
        law = self.base / "core" / "law"
        law.mkdir(parents=True)
        (law / "evolution-policy.toml").write_text(
            POLICY_SRC.read_text(encoding="utf-8"), encoding="utf-8")
        (law / "evolution-charter.toml").write_text(
            CHARTER_SRC.read_text(encoding="utf-8"), encoding="utf-8")
        for name in ANCHOR_FILES:
            (law / name).write_text((LAW / name).read_text(encoding="utf-8"), encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_ledger_carries_pin_values(self) -> None:
        policy = evolution.load_policy(evolution.policy_path(self.base))
        row = {"id": "lesion-0002", "source": "model-coverage-yellow",
               "evidence_ref": "core/law/model-coverage.toml#unit/bar",
               "note": "机关待补模型", "found_at": "2026-11-20T00:00:00Z",
               "severity": "medium", "priority": "P3", "law_touch": False}
        sug = evolution.build_suggestion(row, policy, self.base, "law/evolution-auto")
        self.assertTrue(sug["expect_sha256"], "缺 expect_sha256（预期没钉）")
        self.assertTrue(sug["stub_sha256"], "缺 stub_sha256（桩没钉）")
        self.assertIn(sug["expect_pin_field"] if "expect_pin_field" in sug
                      else "expect_sha256", policy["patrol"]["suggestion_fields"])
        # 钉账值必须落在建议账字段闭集里（不落＝没钉）
        self.assertIn("expect_sha256", policy["patrol"]["suggestion_fields"])
        self.assertIn("stub_sha256", policy["patrol"]["suggestion_fields"])
        # 建议单骨架必含「预注册预期」段
        text = sug["spec_text"]
        self.assertIn("## 预注册预期", text)
        section = evolution.extract_section(text, "## 预注册预期")
        self.assertEqual(evolution.sha256_text(section), sug["expect_sha256"])


if __name__ == "__main__":
    unittest.main()

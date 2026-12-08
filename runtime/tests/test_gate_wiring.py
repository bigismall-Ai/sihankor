"""接门批考题面（gate-wiring）——五型：接门后断链数下降且逐项可点名／门真执行／反向摘锚／留红不消失／登记闭集纪律不破。

法源面：core/law/enforcement-registry.toml（登记册三态与机核钉）
判据面：core/law/gate-wiring.toml（钉面／执法面／留红码闭集）
执法面：py/gate_wiring.py（接门核验器）、py/runtime_tests.py（真机运行时门）
跑法：cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p "test_gate_wiring.py"

五型（先红后绿，每型必须红得起来）：
  ① 断链数下降且逐项可点名：接门批后接门批桶断链数 ≤ 接门批前，且每条断链行带留红码可点名；
  ② 抽验门真实执行（正向）：机核钉的法 ID 真身在该门钉面件里，执法点落在该门执法面内；
  ③ 反向：摘锚→红（复原绿）——把某条机核钉摘掉／改坏，覆盖面查必红；
  ④ 档二留红项如实出现在红清单（不消失不硬绿）：留红行仍在 broken 面且带闭集留红码；
  ⑤ 登记闭集纪律不破（越值拒载照旧）：覆盖面册越值／闭集外留红码／越闭集键皆拒载。
"""
from __future__ import annotations

import copy
import json
import re
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))

import cli_registry as cr  # noqa: E402 三方共用同一读法（sih／gates／guide），防漂成两本账
# 指针：登记册键闭集（ENTRY_KEYS）两条断言已移入 enforcement_registry 自己的
# 自测面（runtime/tests/test_enforcement_registry.py）——本件不再 import
# enforcement_registry（那是一对 cross 对，见设计件 §3.3 栏三第五对）。
import gate_wiring as gw  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

REGISTRY = PATHS.get("core_law") / "enforcement-registry.toml"
WIRING = PATHS.get("core_law") / "gate-wiring.toml"

# 接门批前读数（批前实跑留痕，禁手抄漂移：本批接门前 scan 实测值）
BEFORE = {"broken_total": 74, "redlist": 105, "batch": 55}
# 接门批桶内现总数：接门批前 55 ＋ 第13册《进化控制册》接门批 6（全数接上，无新留红）
# ＋ 排队与恰好一次消费批 2（LSE-07 序律／LSE-08 恰好一次消费律——全数接上，无新留红）
# ＝ 接门数＋留红数（桶内总数随接门批增长而增长：法条接上门就入桶，不接的留红留桶）。
# ＋ 触发面法源批 2（EVC-07 到达律／EVC-08 到期律——全数接上，无新留红；2026-11-21）
# ＋ 蒸馏丙路线第一批（批㊾ 2026-11-26）：桶内七条断链转绿（断链数减、接门数增，
#   桶内归属守恒不变）＋ 桶外一条升格（ONT-03 总台独拼：装载对表试点，纯 law→enforced，
#   接门数 ＋1）＝ 67。
# ＋ 数学治理补批（批88，2026-12-01）：AGT-40 判卷分数定义域／INT-27 意图树与工单同会话绑定
#   两条全数接上（机核钉在位、无新留红）＝ 72。
# ＋ taskbook 接线补齐批（2026-12-01）：LSE-13 派工失败熔断律接上门——机核钉
#   runtime/tests/test_dispatch_contract.py 落进真机运行时门 pin 面（接门数 ＋1、无新留红）＝ 73。
# ＋ P-228 正规取消（2026-12-01）：LSE-14 接上门＝74。
# ＋ 决策登记机械执法（2026-12-01）：AGT-42/43/44 三条接上门＝77。
# ＋ 记忆隔离与转正（2026-12-02）：MEM-13/14/15 三条接上门＝80。
# ＋ 并发硬闸（2026-12-02）：AGT-45 接上门＝81。
# ＋ Z1 上下文闭集（2026-12-05）：CTX-28 槽位声明／闭集执法接上门＝82。
BUCKET_TOTAL = 82
BATCH = "接门批"


def _registry() -> dict:
    return tomllib.loads(REGISTRY.read_text(encoding="utf-8"))


def _wiring() -> dict:
    return tomllib.loads(WIRING.read_text(encoding="utf-8"))


def _broken(doc: dict) -> list[dict]:
    return [e for e in doc.get("entry", []) if isinstance(e, dict) and e.get("status") == "broken"]


def _batch_items(doc: dict) -> list[dict]:
    return [e for e in _broken(doc) if e.get("deadline") == BATCH]


class GateWiringExam(unittest.TestCase):
    # —— ① 断链数下降且逐项可点名 ——
    def test_broken_count_dropped_and_each_item_nameable(self):
        doc = _registry()
        broken = _broken(doc)
        self.assertLess(len(broken), BEFORE["broken_total"],
                        f"断链总数未下降：{len(broken)} ≮ {BEFORE['broken_total']}")
        batch = _batch_items(doc)
        self.assertLess(len(batch), BEFORE["batch"],
                        f"接门批桶断链数未下降：{len(batch)} ≮ {BEFORE['batch']}")
        # 逐项可点名：每条断链行都有 fact_id＋留红码（不留无名债）
        for row in broken:
            self.assertTrue(row.get("fact_id"), "断链行缺 fact_id（不可点名）")
            self.assertIn("留红码=", str(row.get("note") or ""),
                          f"{row.get('fact_id')} 断链行缺留红码（不可点名）")
        # 三分归属总数守恒：接门批桶内 接门数＋留红数 ＝ 桶内总数
        wired = [e for e in doc.get("entry", [])
                 if e.get("status") == "enforced"
                 and any(gw.machine_nail_path(t.get("ref", ""))
                         for t in (e.get("tests") or []) if isinstance(t, dict))]
        self.assertEqual(len(wired) + len(batch), BUCKET_TOTAL,
                         "接门批桶内三分归属不守恒（接门数＋留红数 ≠ 桶内总数）")

    # —— ② 抽验门真实执行（正向：锚在→绿） ——
    def test_machine_nails_are_real(self):
        wiring = _wiring()
        doc = _registry()
        cli_rows, problems = cr.load()
        self.assertFalse(problems, f"CLI 注册表装载即验红：{problems}")
        gates = gw.gate_names()
        self.assertEqual(gw.coverage_problems(wiring, doc, gates, cli_rows), [],
                         "覆盖面查有红（机核钉不是真的）")
        # 抽验十条：钉面件里法 ID 真身在（逐字 grep）
        wired = [e for e in doc.get("entry", [])
                 if e.get("status") == "enforced"
                 and any(gw.machine_nail_path(t.get("ref", ""))
                         for t in (e.get("tests") or []) if isinstance(t, dict))]
        self.assertGreaterEqual(len(wired), 5, "机核钉不足五条（抽验面太小）")
        for row in wired[:5] + wired[-5:]:
            fid = row["fact_id"]
            nail = next(t for t in row["tests"] if gw.machine_nail_path(t.get("ref", "")))
            path = gw.machine_nail_path(nail["ref"])
            text = (REPO / path).read_text(encoding="utf-8", errors="ignore")
            self.assertRegex(text, rf"(?<![A-Za-z0-9-]){fid}(?![0-9])",
                             f"{fid} 的法 ID 不在钉面件 {path} 里（门跑时没在跑该条）")

    # —— ③ 反向：摘锚→红（复原绿） ——
    def test_reverse_unanchor_turns_red(self):
        wiring = _wiring()
        doc = _registry()
        cli_rows, _ = cr.load()
        gates = gw.gate_names()
        self.assertEqual(gw.coverage_problems(wiring, doc, gates, cli_rows), [])

        # 摘锚一：把某条机核钉改到钉面外 → 必红
        bad = copy.deepcopy(doc)
        target = next(e for e in bad["entry"]
                      if e.get("status") == "enforced"
                      and any(gw.machine_nail_path(t.get("ref", ""))
                              for t in (e.get("tests") or []) if isinstance(t, dict)))
        target["tests"][0]["ref"] = "core/law/agents-template.toml::摘锚坏样"
        self.assertTrue(gw.coverage_problems(wiring, bad, gates, cli_rows),
                        "反向摘锚未变红（接线没真起作用）")
        # 复原：原样回灌 → 必绿
        self.assertEqual(gw.coverage_problems(wiring, doc, gates, cli_rows), [],
                         "复原后仍红（复原失败）")

    # —— ④ 档二留红项如实出现在红清单（不消失不硬绿） ——
    def test_red_items_stay_in_redlist_with_code(self):
        doc = _registry()
        red_codes = set((_wiring().get("red") or {}).get("codes") or [])
        self.assertTrue(red_codes, "留红码闭集缺位")
        for row in _broken(doc):
            note = str(row.get("note") or "")
            self.assertIn("留红码=", note, f"{row.get('fact_id')} 留红行未带留红码")
            for code in note.split("留红码=")[1:]:
                code = code.split("——")[0].split("；")[0].strip()
                self.assertIn(code, red_codes, f"{row.get('fact_id')} 留红码越闭集：{code}")
            # 留红行仍是 broken（不许硬绿）：status 由登记册现读
            self.assertEqual(row.get("status"), "broken")
        # 留红码分布可点名（报告面）
        dist: dict[str, list[str]] = {}
        for row in _broken(doc):
            code = str(row.get("note") or "").split("留红码=")[1].split("——")[0].strip()
            dist.setdefault(code, []).append(row["fact_id"])
        self.assertTrue(dist, "留红分布为空（不可能——断链必留红）")

    # —— ⑤ 登记闭集纪律不破（越值拒载照旧） ——
    def test_closed_set_still_rejects(self):
        # ⑤-1 覆盖面册越闭集键 → 拒载
        # 用真文件读法验：改判据件的键名再读（越闭集键即拒载）
        raw = WIRING.read_text(encoding="utf-8")
        tampered = raw.replace('name = "真机运行时"', 'name = "真机运行时"\nbogus_key = "越值"', 1)
        tmp = Path("/tmp/_gw_tampered_wiring.toml")
        tmp.write_text(tampered, encoding="utf-8")
        _, problems = gw.load_law(tmp)
        self.assertTrue(problems, "覆盖面册越闭集键未被拒载（闭集纪律破了）")
        # ⑤-2 留红码越闭集 → 登记册行必红（核验器抓到）
        doc = _registry()
        bad_reg = copy.deepcopy(doc)
        row = next(e for e in bad_reg["entry"] if e.get("status") == "broken")
        row["note"] = str(row.get("note") or "") + " 留红码=not-a-code"
        cli_rows, _ = cr.load()
        problems = gw.coverage_problems(_wiring(), bad_reg, gw.gate_names(), cli_rows)
        self.assertTrue(any("留红码越闭集" in p for p in problems),
                        "留红码越闭集未被抓住（闭集纪律破了）")
        # ⑤-3 登记册 schema 闭集仍破（多键即红）——执法登记册自身纪律未被本批放宽
        # 指针：「登记册键闭集（ENTRY_KEYS）含 deadline／upgrade_when」两条断言
        # **已移入 enforcement_registry 自己的自测面**
        # （runtime/tests/test_enforcement_registry.py，owner＝py/enforcement_registry.py）：
        # 键闭集是登记册自己的契约，由登记册自证——本件不再 import enforcement_registry
        # （那是一对 cross 对：登记册只作参照系、断言的被测对象是登记册自己的键闭集——
        # 设计件 device-openings-design.md §3.3 栏三第五对，归登记册自测面）。


class GateRunnerExam(unittest.TestCase):
    """门跑实证：接门两门真跑（真机运行时门跑钉面考题；接门门跑覆盖面核验）。"""

    def test_runtime_gate_runs(self):
        proc = subprocess.run([sys.executable, "py/runtime_tests.py", "--stats"],
                              cwd=str(REPO), capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, f"真机运行时门读数面红：{proc.stdout[-400:]}")
        payload = json.loads([ln for ln in proc.stdout.splitlines() if ln.startswith("{")][-1])
        self.assertGreaterEqual(payload["detail"]["count"], 20, "钉面件数太少（覆盖面不够）")

    def test_wiring_gate_runs(self):
        proc = subprocess.run([sys.executable, "py/gate_wiring.py"],
                              cwd=str(REPO), capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, f"接门门红：{proc.stdout[-400:]}")
        payload = json.loads([ln for ln in proc.stdout.splitlines() if ln.startswith("{")][-1])
        self.assertGreaterEqual(payload["detail"]["machine_nails"], 30, "机核钉太少")
        self.assertGreaterEqual(payload["detail"]["red_coded"], 30, "留红码行太少")


if __name__ == "__main__":
    unittest.main()

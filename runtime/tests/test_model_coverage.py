#!/usr/bin/env python3
"""模型覆盖三态闸考题（model-coverage）——先红后绿八型。

跑法：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p "test_model_coverage.py" -v`

八型（预注册）：
  ①未登记机关 → 门红＋点名            ⑤真锚 → 门绿
  ②provisional 缺 reason → 拒载        ⑥三态闭集越值 → 拒载
  ③provisional 缺 reason 补齐 → 门黄   ⑦扫描面现算：注册表加假工具 → 门红点名它
    （＋待补法清单点名＋挂牌天数）      ⑧黄不进红名单（红名单基线不劣化）
  ④modeled 挂假锚 → 拒载
"""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

_spec = importlib.util.spec_from_file_location("model_coverage", PATHS.path("file_py_model_coverage_py"))
mc = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(mc)


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    return json.dumps(str(value), ensure_ascii=False)


def _workspace(cli_names: list[str], entries: list[dict], units: list[dict],
               policy_sections: list[str] | None = None) -> Path:
    """搭一间临时法源仓：cli-registry／enforcement-registry／政策件／model-coverage 本件。"""
    tmp = Path(tempfile.mkdtemp(prefix="mc-"))
    law = tmp / "core" / "law"
    law.mkdir(parents=True)

    cli_lines = ["[registry]", 'ruling = "cli-registry"', ""]
    for name in cli_names:
        cli_lines += ["[[cli]]", f'name = "{name}"', f'path = "py/{name}.py"',
                      f'usage = "假工具 {name}。"', "in_gates = false", 'note = "考题件"', ""]
    (law / "cli-registry.toml").write_text("\n".join(cli_lines), encoding="utf-8")

    reg_lines = ["[registry]", 'schema = "enforcement-registry@1"', ""]
    for entry in entries:
        reg_lines += ["[[entry]]", f'fact_id = "{entry["fact_id"]}"',
                      f'book = "{entry.get("book", "agent-runtime.toml")}"',
                      f'status = "{entry.get("status", "enforced")}"',
                      f'note = "{entry.get("note", "考题件")}"', ""]
    (law / "enforcement-registry.toml").write_text("\n".join(reg_lines), encoding="utf-8")

    pol_lines = ["[meta]", 'note = "考题政策件"']
    for section in policy_sections or []:
        pol_lines += ["", f"[{section}]", 'note = "考题判据段"']
    (law / "policy.toml").write_text("\n".join(pol_lines), encoding="utf-8")

    mc_lines = [
        "[registry]", 'schema = "model-coverage@1"', 'ruling = "model-coverage-law"', "",
        "[schema]", 'coverages = ["modeled", "provisional"]',
        'kinds = ["tool", "policy", "engine"]', 'anchors = ["fact", "ruling"]',
        'unregistered = "red"', "",
        "[scan]", 'cli_registry = "core/law/cli-registry.toml"',
        'policy_files = ["core/law/policy.toml"]', 'policy_exclude = ["meta"]',
        'engine_registry = "core/law/enforcement-registry.toml"', 'engine_field = "enforcers"',
        "",
    ]
    for unit in units:
        mc_lines.append("[[unit]]")
        for key, value in unit.items():
            mc_lines.append(f"{key} = {_toml_value(value)}")
        mc_lines.append("")
    (law / "model-coverage.toml").write_text("\n".join(mc_lines), encoding="utf-8")
    return tmp


class ModelCoverageGateTest(unittest.TestCase):
    """八型考题（先红后绿）：每型一断言，红在机理不在期望值。"""

    def _run(self, tmp: Path):
        facts, fact_problems = mc.load_facts(tmp / "core" / "law" / "enforcement-registry.toml")
        self.assertEqual(fact_problems, [], "考题仓的登记册必须能装载")
        doc, law_problems = mc.load_law(tmp / "core" / "law" / "model-coverage.toml", facts=facts)
        surface, scan_problems = mc.scan_surface(doc, tmp)
        self.assertEqual(scan_problems, [], "考题仓的扫描面必须能装载")
        result = mc.evaluate(doc, surface, facts, today=date(2026, 11, 19))
        return doc, law_problems, result

    # ①未登记机关 → 门红＋点名
    def test_unregistered_unit_is_red_and_named(self):
        tmp = _workspace(["tool-a"], [{"fact_id": "AGT-01"}],
                         [{"name": "tool-b", "kind": "tool", "coverage": "modeled", "anchor": "fact",
                           "fact_id": "AGT-01"}])
        _, _, result = self._run(tmp)
        self.assertTrue(result["red"], "未登记机关必须红")
        red_names = [item["name"] for item in result["red"]]
        self.assertIn("tool-a", red_names, "红必须点名未登记的机关")
        self.assertTrue(any("未经允许的代码写入" in item["reason"] for item in result["red"]),
                        "红理由须是「未经允许的代码写入」")

    # ②provisional 缺 reason → 拒载
    def test_provisional_without_reason_is_rejected(self):
        tmp = _workspace(["tool-a"], [{"fact_id": "AGT-01"}],
                         [{"name": "tool-a", "kind": "tool", "coverage": "provisional",
                           "since": "2026-11-19"}])
        facts, _ = mc.load_facts(tmp / "core" / "law" / "enforcement-registry.toml")
        _, problems = mc.load_law(tmp / "core" / "law" / "model-coverage.toml", facts=facts)
        self.assertTrue(problems, "provisional 缺 reason 必须拒载")
        self.assertTrue(any("缺 reason" in p for p in problems), f"拒载须点名缺 reason：{problems}")

    # ③补齐 reason → 门黄＋待补法清单点名＋挂牌天数
    def test_provisional_with_reason_is_yellow_with_pending_list(self):
        tmp = _workspace(["tool-a"], [{"fact_id": "AGT-01"}],
                         [{"name": "tool-a", "kind": "tool", "coverage": "provisional",
                           "reason": "先码后法候补数学模型", "since": "2026-11-09"}])
        _, _, result = self._run(tmp)
        self.assertEqual(result["red"], [], "黄不进红名单")
        self.assertEqual(len(result["yellow"]), 1)
        item = result["yellow"][0]
        self.assertEqual(item["name"], "tool-a", "待补法清单须点名机关")
        self.assertIn("先码后法", item["reason"])
        self.assertEqual(item["days"], 10, "挂牌天数须算出来（2026-11-09 → 2026-11-19）")

    # ④modeled 挂假锚 → 拒载
    def test_modeled_with_fake_anchor_is_rejected(self):
        tmp = _workspace(["tool-a"], [{"fact_id": "AGT-01"}],
                         [{"name": "tool-a", "kind": "tool", "coverage": "modeled", "anchor": "fact",
                           "fact_id": "NO-SUCH-FACT"}])
        facts, _ = mc.load_facts(tmp / "core" / "law" / "enforcement-registry.toml")
        _, problems = mc.load_law(tmp / "core" / "law" / "model-coverage.toml", facts=facts)
        self.assertTrue(problems, "假锚必须拒载")
        self.assertTrue(any("不在执法登记册" in p for p in problems), f"拒载须点名假锚：{problems}")

    # ⑤真锚 → 门绿
    def test_modeled_with_real_anchor_is_green(self):
        tmp = _workspace(["tool-a"], [{"fact_id": "AGT-01", "status": "enforced"}],
                         [{"name": "tool-a", "kind": "tool", "coverage": "modeled", "anchor": "fact",
                           "fact_id": "AGT-01"}])
        _, problems, result = self._run(tmp)
        self.assertEqual(problems, [], "真锚必须装载通过")
        self.assertEqual(result["red"], [])
        self.assertEqual(len(result["green"]), 1)
        self.assertEqual(result["green"][0]["fact_id"], "AGT-01")
        self.assertEqual(result["green"][0]["anchor_status"], "enforced")

    # ⑥三态闭集越值 → 拒载
    def test_coverage_outside_closed_set_is_rejected(self):
        tmp = _workspace(["tool-a"], [{"fact_id": "AGT-01"}],
                         [{"name": "tool-a", "kind": "tool", "coverage": "gray"}])
        facts, _ = mc.load_facts(tmp / "core" / "law" / "enforcement-registry.toml")
        _, problems = mc.load_law(tmp / "core" / "law" / "model-coverage.toml", facts=facts)
        self.assertTrue(problems, "闭集外值必须拒载")
        self.assertTrue(any("越闭集" in p for p in problems), f"拒载须点名越闭集：{problems}")

    # ⑦扫描面现算：注册表加一个假工具 → 门红点名它（证明真读注册表，不靠手抄清单）
    def test_scan_reads_registry_live(self):
        tmp = _workspace(["tool-a"], [{"fact_id": "AGT-01"}],
                         [{"name": "tool-a", "kind": "tool", "coverage": "modeled", "anchor": "fact",
                           "fact_id": "AGT-01"}])
        _, _, before = self._run(tmp)
        self.assertEqual(before["red"], [], "基线须绿")
        # 现算：注册表里追加一个没登记的假工具，法源件一字不改
        cli_path = tmp / "core" / "law" / "cli-registry.toml"
        cli_path.write_text(cli_path.read_text(encoding="utf-8") + (
            '\n[[cli]]\nname = "fake-tool"\npath = "py/fake_tool.py"\n'
            'usage = "假工具。"\nin_gates = false\nnote = "考题件"\n'), encoding="utf-8")
        _, _, after = self._run(tmp)
        self.assertTrue(after["red"], "注册表新增的未登记机关必须红")
        self.assertIn("fake-tool", [item["name"] for item in after["red"]],
                      "红必须点名注册表里新出现的假工具")

    # ⑧黄不进红名单（现有基线红不劣化）
    def test_yellow_does_not_enter_red_list(self):
        tmp = _workspace(["tool-a"], [{"fact_id": "AGT-01"}],
                         [{"name": "tool-a", "kind": "tool", "coverage": "provisional",
                           "reason": "先码后法候补数学模型", "since": "2026-11-19"}])
        _, _, result = self._run(tmp)
        self.assertEqual(result["red"], [], "黄不进红名单——红名单基线不劣化")
        self.assertEqual(result["green"], [])
        self.assertEqual(len(result["yellow"]), 1)

    # 附：门自带的负例自证（五型坏料必须被抓到）
    def test_gate_selftest_kills_five_bad_shapes(self):
        self.assertEqual(mc._selftest(), [], "负例自证必须全抓到")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""锚校准批考题（anchor-calibration）——四态制＋数模升级清单，先红后绿七型。

跑法：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p "test_anchor_calibration.py" -v`

七型（预注册）：
  ①ruling 锚指向不存在件 → 拒载点名
  ②ruling 锚指向未签发伪裁定（末行无「来源：」的夹具）→ 拒载
  ③ruling 锚装载 → 绿(ruling)＋升级清单自动点名该机关
  ④同机关补 fact_id 换锚 → 出队（清单不再点名）
  ⑤四态计数读数（夹具册四态各一 → 读数 1/1/1/红1＋清单1）
  ⑥锚类型越闭集值 → 拒载
  ⑦校准幂等：重跑校准器结果不变（已转绿的不再动）

七型全部在内存夹具上跑：不碰仓内法源件（真仓读数由门禁面负责）。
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

TODAY = date(2026, 11, 19)
GOOD_RULING = "# 考题裁定（已签发）\n\n## 一、正文\n\n- 考题件。\n\n来源：考题夹具。\n"
PSEUDO_RULING = "# 考题伪裁定\n\n## 一、正文\n\n- 末行无「来源：」的伪裁定。\n"


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    return json.dumps(str(value), ensure_ascii=False)


def _workspace(units: list[dict], cli_names: list[str] | None = None,
               rulings: dict[str, str] | None = None) -> Path:
    """搭一间临时法源仓：注册表／登记册／政策件／model-coverage 本件／裁定件目录。"""
    tmp = Path(tempfile.mkdtemp(prefix="ac-"))
    law = tmp / "core" / "law"
    law.mkdir(parents=True)
    (law / "rulings").mkdir(parents=True)

    cli_lines = ["[registry]", 'ruling = "cli-registry"', ""]
    for name in cli_names or []:
        cli_lines += ["[[cli]]", f'name = "{name}"', f'path = "py/{name}.py"',
                      f'usage = "考题工具 {name}。"', "in_gates = false", 'note = "考题件"', ""]
    (law / "cli-registry.toml").write_text("\n".join(cli_lines), encoding="utf-8")

    reg_lines = ["[registry]", 'schema = "enforcement-registry@1"', "",
                 "[[entry]]", 'fact_id = "AGT-01"', 'book = "agent-runtime.toml"',
                 'status = "enforced"', 'note = "考题件"', ""]
    (law / "enforcement-registry.toml").write_text("\n".join(reg_lines), encoding="utf-8")

    pol_lines = ["[meta]", 'note = "考题政策件"', "", "[section]", 'note = "考题判据段"', ""]
    (law / "policy.toml").write_text("\n".join(pol_lines), encoding="utf-8")

    mc_lines = [
        "[registry]", 'schema = "model-coverage@1"', 'ruling = "model-coverage-law"', "",
        "[schema]", 'coverages = ["modeled", "provisional"]',
        'kinds = ["tool", "policy", "engine"]', 'anchors = ["fact", "ruling"]',
        'unregistered = "red"', "",
        "[scan]", 'cli_registry = "core/law/cli-registry.toml"',
        'policy_files = ["core/law/policy.toml"]', 'policy_exclude = ["meta", "section"]',
        'engine_registry = "core/law/enforcement-registry.toml"',
        'engine_field = "enforcers"', "",
    ]
    for unit in units:
        mc_lines.append("[[unit]]")
        for key, value in unit.items():
            mc_lines.append(f"{key} = {_toml_value(value)}")
        mc_lines.append("")
    (law / "model-coverage.toml").write_text("\n".join(mc_lines), encoding="utf-8")

    for slug, text in (rulings or {}).items():
        (law / "rulings" / f"{slug}.md").write_text(text, encoding="utf-8")
    return tmp


class AnchorCalibrationTest(unittest.TestCase):
    """七型考题：红在机理不在期望值。"""

    # ①ruling 锚指向不存在件 → 拒载点名
    def test_ruling_anchor_to_missing_file_is_rejected(self):
        tmp = _workspace([{"name": "tool-a", "kind": "tool", "coverage": "modeled",
                           "anchor": "ruling", "ruling": "no-such-ruling"}],
                          cli_names=["tool-a"])
        facts, _ = mc.load_facts(tmp / "core" / "law" / "enforcement-registry.toml")
        rulings, _ = mc.load_rulings(tmp / "core" / "law" / "rulings")
        _, problems = mc.load_law(tmp / "core" / "law" / "model-coverage.toml",
                                  facts=facts, rulings=rulings)
        self.assertTrue(problems, "不存在的裁定件必须拒载")
        self.assertTrue(any("不在册" in p and "no-such-ruling" in p for p in problems),
                        f"拒载须点名不存在的裁定件：{problems}")

    # ②ruling 锚指向伪裁定（末行无「来源：」）→ 拒载
    def test_pseudo_ruling_without_source_line_is_rejected(self):
        tmp = _workspace([{"name": "tool-a", "kind": "tool", "coverage": "modeled",
                           "anchor": "ruling", "ruling": "pseudo-ruling"}],
                          cli_names=["tool-a"], rulings={"pseudo-ruling": PSEUDO_RULING})
        facts, _ = mc.load_facts(tmp / "core" / "law" / "enforcement-registry.toml")
        rulings, _ = mc.load_rulings(tmp / "core" / "law" / "rulings")
        self.assertFalse(rulings["pseudo-ruling"]["form_ok"], "末行无「来源：」即形制不合格")
        _, problems = mc.load_law(tmp / "core" / "law" / "model-coverage.toml",
                                  facts=facts, rulings=rulings)
        self.assertTrue(problems, "伪裁定必须拒载")
        self.assertTrue(any("形制不合格" in p for p in problems), f"拒载须点名伪裁定：{problems}")

    # ③ruling 锚装载 → 绿(ruling)＋升级清单自动点名该机关
    def test_ruling_anchor_is_green_and_queued(self):
        tmp = _workspace([{"name": "tool-a", "kind": "tool", "coverage": "modeled",
                           "anchor": "ruling", "ruling": "good-ruling", "since": "2026-11-19"}],
                          cli_names=["tool-a"], rulings={"good-ruling": GOOD_RULING})
        facts, _ = mc.load_facts(tmp / "core" / "law" / "enforcement-registry.toml")
        rulings, _ = mc.load_rulings(tmp / "core" / "law" / "rulings")
        doc, problems = mc.load_law(tmp / "core" / "law" / "model-coverage.toml",
                                    facts=facts, rulings=rulings)
        self.assertEqual(problems, [], "真裁定锚必须装载通过")
        surface, _ = mc.scan_surface(doc, tmp)
        result = mc.evaluate(doc, surface, facts, rulings, today=TODAY)
        self.assertEqual(len(result["green_ruling"]), 1, "ruling 锚必须算绿(ruling)")
        self.assertEqual(result["green_ruling"][0]["ruling"], "good-ruling")
        queue = mc.upgrade_queue(doc, rulings, today=TODAY)
        self.assertEqual([q["name"] for q in queue], ["tool-a"], "升级清单须自动点名该机关")
        self.assertEqual(queue[0]["ruling"], "good-ruling")
        self.assertEqual(queue[0]["since"], "2026-11-19", "挂队日期须落账")

    # ④同机关补 fact_id 换锚 → 出队（清单不再点名）
    def test_switching_to_fact_anchor_leaves_the_queue(self):
        tmp = _workspace([{"name": "tool-a", "kind": "tool", "coverage": "modeled",
                           "anchor": "ruling", "ruling": "good-ruling", "since": "2026-11-19"}],
                          cli_names=["tool-a"], rulings={"good-ruling": GOOD_RULING})
        facts, _ = mc.load_facts(tmp / "core" / "law" / "enforcement-registry.toml")
        rulings, _ = mc.load_rulings(tmp / "core" / "law" / "rulings")
        law_path = tmp / "core" / "law" / "model-coverage.toml"
        doc, _ = mc.load_law(law_path, facts=facts, rulings=rulings)
        self.assertEqual([q["name"] for q in mc.upgrade_queue(doc, rulings, today=TODAY)],
                         ["tool-a"], "换锚前清单须有该机关")
        # 补 fact 锚换锚（一锚一型：去掉 ruling，加 fact_id）
        text = law_path.read_text(encoding="utf-8")
        text = text.replace('anchor = "ruling"', 'anchor = "fact"')
        text = text.replace('ruling = "good-ruling"', 'fact_id = "AGT-01"')
        law_path.write_text(text, encoding="utf-8")
        doc2, problems2 = mc.load_law(law_path, facts=facts, rulings=rulings)
        self.assertEqual(problems2, [], "换锚后必须装载通过")
        self.assertEqual(mc.upgrade_queue(doc2, rulings, today=TODAY), [],
                         "补齐 fact 锚后必须出队")

    # ⑤四态计数读数（夹具册四态各一 → 读数 1/1/1/红1＋清单1）
    def test_four_state_reading_counts(self):
        units = [
            {"name": "green-fact", "kind": "tool", "coverage": "modeled",
             "anchor": "fact", "fact_id": "AGT-01"},
            {"name": "green-ruling", "kind": "tool", "coverage": "modeled",
             "anchor": "ruling", "ruling": "good-ruling", "since": "2026-11-19"},
            {"name": "yellow-one", "kind": "tool", "coverage": "provisional",
             "reason": "先码后法候补数学模型", "since": "2026-11-19"},
        ]
        tmp = _workspace(units, cli_names=["green-fact", "green-ruling", "yellow-one"],
                          rulings={"good-ruling": GOOD_RULING})
        facts, _ = mc.load_facts(tmp / "core" / "law" / "enforcement-registry.toml")
        rulings, _ = mc.load_rulings(tmp / "core" / "law" / "rulings")
        doc, problems = mc.load_law(tmp / "core" / "law" / "model-coverage.toml",
                                    facts=facts, rulings=rulings)
        self.assertEqual(problems, [])
        surface, _ = mc.scan_surface(doc, tmp)
        # 红件：扫描面里有、册里没有
        surface = surface + [("tool", "ghost-tool")]
        result = mc.evaluate(doc, surface, facts, rulings, today=TODAY)
        queue = mc.upgrade_queue(doc, rulings, today=TODAY)
        counts = mc._four_state_reading(result, queue)
        self.assertEqual(counts["green_fact"], 1, "绿(fact) 须算 1")
        self.assertEqual(counts["green_ruling"], 1, "绿(ruling) 须算 1")
        self.assertEqual(counts["yellow"], 1, "黄须算 1")
        self.assertEqual(counts["red"], 1, "红须算 1")
        self.assertEqual(counts["upgrade_queue"], 1, "升级清单须算 1")

    # ⑥锚类型越闭集值 → 拒载
    def test_anchor_type_outside_closed_set_is_rejected(self):
        tmp = _workspace([{"name": "tool-a", "kind": "tool", "coverage": "modeled",
                           "anchor": "gray", "fact_id": "AGT-01"}], cli_names=["tool-a"])
        facts, _ = mc.load_facts(tmp / "core" / "law" / "enforcement-registry.toml")
        rulings, _ = mc.load_rulings(tmp / "core" / "law" / "rulings")
        _, problems = mc.load_law(tmp / "core" / "law" / "model-coverage.toml",
                                  facts=facts, rulings=rulings)
        self.assertTrue(problems, "锚类型越闭集必须拒载")
        self.assertTrue(any("越闭集" in p for p in problems), f"拒载须点名越闭集：{problems}")

    # ⑦校准幂等：重跑校准器结果不变（已转绿的不再动）
    def test_calibration_is_idempotent(self):
        units = [
            {"name": "green-ruling", "kind": "tool", "coverage": "modeled",
             "anchor": "ruling", "ruling": "good-ruling", "since": "2026-11-19"},
            {"name": "yellow-one", "kind": "tool", "coverage": "provisional",
             "reason": "先码后法候补数学模型", "since": "2026-11-19"},
        ]
        tmp = _workspace(units, cli_names=["green-ruling", "yellow-one"],
                          rulings={"good-ruling": GOOD_RULING})
        law_path = tmp / "core" / "law" / "model-coverage.toml"
        rulings = {"good-ruling": {"status": "已签发", "form_ok": True}}
        changed1, queue1, problems1 = mc.calibrate(law_path, rulings=rulings, today=TODAY)
        self.assertEqual(problems1, [], "校准必须装载通过")
        self.assertTrue(changed1, "首跑校准须写出升级清单")
        first_bytes = law_path.read_bytes()
        changed2, queue2, problems2 = mc.calibrate(law_path, rulings=rulings, today=TODAY)
        self.assertEqual(problems2, [])
        self.assertFalse(changed2, "重跑校准不得再改件（幂等）")
        self.assertEqual(law_path.read_bytes(), first_bytes, "重跑校准结果须逐字节相同")
        self.assertEqual(queue1, queue2, "重跑校准清单须相同")
        self.assertEqual([q["name"] for q in queue2], ["green-ruling"])

    # 附：门自带的负例自证（九型坏料必须被抓到）
    def test_gate_selftest_kills_nine_bad_shapes(self):
        self.assertEqual(mc._selftest(), [], "负例自证必须全抓到")


if __name__ == "__main__":
    unittest.main()

"""判卷器前缀路的**逐字全等优先**（2026-12 修，sphinx-13318 实锤）——考题先写后码。

**病灶（真机铁证）**：`swerebench/sphinx-doc__sphinx-13318` 金标自检 5/6 节点过，
节点 `tests/test_config/test_config.py::test_translation_progress_classes_command_line`
**永远 not_found**——卷面同时登记一对**前缀重叠**节点（`…_command_line` 与
`…_command_line_false`），输出里三行俱全（`…_command_line`／`…_command_line_false`／
`…_command_line_str`）。前缀回退路把**逐字全等行**当普通前缀候选 → 三行凑成
三个函数组 → 误标「歧义」→ fail-closed not_found（金标明明全过）。

**修法（机制化，零题号／仓名特判）**：前缀候选收集**逐字全等优先**——输出里有
与卷面 id 全等的结果行 → 归属唯一，候选只收全等行；前缀回退只在**逐字不中**
时参与（真截断 id 的口径一字不动）。真歧义（无全等行、命中跨函数组）照旧
not_found＋歧义标记，**不新增闭集值**。

考题：
  ① 13318 形（真节点名形制）：`…_command_line` 与 `…_false`／`…_str` 三行俱全
     → 各归其位，金标臂 pass、not_found=0；
  ② 合成 `A` 与 `A::x` 前缀重叠 → 各归其位（互不吞）；
  ③ 全等行在场但兄弟行红 → 本节点按全等行判（兄弟归兄弟的节点）；
  ④ 真缺失仍 not_found（无歧义标记）；
  ⑤ 真歧义（无全等行、跨函数组）照旧 not_found＋歧义标记（批63 口径不松）；
  ⑥ 截断 id 唯一函数组（真 933 形）组判定照旧——既有路零漂移。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path


from bench import judge as judgemod          # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
ROOT = PATHS.get("engine_runtime")

#: 13318 的三个真实节点（前缀重叠族——短名是两个长名的**逐字前缀**）。
NODE_SHORT = ("tests/test_config/test_config.py::"
              "test_translation_progress_classes_command_line")
NODE_FALSE = NODE_SHORT + "_false"
NODE_STR = NODE_SHORT + "_str"

#: 13318 金标臂的六节点（卷面原样——短名与长名同卷）。
SHEET_13318 = [
    "tests/test_config/test_config.py::test_gettext_compact_command_line_true",
    "tests/test_config/test_config.py::test_gettext_compact_command_line_false",
    NODE_SHORT,
    NODE_FALSE,
    "tests/test_config/test_config.py::test_autosummary_generate_command_line_false",
    "tests/test_config/test_config.py::test_boolean_command_line_invalid",
]


def _summary_output(nodes: list[str], statuses: list[str]) -> str:
    lines = []
    for node, status in zip(nodes, statuses):
        tail = " - AssertionError: boom" if status == "FAILED" else ""
        lines.append(f"{status} {node}{tail}")
    lines.append("=========================== short test summary info "
                 "===========================")
    return "\n".join(lines) + "\n"


class ExactPriorityPrefixPath(unittest.TestCase):
    """①②③④：前缀路全等优先的四个分支。"""

    def test_01_13318_shape_all_three_lines_each_in_its_place(self):
        """① 13318 形：三行俱全 → 短名节点不再被吞成歧义 not_found。"""
        out = _summary_output([NODE_SHORT, NODE_FALSE, NODE_STR],
                              ["PASSED", "PASSED", "PASSED"])
        results = judgemod.parse_test_results(out)
        row = judgemod._official_node_row(NODE_SHORT, results, out,
                                          match="prefix")
        self.assertEqual(row["status"], "passed", row)
        self.assertEqual(row["returncode"], 0, row)
        self.assertIn("全等", row["match_note"], row)
        self.assertNotIn("歧义", row["match_note"], row)
        # 兄弟节点各归其位（不因短名在场而漂）。
        for node in (NODE_FALSE, NODE_STR):
            sib = judgemod._official_node_row(node, results, out,
                                              match="prefix")
            self.assertEqual(sib["status"], "passed", sib)
            self.assertIn("全等", sib["match_note"], sib)

    def test_01_13318_gold_arm_end_to_end_pass(self):
        """① 完整判卷（13318 六节点卷面）→ pass ＋ not_found=0。"""
        others = [n for n in SHEET_13318
                  if n not in (NODE_SHORT, NODE_FALSE, NODE_STR)]
        out = _summary_output([NODE_SHORT, NODE_FALSE, NODE_STR],
                              ["PASSED", "PASSED", "PASSED"])
        out += _summary_output(others, ["PASSED"] * len(others))
        res = judgemod.judge_official_output(out, SHEET_13318, [],
                                             match="prefix", returncode=0)
        self.assertEqual(res["verdict"], "pass", res.get("reason"))
        self.assertEqual(res["not_found"], 0, res.get("reason"))

    def test_02_synthetic_a_and_a_colon_x_each_in_its_place(self):
        """② 合成前缀重叠：`A` 与 `A::x` 同卷同输出 → 各归其位。"""
        node_a = "t/test_x.py::test_a"
        node_ax = "t/test_x.py::test_a::x"
        out = _summary_output([node_a, node_ax], ["PASSED", "PASSED"])
        results = judgemod.parse_test_results(out)
        row_a = judgemod._official_node_row(node_a, results, out,
                                            match="prefix")
        row_ax = judgemod._official_node_row(node_ax, results, out,
                                             match="prefix")
        self.assertEqual(row_a["status"], "passed", row_a)
        self.assertEqual(row_ax["status"], "passed", row_ax)
        self.assertIn("全等", row_a["match_note"], row_a)
        self.assertIn("全等", row_ax["match_note"], row_ax)

    def test_03_exact_row_wins_even_when_sibling_fails(self):
        """③ 全等行过、兄弟行红 → 本节点按**全等行**判（兄弟归兄弟）。"""
        out = _summary_output([NODE_SHORT, NODE_FALSE],
                              ["PASSED", "FAILED"])
        results = judgemod.parse_test_results(out)
        row = judgemod._official_node_row(NODE_SHORT, results, out,
                                          match="prefix")
        self.assertEqual(row["status"], "passed", row)
        # 反向：兄弟节点按它自己的红行判——各归其位两个方向都成立。
        sib = judgemod._official_node_row(NODE_FALSE, results, out,
                                          match="prefix")
        self.assertEqual(sib["status"], "failed", sib)
        self.assertIn("boom", sib["failure_excerpt"], sib)

    def test_04_true_missing_is_still_not_found(self):
        """④ 真缺失（输出里没有这个节点）→ 照旧 not_found（无歧义标记）。"""
        out = _summary_output([NODE_SHORT, NODE_FALSE],
                              ["PASSED", "PASSED"])
        results = judgemod.parse_test_results(out)
        row = judgemod._official_node_row("t/test_x.py::test_absent",
                                          results, out, match="prefix")
        self.assertEqual(row["status"], "not_found", row)
        self.assertNotIn("歧义", " ".join(row["summary"]), row)

    def test_05_true_ambiguity_still_fail_closed(self):
        """⑤ 真歧义（无全等行、命中跨函数组）→ 照旧 not_found＋歧义标记。"""
        real_a = "py/test_x.py::test_alpha[SELECT 1]"
        real_b = "py/test_x.py::test_alpha_param[SELECT 2]"
        out = _summary_output([real_a, real_b], ["PASSED", "PASSED"])
        results = judgemod.parse_test_results(out)
        row = judgemod._official_node_row("py/test_x.py::test_alpha",
                                          results, out, match="prefix")
        self.assertEqual(row["status"], "not_found", row)
        self.assertIn("歧义", row["match_note"], row)

    def test_06_truncated_id_group_verdict_unchanged(self):
        """⑥ 截断 id（逐字不中）唯一函数组 → 组判定照旧（前缀路零漂移）。"""
        trunc = ("test/dialects/postgres_test.py::"
                 "test_space_is_not_reserved[SELECT")
        real = ["test/dialects/postgres_test.py::test_space_is_not_reserved"
                "[SELECT foo AS space FROM t1]",
                "test/dialects/postgres_test.py::test_space_is_not_reserved"
                "[SELECT space.something FROM t1 AS space]"]
        out = _summary_output(real, ["PASSED", "PASSED"])
        results = judgemod.parse_test_results(out)
        row = judgemod._official_node_row(trunc, results, out, match="prefix")
        self.assertEqual(row["status"], "passed", row)
        self.assertNotIn("全等", row["match_note"], row)
        self.assertIn("唯一函数组", row["match_note"], row)

    def test_07_exact_priority_unit_in_candidate_groups(self):
        """⑦ 候选收集机械面：全等行在场 → 候选只收全等行（一组）。"""
        out = _summary_output([NODE_SHORT, NODE_FALSE, NODE_STR],
                              ["PASSED", "PASSED", "PASSED"])
        results = judgemod.parse_test_results(out)
        groups = judgemod._prefix_candidate_groups(NODE_SHORT, results)
        self.assertEqual(list(groups), [judgemod._node_function_group(NODE_SHORT)])
        self.assertEqual(len(groups[judgemod._node_function_group(NODE_SHORT)]),
                         1, groups)


if __name__ == "__main__":
    unittest.main()

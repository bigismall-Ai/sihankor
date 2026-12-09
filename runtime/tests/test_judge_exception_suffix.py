"""判卷解析剥 pytest 摘要行的异常尾巴（批⑲庚）——考题。

**病根（2026-11-20 烟考 20e 补考真机复演实锤）**：官方判卷命令（pytest `-rA`）
的摘要行，FAILED／ERROR 行**带异常尾巴**——真容（判卷容器实跑 75s 抓获）：

    FAILED xarray/tests/test_dataset.py::test_integrate[True] - TypeError: DataArray.__array_function__ not implemented

解析器把 ` - TypeError: …` 整段并进 nodeid → **与卷面节点名对不上** → 判卷报
`not_found`：

  ① **报告失真**：节点明明是 failed，却记 not_found；
  ② **打回循环证据被剥**：工人只看到 not_found，看不到 TypeError 类型与消息
     （XFAIL／SKIPPED 行同样带尾巴，如 ` - column type unsupported`）。

**治法**：模块级加 `_strip_exception_suffix(nodeid)`——**只在括号深度 0 的第一个
` - ` 处剥**（参数化 id 里可以有 ` - `，如 `test_bar[x - y]`，深度 > 0 → 不许
误剥）；`parse_test_results` 的两个 pytest 分支（状态词在前／在后）抽出 nodeid
后**先剥尾巴再拆 module/name**。unittest／sympy 两分支与 `match_node` 匹配
逻辑**逐字节不动**。

考题四组（照工单）：

  ① FAILED 行带异常尾巴 → nodeid 干净、status=failed；
  ② XFAIL／SKIPPED 行带尾巴 → nodeid 干净、status 照旧；
  ③ 参数化 id 含 ` - `（`test_bar[x - y] - AssertionError`）→ 括号内的 ` - `
     不剥、尾巴剥；
  ④ 无尾巴回归（PASSED 行逐字节照旧）。

跑法：cd <repo> && python3 -m unittest discover -s tests -p "test_judge*.py" -v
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

#: 真容（判卷容器实跑 75s 抓获）：pytest `-rA` 摘要行的 FAILED 行**带异常尾巴**。
TRUE_CONTAINER_FAILED_LINE = (
    "FAILED xarray/tests/test_dataset.py::test_integrate[True] - "
    "TypeError: DataArray.__array_function__ not implemented"
)

#: 真容里的节点名（卷面 F2P 清单里写的那个名字——**不带尾巴**）。
TRUE_CONTAINER_NODE = "xarray/tests/test_dataset.py::test_integrate[True]"

#: 摘要行里的异常尾巴（真容形状）。
TRUE_CONTAINER_TAIL = "TypeError: DataArray.__array_function__ not implemented"

#: XFAIL／SKIPPED 行同样带尾巴（真容形状）。
TRUE_CONTAINER_XFAIL_LINE = (
    "XFAIL a/b/test_x.py::test_known_bug - expected failure message"
)
TRUE_CONTAINER_SKIPPED_LINE = (
    "SKIPPED a/b/test_x.py::test_col - column type unsupported"
)

#: 参数化 id 里**自带** ` - `（括号深度 > 0——不许误剥）。
PARAM_DASH_NODE = "a/b/test_x.py::test_bar[x - y]"
PARAM_DASH_TAIL = "a/b/test_x.py::test_bar[x - y] - AssertionError: boom"
PARAM_DASH_LINE = "FAILED a/b/test_x.py::test_bar[x - y] - AssertionError: boom"


class StripExceptionSuffixHelperTest(unittest.TestCase):
    """剥尾巴帮手本身（模块级、口径可见）。"""

    def test_helper_exists_at_module_level(self):
        """`_strip_exception_suffix` 在模块级（解析器用得到）。"""
        self.assertTrue(hasattr(judgemod, "_strip_exception_suffix"))
        self.assertTrue(callable(judgemod._strip_exception_suffix))

    def test_helper_strips_tail_at_depth_zero(self):
        """深度 0 的 ` - ` → 尾巴剥掉（nodeid 干净）。"""
        self.assertEqual(
            judgemod._strip_exception_suffix(TRUE_CONTAINER_NODE + " - "
                                              + TRUE_CONTAINER_TAIL),
            TRUE_CONTAINER_NODE)

    def test_helper_keeps_dash_inside_brackets(self):
        """括号**内**的 ` - ` 不许剥（参数化 id 自带 ` - `）。"""
        self.assertEqual(
            judgemod._strip_exception_suffix(PARAM_DASH_TAIL),
            PARAM_DASH_NODE)

    def test_helper_strips_only_the_first_depth_zero_dash(self):
        """只剥**第一个**深度 0 的 ` - `（尾巴里的 ` - ` 保留在剥掉的段里）。"""
        self.assertEqual(
            judgemod._strip_exception_suffix(
                "a/b/test_x.py::test_x - ValueError: a - b"),
            "a/b/test_x.py::test_x")

    def test_helper_returns_unchanged_without_colons(self):
        """没有 `::` → **原样返回**（不猜、不改）。"""
        raw = "test_bar[x - y] - AssertionError: boom"
        self.assertEqual(judgemod._strip_exception_suffix(raw), raw)

    def test_helper_returns_unchanged_without_dash(self):
        """没有 ` - ` → **原样返回**（逐字节照旧）。"""
        raw = "a/b/test_x.py::test_a"
        self.assertEqual(judgemod._strip_exception_suffix(raw), raw)

    def test_helper_keeps_text_without_dash_but_with_colons(self):
        """有 `::`、无 ` - ` → 原样返回（PASSED 行走这条路）。"""
        raw = "a/b/test_x.py::test_integrate[True]"
        self.assertEqual(judgemod._strip_exception_suffix(raw), raw)


class FailedLineWithTailTest(unittest.TestCase):
    """① FAILED 行带异常尾巴 → nodeid 干净、status=failed。"""

    def test_failed_line_nodeid_is_clean(self):
        """FAILED 行的 nodeid **不带尾巴**（否则与卷面节点名对不上）。"""
        results = judgemod.parse_test_results(TRUE_CONTAINER_FAILED_LINE + "\n")
        pytest_rows = [r for r in results if r["kind"] == "pytest"]
        self.assertEqual(len(pytest_rows), 1)
        self.assertEqual(pytest_rows[0]["nodeid"], TRUE_CONTAINER_NODE)

    def test_failed_line_status_is_failed(self):
        """剥尾巴**不改变判定**：状态词仍是 failed。"""
        results = judgemod.parse_test_results(TRUE_CONTAINER_FAILED_LINE + "\n")
        self.assertEqual(results[0]["status"], "failed")

    def test_failed_line_module_and_name_split_clean(self):
        """剥完尾巴再拆 module/name → 拆得干净。"""
        results = judgemod.parse_test_results(TRUE_CONTAINER_FAILED_LINE + "\n")
        row = results[0]
        self.assertEqual(row["module"], "xarray/tests/test_dataset.py")
        self.assertEqual(row["name"], "test_integrate[True]")

    def test_failed_line_keeps_raw_line_as_evidence(self):
        """`line` 留**行原文**（含尾巴）——异常类型与消息是打回循环的证据。"""
        results = judgemod.parse_test_results(TRUE_CONTAINER_FAILED_LINE + "\n")
        self.assertIn(TRUE_CONTAINER_TAIL, results[0]["line"])

    def test_true_container_node_is_matched_not_not_found(self):
        """真机铁证：那个节点 → **认得出**（不是 not_found）。"""
        results = judgemod.parse_test_results(TRUE_CONTAINER_FAILED_LINE + "\n")
        hit = judgemod.match_node(TRUE_CONTAINER_NODE, results)
        self.assertIsNotNone(hit, "带尾巴的摘要行里必须认得出这个节点")
        self.assertEqual(hit["status"], "failed")

    def test_official_node_row_reports_failed_not_not_found(self):
        """逐节点判定行：判 **failed**（不是 not_found）。"""
        results = judgemod.parse_test_results(TRUE_CONTAINER_FAILED_LINE + "\n")
        row = judgemod._official_node_row(TRUE_CONTAINER_NODE, results)
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["returncode"], 1)

    def test_official_node_row_keeps_exception_evidence(self):
        """打回循环的证据：失败段里看得见 TypeError 类型与消息。"""
        results = judgemod.parse_test_results(TRUE_CONTAINER_FAILED_LINE + "\n")
        row = judgemod._official_node_row(TRUE_CONTAINER_NODE, results)
        self.assertIn("TypeError", row["failure_excerpt"])
        self.assertIn("DataArray.__array_function__", row["failure_excerpt"])

    def test_end_to_end_official_cmd_names_the_failed_node(self):
        """整条官方命令路：节点判 failed、**不是 not_found**、证据带尾巴。"""
        captured: list = []

        def fake_docker(argv, **kwargs):
            captured.append(list(argv))
            return {"returncode": 1, "timed_out": False,
                    "output": TRUE_CONTAINER_FAILED_LINE + "\n", "argv": argv}

        original = judgemod._docker
        judgemod._docker = fake_docker
        try:
            out = judgemod._judge_docker_by_official_cmd(
                "c0ffee", "pytest -rA xarray/tests/test_dataset.py",
                [TRUE_CONTAINER_NODE], [], timeout=60)
        finally:
            judgemod._docker = original
        self.assertEqual(out["judge_mode"], "official-cmd")
        self.assertEqual(out["not_found"], 0, out)
        self.assertEqual(out["nodes"][0]["status"], "failed")
        self.assertIn("TypeError", out["nodes"][0]["failure_excerpt"])
        self.assertTrue(captured, "官方命令该真跑一次")


class XfailSkippedWithTailTest(unittest.TestCase):
    """② XFAIL／SKIPPED 行带尾巴 → nodeid 干净、status 照旧。"""

    def test_xfail_line_nodeid_is_clean_and_status_skipped(self):
        """XFAIL 行：nodeid 干净、状态照旧（skipped）。"""
        results = judgemod.parse_test_results(TRUE_CONTAINER_XFAIL_LINE + "\n")
        row = [r for r in results if r["kind"] == "pytest"][0]
        self.assertEqual(row["nodeid"], "a/b/test_x.py::test_known_bug")
        self.assertEqual(row["status"], "skipped")

    def test_skipped_line_nodeid_is_clean_and_status_skipped(self):
        """SKIPPED 行（真容尾巴 ` - column type unsupported`）：同样干净。"""
        results = judgemod.parse_test_results(TRUE_CONTAINER_SKIPPED_LINE + "\n")
        row = [r for r in results if r["kind"] == "pytest"][0]
        self.assertEqual(row["nodeid"], "a/b/test_x.py::test_col")
        self.assertEqual(row["status"], "skipped")

    def test_xfail_skipped_nodes_are_matched(self):
        """带尾巴的 XFAIL／SKIPPED 行 → 节点**认得出**（不是 not_found）。"""
        results = judgemod.parse_test_results(
            TRUE_CONTAINER_XFAIL_LINE + "\n" + TRUE_CONTAINER_SKIPPED_LINE + "\n")
        hit = judgemod.match_node("a/b/test_x.py::test_known_bug", results)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["status"], "skipped")
        hit2 = judgemod.match_node("a/b/test_x.py::test_col", results)
        self.assertIsNotNone(hit2)
        self.assertEqual(hit2["status"], "skipped")

    def test_tail_lines_do_not_disturb_neighbouring_lines(self):
        """带尾巴的行**不污染**邻行（逐行独立解析）。"""
        output = (
            "PASSED a/b/test_x.py::test_ok\n"
            + TRUE_CONTAINER_FAILED_LINE + "\n"
            + "PASSED a/b/test_x.py::test_ok2\n"
        )
        results = judgemod.parse_test_results(output)
        by_node = {r["nodeid"]: r["status"] for r in results}
        self.assertEqual(by_node["a/b/test_x.py::test_ok"], "passed")
        self.assertEqual(by_node[TRUE_CONTAINER_NODE], "failed")
        self.assertEqual(by_node["a/b/test_x.py::test_ok2"], "passed")


class ParamIdWithDashTest(unittest.TestCase):
    """③ 参数化 id 含 ` - ` → 括号内的不剥、尾巴剥。"""

    def test_param_id_inner_dash_is_kept(self):
        """参数化 id 里的 ` - ` **保留**在 nodeid 里。"""
        results = judgemod.parse_test_results(PARAM_DASH_LINE + "\n")
        row = [r for r in results if r["kind"] == "pytest"][0]
        self.assertEqual(row["nodeid"], PARAM_DASH_NODE)
        self.assertIn("x - y", row["nodeid"])

    def test_param_id_tail_is_stripped(self):
        """参数化 id **后面**的异常尾巴剥掉（只剥深度 0 的那个）。"""
        results = judgemod.parse_test_results(PARAM_DASH_LINE + "\n")
        row = [r for r in results if r["kind"] == "pytest"][0]
        self.assertNotIn("AssertionError", row["nodeid"])

    def test_param_id_status_is_failed(self):
        """剥尾巴不改变判定：状态仍是 failed。"""
        results = judgemod.parse_test_results(PARAM_DASH_LINE + "\n")
        self.assertEqual(results[0]["status"], "failed")

    def test_param_id_node_is_matched(self):
        """参数化节点 → 与卷面节点名**对得上**（不是 not_found）。"""
        results = judgemod.parse_test_results(PARAM_DASH_LINE + "\n")
        hit = judgemod.match_node(PARAM_DASH_NODE, results)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["status"], "failed")

    def test_param_id_without_tail_is_unchanged(self):
        """参数化 id **本来就没尾巴** → 逐字节照旧。"""
        results = judgemod.parse_test_results("PASSED " + PARAM_DASH_NODE + "\n")
        row = [r for r in results if r["kind"] == "pytest"][0]
        self.assertEqual(row["nodeid"], PARAM_DASH_NODE)
        self.assertEqual(row["status"], "passed")


class NoTailRegressionTest(unittest.TestCase):
    """④ 无尾巴回归（PASSED 行逐字节照旧）。"""

    def test_plain_passed_line_is_unchanged(self):
        """PASSED 行（无尾巴）：nodeid 逐字照旧。"""
        results = judgemod.parse_test_results(
            "PASSED a/b/test_x.py::test_a\n")
        row = [r for r in results if r["kind"] == "pytest"][0]
        self.assertEqual(row["nodeid"], "a/b/test_x.py::test_a")
        self.assertEqual(row["module"], "a/b/test_x.py")
        self.assertEqual(row["name"], "test_a")
        self.assertEqual(row["status"], "passed")

    def test_plain_pytest_output_reads_the_same_as_before(self):
        """无尾巴的 `-rA` 输出 → 逐条读数照旧（三态齐）。"""
        output = (
            "PASSED a/b/test_x.py::test_a\n"
            "FAILED a/b/test_x.py::test_b\n"
            "ERROR a/b/test_x.py::test_c\n"
            "SKIPPED a/b/test_x.py::test_d\n"
        )
        results = judgemod.parse_test_results(output)
        self.assertEqual(
            [(r["kind"], r["nodeid"], r["status"]) for r in results],
            [("pytest", "a/b/test_x.py::test_a", "passed"),
             ("pytest", "a/b/test_x.py::test_b", "failed"),
             ("pytest", "a/b/test_x.py::test_c", "error"),
             ("pytest", "a/b/test_x.py::test_d", "skipped")])

    def test_status_after_branch_also_strips_tail(self):
        """状态词**在后**的 pytest 分支：同样先剥尾巴。"""
        results = judgemod.parse_test_results(
            "a/b/test_x.py::test_a - TypeError: boom FAILED\n")
        row = [r for r in results if r["kind"] == "pytest"][0]
        self.assertEqual(row["nodeid"], "a/b/test_x.py::test_a")
        self.assertEqual(row["status"], "failed")

    def test_unittest_branch_is_unchanged(self):
        """unittest verbose 形**逐字节不动**（尾巴那类改动不许碰它）。"""
        results = judgemod.parse_test_results(
            "test_one (pkg.mod.TestA.test_one) ... ok\n"
            "test_two (pkg.mod.TestA.test_two) ... FAIL\n")
        by_name = {r["name"]: r["status"] for r in results}
        self.assertEqual(by_name, {"test_one": "passed", "test_two": "failed"})
        for res in results:
            self.assertEqual(res["kind"], "unittest")

    def test_sympy_branch_is_unchanged(self):
        """`bin/test --verbose` 形**逐字节不动**。"""
        results = judgemod.parse_test_results(
            "test_point ok\n"
            "test_point3D E\n"
            "test_x [FAIL]\n")
        by_name = {r["name"]: r["status"] for r in results}
        self.assertEqual(by_name, {"test_point": "passed", "test_point3D": "error",
                                   "test_x": "failed"})
        for res in results:
            self.assertEqual(res["kind"], "sympy")

    def test_same_name_different_file_is_still_not_the_same_node(self):
        """同名不同文件**不是**同一个节点（匹配口径没被放宽）。"""
        results = judgemod.parse_test_results(
            "FAILED a/b/test_x.py::test_a - TypeError: boom\n")
        self.assertIsNone(
            judgemod.match_node("a/b/test_y.py::test_a", results))
        self.assertIsNotNone(
            judgemod.match_node("a/b/test_x.py::test_a", results))

    def test_ansi_and_tail_together(self):
        """带色**又**带尾巴 → 色码剥掉、尾巴也剥（nodeid 干净）。"""
        colored = ("\x1b[31mFAILED\x1b[0m a/b/test_x.py::test_a - "
                   "\x1b[31mTypeError: boom\x1b[0m\n")
        results = judgemod.parse_test_results(colored)
        row = [r for r in results if r["kind"] == "pytest"][0]
        self.assertEqual(row["nodeid"], "a/b/test_x.py::test_a")
        self.assertEqual(row["status"], "failed")
        self.assertNotIn("\x1b", row["nodeid"])

    def test_empty_output_still_yields_no_results(self):
        """空输出 → 空结果表（判卷器照旧记 not_found，不猜）。"""
        self.assertEqual(judgemod.parse_test_results(""), [])
        self.assertEqual(judgemod.parse_test_results("\n\n"), [])


if __name__ == "__main__":
    unittest.main()

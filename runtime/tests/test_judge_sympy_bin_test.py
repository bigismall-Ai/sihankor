"""判卷解析补第三种官方输出形：`bin/test --verbose`（批⑲戊）——考题。

**病根（2026-11-20 真机烟考 20e 实锤）**：官方跑测命令有**四种输出格式**，批⑰
只写了两个解析器（pytest `-rA` 形／unittest verbose 形）。第三种形——`bin/test`
逐测试行——**两个解析器都不认**：

    test_point E
    test_point3D ok
    test_x [FAIL]

这一形**无括号模块名、无前置状态词** → ① pytest 形（状态词在前）不认、② unittest
形（`test_x (...) ... ok`）不认 → F2P 全判 `not_found`（真机铁证：节点在容器里
实际 PASSED，判卷器却报 not_found）。

**治法**（零题目知识——只认**输出格式**，不认任何仓名／实例名）：

  * 模块级 `_SYMPY_TEST_LINE_RE`：裸用例名 ＋ 三态词（`ok`／`E`／`[FAIL]`）
    ＋ 可选耗时尾巴（` (0.05 seconds)`）；
  * 模块级 `_SYMPY_STATUS_MAP`：状态词（小写）→ 本件口径（passed／error／failed）；
  * `parse_test_results` 循环里、**pytest 分支之前**插 sympy 分支（行形最窄，
    先判它**不会误吃**别人的行）→ 命中记 `{"kind": "sympy", "name", "module": "",
    "nodeid": "", "status", "line"}`；
  * `match_node` **一字未动**——sympy 行的 `name` 就是用例名，走既有 name 匹配路
    （卷面 F2P 常是**裸名** `test_xxx`；`module` 空 → 既有「模块空」那一档命中）。

考题四组（照工单）：

  ① 三态行（`ok`／`E`／`[FAIL]`）各自解析正确；
  ② 行尾耗时尾巴（`ok (0.05 seconds)`）剥掉后正确判定；
  ③ 无色回归——pytest／unittest 两形**逐字节照旧**（既有考题全绿）；
  ④ 混合输出（sympy 行 ＋ 无关行）**只挑出 sympy 行**、不误吃
     （`test_x ok extra` 这种多词行**不匹配**）。

外加：模块级常量与分支顺序（口径可见）、裸名节点匹配、端到端 verdict。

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

# ══════════════════════════════════════════════════════════════════════
# 夹具：三种官方输出形（真容形态照官方镜像容器实跑）
# ══════════════════════════════════════════════════════════════════════

#: ① `bin/test --verbose` 形真容：三态各一（裸用例名、无模块名、无前置状态词）。
SYMPY_BIN_TEST_OUTPUT = (
    "test_point E\n"
    "test_point3D ok\n"
    "test_x [FAIL]\n"
)

#: ② 带耗时尾巴的真容形态（尾巴随行剥掉，判定的是**真状态**）。
#: 三行状态与 `SYMPY_BIN_TEST_OUTPUT` **逐行对齐**（只多一条尾巴）→ 可直接对照。
SYMPY_BIN_TEST_TIMING_OUTPUT = (
    "test_point E (0.05 seconds)\n"
    "test_point3D ok (0.12 seconds)\n"
    "test_x [FAIL] (0.00 seconds)\n"
)

#: ④ 混合输出：sympy 行 ＋ 无关行（无关行**不许**被挑出来）。
SYMPY_MIXED_OUTPUT = (
    "Running tests in sympy/geometry/tests/test_point.py\n"
    "test_point E\n"
    "some unrelated log line\n"
    "test_point3D ok\n"
    "test_x ok extra\n"          # ← 多词行：不是这一形（不许误吃）
    "test_y [FAIL]\n"
    "another unrelated line\n"
)

#: ① 无色回归基线：pytest `-rA` 形（既有考题照旧）。
PLAIN_PYTEST_RA_OUTPUT = (
    "PASSED pkg/tests/test_a.py::test_one\n"
    "FAILED pkg/tests/test_a.py::test_two\n"
    "ERROR pkg/tests/test_a.py::test_three\n"
)

#: ① 无色回归基线：unittest verbose 形（既有考题照旧）。
PLAIN_UNITTEST_OUTPUT = (
    "test_one (pkg.mod.TestA.test_one) ... ok\n"
    "test_two (pkg.mod.TestA.test_two) ... FAIL\n"
    "test_three (pkg.mod.TestA.test_three) ... ERROR\n"
)


# ══════════════════════════════════════════════════════════════════════
# ① 三态行：ok／E／[FAIL] 各自解析正确
# ══════════════════════════════════════════════════════════════════════

class SympyStatusParseTest(unittest.TestCase):
    """① `bin/test` 形三态行 → 各自解析正确。"""

    def test_sympy_module_level_regex_and_map_exist(self):
        """模块级常量在册：行形正则 ＋ 状态词表（口径可见、可查）。"""
        self.assertTrue(hasattr(judgemod, "_SYMPY_TEST_LINE_RE"))
        self.assertTrue(hasattr(judgemod, "_SYMPY_STATUS_MAP"))
        self.assertEqual(judgemod._SYMPY_STATUS_MAP,
                         {"ok": "passed", "e": "error", "[fail]": "failed"})

    def test_sympy_regex_matches_three_states(self):
        """行形正则：三态行都命中（真容形态逐字喂进去）。"""
        rx = judgemod._SYMPY_TEST_LINE_RE
        for line, status in (("test_point E", "E"),
                             ("test_point3D ok", "ok"),
                             ("test_x [FAIL]", "[FAIL]")):
            m = rx.match(line)
            self.assertIsNotNone(m, line)
            self.assertEqual(m.group("name"), line.split()[0])
            self.assertEqual(m.group("status"), status)

    def test_sympy_three_states_are_parsed_correctly(self):
        """三态 → 三种判定（passed／error／failed）。"""
        results = judgemod.parse_test_results(SYMPY_BIN_TEST_OUTPUT)
        by_name = {r["name"]: r["status"] for r in results
                   if r["kind"] == "sympy"}
        self.assertEqual(by_name, {"test_point": "error",
                                   "test_point3D": "passed",
                                   "test_x": "failed"})

    def test_sympy_rows_carry_expected_shape(self):
        """命中行的形状：`kind=sympy`／`module` 空／`nodeid` 空／`line` 行原文。"""
        results = judgemod.parse_test_results(SYMPY_BIN_TEST_OUTPUT)
        self.assertEqual(len(results), 3)
        for res in results:
            self.assertEqual(res["kind"], "sympy")
            self.assertEqual(res["module"], "")
            self.assertEqual(res["nodeid"], "")
            self.assertTrue(res["line"])
        self.assertEqual(results[0]["line"], "test_point E")

    def test_sympy_branch_runs_before_pytest_branch(self):
        """分支顺序：sympy 在 pytest **之前**（行形最窄、先判不吃别人的行）。"""
        src = Path(judgemod.__file__).read_text(encoding="utf-8")
        self.assertLess(src.index("_SYMPY_TEST_LINE_RE.match(line)"),
                        src.index("head[0] in _PYTEST_STATUS_MAP"))

    def test_sympy_node_row_status_is_read_per_node(self):
        """逐节点判定行：sympy 形下真节点判 passed／failed／error（不是 not_found）。"""
        results = judgemod.parse_test_results(SYMPY_BIN_TEST_OUTPUT)
        self.assertEqual(
            judgemod._official_node_row("test_point3D", results)["status"],
            "passed")
        self.assertEqual(
            judgemod._official_node_row("test_x", results)["status"], "failed")
        self.assertEqual(
            judgemod._official_node_row("test_point", results)["status"], "error")
        self.assertEqual(
            judgemod._official_node_row("test_point3D", results)["returncode"], 0)
        self.assertEqual(
            judgemod._official_node_row("test_x", results)["returncode"], 1)


# ══════════════════════════════════════════════════════════════════════
# ② 行尾耗时尾巴：剥掉后正确判定
# ══════════════════════════════════════════════════════════════════════

class SympyTimingSuffixTest(unittest.TestCase):
    """② 行尾耗时尾巴（`ok (0.05 seconds)`）→ 剥掉后判定正确。"""

    def test_timing_suffix_is_stripped_and_state_read(self):
        """带耗时尾巴的三态 → 判定**与无尾巴一致**（尾巴不吃掉状态词）。"""
        results = judgemod.parse_test_results(SYMPY_BIN_TEST_TIMING_OUTPUT)
        by_name = {r["name"]: r["status"] for r in results
                   if r["kind"] == "sympy"}
        self.assertEqual(by_name, {"test_point": "error",
                                   "test_point3D": "passed",
                                   "test_x": "failed"})

    def test_timing_suffix_line_is_kept_verbatim(self):
        """`line` 字段留**行原文**（含尾巴——便于失败段回读；判定不看尾巴）。"""
        results = judgemod.parse_test_results(SYMPY_BIN_TEST_TIMING_OUTPUT)
        self.assertEqual(results[0]["line"], "test_point E (0.05 seconds)")

    def test_ok_with_timing_suffix_reads_as_passed(self):
        """工单真容形态 `ok (0.05 seconds)` → 判 **passed**（尾巴不吃掉状态词）。"""
        results = judgemod.parse_test_results("test_point ok (0.05 seconds)\n")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["status"], "passed")
        self.assertEqual(results[0]["name"], "test_point")

    def test_timing_and_plain_read_the_same(self):
        """带尾巴 ＋ 不带尾巴两份输出 → 读数**完全一致**（尾巴是纯装饰）。"""
        timed = judgemod.parse_test_results(SYMPY_BIN_TEST_TIMING_OUTPUT)
        plain = judgemod.parse_test_results(SYMPY_BIN_TEST_OUTPUT)
        self.assertEqual(
            [(r["name"], r["status"]) for r in timed],
            [(r["name"], r["status"]) for r in plain])

    def test_multi_word_line_is_not_a_sympy_row(self):
        """多词行（`test_x ok extra`）**不是**这一形——不匹配、不吃掉。"""
        results = judgemod.parse_test_results("test_x ok extra\n")
        self.assertEqual([r for r in results if r["kind"] == "sympy"], [])


# ══════════════════════════════════════════════════════════════════════
# ③ 无色回归：pytest／unittest 两形逐字节照旧
# ══════════════════════════════════════════════════════════════════════

class NoColorRegressionTest(unittest.TestCase):
    """③ 无色回归——既有两种解析器**逐字节照旧**（本批一字未动）。"""

    def test_plain_pytest_ra_output_is_unchanged(self):
        """pytest `-rA` 形：状态词 ＋ nodeid 逐字照旧。"""
        results = judgemod.parse_test_results(PLAIN_PYTEST_RA_OUTPUT)
        by_node = {r["nodeid"]: r["status"] for r in results
                   if r["kind"] == "pytest"}
        self.assertEqual(by_node, {
            "pkg/tests/test_a.py::test_one": "passed",
            "pkg/tests/test_a.py::test_two": "failed",
            "pkg/tests/test_a.py::test_three": "error",
        })

    def test_plain_unittest_output_is_unchanged(self):
        """unittest verbose 形：逐条状态照旧（ok／FAIL／ERROR）。"""
        results = judgemod.parse_test_results(PLAIN_UNITTEST_OUTPUT)
        by_name = {r["name"]: r["status"] for r in results
                   if r["kind"] == "unittest"}
        self.assertEqual(by_name, {"test_one": "passed", "test_two": "failed",
                                   "test_three": "error"})

    def test_unittest_rows_are_not_stolen_by_sympy_branch(self):
        """unittest 行**不许**被 sympy 分支抢走（括号形不是这一形）。"""
        results = judgemod.parse_test_results(PLAIN_UNITTEST_OUTPUT)
        self.assertEqual(len([r for r in results if r["kind"] == "sympy"]), 0)
        self.assertEqual(len([r for r in results if r["kind"] == "unittest"]), 3)

    def test_pytest_rows_are_not_stolen_by_sympy_branch(self):
        """pytest 行**不许**被 sympy 分支抢走（nodeid 形不是这一形）。"""
        results = judgemod.parse_test_results(PLAIN_PYTEST_RA_OUTPUT)
        self.assertEqual(len([r for r in results if r["kind"] == "sympy"]), 0)
        self.assertEqual(len([r for r in results if r["kind"] == "pytest"]), 3)

    def test_same_name_different_file_is_still_not_the_same_node(self):
        """同名不同文件**不是**同一个节点（匹配口径不变）。"""
        results = judgemod.parse_test_results("PASSED pkg/tests/test_x.py::test_a\n")
        self.assertIsNone(judgemod.match_node("pkg/tests/test_y.py::test_a", results))
        self.assertIsNotNone(
            judgemod.match_node("pkg/tests/test_x.py::test_a", results))


# ══════════════════════════════════════════════════════════════════════
# ④ 混合输出：只挑 sympy 行、不误吃
# ══════════════════════════════════════════════════════════════════════

class SympyMixedOutputTest(unittest.TestCase):
    """④ 混合输出 → **只挑出 sympy 行**，别的行原样放行。"""

    def test_only_sympy_rows_are_picked_out(self):
        """混合输出里挑出的**只有** sympy 三行（无关行一条都不算）。"""
        results = judgemod.parse_test_results(SYMPY_MIXED_OUTPUT)
        sympy_rows = [r for r in results if r["kind"] == "sympy"]
        self.assertEqual([r["name"] for r in sympy_rows],
                         ["test_point", "test_point3D", "test_y"])
        self.assertEqual([r["status"] for r in sympy_rows],
                         ["error", "passed", "failed"])

    def test_unrelated_lines_are_not_parsed(self):
        """无关行（普通日志行）**一条都不进**结果表（不猜）。"""
        results = judgemod.parse_test_results(SYMPY_MIXED_OUTPUT)
        self.assertEqual(len(results), 3)

    def test_multi_word_line_is_not_eaten(self):
        """`test_x ok extra`（多词行）**不许**被吃掉——它不是这一形。"""
        results = judgemod.parse_test_results(SYMPY_MIXED_OUTPUT)
        self.assertNotIn("test_x", [r["name"] for r in results])

    def test_mixed_output_node_rows_read_correctly(self):
        """混合输出下逐节点判定：真节点判出真状态（不是 not_found）。"""
        results = judgemod.parse_test_results(SYMPY_MIXED_OUTPUT)
        self.assertEqual(
            judgemod._official_node_row("test_point3D", results)["status"],
            "passed")
        self.assertEqual(
            judgemod._official_node_row("test_y", results)["status"], "failed")
        self.assertEqual(
            judgemod._official_node_row("test_point", results)["status"], "error")


# ══════════════════════════════════════════════════════════════════════
# 裸名节点匹配 ＋ 端到端 verdict（官方命令路）
# ══════════════════════════════════════════════════════════════════════

class SympyNodeMatchTest(unittest.TestCase):
    """卷面 F2P 常是**裸用例名** → sympy 行的 `name` 走既有 name 匹配路。"""

    def test_bare_node_name_matches_sympy_row(self):
        """裸名节点（`test_xxx`，无模块无路径）→ 认得出 sympy 结果行。"""
        results = judgemod.parse_test_results(SYMPY_BIN_TEST_OUTPUT)
        hit = judgemod.match_node("test_point3D", results)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["status"], "passed")
        self.assertEqual(hit["kind"], "sympy")

    def test_path_form_node_name_also_matches(self):
        """路径形节点（`a/b/test_x.py::test_y`）→ 同样认得出（模块空→宽松档）。"""
        results = judgemod.parse_test_results(SYMPY_BIN_TEST_OUTPUT)
        hit = judgemod.match_node("a/b/test_point.py::test_point3D", results)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["status"], "passed")

    def test_unknown_bare_node_is_not_found(self):
        """输出里没有的裸名节点 → 如实 not_found（不猜）。"""
        results = judgemod.parse_test_results(SYMPY_BIN_TEST_OUTPUT)
        hit = judgemod.match_node("test_not_there", results)
        self.assertIsNone(hit)
        row = judgemod._official_node_row("test_not_there", results)
        self.assertEqual(row["status"], "not_found")


class SympyEndToEndTest(unittest.TestCase):
    """整条官方命令路（跑命令 → 解析 → 逐节点判）：sympy 形下 verdict 正确。"""

    def _run_official(self, output: str, nodes: list[str]) -> dict:
        captured: list = []

        def fake_docker(argv, **kwargs):
            captured.append(list(argv))
            return {"returncode": 0, "timed_out": False,
                    "output": output, "argv": argv}

        original = judgemod._docker
        judgemod._docker = fake_docker
        try:
            return judgemod._judge_docker_by_official_cmd(
                "c0ffee", "bin/test -C --verbose pkg/tests/test_point.py",
                nodes, [], timeout=60)
        finally:
            judgemod._docker = original

    def test_all_sympy_nodes_pass_gives_pass(self):
        """两个 F2P 都 ok → verdict＝pass（不是 not_found 假 fail）。"""
        out = self._run_official(
            "test_point ok\ntest_point3D ok\n",
            ["test_point", "test_point3D"])
        self.assertEqual(out["verdict"], "pass", out.get("reason"))
        self.assertEqual(out["not_found"], 0)
        self.assertEqual(out["nodes"][0]["status"], "passed")

    def test_sympy_failure_fails_and_names_the_node(self):
        """一个 F2P 是 E／[FAIL] → verdict＝fail 且**点名**那个节点。"""
        out = self._run_official(
            "test_point ok\ntest_point3D E\n",
            ["test_point", "test_point3D"])
        self.assertEqual(out["verdict"], "fail")
        self.assertEqual(out["nodes"][1]["status"], "error")
        self.assertIn("test_point3D", out["reason"])

    def test_missing_sympy_node_is_honestly_not_found(self):
        """输出里缺这个节点 → 如实 not_found → 判 fail（不猜）。"""
        out = self._run_official("test_point ok\n", ["test_point", "test_other"])
        self.assertEqual(out["verdict"], "fail")
        self.assertEqual(out["nodes"][1]["status"], "not_found")
        self.assertEqual(out["not_found"], 1)


if __name__ == "__main__":
    unittest.main()

"""判卷解析剥 ANSI 色码（批⑲乙）——考题。

**病根（2026-11-20 烟考 20d 轮真机逐步验实）**：官方 sweb.eval 镜像里
pytest `-rA` 的输出**带 ANSI 色码**——真容：

    \x1b[32mPASSED\x1b[0m astropy/io/fits/tests/test_connect.py::\x1b[1mtest_is_fits_gh_14305\x1b[0m

`parse_test_results` 按**裸状态词**匹配（`head[0] in _PYTEST_STATUS_MAP`）→
色码粘在状态词上 → 一个都认不出 → F2P 全判 `not_found` → 判卷器报 fail，
**而节点在容器里实际 PASSED**（同一容器同一条命令——判卷器与节点读数矛盾，
真机铁证）。批⑯前逐节点路只看退出码，所以从没现形。

**治法**：`parse_test_results` 循环首行剥色码（`_ANSI_RE.sub("", raw_line).strip()`），
其余逻辑一字不动。

考题三组（照工单）：

  ① pytest `-rA` 形（带色）→ PASSED／FAILED／ERROR 三色**逐节点正确判定**；
  ② unittest verbose 形（带色）→ 正确判定；
  ③ 无 ANSI 回归——既有考题**照绿**（逐字节不变）。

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

#: 官方镜像真容：pytest `-rA` 带色输出（PASSED 绿／FAILED 红／ERROR 红）。
ANSI_PYTEST_RA_OUTPUT = (
    "============================= test session starts ==============================\n"
    "collected 3 items\n"
    "\x1b[32mPASSED\x1b[0m astropy/io/fits/tests/test_connect.py::"
    "\x1b[1mtest_is_fits_gh_14305\x1b[0m                                 [ 33%]\n"
    "\x1b[31mFAILED\x1b[0m astropy/io/fits/tests/test_connect.py::"
    "\x1b[1mtest_read_never_ends\x1b[0m                                 [ 66%]\n"
    "\x1b[31mERROR\x1b[0m astropy/io/fits/tests/test_connect.py::"
    "\x1b[1mtest_boom\x1b[0m                                           [100%]\n"
    "=========================== short test summary info ============================\n"
    "\x1b[32mPASSED\x1b[0m astropy/io/fits/tests/test_connect.py::"
    "\x1b[1mtest_is_fits_gh_14305\x1b[0m\n"
    "\x1b[31mFAILED\x1b[0m astropy/io/fits/tests/test_connect.py::"
    "\x1b[1mtest_read_never_ends\x1b[0m\n"
    "\x1b[31mERROR\x1b[0m astropy/io/fits/tests/test_connect.py::"
    "\x1b[1mtest_boom\x1b[0m\n"
)

#: 同一份输出的**无色**对照（回归基线：剥色码后两者读数必须一致）。
PLAIN_PYTEST_RA_OUTPUT = (
    "============================= test session starts ==============================\n"
    "collected 3 items\n"
    "PASSED astropy/io/fits/tests/test_connect.py::test_is_fits_gh_14305"
    "                                 [ 33%]\n"
    "FAILED astropy/io/fits/tests/test_connect.py::test_read_never_ends"
    "                                 [ 66%]\n"
    "ERROR astropy/io/fits/tests/test_connect.py::test_boom"
    "                                           [100%]\n"
    "=========================== short test summary info ============================\n"
    "PASSED astropy/io/fits/tests/test_connect.py::test_is_fits_gh_14305\n"
    "FAILED astropy/io/fits/tests/test_connect.py::test_read_never_ends\n"
    "ERROR astropy/io/fits/tests/test_connect.py::test_boom\n"
)

#: 真机铁证里那个节点（真容器里实际 PASSED，判卷器却报 not_found）。
TRUE_CONTAINER_NODE = "astropy/io/fits/tests/test_connect.py::test_is_fits_gh_14305"

#: unittest verbose 形带色输出（django 的 runtests／sympy 的 bin/test 那路）。
ANSI_UNITTEST_OUTPUT = (
    "\x1b[32mtest_one\x1b[0m \x1b[1m(pkg.mod.TestA.test_one)\x1b[0m "
    "\x1b[32m... ok\x1b[0m\n"
    "\x1b[31mtest_two\x1b[0m \x1b[1m(pkg.mod.TestA.test_two)\x1b[0m "
    "\x1b[31m... FAIL\x1b[0m\n"
    "\x1b[31mtest_three\x1b[0m \x1b[1m(pkg.mod.TestA.test_three)\x1b[0m "
    "\x1b[31m... ERROR\x1b[0m\n"
)

PLAIN_UNITTEST_OUTPUT = (
    "test_one (pkg.mod.TestA.test_one) ... ok\n"
    "test_two (pkg.mod.TestA.test_two) ... FAIL\n"
    "test_three (pkg.mod.TestA.test_three) ... ERROR\n"
)


class AnsiRegexTest(unittest.TestCase):
    """① 色码剥除器本身（模块级、口径可见）。"""

    def test_ansi_re_is_module_level_and_strips_colors(self):
        """`_ANSI_RE` 在模块级（解析器用得到），且剥得掉真容色码。"""
        self.assertTrue(hasattr(judgemod, "_ANSI_RE"))
        raw = "\x1b[32mPASSED\x1b[0m"
        self.assertEqual(judgemod._ANSI_RE.sub("", raw), "PASSED")
        self.assertEqual(judgemod._ANSI_RE.sub("", "\x1b[1;32mX\x1b[0m"), "X")

    def test_ansi_re_is_defined_before_status_map(self):
        """色码表必须**排在状态词表前面**（口径块里紧挨着，便于对读）。"""
        src = Path(judgemod.__file__).read_text(encoding="utf-8")
        self.assertLess(src.index("_ANSI_RE = re.compile"),
                        src.index("_PYTEST_STATUS_MAP = {"))


class AnsiPytestParseTest(unittest.TestCase):
    """① pytest `-rA` 形（带色）→ 逐节点正确判定。"""

    def test_colored_pytest_lines_are_parsed(self):
        """三色（PASSED／FAILED／ERROR）逐节点认得出（剥色码后按裸状态词匹配）。"""
        results = judgemod.parse_test_results(ANSI_PYTEST_RA_OUTPUT)
        by_node = {r["nodeid"]: r["status"] for r in results
                   if r["kind"] == "pytest"}
        self.assertEqual(
            by_node.get("astropy/io/fits/tests/test_connect.py::test_is_fits_gh_14305"),
            "passed")
        self.assertEqual(
            by_node.get("astropy/io/fits/tests/test_connect.py::test_read_never_ends"),
            "failed")
        self.assertEqual(
            by_node.get("astropy/io/fits/tests/test_connect.py::test_boom"),
            "error")

    def test_colored_nodeid_carries_no_escape_codes(self):
        """剥色码后 nodeid **干净**（否则节点逐字比对必失配）。"""
        results = judgemod.parse_test_results(ANSI_PYTEST_RA_OUTPUT)
        for res in results:
            self.assertNotIn("\x1b", res["nodeid"])
            self.assertNotIn("\x1b", res["line"])

    def test_true_container_node_is_matched_not_not_found(self):
        """真机铁证：同一容器实际 PASSED 的节点 → **认得出**（不是 not_found）。"""
        results = judgemod.parse_test_results(ANSI_PYTEST_RA_OUTPUT)
        hit = judgemod.match_node(TRUE_CONTAINER_NODE, results)
        self.assertIsNotNone(hit, "带色输出里必须认得出这个节点")
        self.assertEqual(hit["status"], "passed")

    def test_official_node_row_is_passed_for_colored_output(self):
        """逐节点判定行：带色输出下真实节点判 **passed**（不是 not_found）。"""
        results = judgemod.parse_test_results(ANSI_PYTEST_RA_OUTPUT)
        row = judgemod._official_node_row(TRUE_CONTAINER_NODE, results)
        self.assertEqual(row["status"], "passed")
        self.assertEqual(row["returncode"], 0)

    def test_end_to_end_official_cmd_verdict_is_pass(self):
        """整条官方命令路（跑命令 → 解析 → 逐节点判）：带色输出下 verdict＝pass。"""
        captured: list = []

        def fake_docker(argv, **kwargs):
            captured.append(list(argv))
            return {"returncode": 0, "timed_out": False,
                    "output": ANSI_PYTEST_RA_OUTPUT, "argv": argv}

        original = judgemod._docker
        judgemod._docker = fake_docker
        try:
            out = judgemod._judge_docker_by_official_cmd(
                "c0ffee", "pytest -rA astropy/io/fits/tests/test_connect.py",
                [TRUE_CONTAINER_NODE], [], timeout=60)
        finally:
            judgemod._docker = original
        self.assertEqual(out["verdict"], "pass", out.get("reason"))
        self.assertEqual(out["judge_mode"], "official-cmd")
        self.assertEqual(out["nodes"][0]["status"], "passed")
        self.assertEqual(out["not_found"], 0)
        self.assertTrue(captured, "官方命令该真跑一次")

    def test_colored_and_plain_outputs_read_the_same(self):
        """带色 ＋ 无色两份输出 → 读数**完全一致**（剥色码不改变判定）。"""
        colored = judgemod.parse_test_results(ANSI_PYTEST_RA_OUTPUT)
        plain = judgemod.parse_test_results(PLAIN_PYTEST_RA_OUTPUT)
        self.assertEqual(
            [(r["kind"], r["name"], r["module"], r["status"]) for r in colored],
            [(r["kind"], r["name"], r["module"], r["status"]) for r in plain])


class AnsiUnittestParseTest(unittest.TestCase):
    """② unittest verbose 形（带色）→ 正确判定。"""

    def test_colored_unittest_lines_are_parsed(self):
        """带色的 `test_x (...) ... ok/FAIL/ERROR` 三态都要认得出。"""
        results = judgemod.parse_test_results(ANSI_UNITTEST_OUTPUT)
        by_name = {r["name"]: r["status"] for r in results
                   if r["kind"] == "unittest"}
        self.assertEqual(by_name.get("test_one"), "passed")
        self.assertEqual(by_name.get("test_two"), "failed")
        self.assertEqual(by_name.get("test_three"), "error")

    def test_colored_unittest_line_is_not_read_as_pytest(self):
        """带色的 unittest 行**不许**被 pytest 分支抢走（尾巴也是状态词）。"""
        results = judgemod.parse_test_results(ANSI_UNITTEST_OUTPUT)
        self.assertTrue(results)
        for res in results:
            self.assertEqual(res["kind"], "unittest", res)
        self.assertEqual(len([r for r in results if r["kind"] == "pytest"]), 0)

    def test_colored_unittest_node_is_matched(self):
        """带色输出里，节点仍能与 unittest 结果行对上（模块写法兼容口径不变）。"""
        results = judgemod.parse_test_results(ANSI_UNITTEST_OUTPUT)
        hit = judgemod.match_node("pkg.mod.TestA.test_one", results)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["status"], "passed")

    def test_colored_and_plain_unittest_read_the_same(self):
        """带色 ＋ 无色两份 unittest 输出 → 读数一致。"""
        colored = judgemod.parse_test_results(ANSI_UNITTEST_OUTPUT)
        plain = judgemod.parse_test_results(PLAIN_UNITTEST_OUTPUT)
        self.assertEqual(
            [(r["kind"], r["name"], r["module"], r["status"]) for r in colored],
            [(r["kind"], r["name"], r["module"], r["status"]) for r in plain])


class PlainOutputRegressionTest(unittest.TestCase):
    """③ 无 ANSI 回归——既有考题照绿（逐字节不变）。"""

    def test_plain_pytest_output_is_unchanged(self):
        """无色 pytest `-rA`：状态词 ＋ nodeid 逐字照旧。"""
        results = judgemod.parse_test_results(PLAIN_PYTEST_RA_OUTPUT)
        by_node = {r["nodeid"]: r["status"] for r in results
                   if r["kind"] == "pytest"}
        self.assertEqual(by_node["astropy/io/fits/tests/test_connect.py::"
                                 "test_is_fits_gh_14305"], "passed")
        self.assertEqual(by_node["astropy/io/fits/tests/test_connect.py::"
                                 "test_read_never_ends"], "failed")
        self.assertEqual(by_node["astropy/io/fits/tests/test_connect.py::"
                                 "test_boom"], "error")

    def test_plain_unittest_output_is_unchanged(self):
        """无色 unittest verbose：逐条状态照旧（ok/FAIL/ERROR）。"""
        results = judgemod.parse_test_results(PLAIN_UNITTEST_OUTPUT)
        by_name = {r["name"]: r["status"] for r in results
                   if r["kind"] == "unittest"}
        self.assertEqual(by_name, {"test_one": "passed", "test_two": "failed",
                                   "test_three": "error"})

    def test_same_name_different_file_is_still_not_the_same_node(self):
        """同名不同文件**不是**同一个节点（口径不变——剥色码不许放宽匹配）。"""
        results = judgemod.parse_test_results("PASSED pkg/tests/test_x.py::test_a\n")
        self.assertIsNone(judgemod.match_node("pkg/tests/test_y.py::test_a", results))
        self.assertIsNotNone(
            judgemod.match_node("pkg/tests/test_x.py::test_a", results))

    def test_empty_output_still_yields_no_results(self):
        """空输出 → 空结果表（判卷器照旧记 not_found，不猜）。"""
        self.assertEqual(judgemod.parse_test_results(""), [])
        self.assertEqual(judgemod.parse_test_results("\n\n"), [])


if __name__ == "__main__":
    unittest.main()

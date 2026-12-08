"""批⑳丁：判卷证据的「现场」——按节点提取失败块 ＋ not_found 带输出尾部。

**病根**（2026-11-21 真机复跑第二轮实锤）：批⑳丙后**管道全通**（bench 判回 →
`retry_evidence.json` → 下一局 verify-result 段 inline 在场），但**证据内容浅**：

  ① 失败行只有 `-rA` **摘要行**（真容：`FAILED astropy/timeseries/tests/
     test_sampled.py::test_required_columns - asse…`）——那条尾巴是 pytest 自己
     截的，**真正的 traceback 块就在判卷输出里**（`_judge_docker_by_official_cmd`
     的 `output` 全文在场），却没被**按节点**提取 → 工人只看到一句摘要；
  ② `not_found` 行**零现场**（真容：`{"status": "not_found", "summary": "官方命令
     输出里没有这个节点的结果行"}`）——某实例第一局工人补丁引发**收集崩**
     （ImportError），崩溃尾巴就在 output 里，证据却只有一句「没有结果行」
     ——工人拿到也不知道往哪查。

**治法**（**形制通用，零题目知识**——只认分隔线的形状，不认任何仓库名／实例名）：

  * 节点 status=failed／error → 从 `output` 里提取**该节点**的失败块，写进该行的
    `failure_excerpt`：pytest 形＝`_` 分隔线（`____ 节点名 ____`）之间的块；
    unittest 形＝`FAIL:`／`ERROR:` 开头的块；上限 4000 字符（**超出取尾部**
    ——现场在尾部：异常类型与消息都在尾上）；
  * 节点 not_found → `failure_excerpt`＝**判卷输出尾部**（最后 40 行——收集崩／
    环境崩的 ImportError 就在那里），summary 原句后缀「（输出尾部已附）」；
  * 节点 passed → `failure_excerpt` **照旧空串**（回归）。

**考题四组**（照工单）＋ 护栏：

  ① **failed 节点** → failure_excerpt 含断言／异常原文（构造带 traceback 的输出）；
  ② **error 节点** → 同上；
  ③ **not_found 节点** → failure_excerpt＝输出尾部（构造收集崩输出）；
  ④ **passed 节点** → excerpt 照旧空（回归）；多节点输出**各取各块不串门**。

跑法：`cd runtime && python3 -m unittest discover -s tests -p "test_judge*.py" -v`
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bench import judge as judgemod          # noqa: E402
from bench import runner as runnermod        # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

# ══════════════════════════════════════════════════════════════════════
# 夹具：三种官方输出形（pytest `-rA`／unittest verbose／收集崩）
# ══════════════════════════════════════════════════════════════════════

#: pytest `-rA` 形：两个 failed（各带自己的 traceback 块）＋ 一个 error
#: （fixture 坏了）＋ 一个 passed。**形制通用**——不含任何真实仓库名。
PYTEST_OUTPUT = """\
============================= test session starts ==============================
collected 4 items

tests/test_sampled.py::test_required_columns FAILED                [ 25%]
tests/test_sampled.py::test_other_values FAILED                   [ 50%]
tests/test_sampled.py::test_broken_fixture ERROR                   [ 75%]
tests/test_sampled.py::test_ok PASSED                             [100%]

=================================== FAILURES ===================================
_____________________ test_required_columns ______________________

    def test_required_columns():
>       assert df.columns.tolist() == ["a", "b"]

E       AssertionError: assert ['a'] == ['a', 'b']
E        +  where 1 = ['a']

tests/test_sampled.py:12: AssertionError
______________________ test_other_values _______________________
    def test_other_values():
>       assert normalize('x') == 1

E       TypeError: unsupported operand type(s) for +: 'int' and 'str'

tests/test_sampled.py:19: TypeError
______________________ ERROR at setup of test_broken_fixture ______________________
E       ImportError: cannot import name 'missing_symbol' from 'pkg.mod'
=========================== short test summary info ============================
FAILED tests/test_sampled.py::test_required_columns - AssertionError: assert ['a'] == ['a', 'b']
FAILED tests/test_sampled.py::test_other_values - TypeError: unsupported operand type(s) for +: 'int' and 'str'
ERROR tests/test_sampled.py::test_broken_fixture
PASSED tests/test_sampled.py::test_ok
======================= 1 passed, 2 failed, 1 error in 0.42s ========================
"""

#: 收集崩形（真机实锤那类）：工人补丁引发 ImportError → 节点**没跑** →
#: 判卷行 not_found；崩溃尾巴就在输出里。
COLLECT_CRASH_OUTPUT = """\
============================= test session starts ==============================
collected 1 item

tests/test_collect.py::test_import FAILED                       [100%]

=================================== ERRORS ====================================
_____________________ ERROR collecting tests/test_collect.py ______________________
Traceback:
tests/test_collect.py:3: in <module>
    from pkg.mod import missing_symbol
ImportError: cannot import name 'missing_symbol' from 'pkg.mod'
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
=============================== short test summary info ============================
ERROR tests/test_collect.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
"""

#: unittest verbose 形（django 的 runtests.py 那类）：`FAIL:`／`ERROR:` 开头的块。
UNITTEST_OUTPUT = """\
test_alpha (pkg.mod.TestAlpha.test_alpha) ... ok
test_beta (pkg.mod.TestBeta.test_beta) ... FAIL
test_gamma (pkg.mod.TestGamma.test_gamma) ... ERROR
======================================================================
FAIL: test_beta (pkg.mod.TestBeta.test_beta)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/testbed/pkg/tests/test_x.py", line 42, in test_beta
    assert 3 == 4
AssertionError: assert 3 == 4
======================================================================
ERROR: test_gamma (pkg.mod.TestGamma.test_gamma)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/testbed/pkg/tests/test_x.py", line 51, in test_gamma
    raise RuntimeError("boom")
RuntimeError: boom
======================================================================
Ran 3 tests in 0.01s

FAILED (failures=1, errors=1)
"""

#: 节点名（卷面 F2P 清单里写的那种）。
FAILED_NODE = "tests/test_sampled.py::test_required_columns"
OTHER_FAILED_NODE = "tests/test_sampled.py::test_other_values"
ERROR_NODE = "tests/test_sampled.py::test_broken_fixture"
PASSED_NODE = "tests/test_sampled.py::test_ok"
MISSING_NODE = "tests/test_collect.py::test_never_ran"


def _rows(output: str) -> dict:
    """输出 → 逐节点判定行（`node` → row）。"""
    results = judgemod.parse_test_results(output)
    return {node: judgemod._official_node_row(node, results, output)
            for node in (FAILED_NODE, OTHER_FAILED_NODE, ERROR_NODE,
                         PASSED_NODE, MISSING_NODE)}


# ══════════════════════════════════════════════════════════════════════
# ① failed 节点 → failure_excerpt 含断言／异常原文
# ══════════════════════════════════════════════════════════════════════

class FailedNodeEvidenceTest(unittest.TestCase):
    """① failed 节点：失败块（含 traceback 现场）进 `failure_excerpt`。"""

    def setUp(self):
        self.rows = _rows(PYTEST_OUTPUT)

    def test_status_is_failed(self):
        """节点判 failed（口径照旧）。"""
        self.assertEqual(self.rows[FAILED_NODE]["status"], "failed")

    def test_excerpt_has_assertion_text(self):
        """断言原文在（`E   AssertionError: assert [...] == [...]`）。"""
        excerpt = self.rows[FAILED_NODE]["failure_excerpt"]
        self.assertIn("AssertionError: assert ['a'] == ['a', 'b']", excerpt)

    def test_excerpt_has_traceback_frame(self):
        """**traceback 现场**在（源码行 ＋ 文件行号）——不只是摘要行。"""
        excerpt = self.rows[FAILED_NODE]["failure_excerpt"]
        self.assertIn("def test_required_columns():", excerpt)
        self.assertIn("tests/test_sampled.py:12: AssertionError", excerpt)

    def test_excerpt_is_more_than_the_summary_line(self):
        """失败块**不止**摘要行那一行（证据变深了）。"""
        excerpt = self.rows[FAILED_NODE]["failure_excerpt"]
        self.assertGreater(len(excerpt.splitlines()), 1)
        self.assertIn("_____ test_required_columns _____", excerpt)

    def test_second_failed_node_gets_its_own_block(self):
        """第二个 failed 节点 → **它自己**的块（异常类型／消息是它的）。"""
        excerpt = self.rows[OTHER_FAILED_NODE]["failure_excerpt"]
        self.assertIn("TypeError: unsupported operand type(s)", excerpt)
        self.assertNotIn("assert ['a'] == ['a', 'b']", excerpt)

    def test_no_block_found_falls_back_to_summary_line(self):
        """输出里**没有**失败块 → 退回摘要行（不硬凑、不空掉）。"""
        output = "FAILED tests/test_sampled.py::test_required_columns - " \
                 "AssertionError: boom\n"
        results = judgemod.parse_test_results(output)
        row = judgemod._official_node_row(FAILED_NODE, results, output)
        self.assertEqual(row["status"], "failed")
        self.assertIn("AssertionError: boom", row["failure_excerpt"])


# ══════════════════════════════════════════════════════════════════════
# ② error 节点 → 同上
# ══════════════════════════════════════════════════════════════════════

class ErrorNodeEvidenceTest(unittest.TestCase):
    """② error 节点：失败块（含异常原文）进 `failure_excerpt`。"""

    def setUp(self):
        self.rows = _rows(PYTEST_OUTPUT)

    def test_status_is_error(self):
        """节点判 error（环境／收集类，不与 failed 混）。"""
        self.assertEqual(self.rows[ERROR_NODE]["status"], "error")

    def test_excerpt_has_exception_text(self):
        """异常原文在（`ImportError: cannot import name …`）。"""
        excerpt = self.rows[ERROR_NODE]["failure_excerpt"]
        self.assertIn("ImportError: cannot import name 'missing_symbol'", excerpt)

    def test_excerpt_has_the_error_block_header(self):
        """失败块头在（`ERROR at setup of test_broken_fixture`）。"""
        excerpt = self.rows[ERROR_NODE]["failure_excerpt"]
        self.assertIn("ERROR at setup of test_broken_fixture", excerpt)

    def test_error_block_does_not_swallow_neighbour_blocks(self):
        """error 块**不吞**邻块（各取各块，不串门）。"""
        excerpt = self.rows[ERROR_NODE]["failure_excerpt"]
        self.assertNotIn("assert ['a'] == ['a', 'b']", excerpt)
        self.assertNotIn("unsupported operand type(s)", excerpt)


# ══════════════════════════════════════════════════════════════════════
# ③ not_found 节点 → failure_excerpt＝输出尾部（收集崩现场）
# ══════════════════════════════════════════════════════════════════════

class NotFoundEvidenceTest(unittest.TestCase):
    """③ not_found 节点：输出尾部当现场（收集崩／环境崩就在那里）。"""

    def setUp(self):
        self.rows = _rows(COLLECT_CRASH_OUTPUT)

    def test_status_is_not_found(self):
        """节点判 not_found（口径照旧，不猜）。"""
        self.assertEqual(self.rows[MISSING_NODE]["status"], "not_found")

    def test_excerpt_is_the_output_tail(self):
        """`failure_excerpt`＝**输出尾部**（收集崩的现场）。"""
        excerpt = self.rows[MISSING_NODE]["failure_excerpt"]
        self.assertIn("ImportError: cannot import name 'missing_symbol'", excerpt)
        self.assertIn("ERROR collecting tests/test_collect.py", excerpt)

    def test_excerpt_is_the_tail_not_the_whole_output(self):
        """尾部＝**末尾**那几行（输出更长时，开头那几行不在场）。"""
        head = "".join(f"setup line {i}\n" for i in range(60))
        output = head + COLLECT_CRASH_OUTPUT
        results = judgemod.parse_test_results(output)
        row = judgemod._official_node_row(MISSING_NODE, results, output)
        excerpt = row["failure_excerpt"]
        self.assertNotIn("setup line 0", excerpt)
        self.assertIn("ImportError: cannot import name 'missing_symbol'", excerpt)
        self.assertLessEqual(len(excerpt.splitlines()),
                             judgemod.OUTPUT_TAIL_LINES)

    def test_tail_line_count_is_capped(self):
        """尾部**行数有帽**（40 行；超出的老行不在场）。"""
        filler = "".join(f"noise line {i}\n" for i in range(120))
        output = COLLECT_CRASH_OUTPUT + filler
        results = judgemod.parse_test_results(output)
        row = judgemod._official_node_row(MISSING_NODE, results, output)
        self.assertLessEqual(len(row["failure_excerpt"].splitlines()),
                             judgemod.OUTPUT_TAIL_LINES)

    def test_summary_keeps_original_sentence_and_marks_tail(self):
        """summary **保留原句**并追加「（输出尾部已附）」。"""
        summary = " ".join(self.rows[MISSING_NODE]["summary"])
        self.assertIn("官方命令输出里没有这个节点的结果行", summary)
        self.assertIn("（输出尾部已附）", summary)

    def test_without_output_summary_is_unchanged(self):
        """输出为空 → summary **原句照旧**（不谎称附了尾部）。"""
        results = judgemod.parse_test_results("")
        row = judgemod._official_node_row(MISSING_NODE, results, "")
        self.assertEqual(row["status"], "not_found")
        self.assertEqual(row["summary"], ["官方命令输出里没有这个节点的结果行"])
        self.assertEqual(row["failure_excerpt"], "")


# ══════════════════════════════════════════════════════════════════════
# ④ passed 节点 → excerpt 照旧空（回归）＋ 多节点各取各块
# ══════════════════════════════════════════════════════════════════════

class PassedAndIsolationTest(unittest.TestCase):
    """④ passed 回归 ＋ 多节点各取各块。"""

    def setUp(self):
        self.rows = _rows(PYTEST_OUTPUT)

    def test_passed_node_excerpt_is_empty(self):
        """passed 节点 → `failure_excerpt` **照旧空串**（回归）。"""
        self.assertEqual(self.rows[PASSED_NODE]["status"], "passed")
        self.assertEqual(self.rows[PASSED_NODE]["failure_excerpt"], "")

    def test_passed_node_row_is_unchanged(self):
        """passed 节点的行**逐字照旧**（summary＝那一行；output＝那一行）。"""
        row = self.rows[PASSED_NODE]
        self.assertEqual(row["summary"], ["PASSED tests/test_sampled.py::test_ok"])
        self.assertEqual(row["output"], "PASSED tests/test_sampled.py::test_ok")
        self.assertEqual(row["returncode"], 0)

    def test_each_node_takes_its_own_block(self):
        """多节点输出：**各取各块，不串门**（三块互不含对方的异常）。"""
        first = self.rows[FAILED_NODE]["failure_excerpt"]
        second = self.rows[OTHER_FAILED_NODE]["failure_excerpt"]
        third = self.rows[ERROR_NODE]["failure_excerpt"]
        self.assertNotIn("unsupported operand type(s)", first)
        self.assertNotIn("assert ['a'] == ['a', 'b']", second)
        self.assertNotIn("missing_symbol", first)
        self.assertNotIn("missing_symbol", second)
        self.assertNotIn("assert ['a'] == ['a', 'b']", third)

    def test_block_cap_takes_the_tail(self):
        """失败块超上限 → **取尾部**（现场在尾部：异常类型与消息在尾上）。"""
        bulk = "".join(f"E   frame line {i}\n" for i in range(400))
        output = ("_____ test_required_columns _____\n" + bulk
                  + "E   TypeError: the very last line\n"
                  + "=" * 40 + "\n")
        block = judgemod._failure_block(output, FAILED_NODE)
        self.assertLessEqual(len(block), judgemod.FAILURE_BLOCK_MAX_CHARS)
        self.assertIn("TypeError: the very last line", block)


# ══════════════════════════════════════════════════════════════════════
# 护栏：另一种形制／带色／端到端／零题目知识
# ══════════════════════════════════════════════════════════════════════

class BlockFormGuardTest(unittest.TestCase):
    """护栏：unittest 形、带色、端到端、零题目知识。"""

    def test_unittest_form_block_is_extracted(self):
        """unittest 形：`FAIL:`／`ERROR:` 开头的块（带 traceback 现场）。"""
        results = judgemod.parse_test_results(UNITTEST_OUTPUT)
        row = judgemod._official_node_row("pkg.mod.TestBeta.test_beta",
                                          results, UNITTEST_OUTPUT)
        self.assertEqual(row["status"], "failed")
        self.assertIn("AssertionError: assert 3 == 4", row["failure_excerpt"])
        self.assertIn("Traceback (most recent call last):",
                      row["failure_excerpt"])

    def test_unittest_error_block_is_extracted(self):
        """unittest 形：ERROR 块也是它自己的（不与 FAIL 块串门）。"""
        results = judgemod.parse_test_results(UNITTEST_OUTPUT)
        row = judgemod._official_node_row("pkg.mod.TestGamma.test_gamma",
                                          results, UNITTEST_OUTPUT)
        self.assertEqual(row["status"], "error")
        self.assertIn("RuntimeError: boom", row["failure_excerpt"])
        self.assertNotIn("assert 3 == 4", row["failure_excerpt"])

    def test_ansi_colored_output_is_extracted(self):
        """带色码的官方输出 → 失败块照样提取（色码先剥）。"""
        colored = PYTEST_OUTPUT.replace(
            "_____ test_required_columns _____",
            "\x1b[1m_____ test_required_columns _____\x1b[0m")
        results = judgemod.parse_test_results(colored)
        row = judgemod._official_node_row(FAILED_NODE, results, colored)
        self.assertIn("AssertionError: assert ['a'] == ['a', 'b']",
                      row["failure_excerpt"])
        self.assertNotIn("\x1b", row["failure_excerpt"])

    def test_end_to_end_official_cmd_carries_the_block(self):
        """端到端：整条官方命令路 → 节点行带**现场**（不只摘要行）。"""
        captured: list = []

        def fake_docker(argv, **kwargs):
            captured.append(list(argv))
            return {"returncode": 1, "timed_out": False,
                    "output": PYTEST_OUTPUT, "argv": argv}

        original = judgemod._docker
        judgemod._docker = fake_docker
        try:
            out = judgemod._judge_docker_by_official_cmd(
                "c0ffee", "pytest -rA tests/test_sampled.py",
                [FAILED_NODE, PASSED_NODE], [], timeout=60)
        finally:
            judgemod._docker = original
        self.assertTrue(captured, "官方命令该真跑一次")
        self.assertEqual(out["nodes"][0]["status"], "failed")
        self.assertIn("AssertionError: assert ['a'] == ['a', 'b']",
                      out["nodes"][0]["failure_excerpt"])
        # passed 节点照旧空（回归）。
        self.assertEqual(out["nodes"][1]["failure_excerpt"], "")

    def test_end_to_end_not_found_carries_the_tail(self):
        """端到端：not_found 节点 → 输出尾部进 `failure_excerpt`。"""
        def fake_docker(argv, **kwargs):
            return {"returncode": 2, "timed_out": False,
                    "output": COLLECT_CRASH_OUTPUT, "argv": argv}

        original = judgemod._docker
        judgemod._docker = fake_docker
        try:
            out = judgemod._judge_docker_by_official_cmd(
                "c0ffee", "pytest -rA tests/test_collect.py",
                [MISSING_NODE], [], timeout=60)
        finally:
            judgemod._docker = original
        self.assertEqual(out["nodes"][0]["status"], "not_found")
        self.assertIn("ImportError: cannot import name 'missing_symbol'",
                      out["nodes"][0]["failure_excerpt"])

    def test_downstream_material_prefers_the_failure_excerpt(self):
        """下游零改动：丙的材料组装处**优读** `failure_excerpt`（丙已如此）。"""
        rows = _rows(PYTEST_OUTPUT)
        material = runnermod.build_retry_evidence(
            {"nodes": [rows[FAILED_NODE], rows[MISSING_NODE]]}, attempt=2)
        self.assertTrue(material["cumulative"])
        self.assertEqual(material["attempt"], 2)
        self.assertEqual(material["nodes"][0]["summary"],
                         rows[FAILED_NODE]["failure_excerpt"])
        self.assertIn("AssertionError: assert ['a'] == ['a', 'b']",
                      material["nodes"][0]["summary"])
        # not_found 节点的证据也带得上（收集崩现场在场）。
        self.assertIn("ImportError: cannot import name 'missing_symbol'",
                      material["nodes"][1]["summary"])

    def test_zero_repo_knowledge_in_the_implementation(self):
        """零题目知识：实现里**不许**出现夹具的仓库名／实例名。"""
        source = (PATHS.get("runtime_bench") / "judge.py").read_text(encoding="utf-8")
        for token in ("test_sampled", "test_collect", "missing_symbol",
                      "test_other_values", "test_required_columns"):
            self.assertNotIn(token, source,
                             f"实现里出现了题目知识：{token}")


if __name__ == "__main__":
    unittest.main()

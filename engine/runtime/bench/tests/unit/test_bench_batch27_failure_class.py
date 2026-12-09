"""判卷失败分类（批㉗）——「判卷没发生」与「题没做对」分开记账的考题。

**病根**（2026-11-25 SWE-rebench 首考实锤）：判卷器把「环境起不来／装包超时／
收集崩」与「测试跑了没过」记成**同一类 not_found**——SR 首考 126 份判卷里 99 份
因 `EnvironmentNameNotFound` 测试一条没跑，全被当普通败局记进分母；首考 0/131
那批分数里没有一道读数是「模型没做对」。

**治法**＝**分类**（**不加重试、不换离线写法、不改卷面**——只做如实分类）：
判卷结果带分类字段 `failure_class`（分类名闭集与形制判据住数据件
`bench/failure-class.toml`，**代码零字面量**）；成绩行 `reason` 带分类；
**环境类与收集类不得计为「验收节点没过」**（那两类是「判卷没发生」）。

考题（批㉗ 规格二：**每类至少一道正例＋一道不误判的反例**；共 13 道）：

  ① 环境类正例：conda 环境名不存在（`EnvironmentNameNotFound`）→ env，
     reason 说「环境类失败」且**不含**「验收节点没过」。
  ② 环境类反例：节点**真跑了**、断言消息里带 `Read timed out` → 真判（不是环境类）。
  ③ 收集类正例：收集崩（`No module named` ＋ 没有节点结果行）→ collect，
     reason 说「收集类失败」且**不含**「验收节点没过」。
  ④ 收集类反例：节点**真跑了**、失败块里有 `ImportError: No module named` →
     真判（不是收集类）——**结构优先**，不误判。
  ⑤ 真判正例：节点跑了断言不过 → judged ＋「验收节点没过」。
  ⑥ 真判反例：一个节点都没跑到（环境类）→ 不是真判。
  ⑦ 找不到正例：没有节点结果行、输出里也没有环境/收集形制 → not_found，
     节点仍如实记 not_found。
  ⑧ 找不到反例：**装包步失败**（`error: subprocess-exited-with-error`）→ 环境类
     （不是找不到）——**规格四**：装包失败要如实记进环境类，不是 not_found。
  ⑨ 分类闭集**现读数据件**：换一份册子（临时件）→ 分类名与判据照册子走
     （证明码里零字面量）。
  ⑩ 分类册缺件 → **拒载**（fail-closed——不默认、不猜）。
  ⑪ 成绩行 reason 带分类前缀（机器按前缀分桶）；环境类/收集类**不计**
     「验收节点没过」；逐节点行也带分类。
  ⑫ **不加重试、不改命令**：装包步失败时官方命令只跑一次（一次 exec），
     且命令原文一字不改（不塞离线写法）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from bench import judge as judgemod          # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
ROOT = PATHS.get("engine_runtime")

#: 卷面里的两个 F2P 节点（假名——零题目知识：分类面只认输出的形制）。
NODES = ["pkg/tests/test_a.py::test_one", "pkg/tests/test_a.py::test_two"]

#: 官方跑测命令（假名；分类面不读它，只借它验「命令原文一字不改」）。
OFFICIAL_CMD = "pytest -rA pkg/tests/test_a.py"

#: 判卷用的假 conda 布局（探到了／没探到都不改命令原文——只给 activate 与 python）。
CONDA = {"root": "/opt/conda",
         "activate": "source /opt/conda/bin/activate && conda activate testbed",
         "python": "/opt/conda/envs/testbed/bin/python", "probed": True}


def run_official(output: str, nodes: list[str] | None = None) -> tuple[dict, list]:
    """跑一遍官方命令判卷（假 docker：录调用面、注入输出）→ (判卷结果, 调用录)。"""
    calls: list = []

    def fake_docker(argv, **kwargs):
        calls.append(list(argv))
        return {"returncode": 0, "timed_out": False,
                "output": output, "argv": argv}

    original = judgemod._docker
    judgemod._docker = fake_docker
    try:
        out = judgemod._judge_docker_by_official_cmd(
            "c0ffee", OFFICIAL_CMD, list(nodes if nodes is not None else NODES),
            [], timeout=60, conda=CONDA)
    finally:
        judgemod._docker = original
    return out, calls


class FailureClassPositiveTest(unittest.TestCase):
    """①③⑤⑦：四类的正例。"""

    def test_env_class_when_conda_environment_missing(self):
        """① 环境类正例：conda 环境名不存在 → env，**不计**「验收节点没过」。"""
        out, _calls = run_official(
            "EnvironmentNameNotFound: Could not find conda environment: testbed\n")
        self.assertEqual(out["failure_class"], "env", out["reason"])
        self.assertEqual(out["verdict"], "fail")
        self.assertIn("环境类", out["reason"])
        self.assertNotIn("验收节点没过", out["reason"])
        # 节点行也带分类（逐节点可追）。
        self.assertTrue(all(r["failure_class"] == "env" for r in out["nodes"]))

    def test_collect_class_when_collection_crashed(self):
        """③ 收集类正例：收集崩（模块导不进来）→ collect，**不计**「验收节点没过」。"""
        out, _calls = run_official(
            "ImportError while importing conftest '/testbed/conftest.py'\n"
            "No module named numpy\n")
        self.assertEqual(out["failure_class"], "collect", out["reason"])
        self.assertIn("收集类", out["reason"])
        self.assertNotIn("验收节点没过", out["reason"])

    def test_judged_class_when_node_ran_and_failed(self):
        """⑤ 真判正例：节点跑了断言不过 → judged ＋「验收节点没过」。"""
        out, _calls = run_official(
            "PASSED pkg/tests/test_a.py::test_one\n"
            "FAILED pkg/tests/test_a.py::test_two - AssertionError: nope\n")
        self.assertEqual(out["failure_class"], "judged", out["reason"])
        self.assertIn("验收节点没过", out["reason"])
        self.assertIn("test_two", out["reason"])

    def test_not_found_class_when_no_shape_at_all(self):
        """⑦ 找不到正例：没有节点结果行、也没有环境/收集形制 → not_found。"""
        out, _calls = run_official(
            "PASSED pkg/tests/test_a.py::test_other\n")
        self.assertEqual(out["failure_class"], "not_found", out["reason"])
        self.assertIn("not_found", out["reason"])
        self.assertEqual(out["not_found"], 2)


class FailureClassNoMisjudgeTest(unittest.TestCase):
    """②④⑥⑧：四类的不误判反例（**结构优先**——节点跑到了就不是环境/收集类）。"""

    def test_env_shape_inside_a_ran_node_is_still_judged(self):
        """② 环境类反例：节点真跑了、断言消息里带 `Read timed out` → 真判。"""
        out, _calls = run_official(
            "FAILED pkg/tests/test_a.py::test_one - AssertionError: Read timed out\n")
        self.assertEqual(out["failure_class"], "judged", out["reason"])
        self.assertIn("验收节点没过", out["reason"])

    def test_collect_shape_inside_a_ran_node_is_still_judged(self):
        """④ 收集类反例：节点真跑了、失败块里有 ImportError → 真判（不是收集类）。"""
        out, _calls = run_official(
            "FAILED pkg/tests/test_a.py::test_one - ImportError: No module named foo\n")
        self.assertEqual(out["failure_class"], "judged", out["reason"])
        self.assertIn("验收节点没过", out["reason"])

    def test_nothing_ran_is_not_judged(self):
        """⑥ 真判反例：一个节点都没跑到 → 不是真判（落环境类）。"""
        out, _calls = run_official(
            "bash: /opt/miniconda3/bin/activate: No such file or directory\n")
        self.assertNotEqual(out["failure_class"], "judged", out["reason"])
        self.assertEqual(out["failure_class"], "env")

    def test_install_failure_is_env_not_not_found(self):
        """⑧ 找不到反例：**装包步失败** → 环境类（规格四：不是 not_found）。"""
        out, _calls = run_official(
            "ERROR: subprocess-exited-with-error\n"
            "× No wheel found for foo\n")
        self.assertEqual(out["failure_class"], "env", out["reason"])
        self.assertNotEqual(out["failure_class"], "not_found")
        self.assertNotIn("验收节点没过", out["reason"])


class FailureClassDataDrivenTest(unittest.TestCase):
    """⑨⑩：分类闭集现读数据件（代码零字面量）＋ 缺件即红。"""

    def test_class_set_is_read_from_the_data_file(self):
        """⑨ 换一份册子 → 分类名与形制判据照册子走（证明码里零字面量）。"""
        spec_text = (
            "[classes]\n"
            'names = ["boom", "fine"]\n'
            'labels = { boom = "炸了", fine = "成了" }\n'
            "counts_as_failed = { boom = false, fine = true }\n"
            'ran = "fine"\n'
            'catch_all = "boom"\n'
            "\n"
            "[[pattern]]\n"
            'class = "boom"\n'
            "match = 'SOME_UNIQUE_SHAPE'\n"
            'note = "特殊形制"\n'
        )
        with tempfile.TemporaryDirectory() as td:
            book = Path(td) / "failure-class.toml"
            book.write_text(spec_text, encoding="utf-8")
            judgemod.clear_failure_class_cache()
            try:
                with mock.patch.object(judgemod, "FAILURE_CLASS_FILE", book):
                    spec = judgemod.load_failure_class_spec()
                    self.assertEqual(spec["names"], ["boom", "fine"])
                    self.assertEqual(spec["ran"], "fine")
                    self.assertEqual(spec["catch_all"], "boom")
                    klass, detail = judgemod.classify_failure_output(
                        "xx SOME_UNIQUE_SHAPE yy\n", spec)
                    self.assertEqual(klass, "boom")
                    self.assertIn("特殊形制", detail)
                    # 没命中 → 残差类（照册子的 catch_all）。
                    self.assertEqual(
                        judgemod.classify_failure_output("nothing here\n", spec)[0],
                        "boom")
            finally:
                judgemod.clear_failure_class_cache()

    def test_missing_class_book_is_rejected(self):
        """⑩ 分类册缺件 → 拒载（fail-closed——不默认、不猜）。"""
        judgemod.clear_failure_class_cache()
        try:
            with tempfile.TemporaryDirectory() as td:
                missing = Path(td) / "no-such-book.toml"
                with mock.patch.object(judgemod, "FAILURE_CLASS_FILE", missing):
                    with self.assertRaises(judgemod.JudgeError) as ctx:
                        judgemod.load_failure_class_spec()
        finally:
            judgemod.clear_failure_class_cache()
        self.assertIn("失败分类册", str(ctx.exception))


class FailureClassScoreRowTest(unittest.TestCase):
    """⑪⑫：成绩行 reason 带分类；**不加重试、不改命令**。"""

    def test_reason_carries_class_prefix_for_the_score_row(self):
        """⑪ reason 前缀带分类名（机器按前缀分桶）；跑批面的 reason 照传。"""
        from bench import runner as runnermod            # noqa: PLC0415
        out, _calls = run_official(
            "EnvironmentNameNotFound: Could not find conda environment: testbed\n")
        self.assertTrue(out["reason"].startswith("[env] "), out["reason"])
        # 跑批面取判卷理由＝原样带分类（成绩行 reason 就是它）。
        self.assertEqual(runnermod._judge_reason(out), out["reason"])
        self.assertTrue(runnermod._judge_reason(out).startswith("[env] "))

    def test_env_and_collect_are_not_counted_as_acceptance_failures(self):
        """⑪ 环境类/收集类**不得计为「验收节点没过」**（判卷没发生）。"""
        for output in ("EnvironmentNameNotFound: nope\n",
                       "No module named numpy\n"):
            out, _calls = run_official(output)
            self.assertNotIn("验收节点没过", out["reason"])
            self.assertEqual(out["verdict"], "fail")

    def test_install_failure_runs_the_official_command_once_verbatim(self):
        """⑫ 装包步失败：官方命令**只跑一次**（无重试）且**原文一字不改**。"""
        out, calls = run_official("ERROR: subprocess-exited-with-error\n")
        self.assertEqual(out["failure_class"], "env")
        self.assertEqual(len(calls), 1, calls)
        joined = " ".join(calls[0])
        self.assertIn(OFFICIAL_CMD, joined)
        # 不塞离线写法（规格四：主编排实测过离线写法会弄坏 sphinx）。
        self.assertNotIn("--no-build-isolation", joined)
        self.assertNotIn("--no-deps", joined)


if __name__ == "__main__":
    unittest.main()

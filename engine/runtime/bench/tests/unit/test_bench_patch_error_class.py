"""patch_error 覆盖归类（2026-12 用户裁定批）——考题先写后码。

**裁定**（用户，2026-12 批工单转述）：
  * 工人补丁弄崩测试收集 ＝ **模型的问题**——记 `failure_class=patch_error`／
    `coverage_class=patch_error`，`counts_as_failed=true`、`counts_as_judged=true`
    （**真判失败**，进验收失败分母、进覆盖分子）；
  * 只有环境／镜像／依赖本身起不来（**补丁未触及**）才保持 environment_error；
  * 判据住数据件（`failure-class.toml`），代码只求值；**不许按题号／仓名特判**。

**与批㉝③的关系**：机械判据原样沿用（崩在补丁动过的文件／缺模块尾段落在补丁
词干／缺符号在补丁删掉的符号表——三条全零 LLM）；变的只有**改判落点**：
批㉝③落 `judged`（真判类），本裁定起落**新类 `patch_error`**（六类闭集末尾追加，
既有五类名字与顺序一字不动）——「模型的锅」在账面上自成一桶，不再与「节点跑了
没过」混记。

**覆盖口径**（政策件写明）：ratio 分子＝`judged` ＋ **失败分类判定出的
patch_error**（覆盖行带 `failure_class=patch_error`）；**结构化** patch_error
（抽不出／打不上补丁——行带空 failure_class）照旧**不算分子**（既有考题③钉着）。

考题：
  ① 补丁改 `pkg/foo.py` 且收集 traceback 指向它 → patch_error／真判失败
    （counts_as_failed=true：理由带「验收节点没过」；coverage_class=patch_error）。
  ② 镜像缺 conda 环境／模块且不在补丁路径 → environment_error（环境类照旧）。
  ③ 补丁改 A、报错指向无关 B → 环境错（收集类照旧，不许被 patch_error 抢走）。
  ④ 金标／正常收集不受影响：无归因素材 → 照旧收集类；真判局照旧真判。
  ⑤ 判据住数据件：闭集／标签／counts_as_failed／改判落点／覆盖映射全现读本件。
  ⑥ 覆盖闸分子口径：失败分类判定出的 patch_error **进分子**；结构化
    patch_error 照旧**不进**（fail-closed 语义一字不动）。
  ⑦ 机器故障／环境类／收集类的分子资格照旧（不许被本批翻转）。

「patch_error 归因形制」修复席（2026-12-04 工单，预热 1079 实锤）：判卷输出是
**pytest 形** traceback（`path:line: in func`，E 帧含补丁新增行）时，现行
path_forms 只认 CPython 形 `File "…" → 判据 1 永扑空 → in-run 误记 collect。
用户裁定「补丁弄崩收集＝模型锅」，判据形制补全（判据仍住数据件，码只求值）：
  ⑧ pytest 形 traceback（含 1079 实形）→ patch_error；
  ⑨ pytest 形 E 帧带路径形（`path:line: AttributeError` 等）→ 命中补丁路径；
    异常名 **alone 不触发**（无路径命中补丁清单 → 照旧收集类）；
  ⑩ 混合形（pytest 头部＋CPython 帧）→ 照旧命中；
  ⑪ 缺模块形 `ImportError: No module named 'x'` 尾段 ∈ 补丁词干（补全）；
    `ModuleNotFoundError` 形照旧（核）；
  ⑫ fail-closed：补丁未触路径崩 → environment_error；真环境错（conda 缺 env）
    照旧 environment_error（环境类在前的结构优先不许被归属翻掉）；
  ⑬ 数据件纪律：判据零仓名／零题号字面量（marshmallow／1079 不许进册子）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock


from bench import bank as bankmod            # noqa: E402
from bench import judge as judgemod          # noqa: E402
from bench import runner as runnermod        # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
ROOT = PATHS.get("engine_runtime")

#: 卷面里的两个 F2P 节点（假名——零题目知识：分类面只认输出的形制）。
NODES = ["pkg/tests/test_a.py::test_one", "pkg/tests/test_a.py::test_two"]
OFFICIAL_CMD = "pytest -rA pkg/tests/test_a.py"

#: 判卷用的假 conda 布局（给了它就不必再探一次）。
CONDA = {"root": "/opt/conda",
         "activate": "source /opt/conda/bin/activate && conda activate testbed",
         "python": "/opt/conda/envs/testbed/bin/python", "probed": True}

#: 补丁：改 `pkg/foo.py`（①的归因素材——崩点文件在补丁改动清单里）。
PATCH_FOO = (
    "diff --git a/pkg/foo.py b/pkg/foo.py\n"
    "--- a/pkg/foo.py\n"
    "+++ b/pkg/foo.py\n"
    "@@ -1,3 +1,2 @@\n"
    " def f():\n"
    "-def helper():\n"
    "-    return 7\n"
)
#: 补丁：改 `pkg/other.py`（③的归因素材——与崩点无关）。
PATCH_OTHER = (
    "diff --git a/pkg/other.py b/pkg/other.py\n"
    "--- a/pkg/other.py\n"
    "+++ b/pkg/other.py\n"
    "@@ -1,1 +1,1 @@\n"
    "-X = 1\n"
    "+X = 2\n"
)

#: ①收集崩：traceback 的 `File` 现场**落在补丁动过的文件**上。
COLLECT_IN_PATCHED_FILE = (
    'File "/testbed/pkg/foo.py", line 3, in <module>\n'
    "ImportError: cannot import name 'helper' from 'pkg.foo'\n"
    "ERROR collecting pkg/tests/test_a.py\n"
    "1 error in 0.02s\n"
)
#: ②环境类：conda 环境名不存在（崩点与补丁无关）。
ENV_MISSING = (
    "EnvironmentNameNotFound: Could not find conda environment: testbed\n"
)
#: ③收集崩：崩点与缺模块都**不在**补丁改动清单里。
COLLECT_UNRELATED = (
    'File "/testbed/pkg/bar.py", line 1, in <module>\n'
    "ModuleNotFoundError: No module named 'bar_dep'\n"
    "ERROR collecting pkg/tests/test_a.py\n"
    "1 error in 0.02s\n"
)
#: ④真判局（节点真跑、有一个没过）——本批不许动它。
RA_FAIL = ("pkg/tests/test_a.py::test_one PASSED\n"
           "pkg/tests/test_a.py::test_two FAILED\n"
           "FAILED pkg/tests/test_a.py::test_two - AssertionError: assert 0 == 1\n"
           "1 failed, 1 passed in 0.01s\n")

# ── 「patch_error 归因形制」修复席（2026-12-04 工单）考题素材 ──────────────
# 形制三形：CPython 形 `File "p", line N, in f`／pytest 形帧 `p:N: in f`／
# pytest 形 E 帧 `p:N: 异常类型: …`。判据住数据件（[collect.attribution]）。

#: 补丁：改 `marshmallow/schema.py`（⑧⑨⑩的归因素材——崩点文件在补丁改动清单里）。
PATCH_SCHEMA = (
    "diff --git a/marshmallow/schema.py b/marshmallow/schema.py\n"
    "--- a/marshmallow/schema.py\n"
    "+++ b/marshmallow/schema.py\n"
    "@@ -138,3 +138,4 @@\n"
    "     def __init__(self):\n"
    "         self.fields = {}\n"
    "+        if name and self.opts.register:\n"
    "+        self.declared_fields = {}\n"
)

#: ⑧a pytest 形收集崩（**1079 实形**——预热批存档 traceback 的逐行复刻：
#: 帧行 `p:N: in f`，E 帧是补丁新增行 `if name and self.opts.register:`，
#: 尾行 `E   AttributeError: …` 不带路径——崩点路径在紧邻的帧行上）。
PYTEST_COLLECT_IN_PATCHED = (
    "ImportError while loading conftest '/testbed/tests/conftest.py'.\n"
    "tests/conftest.py:5: in <module>\n"
    "    from tests.base import User, UserSchema, Blog\n"
    "tests/base.py:10: in <module>\n"
    "    from marshmallow import Schema, fields, post_load, validate, missing\n"
    "marshmallow/__init__.py:4: in <module>\n"
    "    from marshmallow.schema import Schema, SchemaOpts\n"
    "marshmallow/schema.py:1146: in <module>\n"
    "    class Schema(with_metaclass(SchemaMeta, BaseSchema)):\n"
    "marshmallow/compat.py:47: in __new__\n"
    "    return meta(name, bases, d)\n"
    "marshmallow/schema.py:140: in __init__\n"
    "    if name and self.opts.register:\n"
    "E   AttributeError: 'SchemaOpts' object has no attribute 'register'\n"
    "ERROR collecting pkg/tests/test_a.py\n"
    "1 error in 0.02s\n"
)
#: ⑧b pytest 形 E 帧带路径形（工单考题原样：`tests/base.py:10: in …` ＋
#: `marshmallow/schema.py:140: AttributeError`——路径与异常类型同现一行）。
PYTEST_EFRAME_WITH_PATH = (
    "tests/base.py:10: in <module>\n"
    "marshmallow/schema.py:140: AttributeError: "
    "'SchemaOpts' object has no attribute 'register'\n"
    "ERROR collecting pkg/tests/test_a.py\n"
    "1 error in 0.02s\n"
)
#: ⑩ 混合形：pytest 头部＋CPython 形帧——CPython 判据照旧要命中（回归）。
MIXED_FORM_IN_PATCHED = (
    "ImportError while loading conftest '/testbed/tests/conftest.py'.\n"
    "Traceback (most recent call last):\n"
    '  File "/testbed/marshmallow/schema.py", line 140, in __init__\n'
    "    if name and self.opts.register:\n"
    "AttributeError: 'SchemaOpts' object has no attribute 'register'\n"
    "ERROR collecting pkg/tests/test_a.py\n"
    "1 error in 0.02s\n"
)
#: ⑫a 收集崩：pytest 形，崩点与缺模块都**不在**补丁改动清单里
#: （补丁改 pkg/other.py、崩在无关模块——fail-closed：照旧收集类）。
PYTEST_COLLECT_UNRELATED = (
    "ImportError while loading conftest '/testbed/tests/conftest.py'.\n"
    "tests/conftest.py:8: in <module>\n"
    "    import unrelated_dep\n"
    "unrelated/__init__.py:3: in <module>\n"
    "    from unrelated.extra import plugin\n"
    "E   ModuleNotFoundError: No module named 'unrelated_extra'\n"
    "ERROR collecting pkg/tests/test_a.py\n"
    "1 error in 0.02s\n"
)
#: ⑫b 真环境错：conda 环境名不存在——**即便**输出里另有 pytest 形帧行指向
#: 补丁动过的文件，环境类在前的结构优先也不许被归属翻掉（歧义不猜）。
PYTEST_ENV_WINS = (
    "EnvironmentNameNotFound: Could not find conda environment: testbed\n"
    "tests/base.py:10: in <module>\n"
    "marshmallow/schema.py:140: AttributeError: boom\n"
)
#: ⑨ 异常名 **alone 不触发**：AttributeError 形在（E 帧无路径、帧行全在补丁外）
#: → 照旧收集类（不许只凭异常名归因——仍须路径命中补丁清单）。
EXC_NAME_ALONE = (
    "tests/conftest.py:5: in <module>\n"
    "E   AttributeError: 'Foo' object has no attribute 'bar'\n"
    "ERROR collecting pkg/tests/test_a.py\n"
    "1 error in 0.02s\n"
)
#: ⑪ 缺模块形补全：`ImportError: No module named 'foo'` 的尾段 `foo` 落在
#: 补丁动过的文件词干上（pkg/foo.py → 词干 foo）→ patch_error。
PYTEST_IMPORTERROR_NO_MODULE = (
    "ImportError while importing test module '/testbed/pkg/tests/test_a.py'.\n"
    "E   ImportError: No module named 'foo'\n"
    "ERROR collecting pkg/tests/test_a.py\n"
    "1 error in 0.02s\n"
)
#: ⑪b 缺模块形核（既有）：`ModuleNotFoundError: No module named 'foo'` 尾段
#: 落在补丁词干上 → 照旧 patch_error（回归）。
PYTEST_MODNOTFOUND_IN_PATCH_STEM = (
    "ImportError while importing test module '/testbed/pkg/tests/test_a.py'.\n"
    "E   ModuleNotFoundError: No module named 'foo'\n"
    "ERROR collecting pkg/tests/test_a.py\n"
    "1 error in 0.02s\n"
)


def run_official(output: str, attrib=None,
                 nodes: list[str] | None = None) -> tuple[dict, list]:
    """跑一遍容器·官方命令路判卷（假 docker：注入读数）→ (判卷结果, 调用录)。"""
    calls: list = []

    def fake_docker(argv, **kwargs):
        calls.append(list(argv))
        return {"returncode": 1, "timed_out": False,
                "output": output, "argv": argv}

    original = judgemod._docker
    judgemod._docker = fake_docker
    try:
        out = judgemod._judge_docker_by_official_cmd(
            "c0ffee", OFFICIAL_CMD, list(nodes if nodes is not None else NODES),
            [], timeout=60, conda=CONDA, patch_attrib=attrib)
    finally:
        judgemod._docker = original
    return out, calls


def attrib_of(patch_text: str) -> dict:
    """补丁 → 归因素材（执法面助手现算）。"""
    return judgemod.patch_attribution(patch_text)


def coverage_class_of(out: dict) -> str:
    """判卷结果 → 覆盖类别（跑批面执法点现算——与成绩行同一条路）。"""
    cov = runnermod.coverage_spec()
    return runnermod._judge_coverage_class(out, cov)


class PatchErrorClassificationTest(unittest.TestCase):
    """①③④：判据命中／不命中的正反例。"""

    def test_collect_crash_in_patched_file_is_patch_error(self):
        """① 补丁改 `pkg/foo.py` 且收集 traceback 指向它 → **patch_error**。"""
        out, _calls = run_official(COLLECT_IN_PATCHED_FILE, attrib_of(PATCH_FOO))
        self.assertEqual(out["failure_class"], "patch_error", out["reason"])
        self.assertTrue(out["reason"].startswith("[patch_error] "), out["reason"])
        # counts_as_failed=true（模型锅）：理由带「验收节点没过」——真判失败口径。
        self.assertIn("验收节点没过", out["reason"], out["reason"])
        # 逐节点行也带 patch_error（逐节点可追）。
        self.assertTrue(all(r["failure_class"] == "patch_error"
                            for r in out["nodes"]), out["nodes"])
        # coverage_class=patch_error（覆盖账同桶）。
        self.assertEqual(coverage_class_of(out), "patch_error")

    def test_env_missing_conda_stays_environment_error(self):
        """② 镜像缺 conda 环境且不在补丁路径 → **environment_error**（照旧）。"""
        out, _calls = run_official(ENV_MISSING, attrib_of(PATCH_FOO))
        self.assertEqual(out["failure_class"], "env", out["reason"])
        self.assertNotIn("patch_error", out["reason"])
        self.assertEqual(coverage_class_of(out), "environment_error")

    def test_crash_in_unrelated_file_stays_collect(self):
        """③ 补丁改 A、报错指向无关 B → **环境错**（收集类照旧，不被抢走）。"""
        out, _calls = run_official(COLLECT_UNRELATED, attrib_of(PATCH_OTHER))
        self.assertEqual(out["failure_class"], "collect", out["reason"])
        self.assertEqual(coverage_class_of(out), "environment_error")

    def test_no_attribution_material_stays_collect(self):
        """④a 无归因素材（没有补丁）→ 照旧**收集类**（不许凭空判 patch_error）。"""
        out, _calls = run_official(COLLECT_IN_PATCHED_FILE, attrib=None)
        self.assertEqual(out["failure_class"], "collect", out["reason"])
        self.assertEqual(coverage_class_of(out), "environment_error")

    def test_real_judged_run_unchanged(self):
        """④b 金标／正常局不受影响：节点真跑没过 → 照旧**真判**。"""
        out, _calls = run_official(RA_FAIL, attrib_of(PATCH_FOO))
        self.assertEqual(out["failure_class"], "judged", out["reason"])
        self.assertEqual(coverage_class_of(out), "judged")


class PatchErrorPytestFormTest(unittest.TestCase):
    """⑧–⑬：归因路径形制补全——pytest 形 traceback 不许再漏成收集类。

    病根（预热 1079 实锤，2026-12-04 工单）：判卷输出是 pytest 形
    traceback（`path:line: in func`，E 帧含补丁新增行）→ 现行 path_forms 只认
    CPython 形 `File "…"` → 判据 1（崩点路径∈补丁清单）永扑空 → in-run 误记
    collect／environment_error。用户裁定「补丁弄崩收集＝模型锅」→ 判据形制
    补全；判据仍住数据件（形制正则），代码只求值，零题号／仓名特判。
    """

    def test_pytest_traceback_in_patched_file_is_patch_error(self):
        """⑧a pytest 形收集崩（1079 实形）→ **patch_error**（真判失败）。"""
        out, _calls = run_official(PYTEST_COLLECT_IN_PATCHED,
                                   attrib_of(PATCH_SCHEMA))
        self.assertEqual(out["failure_class"], "patch_error", out["reason"])
        self.assertTrue(out["reason"].startswith("[patch_error] "), out["reason"])
        self.assertIn("验收节点没过", out["reason"], out["reason"])
        self.assertEqual(coverage_class_of(out), "patch_error")

    def test_pytest_e_frame_with_path_is_patch_error(self):
        """⑧b pytest 形 E 帧带路径（`p:N: AttributeError`）→ **patch_error**。"""
        out, _calls = run_official(PYTEST_EFRAME_WITH_PATH,
                                   attrib_of(PATCH_SCHEMA))
        self.assertEqual(out["failure_class"], "patch_error", out["reason"])
        self.assertEqual(coverage_class_of(out), "patch_error")

    def test_mixed_pytest_header_cpython_frames_is_patch_error(self):
        """⑩ 混合形（pytest 头部＋CPython 帧）→ **patch_error**（照旧命中）。"""
        out, _calls = run_official(MIXED_FORM_IN_PATCHED, attrib_of(PATCH_SCHEMA))
        self.assertEqual(out["failure_class"], "patch_error", out["reason"])

    def test_cpython_form_regression(self):
        """⑩b CPython 形照旧命中（形制补全不许翻掉既有判据——回归）。"""
        out, _calls = run_official(COLLECT_IN_PATCHED_FILE, attrib_of(PATCH_FOO))
        self.assertEqual(out["failure_class"], "patch_error", out["reason"])

    def test_pytest_crash_unrelated_stays_environment_error(self):
        """⑫a 补丁改 A、pytest 崩在无关 B → **environment_error**（照旧）。"""
        out, _calls = run_official(PYTEST_COLLECT_UNRELATED,
                                   attrib_of(PATCH_OTHER))
        self.assertEqual(out["failure_class"], "collect", out["reason"])
        self.assertNotIn("patch_error", out["reason"], out["reason"])
        self.assertEqual(coverage_class_of(out), "environment_error")

    def test_real_env_error_beats_patch_paths(self):
        """⑫b 真环境错（conda 缺 env）→ **environment_error**；环境类在前的
        结构优先不许被归属翻掉（即便输出里另有 pytest 形补丁路径形）。"""
        out, _calls = run_official(PYTEST_ENV_WINS, attrib_of(PATCH_SCHEMA))
        self.assertEqual(out["failure_class"], "env", out["reason"])
        self.assertEqual(coverage_class_of(out), "environment_error")

    def test_exception_name_alone_does_not_trigger(self):
        """⑨ 异常名 alone 不触发：AttributeError 形在、崩点路径不在补丁清单
        → 照旧**收集类**（仍须路径命中补丁清单）。"""
        out, _calls = run_official(EXC_NAME_ALONE, attrib_of(PATCH_SCHEMA))
        self.assertEqual(out["failure_class"], "collect", out["reason"])
        self.assertEqual(coverage_class_of(out), "environment_error")

    def test_importerror_no_module_named_tail_stem(self):
        """⑪ 缺模块形补全：`ImportError: No module named 'foo'` 尾段落在补丁
        词干（pkg/foo.py → foo）→ **patch_error**。"""
        out, _calls = run_official(PYTEST_IMPORTERROR_NO_MODULE,
                                   attrib_of(PATCH_FOO))
        self.assertEqual(out["failure_class"], "patch_error", out["reason"])

    def test_modulenotfound_tail_stem_regression(self):
        """⑪b 缺模块形核（既有）：`ModuleNotFoundError: No module named 'foo'`
        尾段落词干 → 照旧 **patch_error**（回归）。"""
        out, _calls = run_official(PYTEST_MODNOTFOUND_IN_PATCH_STEM,
                                   attrib_of(PATCH_FOO))
        self.assertEqual(out["failure_class"], "patch_error", out["reason"])


class PatchErrorDataFileDisciplineTest(unittest.TestCase):
    """⑬：判据住数据件且**零仓名／零题号**——形制只认输出的通用形状。"""

    def test_data_file_has_no_repo_or_task_literals(self):
        """册子里不许出现仓名（marshmallow）或题号（1079）——零题目知识。"""
        doc_text = (ROOT / "bench" / "failure-class.toml").read_text(
            encoding="utf-8").lower()
        self.assertNotIn("marshmallow", doc_text)
        self.assertNotIn("1079", doc_text)

    def test_path_forms_cover_three_shapes(self):
        """路径形制三形在册：CPython 形＋pytest 形帧＋pytest 形 E 帧
        （带异常类型形——AttributeError／TypeError／NameError）。"""
        attrib = tomllib.loads(
            (ROOT / "bench" / "failure-class.toml").read_text(
                encoding="utf-8"))["collect"]["attribution"]
        forms = [str(f) for f in attrib["path_forms"]]
        # CPython 形在册。
        self.assertTrue(any('File "' in f for f in forms), forms)
        # pytest 形帧行与 E 帧带路径形在册（两形都是 `p:N:` 形）。
        self.assertTrue(any(":\\d+:" in f for f in forms), forms)
        self.assertTrue(any(f for f in forms
                            if "AttributeError" in f and "TypeError" in f
                            and "NameError" in f), forms)
        # 缺模块形两名单都在册（ModuleNotFoundError／ImportError 的
        # No module named 形）。
        missing = [str(f) for f in attrib["missing_forms"]]
        self.assertTrue(any("ModuleNotFoundError" in f and "No module named" in f
                            for f in missing), missing)
        self.assertTrue(any("ImportError" in f and "No module named" in f
                            for f in missing), missing)


class PatchErrorPolicyInDataFileTest(unittest.TestCase):
    """⑤：判据住数据件——闭集／标签／资格／落点／映射全现读本件（码里零字面量）。"""

    def _doc(self) -> dict:
        return tomllib.loads(
            (ROOT / "bench" / "failure-class.toml").read_text(encoding="utf-8"))

    def test_patch_error_is_in_the_closed_set_appended_last(self):
        """六类闭集：`patch_error` 在册（末尾追加）；既有五类名字与顺序一字不动。"""
        names = self._doc()["classes"]["names"]
        self.assertEqual(names,
                         ["env", "collect", "judged", "not_found", "machine",
                          "patch_error"])

    def test_patch_error_counts_as_failed(self):
        """模型锅：`counts_as_failed[patch_error]=true`；既有五类资格一字不动。"""
        doc = self._doc()
        counts = doc["classes"]["counts_as_failed"]
        self.assertTrue(counts["patch_error"])
        self.assertFalse(counts["env"])
        self.assertFalse(counts["collect"])
        self.assertFalse(counts["machine"])
        self.assertTrue(counts["judged"])
        # 人话标签也在册（reason 里带它）。
        self.assertIn("patch_error", doc["classes"]["labels"])

    def test_attribution_target_is_patch_error(self):
        """收集归因的改判落点＝`patch_error`（判据三形制照旧住本件）。"""
        attrib = self._doc()["collect"]["attribution"]
        self.assertEqual(attrib["class"], "patch_error")
        self.assertTrue(attrib.get("missing_forms"))
        self.assertTrue(attrib.get("path_forms"))

    def test_coverage_mapping_and_numerator_policy(self):
        """覆盖映射与分子口径住政策件：失败判定的 patch_error 进分子；
        结构化 patch_error（抽不出／打不上）照旧不进。"""
        cov = self._doc()["coverage"]
        self.assertEqual(cov["from_failure_class"].get("patch_error"),
                         "patch_error")
        # 结构化补丁层出错（抽不出／打不上）照旧**不算分子**（既有考题钉着）。
        self.assertFalse(cov["counts_as_judged"]["patch_error"])
        # **失败分类判定出的** patch_error（行带 failure_class=patch_error）进分子。
        self.assertEqual(cov["failure_counts_as_judged"], {"patch_error": True})


class PatchErrorCoverageNumeratorTest(unittest.TestCase):
    """⑥⑦：覆盖闸分子口径——失败判定的 patch_error 进分子；结构化照旧不进。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="bench-perr-"))
        self.root = self.tmp / "bench"
        self.root.mkdir(parents=True, exist_ok=True)
        self._old = os.environ.get(runnermod.ROOT_ENV)
        os.environ[runnermod.ROOT_ENV] = str(self.root)
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        if self._old is None:
            os.environ.pop(runnermod.ROOT_ENV, None)
        else:
            os.environ[runnermod.ROOT_ENV] = self._old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _names(self) -> tuple[str, ...]:
        return runnermod.scorecard_fields(bankmod.load_bank())

    def _score_row(self, **over) -> dict:
        names = self._names()
        row = {k: None for k in names}
        row.update({"question": "probe/mini", "round": 1, "tokens": 0,
                    "tokens_in": 0, "tokens_out": 0, "verdict": "fail",
                    "source": "self:probe", "wall_seconds": 0.0,
                    "session_id": "s1", "diff": "", "reason": "r",
                    "abort_kind": None, "ts": "2026-12-04T10:00:00+0800"})
        row.update(over)
        return {k: row.get(k) for k in names}

    def _write_score(self, row: dict) -> str:
        path = runnermod.scorecard_path(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        return runnermod.score_ref_of(row)

    def _write_coverage(self, score_ref: str, coverage_class: str,
                        failure_class: str = "") -> None:
        path = runnermod.coverage_ledger_path(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"score_ref": score_ref, "question": "probe/mini",
                   "session_id": "s1", "verdict": "fail",
                   "coverage_class": coverage_class,
                   "failure_class": failure_class,
                   "ts": "2026-12-04T10:00:00+0800"}
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def test_failure_derived_patch_error_counts_in_numerator(self):
        """⑥a 失败分类判定出的 patch_error（行带 failure_class）→ **进分子**。"""
        ref_a = self._write_score(self._score_row(session_id="a"))
        self._write_coverage(ref_a, "judged", failure_class="judged")
        ref_b = self._write_score(self._score_row(session_id="b"))
        self._write_coverage(ref_b, "patch_error", failure_class="patch_error")
        cov = runnermod.judge_coverage(self.root)
        self.assertEqual(cov["total"], 2, cov)
        self.assertEqual(cov["judged"], 2, cov)
        self.assertEqual(cov["ratio"], 1.0, cov)
        self.assertTrue(cov["valid"], cov)
        self.assertEqual(cov["by_class"].get("patch_error"), 1, cov)

    def test_structural_patch_error_still_out_of_numerator(self):
        """⑥b 结构化 patch_error（抽不出／打不上——行不带 failure_class）→
        照旧**不进分子**（既有口径一字不动；fail-closed 照旧红）。"""
        ref_a = self._write_score(self._score_row(session_id="a"))
        self._write_coverage(ref_a, "judged", failure_class="judged")
        ref_b = self._write_score(self._score_row(session_id="b"))
        self._write_coverage(ref_b, "patch_error", failure_class="")
        cov = runnermod.judge_coverage(self.root)
        self.assertEqual(cov["total"], 2, cov)
        self.assertEqual(cov["judged"], 1, cov)
        self.assertEqual(cov["ratio"], 0.5, cov)
        self.assertFalse(cov["valid"], cov)

    def test_machine_env_collect_numerator_unchanged(self):
        """⑦ 机器故障／环境类／收集类照旧**不进分子**（本批不许翻转）。"""
        for failure_class, coverage_class in (
                ("machine", "machine_error"), ("env", "environment_error"),
                ("collect", "environment_error")):
            with self.subTest(failure_class=failure_class):
                ref = self._write_score(self._score_row(session_id="x"))
                self._write_coverage(ref, coverage_class,
                                     failure_class=failure_class)
                cov = runnermod.judge_coverage(self.root)
                self.assertEqual(cov["judged"], 0, cov)
                self.assertFalse(cov["valid"], cov)
                # 清账（下一轮 subTest 重来）。
                runnermod.scorecard_path(self.root).write_text("", encoding="utf-8")
                runnermod.coverage_ledger_path(self.root).write_text("",
                                                                     encoding="utf-8")


if __name__ == "__main__":
    unittest.main()

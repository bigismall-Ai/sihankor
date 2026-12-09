"""批⑲丙：官方**环境前置**入卷（判卷与工人跑测都带上前置）。

**病根**（2026-11-20 真机烟考 20e 复演实锤）：官方 `eval_script` **不只有测试
命令**，还有一段**环境前置**。django-10973 官方前置形如：

    sed -i '/en_US.UTF-8/s/^# //g' /etc/locale.gen && locale-gen
    export LANG=en_US.UTF-8
    export LANGUAGE=en_US:en
    export LC_ALL=en_US.UTF-8

我们的判卷（批⑰ 起）**只跑测试命令、没复现前置** → 容器里 locale 是 ascii →
`UnicodeEncodeError: 'ascii' codec can't encode '\\xf4'`——**非 ASCII 场景的 F2P
先天起不来**（与补丁对错无关）。全量 500 道里 111 道（全部 django）的官方前置带
locale 行、113 道带 export 行——全量都得补这层。

**这一批把前置从数据里抽出来、落进卷面、让判卷与跑测都按它走**：

| 面 | 文件 | 做什么 |
|---|---|---|
| 抽取 | `bench/swebench/convert.py` | `eval_script` 的「脚本开头 → 首条 `git status/show/diff` 行之前」按**词形白名单**留行 → 卷面 `[material].judge_env_prelude` |
| 判卷 | `bench/judge.py` | 卷面带前置 → 容器内 `bash -lc "<前置> && <官方命令>"`（前置自带激活序与 cd，**不再另拼**激活段）；没带 → **逐字节不变** |
| 跑测 | `bench/runner.py` | 工人 run_tests 的缺省命令＝**同款** `<前置> && <命令>`（`-k` 消毒逻辑照批⑲乙不动）；没带 → **逐字节不变** |

**考题三组**（照工单）：
  ① 抽取：django 形（locale 前置）→ 抽出 export＋locale-gen＋激活序合形串；
     astropy 形（无 locale）→ 只剩激活序；前置里混 harness 行（`git status`／
     `pip install`）→ **不进前置串**；抽不到 → **不带键**（fail-safe）。
  ② 判卷：带前置 → argv 断言 `bash -lc "<前置> && <命令>"`；无前置 → **逐字节不变**。
  ③ 跑测：同款（带前置／无前置两断言）。

跑法：cd <repo> && python3 -m unittest discover -s tests -p "test_swebench_env_prelude.py" -v
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock


from bench import judge as judgemod                     # noqa: E402
from bench import runner as runnermod                   # noqa: E402
from bench.swebench import convert as conv              # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
ROOT = PATHS.get("engine_runtime")

# ══════════════════════════════════════════════════════════════════════
# 夹具：官方 eval_script（django 形带 locale 前置／astropy 形无 locale）
# ＋ 卷面 ＋ 假 docker
# ══════════════════════════════════════════════════════════════════════

#: django 形官方 eval_script（**带 locale 前置**——批⑲丙的病根真容）。
DJANGO_EVAL_SCRIPT = """\
#!/bin/bash
set -uxo pipefail
source /opt/miniconda3/bin/activate
conda activate testbed
cd /testbed
git config --global --add safe.directory /testbed
export PYTHONWARNINGS='ignore::UserWarning'
sed -i '/en_US.UTF-8/s/^# //g' /etc/locale.gen
locale-gen
export LANG=en_US.UTF-8
export LANGUAGE=en_US:en
export LC_ALL=en_US.UTF-8
git checkout 8b854225b4bf1a6bf1c1e0aa0eeb0bd0a4d0d3c -- tests/dbshell/
pip install -e .
git status --porcelain
: '>>>>> Start Test Output'
./tests/runtests.py --verbosity 2 --settings=test_sqlite --parallel 1 dbshell.test_postgresql
: '>>>>> End Test Output'
"""

#: astropy 形官方 eval_script（**无 locale 前置**——只剩激活序）。
ASTROPY_EVAL_SCRIPT = """\
#!/bin/bash
source /opt/miniconda3/bin/activate
conda activate testbed
cd /testbed
: '>>>>> Start Test Output'
pytest -rA astropy/cosmology/tests/test_thing.py
: '>>>>> End Test Output'
"""

#: 前置段里混着 harness 步（`pip install`／`git status`／`git diff`）。
HARNESS_MIXED_EVAL_SCRIPT = """\
#!/bin/bash
source /opt/miniconda3/bin/activate
conda activate testbed
cd /testbed
pip install -e .
git status --porcelain
git diff HEAD -- pkg/
export LANG=en_US.UTF-8
: '>>>>> Start Test Output'
pytest -rA pkg/tests/test_a.py
: '>>>>> End Test Output'
"""

#: 一行合形行都没有的 eval_script（抽不到前置 → 卷面**不带键**）。
NO_PRELUDE_EVAL_SCRIPT = """\
#!/bin/bash
pip install -e .
git checkout abc123 -- pkg/
: '>>>>> Start Test Output'
pytest -rA pkg/tests/test_a.py
: '>>>>> End Test Output'
"""

#: swe-rebench 形 eval_script（数据集安装配置的**仓名环境名**——与镜像实况
#: `testbed` 不一致；2026-12-04 卷面对齐批的病根实锤）。
SWEREBENCH_EVAL_SCRIPT = """\
#!/bin/bash
source /opt/miniconda3/bin/activate
conda activate marshmallow
cd /testbed
git config --global --add safe.directory /testbed
: '>>>>> Start Test Output'
pytest -rA tests/test_registry.py
: '>>>>> End Test Output'
"""

#: django 形前置（抽取结果的真容；判卷／跑测两边的断言都用它）。
DJANGO_PRELUDE = (
    "source /opt/miniconda3/bin/activate && conda activate testbed "
    "&& cd /testbed "
    "&& git config --global --add safe.directory /testbed "
    "&& export PYTHONWARNINGS='ignore::UserWarning' "
    "&& sed -i '/en_US.UTF-8/s/^# //g' /etc/locale.gen && locale-gen "
    "&& export LANG=en_US.UTF-8 && export LANGUAGE=en_US:en "
    "&& export LC_ALL=en_US.UTF-8"
)

#: astropy 形前置（只剩激活序——**无 locale 行**）。
ASTROPY_PRELUDE = ("source /opt/miniconda3/bin/activate "
                    "&& conda activate testbed && cd /testbed")

#: 官方跑测命令（django 形）。
DJANGO_OFFICIAL_CMD = ("./tests/runtests.py --verbosity 2 --settings=test_sqlite "
                        "--parallel 1 dbshell.test_postgresql")

#: pytest 摘要输出（官方命令跑出来的）。
PYTEST_RA_OUTPUT = """\
PASSED pkg/tests/test_a.py::test_one
PASSED pkg/tests/test_a.py::test_two
PASSED pkg/tests/test_a.py::test_regress
"""

GOLD_PATCH = (
    "diff --git a/pkg/mod.py b/pkg/mod.py\n"
    "--- a/pkg/mod.py\n"
    "+++ b/pkg/mod.py\n"
    "@@ -1,2 +1,2 @@\n"
    "-def f():\n"
    "-    return 0\n"
    "+def f():\n"
    "+    return 1\n"
)

TEST_PATCH = (
    "diff --git a/pkg/tests/test_a.py b/pkg/tests/test_a.py\n"
    "--- a/pkg/tests/test_a.py\n"
    "+++ b/pkg/tests/test_a.py\n"
    "@@ -0,0 +1,3 @@\n"
    "+def test_one():\n"
    "+    assert True\n"
)


def _row(instance_id: str, repo: str, *, eval_script: str,
         f2p: list[str], p2p: list[str]) -> dict:
    """一行假 parquet（含 `eval_script` 列）。"""
    return {
        "repo": repo,
        "instance_id": instance_id,
        "base_commit": "basecommit0123456789abcdef",
        "patch": GOLD_PATCH,
        "test_patch": TEST_PATCH,
        "problem_statement": f"issue body for {instance_id}",
        "hints_text": "",
        "created_at": "2022-03-04 12:00:00",
        "version": "1.2.3",
        "FAIL_TO_PASS": json.dumps(f2p),
        "PASS_TO_PASS": json.dumps(p2p),
        "environment_setup_commit": "envcommit0123456789abcdef",
        "difficulty": "<15 min fix",
        "eval_script": eval_script,
    }


def _question(**over) -> dict:
    """一道 remote-docker ＋ nodes_pass 的卷（形制照 swebench-verified 卷）。"""
    q = {
        "id": "swebench-verified/demo__demo-1",
        "judge": {"gate": "nodes_pass",
                  "fail_to_pass": ["pkg/tests/test_a.py::test_one",
                                   "pkg/tests/test_a.py::test_two"],
                  "pass_to_pass": ["pkg/tests/test_a.py::test_regress"]},
        "env": {"form": "remote-docker", "host": "siinfer",
                "image": "swebench/sweb.eval.x86_64.demo:latest"},
        "material": {"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH,
                     "judge_test_cmd": "pytest -rA pkg/tests/test_a.py"},
    }
    q.update(over)
    return q


class StubDocker:
    """假 docker CLI（monkeypatch `bench.judge.subprocess.run`）：录出入参＋按剧本回读数。

    剧本：`run`／`rm`／`cp` → 照常成功；`exec` 里带 `git apply` → 补丁打上；
    `exec` 里带**官方跑测命令** → 回读 `output`（官方输出）；其余 exec → 「1 passed」。
    """

    def __init__(self, *, output: str = "1 passed\n", exec_returncode: int = 0,
                 official_marker: str = "pytest -rA pkg/tests/test_a.py"):
        self.calls: list[list[str]] = []
        self.output = output
        self.exec_returncode = exec_returncode
        self.official_marker = official_marker

    @property
    def docker_calls(self) -> list[list[str]]:
        return [c for c in self.calls if c and c[0] == "docker"]

    def __call__(self, argv, **kwargs):
        argv = list(argv)
        self.calls.append(argv)
        if not argv or argv[0] != "docker":
            return subprocess.CompletedProcess(argv, 0, "1 passed\n", "")
        verb = argv[1] if len(argv) > 1 else ""
        if verb == "run":
            return subprocess.CompletedProcess(argv, 0, "c0ffee\n", "")
        if verb in ("rm", "cp", "create", "start"):
            return subprocess.CompletedProcess(argv, 0, "", "")
        if verb == "exec":
            command = argv[-1] if argv else ""
            if "git apply" in command:
                return subprocess.CompletedProcess(argv, 0, "", "")
            if self.official_marker and self.official_marker in command:
                return subprocess.CompletedProcess(argv, self.exec_returncode,
                                                  self.output, "")
            return subprocess.CompletedProcess(argv, 0, "1 passed\n", "")
        return subprocess.CompletedProcess(argv, 0, "", "")


# ══════════════════════════════════════════════════════════════════════
# ① 抽取（convert）：django 形／astropy 形／混 harness 行／抽不到
# ══════════════════════════════════════════════════════════════════════

class ConvertEnvPreludeTest(unittest.TestCase):
    """① eval_script → 卷面 `judge_env_prelude`。"""

    def _record(self, script: str) -> dict:
        row = _row("demo__demo-1", "demo/demo", eval_script=script,
                   f2p=["pkg/tests/test_a.py::test_one"], p2p=[])
        return conv.build_record(row)

    # ── ①-a django 形（带 locale 前置）────────────────────────────

    def test_django_form_extracts_locale_prelude(self):
        """django 形：抽出 export＋locale-gen＋激活序的**合形串**（一字不差）。"""
        rec = self._record(DJANGO_EVAL_SCRIPT)
        self.assertEqual(rec["material"]["judge_env_prelude"], DJANGO_PRELUDE)

    def test_prelude_contains_locale_and_exports(self):
        """django 形：locale 生成行与三个 export 都在前置串里。"""
        prelude = self._record(DJANGO_EVAL_SCRIPT)["material"]["judge_env_prelude"]
        self.assertIn("sed -i '/en_US.UTF-8/s/^# //g' /etc/locale.gen", prelude)
        self.assertIn("locale-gen", prelude)
        self.assertIn("export LANG=en_US.UTF-8", prelude)
        self.assertIn("export LANGUAGE=en_US:en", prelude)
        self.assertIn("export LC_ALL=en_US.UTF-8", prelude)

    def test_prelude_keeps_activation_order(self):
        """激活序在前（source → conda activate → cd）——顺序照官方原文。"""
        prelude = self._record(DJANGO_EVAL_SCRIPT)["material"]["judge_env_prelude"]
        self.assertTrue(
            prelude.startswith("source /opt/miniconda3/bin/activate "
                               "&& conda activate testbed && cd /testbed"),
            prelude)
        self.assertLess(prelude.index("conda activate testbed"),
                        prelude.index("cd /testbed"))

    def test_prelude_is_one_string_joined_by_and(self):
        """抽出的行以 ` && ` 串成**一条**前置串（不是多行）。"""
        prelude = self._record(DJANGO_EVAL_SCRIPT)["material"]["judge_env_prelude"]
        self.assertNotIn("\n", prelude)
        self.assertIn(" && ", prelude)

    # ── ①-b astropy 形（无 locale 前置）──────────────────────────

    def test_astropy_form_without_locale_has_only_activation(self):
        """astropy 形（无 locale 前置）：只剩激活序，**无 locale 行**。"""
        rec = self._record(ASTROPY_EVAL_SCRIPT)
        self.assertEqual(rec["material"]["judge_env_prelude"], ASTROPY_PRELUDE)
        self.assertNotIn("locale", rec["material"]["judge_env_prelude"])

    def test_astropy_form_prelude_has_no_export_of_locale(self):
        """astropy 形：前置里**不许**凭空长出 locale 的 export（不猜）。"""
        prelude = self._record(ASTROPY_EVAL_SCRIPT)["material"]["judge_env_prelude"]
        self.assertNotIn("export LANG", prelude)
        self.assertNotIn("export LC_ALL", prelude)

    # ── ①-c 前置里混 harness 行 → 不进前置串 ─────────────────────

    def test_harness_lines_are_not_in_prelude(self):
        """harness 步（`pip install`／`git status`／`git diff`）**不进**前置串。"""
        rec = self._record(HARNESS_MIXED_EVAL_SCRIPT)
        prelude = rec["material"]["judge_env_prelude"]
        self.assertNotIn("pip install", prelude)
        self.assertNotIn("git status", prelude)
        self.assertNotIn("git diff", prelude)
        self.assertNotIn("git checkout", prelude)

    def test_lines_after_git_cut_are_not_in_prelude(self):
        """`git status`／`git diff` **之后**的行不再算前置（官方口径的段界）。"""
        prelude = self._record(HARNESS_MIXED_EVAL_SCRIPT)["material"]["judge_env_prelude"]
        self.assertNotIn("export LANG", prelude,
                         "git status 之后的 export 不属于前置段")

    # ── ①-d 环境名归一（镜像实况 testbed——2026-12-04 卷面对齐批）──

    def test_swerebench_form_env_name_normalized_to_testbed(self):
        """swe-rebench 形：`conda activate marshmallow` 归一成
        `conda activate testbed`（镜像实况名——照抄即 EnvironmentNameNotFound）。"""
        prelude = self._record(SWEREBENCH_EVAL_SCRIPT)["material"]["judge_env_prelude"]
        self.assertIn("conda activate testbed", prelude)
        self.assertNotIn("marshmallow", prelude)

    def test_swerebench_form_keeps_rest_of_prelude(self):
        """swe-rebench 形：归一只改环境名——激活序与其余行原样保留。"""
        prelude = self._record(SWEREBENCH_EVAL_SCRIPT)["material"]["judge_env_prelude"]
        self.assertEqual(
            prelude,
            "source /opt/miniconda3/bin/activate && conda activate testbed "
            "&& cd /testbed "
            "&& git config --global --add safe.directory /testbed")

    def test_testbed_activation_is_untouched(self):
        """已是 `testbed` 的行原样保留（归一对既有 swebench-verified 语料零影响）。"""
        prelude = self._record(ASTROPY_EVAL_SCRIPT)["material"]["judge_env_prelude"]
        self.assertIn("conda activate testbed", prelude)
        self.assertEqual(prelude.count("conda activate"), 1)

    def test_whitelist_is_wordform_only(self):
        """白名单**只看词形**：任意 `export X=…` 都留、任意 `pip install` 都不留。"""
        script = ("#!/bin/bash\n"
                  "export WHATEVER=1\n"
                  "pip install anything\n"
                  "cd /somewhere\n"
                  "git status\n")
        prelude = conv.extract_env_prelude(script)
        self.assertIn("export WHATEVER=1", prelude)
        self.assertIn("cd /somewhere", prelude)
        self.assertNotIn("pip install", prelude)

    # ── ①-d 抽不到 → 卷面**不带键**（fail-safe）──────────────────

    def test_empty_prelude_leaves_key_absent(self):
        """一行合形行都没有 → 卷面**不带** `judge_env_prelude` 键（如实，不猜）。"""
        rec = self._record(NO_PRELUDE_EVAL_SCRIPT)
        self.assertNotIn("judge_env_prelude", rec["material"])

    def test_empty_eval_script_leaves_key_absent(self):
        """`eval_script` 缺席 → 空串 → 卷面**不带**这个键。"""
        self.assertEqual(conv.extract_env_prelude(""), "")
        row = _row("demo__demo-1", "demo/demo", eval_script="",
                   f2p=["pkg/tests/test_a.py::test_one"], p2p=[])
        self.assertNotIn("judge_env_prelude", conv.build_record(row)["material"])

    # ── ①-e 落卷端到端（TOML ＋ 装载器 ＋ 判卷读得到）────────────

    def test_prelude_lands_in_book_and_loader_reads_it(self):
        """落卷：`[material].judge_env_prelude` 真在 TOML 里（且能被装载器读回）。"""
        rows = [_row("django__django-10973", "django/django",
                     eval_script=DJANGO_EVAL_SCRIPT,
                     f2p=["dbshell.test_postgresql.TestPostgresql.test_postgresql"],
                     p2p=[])]
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "questions"
            conv.convert(rows, out_dir)
            books = sorted(out_dir.glob("*.toml"))
            self.assertEqual(len(books), 1)
            doc = tomllib.loads(books[0].read_text(encoding="utf-8"))
        self.assertIn("judge_env_prelude", doc["material"])
        self.assertEqual(doc["material"]["judge_env_prelude"], DJANGO_PRELUDE)

    def test_loaded_book_prelude_is_readable_by_judge(self):
        """**端到端**：数据 → 卷 → 装载器 → 判卷读得到前置。"""
        from bench import bank as bankmod
        schema = {
            "categories": ["bugfix_nodes"],
            "env_forms": ["local-venv", "remote-docker"],
            "gates": ["nodes_pass", "command"],
            "source_fields": ["origin", "license", "fingerprint"],
            "gate_params": {"nodes_pass": ["fail_to_pass"], "command": ["accept_cmds"]},
            "env_params": {"local-venv": ["repo_url", "base_commit", "install_cmd"],
                           "remote-docker": ["host", "image"]},
        }
        rows = [_row("django__django-10973", "django/django",
                     eval_script=DJANGO_EVAL_SCRIPT,
                     f2p=["dbshell.test_postgresql.TestPostgresql.test_postgresql"],
                     p2p=[])]
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "questions"
            conv.convert(rows, out_dir)
            book = bankmod._load_question(out_dir / "django__django-10973.toml",
                                          "swebench-verified/django__django-10973",
                                          schema)
        self.assertEqual(book.material["judge_env_prelude"], DJANGO_PRELUDE)
        self.assertEqual(judgemod.env_prelude(book), DJANGO_PRELUDE)

    def test_prelude_is_not_leaked_into_engine_material(self):
        """前置在材料段（**不进引擎材料**——金标隔离纪律不变）。"""
        q = _question(material={"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH,
                                 "judge_test_cmd": "pytest -rA pkg/tests/test_a.py",
                                 "judge_env_prelude": DJANGO_PRELUDE})
        blob = json.dumps(runnermod.engine_material(q), ensure_ascii=False)
        self.assertNotIn("judge_env_prelude", blob)
        self.assertNotIn("locale-gen", blob)


# ══════════════════════════════════════════════════════════════════════
# ② 判卷（judge）：带前置 → bash -lc "<前置> && <命令>"；无前置 → 逐字节不变
# ══════════════════════════════════════════════════════════════════════

class JudgeEnvPreludeTest(unittest.TestCase):
    """② 判卷带前置。"""

    def _stub(self, **kw) -> StubDocker:
        stub = StubDocker(**kw)
        patcher = mock.patch.object(judgemod.subprocess, "run", stub)
        patcher.start()
        self.addCleanup(patcher.stop)
        return stub

    def _question_with_prelude(self, **over) -> dict:
        material = {"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH,
                    "judge_test_cmd": "pytest -rA pkg/tests/test_a.py",
                    "judge_env_prelude": DJANGO_PRELUDE}
        q = _question(material=material)
        q.update(over)
        return q

    def test_exec_argv_is_prelude_and_command(self):
        """带前置 → 容器内命令＝`bash -lc "<前置> && <命令>"`。"""
        stub = self._stub(output=PYTEST_RA_OUTPUT)
        judgemod.judge(self._question_with_prelude(), None, patch_text=GOLD_PATCH)
        execs = [c for c in stub.docker_calls if c[1] == "exec"]
        official = [c for c in execs
                    if "pytest -rA pkg/tests/test_a.py" in " ".join(c)]
        self.assertEqual(len(official), 1, "官方命令只该跑一次（整模块跑一次）")
        self.assertEqual(official[0][3], "bash")
        self.assertEqual(official[0][4], "-lc")
        self.assertEqual(official[0][-1],
                         f"{DJANGO_PRELUDE} && pytest -rA pkg/tests/test_a.py")

    def test_prelude_replaces_activation_segment(self):
        """前置自带激活序与 cd → **不再另拼**激活段（不重复激活、不重复 cd）。"""
        stub = self._stub(output=PYTEST_RA_OUTPUT)
        judgemod.judge(self._question_with_prelude(), None, patch_text=GOLD_PATCH)
        execs = [c for c in stub.docker_calls if c[1] == "exec"]
        official = [c for c in execs
                    if "pytest -rA pkg/tests/test_a.py" in " ".join(c)]
        command = official[0][-1]
        self.assertEqual(command.count("conda activate testbed"), 1, command)
        self.assertEqual(command.count("cd /testbed"), 1, command)
        self.assertTrue(command.startswith(DJANGO_PRELUDE), command)

    def test_no_prelude_keeps_current_path_byte_identical(self):
        """无前置 → 照现路（激活序 → cd → 命令原文，**逐字节不变**）。"""
        stub = self._stub(output=PYTEST_RA_OUTPUT)
        judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        execs = [c for c in stub.docker_calls if c[1] == "exec"]
        official = [c for c in execs
                    if "pytest -rA pkg/tests/test_a.py" in " ".join(c)]
        self.assertEqual(len(official), 1)
        self.assertEqual(
            official[0][-1],
            "source /opt/miniconda3/bin/activate && conda activate testbed "
            "&& cd /testbed && pytest -rA pkg/tests/test_a.py")

    def test_prelude_is_recorded_in_result(self):
        """判卷结果里带 `env_prelude`（记账——跑完能看出前置有没有复现）。"""
        self._stub(output=PYTEST_RA_OUTPUT)
        out = judgemod.judge(self._question_with_prelude(), None,
                             patch_text=GOLD_PATCH)
        self.assertEqual(out.get("env_prelude"), DJANGO_PRELUDE)
        self.assertEqual(out.get("judge_mode"), "official-cmd")
        self.assertTrue(out["official_cmd_full"].startswith(DJANGO_PRELUDE))

    def test_prelude_does_not_break_verdict(self):
        """带前置 → 逐节点判定照旧（verdict／节点态不受影响）。"""
        self._stub(output=PYTEST_RA_OUTPUT)
        out = judgemod.judge(self._question_with_prelude(), None,
                             patch_text=GOLD_PATCH)
        self.assertEqual(out["verdict"], "pass")
        self.assertEqual(out["passed"], 2)

    def test_per_node_path_also_carries_prelude(self):
        """逐节点路（卷面没官方命令）也带前置——locale 病根不分路径。"""
        stub = self._stub(output="1 passed\n")
        q = self._question_with_prelude()
        q["material"].pop("judge_test_cmd")
        judgemod.judge(q, None, patch_text=GOLD_PATCH)
        node_execs = [c for c in stub.docker_calls
                      if c[1] == "exec" and "no:cacheprovider" in " ".join(c)]
        self.assertTrue(node_execs)
        for call in node_execs:
            self.assertTrue(call[-1].startswith(DJANGO_PRELUDE + " && "), call[-1])


# ══════════════════════════════════════════════════════════════════════
# ③ 工人跑测（runner）：缺省命令带前置／无前置逐字节不变
# ══════════════════════════════════════════════════════════════════════

class RunnerEnvPreludeTest(unittest.TestCase):
    """③ run_tests 的缺省命令带前置。"""

    def _question_with_prelude(self, **over) -> dict:
        material = {"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH,
                    "judge_test_cmd": "pytest -rA pkg/tests/test_a.py",
                    "judge_env_prelude": DJANGO_PRELUDE}
        q = _question(material=material)
        q.update(over)
        return q

    def test_default_command_is_prelude_and_command(self):
        """带前置 → 缺省跑测＝`<前置> && <命令>`（容器内即 `bash -lc "…"`）。"""
        cmd = runnermod.container_test_command(self._question_with_prelude())
        self.assertEqual(
            cmd,
            f"{DJANGO_PRELUDE} && pytest -rA pkg/tests/test_a.py")

    def test_no_prelude_default_is_byte_identical(self):
        """无前置 → 缺省式**逐字节不变**（回归）。"""
        cmd = runnermod.container_test_command(_question())
        self.assertEqual(
            cmd,
            "source /opt/miniconda3/bin/activate && conda activate testbed "
            "&& cd /testbed && pytest -rA pkg/tests/test_a.py")

    def test_prelude_does_not_change_selector_sanitizing(self):
        """带前置 → `-k` 消毒逻辑照批⑲乙不动（选择器仍是**用例名**）。"""
        cmd = runnermod.container_test_command(
            self._question_with_prelude(),
            "astropy/io/fits/tests/test_connect.py::test_is_fits_gh_14305")
        self.assertTrue(cmd.endswith("-k test_is_fits_gh_14305"), cmd)
        self.assertNotIn("::", cmd.split("-k ")[-1])
        self.assertTrue(cmd.startswith(DJANGO_PRELUDE + " && "), cmd)

    def test_fallback_default_also_carries_prelude(self):
        """卷面只有前置、没有官方命令 → 缺省式（逐节点 pytest）也带前置。"""
        q = self._question_with_prelude()
        q["material"].pop("judge_test_cmd")
        cmd = runnermod.container_test_command(q, "test_one")
        self.assertTrue(cmd.startswith(DJANGO_PRELUDE + " && "), cmd)
        self.assertIn('"$P" -m pytest test_one -x -q', cmd)

    def test_material_prelude_is_found_in_runner(self):
        """前置在材料段（转换器落卷处）→ 工人跑测读得到。"""
        q = _question(material={"judge_env_prelude": ASTROPY_PRELUDE})
        cmd = runnermod.container_test_command(q)
        self.assertTrue(cmd.startswith(ASTROPY_PRELUDE + " && "), cmd)


if __name__ == "__main__":
    unittest.main()

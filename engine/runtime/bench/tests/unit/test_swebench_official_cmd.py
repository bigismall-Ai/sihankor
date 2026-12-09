"""批⑰：官方跑测命令入卷（数据驱动判卷 ＋ 工人跑测）。

**病根**（2026-11-20 真 SWE-bench 烟考逐局验实）：官方每个实例的 `eval_script`
自带**精确的官方跑测命令**（各家不同：django＝`./tests/runtests.py …`、sympy＝
`bin/test -C --verbose …`、其余多家＝`pytest -rA <文件>`）。我们判卷（批⑨）与工人
跑测（批⑮）一律裸 pytest → django 类仓库 `ImproperlyConfigured` **先天起不来**
（三题结构性不可解）、sympy **跑错道**（内判 error、官方 resolved）。

**这一批把官方命令从数据里抽出来、落进卷面、让判卷与跑测都按它走**：

| 面 | 文件 | 做什么 |
|---|---|---|
| 抽取 | `bench/swebench/convert.py` | `eval_script` 的 `>>>>> Start/End Test Output` 之间那段 → 卷面 `[material].judge_test_cmd` |
| 判卷 | `bench/judge.py` | 卷面带命令 → 容器内 `bash -lc "source … && conda activate testbed && cd /testbed && <命令>"`，**整模块跑一次** → 从输出**逐节点判**（pytest -rA 形／unittest verbose 形各一个解析器） |
| 跑测 | `bench/runner.py` | 工人 run_tests 的缺省跑测＝**同款官方命令**（同款激活序）；pytest 形 ＋ 工人选择器 → 追加 `-k`（非 pytest 形忽略选择器） |

**考题九组**（照工单）：

  ① 抽取：django 形 runtests／sympy 形 bin/test／astropy 形 pytest 三样各一，
     ＋ 命令**逐字**、＋ 抽不到**不带键**（如实）。
  ② 判卷 argv：激活序 → `cd /testbed` → 命令原文（**一字不改**）。
  ③ 输出解析（pytest -rA 形）：逐节点判定。
  ④ 输出解析（unittest verbose 形）：逐节点判定。
  ⑤ 节点 **not_found** 如实 fail（不猜）。
  ⑥ 无卷面命令 → 照现路逐节点 pytest（**逐字节不变**，回归）。
  ⑦ 工人 run_tests：卷面命令缺省式（含 conda 激活序）；pytest 形 ＋ 选择器 → `-k`；
     非 pytest 形忽略选择器。
  ⑧ local-venv 形**逐字节不变**（回归）。
  ⑨ P2P：有败即 fail 且点名；官方命令没覆盖到的回归节点记 `not_found`（**不算败**——
     没跑到 ≠ 跑坏了）。

**批⑲ 追加考题组（`ConvertExtractGuardTest`，15 道）**——官方跑测命令抽取的
**污染根治**（2026-11-20 真基准烟考 20c 逐步验实：官方标记词**前面带壳**
（`echo '>>>>> Start Test Output'`／`: '>>>>> Start Test Output'`——后者是数据集
真容）；批⑰ 按**标记文本位置**切片 → 收引号被切进命令 → 废命令
`' && pytest … && : '` → 工人 run_tests 每次 rc=127 全程盲飞、判卷器逐节点全
`not_found`，**全 500 卷 500/500 污染**，20c 烟考整轮作废停考）：

  ⓪ 冒号形标记（数据集真容）→ 抽出**干净**命令（零引号残渣）＋ 落卷端到端；
  ⓪ echo 形标记（另一带壳形态）→ 干净命令；裸标记（批⑰ 既有夹具）**逐字节不变**；
  ⓪ 环境变量前缀命令（`PYTHONWARNINGS='…' bin/test …`）→ **原样**抽出（不许误杀）；
  ⓪ 污染形（收引号＋`&& :` 残渣区间）→ **空串** ＋ 卷面**不带键**（回退逐节点路）；
  ⓪ 残渣独占行 → 残渣行丢掉、干净命令留下；首词不像命令 → 空串；
  ⓪ pytest 摘要区间 → 空串（既有防呆一回归）；标记不全／区间空 → 空串（原语义）。

跑法：cd <repo> && python3 -m unittest discover -s tests -p "test_swebench_official_cmd.py" -v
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
# 夹具：官方 eval_script（三家三种形）＋ 卷面 ＋ 假 docker
# ══════════════════════════════════════════════════════════════════════

#: django 形官方 eval_script（官方命令＝runtests.py，**不走 pytest**）。
DJANGO_EVAL_SCRIPT = """\
#!/bin/bash
source /opt/miniconda3/bin/activate
conda activate testbed
cd /testbed
git checkout 8b854225b4bf1a6bf1c1e0aa0eeb0bd0a4d0d3c -- tests/dbshell/
>>>>> Start Test Output
./tests/runtests.py --verbosity 2 --settings=test_sqlite --parallel 1 dbshell.test_postgresql
>>>>> End Test Output
"""

#: sympy 形官方 eval_script（官方命令＝bin/test，**不走 pytest**）。
SYMPY_EVAL_SCRIPT = """\
#!/bin/bash
source /opt/miniconda3/bin/activate
conda activate testbed
cd /testbed
>>>>> Start Test Output
bin/test -C --verbose sympy/geometry/tests/test_point.py
>>>>> End Test Output
"""

#: astropy 形官方 eval_script（官方命令＝pytest -rA）。
ASTROPY_EVAL_SCRIPT = """\
#!/bin/bash
source /opt/miniconda3/bin/activate
conda activate testbed
cd /testbed
>>>>> Start Test Output
pytest -rA astropy/cosmology/tests/test_thing.py
>>>>> End Test Output
"""

#: 没有标记的 eval_script（抽不到命令）。
NO_MARKER_EVAL_SCRIPT = "#!/bin/bash\npytest -rA pkg/tests/test_a.py\n"

#: pytest -rA 形输出（官方命令跑出来的摘要行）。
PYTEST_RA_OUTPUT = """\
============================= test session starts ==============================
collected 3 items
pkg/tests/test_a.py::test_one PASSED                                  [ 33%]
pkg/tests/test_a.py::test_two FAILED                                  [ 66%]
pkg/tests/test_a.py::test_three ERROR                                 [100%]
=========================== short test summary info ============================
PASSED pkg/tests/test_a.py::test_one
FAILED pkg/tests/test_a.py::test_two
ERROR pkg/tests/test_a.py::test_three
"""

#: unittest verbose 形输出（django 的 runtests.py／sympy 的 bin/test）。
UNITTEST_VERBOSE_OUTPUT = """\
test_postgresql (dbshell.test_postgresql.TestPostgresql.test_postgresql) ... ok
test_other (dbshell.test_postgresql.TestPostgresql.test_other) ... FAIL
======================================================================
FAIL: test_other (dbshell.test_postgresql.TestPostgresql.test_other)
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
    """一行假 parquet（含 `eval_script` 列——新格式数据集才有）。"""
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

    剧本：
      * `run` / `rm` / `cp` → 照常成功；
      * `exec` 里带 `git apply` → 补丁打上；
      * `exec` 里带**官方命令**（`conda activate testbed`）→ 回读 `output`（官方输出）。
    """

    def __init__(self, *, output: str = "1 passed\n", exec_returncode: int = 0,
                 apply_fail: bool = False, official: bool = True):
        self.calls: list[list[str]] = []
        self.output = output
        self.exec_returncode = exec_returncode
        self.apply_fail = apply_fail
        self.official = official

    @property
    def docker_calls(self) -> list[list[str]]:
        return [c for c in self.calls if c and c[0] == "docker"]

    def argv_texts(self) -> list[str]:
        return [" ".join(c) for c in self.docker_calls]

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
                if self.apply_fail:
                    return subprocess.CompletedProcess(argv, 1, "", "error: patch failed\n")
                return subprocess.CompletedProcess(argv, 0, "", "")
            if self.official and "conda activate testbed" in command:
                # 官方命令那一次 exec：回读官方输出。
                return subprocess.CompletedProcess(argv, self.exec_returncode,
                                                  self.output, "")
            # 逐节点 pytest 那次 exec：照旧「1 passed」。
            return subprocess.CompletedProcess(argv, 0, "1 passed\n", "")
        return subprocess.CompletedProcess(argv, 0, "", "")


# ══════════════════════════════════════════════════════════════════════
# ① 抽取（convert）：三家三种形 ＋ 逐字 ＋ 抽不到不带键
# ══════════════════════════════════════════════════════════════════════

class ConvertExtractTest(unittest.TestCase):
    """① eval_script → 卷面 judge_test_cmd。"""

    def _record(self, script: str) -> dict:
        row = _row("demo__demo-1", "demo/demo", eval_script=script,
                   f2p=["pkg/tests/test_a.py::test_one"], p2p=[])
        return conv.build_record(row)

    def test_django_form_extracts_runtests_command(self):
        """django 形：抽出的必须是官方 `runtests.py` 命令（逐字）。"""
        rec = self._record(DJANGO_EVAL_SCRIPT)
        self.assertEqual(
            rec["material"]["judge_test_cmd"],
            "./tests/runtests.py --verbosity 2 --settings=test_sqlite "
            "--parallel 1 dbshell.test_postgresql")

    def test_sympy_form_extracts_bin_test_command(self):
        """sympy 形：抽出的必须是官方 `bin/test` 命令（不走 pytest）。"""
        rec = self._record(SYMPY_EVAL_SCRIPT)
        self.assertEqual(rec["material"]["judge_test_cmd"],
                         "bin/test -C --verbose sympy/geometry/tests/test_point.py")

    def test_astropy_form_extracts_pytest_command(self):
        """astropy 形：抽出的必须是官方 `pytest -rA` 命令。"""
        rec = self._record(ASTROPY_EVAL_SCRIPT)
        self.assertEqual(rec["material"]["judge_test_cmd"],
                         "pytest -rA astropy/cosmology/tests/test_thing.py")

    def test_command_is_verbatim(self):
        """抽出来的命令**一字不改**（环境激活行／checkout 行都不许混进来）。"""
        rec = self._record(DJANGO_EVAL_SCRIPT)
        cmd = rec["material"]["judge_test_cmd"]
        self.assertNotIn("conda activate", cmd)
        self.assertNotIn("git checkout", cmd)
        self.assertNotIn("Start Test Output", cmd)
        self.assertTrue(cmd.startswith("./tests/runtests.py"))

    def test_missing_markers_leave_key_absent(self):
        """抽不到 → 卷面**不带**这个键（如实，不猜）。"""
        rec = self._record(NO_MARKER_EVAL_SCRIPT)
        self.assertNotIn("judge_test_cmd", rec["material"])

    def test_command_lands_in_written_book(self):
        """落卷：`[material].judge_test_cmd` 真在 TOML 里（且能被装载器读回）。"""
        rows = [_row("django__django-10973", "django/django",
                     eval_script=DJANGO_EVAL_SCRIPT,
                     f2p=["dbshell.test_postgresql.TestPostgresql.test_postgresql"],
                     p2p=["dbshell.test_postgresql.TestPostgresql.test_ok"])]
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "questions"
            conv.convert(rows, out_dir)
            books = sorted(out_dir.glob("*.toml"))
            self.assertEqual(len(books), 1)
            doc = tomllib.loads(books[0].read_text(encoding="utf-8"))
        self.assertIn("judge_test_cmd", doc["material"])
        self.assertEqual(
            doc["material"]["judge_test_cmd"],
            "./tests/runtests.py --verbosity 2 --settings=test_sqlite "
            "--parallel 1 dbshell.test_postgresql")

    def test_loaded_book_is_readable_by_judge(self):
        """**端到端**：数据 → 卷 → 装载器 → 判卷读得到官方命令（落卷后 judge 可读）。"""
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
        self.assertEqual(
            book.material["judge_test_cmd"],
            "./tests/runtests.py --verbosity 2 --settings=test_sqlite "
            "--parallel 1 dbshell.test_postgresql")
        self.assertEqual(judgemod.official_test_cmd(book),
                         book.material["judge_test_cmd"])


# ══════════════════════════════════════════════════════════════════════
# ①' 批⑲：标记解析污染根治（整行定位标记 ＋ 命令形校验）
# ══════════════════════════════════════════════════════════════════════

#: 官方 eval_script 的**真容**：标记词前面带壳——冒号空命令 ＋ 引号包标记。
#: 批⑰ 按标记文本位置切片 → 收引号被切进命令 → 废命令（真机 rc=127 盲飞）。
COLON_MARKER_EVAL_SCRIPT = """\
#!/bin/bash
source /opt/miniconda3/bin/activate
conda activate testbed
cd /testbed
: '>>>>> Start Test Output'
pytest -rA astropy/io/fits/tests/test_connect.py
: '>>>>> End Test Output'
"""

#: 带壳形态之二：echo 打印标记（壳同在标记行上）。
ECHO_MARKER_EVAL_SCRIPT = """\
#!/bin/bash
source /opt/miniconda3/bin/activate
conda activate testbed
cd /testbed
echo '>>>>> Start Test Output'
pytest -rA astropy/io/fits/tests/test_connect.py
echo '>>>>> End Test Output'
"""

#: 环境变量前缀的官方命令（值可含引号——**不许误杀**）。
ENV_PREFIX_EVAL_SCRIPT = """\
#!/bin/bash
source /opt/miniconda3/bin/activate
conda activate testbed
cd /testbed
: '>>>>> Start Test Output'
PYTHONWARNINGS='ignore::UserWarning,ignore::SyntaxWarning' bin/test -C --verbose sympy/geometry/tests/test_point.py
: '>>>>> End Test Output'
"""

#: 污染形：区间里**自带**收引号＋`&& :` 残渣（＝批⑰ 切片切出来的废命令原样）。
POLLUTED_EVAL_SCRIPT = """\
#!/bin/bash
cd /testbed
>>>>> Start Test Output
' && pytest -rA astropy/io/fits/tests/test_connect.py && : '
>>>>> End Test Output
"""

#: 污染形之二：残渣**独占行**（收引号行／`: '` 行）——残渣行丢掉，命令留下。
RESIDUE_LINES_EVAL_SCRIPT = """\
#!/bin/bash
cd /testbed
>>>>> Start Test Output
'
pytest -rA astropy/io/fits/tests/test_connect.py
: '
>>>>> End Test Output
"""

#: 区间里是 pytest **摘要输出**（测试输出，不是命令）。
SUMMARY_EVAL_SCRIPT = """\
#!/bin/bash
cd /testbed
>>>>> Start Test Output
PASSED astropy/io/fits/tests/test_connect.py::test_one
FAILED astropy/io/fits/tests/test_connect.py::test_two
>>>>> End Test Output
"""


class ConvertExtractGuardTest(unittest.TestCase):
    """①' 批⑲：标记解析**污染根治**（整行定位标记 ＋ 命令形校验）。"""

    def _cmd(self, script: str) -> str:
        return conv.extract_judge_test_cmd(script)

    def _record(self, script: str) -> dict:
        row = _row("demo__demo-1", "demo/demo", eval_script=script,
                   f2p=["pkg/tests/test_a.py::test_one"], p2p=[])
        return conv.build_record(row)

    # ── ① 冒号形标记（数据集真容）→ 抽出干净命令 ──────────────

    def test_colon_marker_form_extracts_clean_command(self):
        """冒号形标记（`: '>>>>> Start Test Output'`）：抽出**干净**命令。"""
        self.assertEqual(
            self._cmd(COLON_MARKER_EVAL_SCRIPT),
            "pytest -rA astropy/io/fits/tests/test_connect.py")

    def test_colon_marker_form_has_no_quote_residue(self):
        """冒号形标记：**不许**把壳的收引号切进命令（`'`／`&& :` 残渣零容忍）。"""
        cmd = self._cmd(COLON_MARKER_EVAL_SCRIPT)
        self.assertNotIn("'", cmd)
        self.assertNotIn('"', cmd)
        self.assertNotIn("&& :", cmd)
        self.assertFalse(cmd.startswith("'"))
        self.assertFalse(cmd.endswith("'"))

    def test_colon_marker_form_lands_clean_command_in_book(self):
        """冒号形标记：**端到端**落卷——卷面里的命令也是干净的。"""
        rec = self._record(COLON_MARKER_EVAL_SCRIPT)
        self.assertEqual(rec["material"]["judge_test_cmd"],
                         "pytest -rA astropy/io/fits/tests/test_connect.py")

    # ── ② echo 形标记回归（批⑰ 既有考题照绿）──────────────────

    def test_echo_marker_form_extracts_clean_command(self):
        """echo 形标记（`echo '>>>>> Start Test Output'`）：同样抽出干净命令。"""
        self.assertEqual(
            self._cmd(ECHO_MARKER_EVAL_SCRIPT),
            "pytest -rA astropy/io/fits/tests/test_connect.py")

    def test_bare_marker_form_unchanged(self):
        """裸标记（批⑰ 既有夹具形）：**逐字节不变**（回归）。"""
        self.assertEqual(self._cmd(ASTROPY_EVAL_SCRIPT),
                         "pytest -rA astropy/cosmology/tests/test_thing.py")
        self.assertEqual(self._cmd(DJANGO_EVAL_SCRIPT),
                         "./tests/runtests.py --verbosity 2 --settings=test_sqlite "
                         "--parallel 1 dbshell.test_postgresql")
        self.assertEqual(self._cmd(SYMPY_EVAL_SCRIPT),
                         "bin/test -C --verbose sympy/geometry/tests/test_point.py")

    # ── ③ 环境变量前缀命令（不许误杀）──────────────────────────

    def test_env_prefix_command_is_kept_verbatim(self):
        """环境变量前缀（`PYTHONWARNINGS='…' bin/test …`）：**原样**抽出。"""
        self.assertEqual(
            self._cmd(ENV_PREFIX_EVAL_SCRIPT),
            "PYTHONWARNINGS='ignore::UserWarning,ignore::SyntaxWarning' "
            "bin/test -C --verbose sympy/geometry/tests/test_point.py")

    def test_env_prefix_only_is_not_a_command(self):
        """只有环境变量赋值、没有命令 → 抽不到（如实，不猜）。"""
        script = ("#!/bin/bash\n>>>>> Start Test Output\n"
                  "PYTHONWARNINGS='ignore::UserWarning'\n"
                  ">>>>> End Test Output\n")
        self.assertEqual(self._cmd(script), "")

    # ── ④ 污染形输入 → 空串 ────────────────────────────────────

    def test_polluted_region_returns_empty(self):
        """污染形（收引号＋`&& :` 残渣区间）→ **空串**（当抽不到，不落废命令）。"""
        self.assertEqual(self._cmd(POLLUTED_EVAL_SCRIPT), "")

    def test_polluted_region_leaves_key_absent(self):
        """污染形 → 卷面**不带** `judge_test_cmd` 键（回退逐节点路，fail-safe）。"""
        rec = self._record(POLLUTED_EVAL_SCRIPT)
        self.assertNotIn("judge_test_cmd", rec["material"])

    def test_residue_only_lines_are_dropped(self):
        """残渣**独占行**（`'`／`: '`）：残渣行丢掉，干净命令留下。"""
        self.assertEqual(
            self._cmd(RESIDUE_LINES_EVAL_SCRIPT),
            "pytest -rA astropy/io/fits/tests/test_connect.py")

    def test_non_command_first_word_returns_empty(self):
        """首词不像命令（`| tee log` 之类管道头）→ 空串（防呆二）。"""
        script = ("#!/bin/bash\n>>>>> Start Test Output\n"
                  "| tee /tmp/out\n"
                  ">>>>> End Test Output\n")
        self.assertEqual(self._cmd(script), "")

    def test_line_continuation_region_returns_empty(self):
        """区间行尾是**续行符**（shell 续行）→ 空串（` && ` 串会拼坏命令）。"""
        script = ("#!/bin/bash\n>>>>> Start Test Output\n"
                  "pytest -rA \\\n"
                  "  astropy/io/fits/tests/test_connect.py\n"
                  ">>>>> End Test Output\n")
        self.assertEqual(self._cmd(script), "")

    # ── ⑤ pytest 摘要区间 → 空串（既有防呆回归）───────────────

    def test_summary_region_returns_empty(self):
        """区间是 pytest 摘要输出 → 空串（既有防呆一，回归）。"""
        self.assertEqual(self._cmd(SUMMARY_EVAL_SCRIPT), "")

    def test_summary_region_leaves_key_absent(self):
        """摘要区间 → 卷面**不带** `judge_test_cmd` 键（如实，不猜）。"""
        rec = self._record(SUMMARY_EVAL_SCRIPT)
        self.assertNotIn("judge_test_cmd", rec["material"])

    # ── ⑥ 标记不全 → 空串（原语义不变）────────────────────────

    def test_missing_end_marker_returns_empty(self):
        """只有起始标记、没有结束标记 → 空串（原语义不变）。"""
        script = ("#!/bin/bash\ncd /testbed\n>>>>> Start Test Output\n"
                  "pytest -rA astropy/io/fits/tests/test_connect.py\n")
        self.assertEqual(self._cmd(script), "")

    def test_empty_region_returns_empty(self):
        """标记齐全但区间为空 → 空串（原语义不变）。"""
        script = ("#!/bin/bash\ncd /testbed\n>>>>> Start Test Output\n"
                  ">>>>> End Test Output\n")
        self.assertEqual(self._cmd(script), "")


# ══════════════════════════════════════════════════════════════════════
# ② 判卷：卷面命令执行（argv 断言）
# ══════════════════════════════════════════════════════════════════════

class JudgeOfficialExecTest(unittest.TestCase):
    """② 判卷执行按卷面命令（激活序 → cd → 命令原文）。"""

    def _stub(self, **kw) -> StubDocker:
        stub = StubDocker(**kw)
        patcher = mock.patch.object(judgemod.subprocess, "run", stub)
        patcher.start()
        self.addCleanup(patcher.stop)
        return stub

    def test_exec_argv_is_activation_cd_and_command(self):
        """容器内命令＝激活序 → cd /testbed → 命令原文（一字不改）。"""
        stub = self._stub(output=PYTEST_RA_OUTPUT)
        judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        execs = [c for c in stub.docker_calls if c[1] == "exec"]
        official = [c for c in execs if "conda activate testbed" in " ".join(c)]
        self.assertEqual(len(official), 1, "官方命令只该跑一次（整模块跑一次）")
        command = official[0][-1]
        self.assertEqual(
            command,
            "source /opt/miniconda3/bin/activate && conda activate testbed "
            "&& cd /testbed && pytest -rA pkg/tests/test_a.py")
        self.assertEqual(official[0][3], "bash")
        self.assertEqual(official[0][4], "-lc")

    def test_official_command_replaces_per_node_pytest(self):
        """带卷面命令 → **不再**逐节点裸 pytest（那是病根）。"""
        stub = self._stub(output=PYTEST_RA_OUTPUT)
        judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        for call in stub.docker_calls:
            joined = " ".join(call)
            self.assertNotIn("-m pytest", joined)
            self.assertNotIn("no:cacheprovider", joined)

    def test_no_volume_command_keeps_per_node_pytest(self):
        """⑥ 无卷面命令 → 照现路逐节点 pytest（**逐字节不变**，回归）。"""
        stub = self._stub(output=PYTEST_RA_OUTPUT)
        q = _question()
        q["material"].pop("judge_test_cmd")
        out = judgemod.judge(q, None, patch_text=GOLD_PATCH)
        self.assertEqual(out.get("judge_mode"), None, "没带命令就不该是官方命令路")
        node_execs = [c for c in stub.docker_calls
                      if c[1] == "exec" and "no:cacheprovider" in " ".join(c)]
        self.assertEqual(len(node_execs), 3,
                         "2 个 F2P ＋ 1 个 P2P 各跑一次 pytest（现路不变）")
        for call in stub.docker_calls:
            self.assertNotIn("conda activate testbed", " ".join(call))


# ══════════════════════════════════════════════════════════════════════
# ③④⑤ 输出解析：pytest -rA 形／unittest verbose 形／not_found
# ══════════════════════════════════════════════════════════════════════

class JudgeOutputParseTest(unittest.TestCase):
    """③④⑤ 从官方命令输出里逐节点判。"""

    def _stub(self, **kw) -> StubDocker:
        stub = StubDocker(**kw)
        patcher = mock.patch.object(judgemod.subprocess, "run", stub)
        patcher.start()
        self.addCleanup(patcher.stop)
        return stub

    def test_pytest_ra_output_is_judged_per_node(self):
        """③ pytest -rA 形：逐节点判定（PASSED/FAILED 各归各）。"""
        self._stub(output=PYTEST_RA_OUTPUT)
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        statuses = {n["node"]: n["status"] for n in out["nodes"]}
        self.assertEqual(statuses["pkg/tests/test_a.py::test_one"], "passed")
        self.assertEqual(statuses["pkg/tests/test_a.py::test_two"], "failed")
        self.assertEqual(out["verdict"], "fail")
        self.assertIn("test_two", out["reason"])

    def test_unittest_verbose_output_is_judged_per_node(self):
        """④ unittest verbose 形：逐节点判定（django 的 runtests／sympy 的 bin/test）。"""
        self._stub(output=UNITTEST_VERBOSE_OUTPUT)
        q = _question(
            judge={"gate": "nodes_pass",
                   "fail_to_pass": ["dbshell.test_postgresql.TestPostgresql.test_postgresql",
                                    "dbshell.test_postgresql.TestPostgresql.test_other"],
                   "pass_to_pass": []},
            material={"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH,
                      "judge_test_cmd": "./tests/runtests.py --verbosity 2 "
                                        "--settings=test_sqlite --parallel 1 "
                                        "dbshell.test_postgresql"})
        out = judgemod.judge(q, None, patch_text=GOLD_PATCH)
        statuses = {n["node"]: n["status"] for n in out["nodes"]}
        self.assertEqual(
            statuses["dbshell.test_postgresql.TestPostgresql.test_postgresql"],
            "passed")
        self.assertEqual(
            statuses["dbshell.test_postgresql.TestPostgresql.test_other"],
            "failed")
        self.assertEqual(out["verdict"], "fail")

    def test_sympy_style_node_matches_dotted_output(self):
        """④′ sympy 形：节点名（`path::name`）对得上点号式输出行。"""
        self._stub(output=("test_something (sympy.geometry.tests.test_point."
                           "test_something) ... ok\n"))
        q = _question(
            judge={"gate": "nodes_pass",
                   "fail_to_pass": ["sympy/geometry/tests/test_point.py::test_something"],
                   "pass_to_pass": []},
            material={"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH,
                      "judge_test_cmd": "bin/test -C --verbose "
                                        "sympy/geometry/tests/test_point.py"})
        out = judgemod.judge(q, None, patch_text=GOLD_PATCH)
        self.assertEqual(out["nodes"][0]["status"], "passed")
        self.assertEqual(out["verdict"], "pass")

    def test_node_not_found_fails_honestly(self):
        """⑤ 输出里没有这个节点 → 如实记 `not_found` → 判 fail（不猜）。"""
        self._stub(output="PASSED pkg/tests/test_a.py::test_other\n")
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        statuses = {n["node"]: n["status"] for n in out["nodes"]}
        self.assertEqual(statuses["pkg/tests/test_a.py::test_one"], "not_found")
        self.assertEqual(statuses["pkg/tests/test_a.py::test_two"], "not_found")
        self.assertEqual(out["verdict"], "fail")
        self.assertIn("not_found", out["reason"])

    def test_all_nodes_pass_gives_pass(self):
        """输出里两个 F2P 都过 → pass。"""
        self._stub(output=("PASSED pkg/tests/test_a.py::test_one\n"
                           "PASSED pkg/tests/test_a.py::test_two\n"
                           "PASSED pkg/tests/test_a.py::test_regress\n"))
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        self.assertEqual(out["verdict"], "pass")
        self.assertEqual(out["passed"], 2)
        self.assertEqual(out["total"], 2)

    def test_p2p_failure_is_named(self):
        """⑨ P2P：输出里有败 → fail 且点名那个回归节点。"""
        self._stub(output=("PASSED pkg/tests/test_a.py::test_one\n"
                           "PASSED pkg/tests/test_a.py::test_two\n"
                           "FAILED pkg/tests/test_a.py::test_regress\n"))
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        self.assertEqual(out["verdict"], "fail")
        self.assertEqual(out["p2p_failed"], ["pkg/tests/test_a.py::test_regress"])
        self.assertIn("test_regress", out["reason"])

    def test_p2p_not_covered_is_not_a_failure(self):
        """⑨′ 官方命令没覆盖到的回归节点 → 记 not_found（**不算败**——没跑到≠跑坏）。"""
        self._stub(output=("PASSED pkg/tests/test_a.py::test_one\n"
                           "PASSED pkg/tests/test_a.py::test_two\n"))
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        self.assertEqual(out["verdict"], "pass")
        self.assertEqual(out["p2p_failed"], [])
        self.assertEqual(out["p2p_not_found"], ["pkg/tests/test_a.py::test_regress"])

    def test_local_venv_path_untouched(self):
        """⑧ local-venv 形**逐字节不变**（回归）：不碰 docker，走既有本地路径。"""
        stub = self._stub(output=PYTEST_RA_OUTPUT)
        with tempfile.TemporaryDirectory() as td:
            q = _question(env={"form": "local-venv", "repo_url": "file:///x",
                               "base_commit": "abc", "install_cmd": "pip -e ."})
            out = judgemod.judge(q, Path(td))
        self.assertEqual(stub.docker_calls, [], "本地路径一次 docker 都不碰")
        self.assertEqual(out["gate"], "nodes_pass")
        self.assertEqual(out.get("judge_mode"), None,
                         "local-venv 不走官方命令路（逐字节不变）")


class ParserTest(unittest.TestCase):
    """③④ 两个解析器各管各的（不互相抢行）。"""

    def test_pytest_status_lines(self):
        """pytest -rA 形：状态词在前（PASSED/FAILED/ERROR/SKIPPED）。"""
        results = judgemod.parse_test_results(PYTEST_RA_OUTPUT)
        by_node = {r["nodeid"]: r["status"] for r in results
                   if r["kind"] == "pytest"}
        self.assertEqual(by_node["pkg/tests/test_a.py::test_one"], "passed")
        self.assertEqual(by_node["pkg/tests/test_a.py::test_two"], "failed")
        self.assertEqual(by_node["pkg/tests/test_a.py::test_three"], "error")

    def test_unittest_error_line_is_not_read_as_pytest(self):
        """unittest 的 `... ERROR` 行**不许**被 pytest 分支抢走（尾巴也是状态词）。"""
        results = judgemod.parse_test_results(
            "test_one (pkg.tests.test_a.TestA.test_one) ... ERROR\n")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["kind"], "unittest")
        self.assertEqual(results[0]["status"], "error")

    def test_same_name_different_file_is_not_the_same_node(self):
        """同名不同文件**不是**同一个节点（pytest 的 nodeid 无歧义）。"""
        results = judgemod.parse_test_results("PASSED pkg/tests/test_x.py::test_a\n")
        self.assertIsNone(judgemod.match_node("pkg/tests/test_y.py::test_a", results))
        self.assertIsNotNone(
            judgemod.match_node("pkg/tests/test_x.py::test_a", results))


# ══════════════════════════════════════════════════════════════════════
# ⑦ 工人跑测（runner）：卷面命令缺省式 ＋ 选择器 `-k`
# ══════════════════════════════════════════════════════════════════════

class RunnerOfficialCmdTest(unittest.TestCase):
    """⑦ run_tests 的缺省命令按卷面官方命令。"""

    def test_volume_command_is_the_default_with_activation(self):
        """缺省跑测＝官方命令（同款 conda 激活序 ＋ cd /testbed）。"""
        cmd = runnermod.container_test_command(_question())
        self.assertEqual(
            cmd,
            "source /opt/miniconda3/bin/activate && conda activate testbed "
            "&& cd /testbed && pytest -rA pkg/tests/test_a.py")

    def test_pytest_form_with_selector_appends_k(self):
        """pytest 形 ＋ 工人选择器 → 官方命令上追加 `-k <选择器>`。"""
        cmd = runnermod.container_test_command(_question(), "test_one")
        self.assertTrue(cmd.endswith("pytest -rA pkg/tests/test_a.py -k test_one"),
                        cmd)

    def test_non_pytest_form_ignores_selector(self):
        """非 pytest 形（django 的 runtests／sympy 的 bin/test）→ **忽略选择器**。"""
        q = _question(material={"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH,
                                "judge_test_cmd": "./tests/runtests.py --verbosity 2 "
                                                  "--settings=test_sqlite "
                                                  "--parallel 1 dbshell.test_postgresql"})
        cmd = runnermod.container_test_command(q, "test_one")
        self.assertNotIn("-k", cmd)
        self.assertTrue(cmd.endswith(
            "cd /testbed && ./tests/runtests.py --verbosity 2 --settings=test_sqlite "
            "--parallel 1 dbshell.test_postgresql"), cmd)

    def test_no_volume_command_default_is_byte_identical(self):
        """无卷面命令 → 缺省式**逐字节不变**（回归）。"""
        q = _question()
        q["material"].pop("judge_test_cmd")
        cmd = runnermod.container_test_command(q, "test_one")
        self.assertEqual(
            cmd,
            'P=/opt/miniconda3/envs/testbed/bin/python; [ -x "$P" ] || '
            'P="$(command -v python)"; cd /testbed && "$P" -m pytest test_one -x -q')

    def test_material_is_not_leaked_into_engine_material(self):
        """官方命令在材料段（不进引擎材料——金标隔离纪律不变）。"""
        material = runnermod.engine_material(_question())
        blob = json.dumps(material, ensure_ascii=False)
        self.assertNotIn("judge_test_cmd", blob)
        self.assertNotIn("pytest -rA", blob)

    def test_is_pytest_command_shapes(self):
        """pytest 形判定：看跑的是什么程序（不是看有没有 'pytest' 字样）。"""
        self.assertTrue(runnermod.is_pytest_command("pytest -rA pkg/tests/test_a.py"))
        self.assertTrue(runnermod.is_pytest_command("python -m pytest pkg/tests/test_a.py"))
        self.assertFalse(runnermod.is_pytest_command(
            "./tests/runtests.py --verbosity 2 --settings=test_sqlite"))
        self.assertFalse(runnermod.is_pytest_command(
            "bin/test -C --verbose sympy/geometry/tests/test_point.py"))


if __name__ == "__main__":
    unittest.main()

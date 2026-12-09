"""批㉕：判卷／跑批的 conda 路径探测（五处写死路径的兼容）。

**病根**（2026-11-25 SWE-rebench 八仓端到端实锤）：判卷命令 **0 秒即死**，
输出 `bash: /opt/miniconda3/bin/activate: No such file or directory`
——该镜像里**只有 `/opt/conda`**，没有 `/opt/miniconda3`。sqlfluff／xarray
镜像能跑，是因为它们的 `/opt/miniconda3` 是指向 `/opt/conda` 的**软链接**
——「所有镜像都有 /opt/miniconda3」是**错误假设**（swebench-verified 的
500 题目前都带 `/opt/miniconda3`，所以那批没踩到；但这是通用问题，不是某个
基准的）。

**这一批把写死的路径改成「探测」**（判据不变、卷面不改、官方 harness 原文不动）：

| 面 | 文件 | 做什么 |
|---|---|---|
| 探测 | `bench/judge.py` | 容器起好后问一次「conda 装在哪」（`probe_container_conda`）→ 布局（激活序 ＋ python 路径）；探不到 → **退回官方路径** |
| 判卷 | `bench/judge.py` | 官方命令路／逐节点 pytest 路都按探到的布局生成命令；探到官方路径 ⇒ **逐字节同改前**（Verified 500 题行为不变） |
| 跑批 | `bench/runner.py` | 工人 run_tests 的缺省命令同款探测（`CONTAINER_CONDA_ACTIVATE`／`CONTAINER_PYTHON`） |

**考题二十二道**（全 mock，**零真容器**）：

  ⓪ 探测面（纯解析，6 道）：只有 /opt/conda ／ 两个路径都有（官方优先）／
     探到根但没探到 python ／ 输出不像 → 退回官方路径；探测 rc≠0 → 退回官方
     路径；同一容器只探一次（缓存）。
  ① 判卷命令（5 道）：只有 /opt/conda → 激活段用 /opt/conda（**不再含不存在
     的路径**）；两个路径都有 → 与改前**逐字节相同**（Verified 回归）；没探 →
     逐字节不变。
  ② python 解释器路径**三级退**（1 道）：官方路径在则用它 → 不在则退
     `/opt/conda/envs/testbed/bin/python` → 再不在退 PATH 上的 python。
  ③ 卷面**自带前置**时整条命令**逐字节不变**（前置是卷面原文，本单不改卷面）。
  ④ 端到端（判卷，5 道）：探到的路径真的进了容器内命令；账上留痕
     `conda_layout`；探测失败 → 命令退回官方路径；逐节点 pytest 路的 python
     路径同款。
  ⑤ runner 侧（6 道）：`CONTAINER_CONDA_ACTIVATE` 同款两例 ＋ python 路径
     ＋ 前置逐字节不变 ＋ 端到端 run_tests。

跑法：cd <repo> && python3 -m pytest tests/test_bench_batch25_conda_paths.py -v
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from bench import judge as judgemod          # noqa: E402
from bench import runner as runnermod        # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
ROOT = PATHS.get("engine_runtime")

#: 官方路径（改前的写死值——本批的**回归基准**）。
OFFICIAL_ACTIVATE = "source /opt/miniconda3/bin/activate && conda activate testbed"
OFFICIAL_PYTHON = "/opt/miniconda3/envs/testbed/bin/python"

#: 只有 /opt/conda 的镜像（astropy 那张）的探测回读。
PROBE_OPT_CONDA = ("sih-conda-probe ROOT=/opt/conda\n"
                   "sih-conda-probe PY=/opt/conda/envs/testbed/bin/python\n")

#: 两个路径都有的镜像（Verified 那批）的探测回读（**官方路径优先**）。
PROBE_BOTH = ("sih-conda-probe ROOT=/opt/miniconda3\n"
              "sih-conda-probe PY=/opt/miniconda3/envs/testbed/bin/python\n")

#: 探测回读：只有 /opt/conda 那个根，但**没有** envs/testbed 的 python
#: （探不到 python → 退官方路径常量，再由 shell 退 PATH）。
PROBE_OPT_CONDA_NO_PY = "sih-conda-probe ROOT=/opt/conda\n"

#: 官方跑测命令（卷面里的 `judge_test_cmd`）。
OFFICIAL_CMD = "pytest -rA pkg/tests/test_a.py"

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

#: 官方命令输出（pytest `-rA` 形——判卷器逐节点解析用）。
PYTEST_RA_OUTPUT = """\
pkg/tests/test_a.py::test_one PASSED                                  [100%]
PASSED pkg/tests/test_a.py::test_one
1 passed in 0.01s
"""


class StubDocker:
    """假 docker CLI（monkeypatch `subprocess.run`）：录出入参 ＋ 按命令分派回读。

    分派：
      * **探测**（命令里带 `sih-conda-probe` 标记）→ 回读 `probe_output`
        （`probe_returncode` 非零＝探测失败）；
      * `git apply` → 补丁打上；
      * 官方命令（带卷面 `judge_test_cmd` 的那条）→ 回读 `output`；
      * 其余 exec → 回读 `output`。
    """

    def __init__(self, *, probe_output: str = "", probe_returncode: int = 0,
                 output: str = "1 passed\n"):
        self.calls: list[list[str]] = []
        self.probe_output = probe_output
        self.probe_returncode = probe_returncode
        self.output = output

    @property
    def docker_calls(self) -> list[list[str]]:
        return [c for c in self.calls if c and c[0] == "docker"]

    def argv_texts(self) -> list[str]:
        return [" ".join(c) for c in self.docker_calls]

    def probe_calls(self) -> list[list[str]]:
        return [c for c in self.docker_calls
                if c[1] == "exec" and judgemod.CONDA_PROBE_MARK in c[-1]]

    def __call__(self, argv, **kwargs):
        argv = list(argv)
        self.calls.append(argv)
        if not argv or argv[0] != "docker":
            return subprocess.CompletedProcess(argv, 0, "1 passed\n", "")
        verb = argv[1] if len(argv) > 1 else ""
        if verb == "exec":
            command = argv[-1] if argv else ""
            if judgemod.CONDA_PROBE_MARK in command:
                return subprocess.CompletedProcess(argv, self.probe_returncode,
                                                  self.probe_output, "")
            if "git apply" in command:
                return subprocess.CompletedProcess(argv, 0, "", "")
            return subprocess.CompletedProcess(argv, 0, self.output, "")
        if verb == "run":
            return subprocess.CompletedProcess(argv, 0, "c0ffee\n", "")
        return subprocess.CompletedProcess(argv, 0, "", "")


def _question(**over) -> dict:
    """一道 remote-docker ＋ nodes_pass 的卷（形制照 swebench-verified 卷）。"""
    q = {
        "id": "swebench-verified/demo__demo-1",
        "judge": {"gate": "nodes_pass",
                  "fail_to_pass": ["pkg/tests/test_a.py::test_one"],
                  "pass_to_pass": []},
        "env": {"form": "remote-docker", "host": "siinfer",
                "image": "swebench/sweb.eval.x86_64.demo:latest"},
        "material": {"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH,
                     "judge_test_cmd": OFFICIAL_CMD},
    }
    q.update(over)
    return q


class CondaProbeBase(unittest.TestCase):
    """基座：装假 docker ＋ 每次开考清掉探测缓存（免得跨考题串味）。"""

    def setUp(self):
        judgemod.clear_conda_layout_cache()
        self.addCleanup(judgemod.clear_conda_layout_cache)

    def _stub(self, **kw) -> StubDocker:
        stub = StubDocker(**kw)
        patcher = mock.patch.object(judgemod.subprocess, "run", stub)
        patcher.start()
        self.addCleanup(patcher.stop)
        return stub

    def _official_exec(self, stub: StubDocker) -> list[str]:
        """容器里跑官方命令那一条 exec（argv）。"""
        hits = [c for c in stub.docker_calls
                if c[1] == "exec" and OFFICIAL_CMD in c[-1]]
        self.assertEqual(len(hits), 1, stub.argv_texts())
        return hits[0]

    def _layout(self, probe_output: str, container: str) -> dict:
        """装假 docker → 探一次 → 拿布局（探的是**假容器**，不连真容器）。"""
        self._stub(probe_output=probe_output)
        return judgemod.probe_container_conda(container)


# ══════════════════════════════════════════════════════════════════════
# ⓪ 探测面：解析 ＋ 退路 ＋ 缓存
# ══════════════════════════════════════════════════════════════════════

class ProbeParseTest(CondaProbeBase):
    """⓪ 探测输出 → 布局；探不到 → 退回官方路径。"""

    def test_only_opt_conda_layout(self):
        """只有 /opt/conda → 激活序与 python 路径都退 /opt/conda。"""
        layout = judgemod.parse_conda_layout(PROBE_OPT_CONDA)
        self.assertTrue(layout["probed"])
        self.assertEqual(layout["root"], "/opt/conda")
        self.assertEqual(layout["activate"],
                         "source /opt/conda/bin/activate && conda activate testbed")
        self.assertEqual(layout["python"],
                         "/opt/conda/envs/testbed/bin/python")

    def test_both_paths_prefers_official(self):
        """两个路径都有 → **官方路径优先**（激活序与 python 都是官方值）。"""
        layout = judgemod.parse_conda_layout(PROBE_BOTH)
        self.assertTrue(layout["probed"])
        self.assertEqual(layout["root"], "/opt/miniconda3")
        self.assertEqual(layout["activate"], OFFICIAL_ACTIVATE)
        self.assertEqual(layout["python"], OFFICIAL_PYTHON)

    def test_root_without_python_falls_back_to_official_python(self):
        """探到根、没探到 python → python 用**根下**的官方形（再由 shell 退 PATH）。"""
        layout = judgemod.parse_conda_layout(PROBE_OPT_CONDA_NO_PY)
        self.assertTrue(layout["probed"])
        self.assertEqual(layout["python"], "/opt/conda/envs/testbed/bin/python")

    def test_unparsable_output_falls_back_to_official(self):
        """输出不像 → 退回官方路径（`probed=False`）——不猜、不刨任意文本。"""
        layout = judgemod.parse_conda_layout("1 passed in 0.01s\n")
        self.assertFalse(layout["probed"])
        self.assertEqual(layout["activate"], OFFICIAL_ACTIVATE)
        self.assertEqual(layout["python"], OFFICIAL_PYTHON)

    def test_probe_failure_falls_back_to_official(self):
        """探测 exec 非零退出 → 退回官方路径（探测失败**不是**判卷失败）。"""
        self._stub(probe_output="", probe_returncode=1)
        layout = judgemod.probe_container_conda("c-probe-fail")
        self.assertFalse(layout["probed"])
        self.assertEqual(layout["activate"], OFFICIAL_ACTIVATE)

    def test_probe_is_cached_per_container(self):
        """同一容器只探一次（探成功才缓存）——省一次 exec。"""
        stub = self._stub(probe_output=PROBE_OPT_CONDA)
        first = judgemod.probe_container_conda("c-cache")
        second = judgemod.probe_container_conda("c-cache")
        self.assertEqual(len(stub.probe_calls()), 1, stub.argv_texts())
        self.assertEqual(first["activate"], second["activate"])

    def test_forgotten_layout_is_probed_again(self):
        """容器重建／收编 → 旧探测结果作废（现探现铺软链）。"""
        stub = self._stub(probe_output=PROBE_OPT_CONDA)
        judgemod.probe_container_conda("c-rebuilt")
        judgemod.forget_conda_layout("c-rebuilt")
        judgemod.probe_container_conda("c-rebuilt")
        self.assertEqual(len(stub.probe_calls()), 2, stub.argv_texts())


class ProbeShellSemanticsTest(CondaProbeBase):
    """⓪′ 探测命令的**真 shell 语义**（跑真 bash；不连真容器）。

    这一组不靠字符串认账——**把探测命令原样丢给 bash**，对着临时目录里的
    假镜像根跑一遍，看它到底探出什么、软链到底铺没铺。
    """

    def _roots(self, td: Path) -> tuple[str, str]:
        """造两个假根（官方根 ＋ /opt/conda 形），返回 (官方根, 退路根)。"""
        official = td / "miniconda3"
        fallback = td / "conda"
        for root in (official, fallback):
            (root / "bin").mkdir(parents=True, exist_ok=True)
            (root / "bin" / "activate").write_text("# activate\n", encoding="utf-8")
        return str(official), str(fallback)

    def _run(self, roots: tuple[str, str]) -> str:
        """把探测命令原样丢给 bash（真 shell），回读输出。"""
        cmd = judgemod.conda_probe_cmd(roots)
        proc = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True,
                              timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_real_shell_prefers_official_root_and_adds_no_symlink(self):
        """⓪′-a 两个根都在 → 探出**官方根**，且**不铺**软链（不重复造形状）。"""
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            roots = self._roots(td)
            out = self._run(roots)
            self.assertIn(f"{judgemod.CONDA_PROBE_MARK} ROOT={roots[0]}", out)
            self.assertFalse(Path(roots[0]).is_symlink(),
                             "官方根本来就在，不该被换成软链")

    def test_real_shell_falls_back_to_second_root_and_lays_symlink(self):
        """⓪′-b 只有退路根 → 探出退路根，并**铺出**官方路径的软链。"""
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            roots = self._roots(td)
            (Path(roots[0]) / "bin" / "activate").unlink()
            (Path(roots[0]) / "bin").rmdir()
            Path(roots[0]).rmdir()
            out = self._run(roots)
            self.assertIn(f"{judgemod.CONDA_PROBE_MARK} ROOT={roots[1]}", out)
            # 软链铺出来了 ⇒ 卷面里的官方原文（`source <官方根>/bin/activate`）可用。
            self.assertTrue(Path(roots[0]).is_symlink())
            self.assertEqual(os.readlink(roots[0]), roots[1])
            self.assertTrue((Path(roots[0]) / "bin" / "activate").is_file())

    def test_real_shell_reports_python_path(self):
        """⓪′-c python 路径也探（`envs/testbed/bin/python` 可执行才认）。"""
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            roots = self._roots(td)
            py = Path(roots[1]) / "envs" / "testbed" / "bin"
            py.mkdir(parents=True, exist_ok=True)
            (py / "python").write_text("#!/bin/sh\n", encoding="utf-8")
            (py / "python").chmod(0o755)
            out = self._run(roots)
            self.assertIn(f"{judgemod.CONDA_PROBE_MARK} PY={py / 'python'}", out)

    def test_real_shell_without_any_conda_prints_nothing(self):
        """⓪′-d 一个 conda 都没有 → **什么都不打印**（调用方退回官方路径）。"""
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            roots = (str(td / "none1"), str(td / "none2"))
            out = self._run(roots)
            self.assertNotIn(judgemod.CONDA_PROBE_MARK, out)


# ══════════════════════════════════════════════════════════════════════
# ①②③ 判卷命令生成：探测生效 ／ 逐字节回归 ／ 前置不动
# ══════════════════════════════════════════════════════════════════════

class JudgeCommandShapeTest(CondaProbeBase):
    """①②③ 判卷侧命令生成。"""

    def test_official_cmd_on_opt_conda_only_image(self):
        """① 镜像只有 /opt/conda → 激活段用 /opt/conda（**不再含不存在的路径**）。"""
        layout = self._layout(PROBE_OPT_CONDA, "c-opt-conda")
        cmd = judgemod._container_official_cmd(OFFICIAL_CMD, conda=layout)
        self.assertEqual(
            cmd,
            "source /opt/conda/bin/activate && conda activate testbed "
            "&& cd /testbed && pytest -rA pkg/tests/test_a.py")
        self.assertNotIn("/opt/miniconda3", cmd)

    def test_official_cmd_on_both_paths_image_is_byte_identical(self):
        """①′ 两个路径都有 → 命令与改前**逐字节相同**（Verified 回归）。"""
        layout = self._layout(PROBE_BOTH, "c-both")
        cmd = judgemod._container_official_cmd(OFFICIAL_CMD, conda=layout)
        self.assertEqual(
            cmd,
            "source /opt/miniconda3/bin/activate && conda activate testbed "
            "&& cd /testbed && pytest -rA pkg/tests/test_a.py")

    def test_official_cmd_without_probe_is_byte_identical(self):
        """①″ 没探（老调用形）→ **逐字节不变**（默认就是官方路径）。"""
        cmd = judgemod._container_official_cmd(OFFICIAL_CMD)
        self.assertEqual(
            cmd,
            "source /opt/miniconda3/bin/activate && conda activate testbed "
            "&& cd /testbed && pytest -rA pkg/tests/test_a.py")

    def test_python_path_three_level_fallback(self):
        """② python 三级退：官方 → /opt/conda → PATH 上的 python。"""
        official = judgemod._container_pytest_cmd(
            "pkg/tests/test_a.py::test_one",
            conda=judgemod.parse_conda_layout(PROBE_BOTH))
        self.assertTrue(
            official.startswith(f'P={OFFICIAL_PYTHON}; [ -x "$P" ] || '
                                'P="$(command -v python)"; '),
            official)

        fallback = judgemod._container_pytest_cmd(
            "pkg/tests/test_a.py::test_one",
            conda=judgemod.parse_conda_layout(PROBE_OPT_CONDA))
        self.assertTrue(
            fallback.startswith('P=/opt/conda/envs/testbed/bin/python; '
                                '[ -x "$P" ] || P="$(command -v python)"; '),
            fallback)

        # 再不在 → 退 PATH（这一级退路是**既有**的 shell 逻辑，不许被改没）。
        neither = judgemod._container_pytest_cmd(
            "pkg/tests/test_a.py::test_one",
            conda=judgemod.parse_conda_layout(""))
        self.assertIn('|| P="$(command -v python)"', neither)

    def test_prelude_path_is_byte_identical(self):
        """③ 卷面自带前置 → 整条命令**逐字节不变**（前置是卷面原文）。"""
        prelude = ("source /opt/miniconda3/bin/activate "
                   "&& conda activate testbed && cd /testbed")
        layout = self._layout(PROBE_OPT_CONDA, "c-prelude")
        cmd = judgemod._container_official_cmd(OFFICIAL_CMD, prelude=prelude,
                                                conda=layout)
        self.assertEqual(cmd, f"{prelude} && pytest -rA pkg/tests/test_a.py")


# ══════════════════════════════════════════════════════════════════════
# ④ 端到端（判卷）：探到的路径真的进了容器内命令 ＋ 账上留痕
# ══════════════════════════════════════════════════════════════════════

class JudgeEndToEndTest(CondaProbeBase):
    """④ 判卷端到端（假 docker；零真容器）。"""

    def test_judge_uses_probed_conda_on_opt_conda_only_image(self):
        """④ 镜像只有 /opt/conda → 容器内命令的激活段是 /opt/conda。"""
        stub = self._stub(probe_output=PROBE_OPT_CONDA, output=PYTEST_RA_OUTPUT)
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        command = self._official_exec(stub)[-1]
        self.assertTrue(command.startswith(
            "source /opt/conda/bin/activate && conda activate testbed "
            "&& cd /testbed && "), command)
        self.assertNotIn("/opt/miniconda3", command)
        self.assertEqual(out["verdict"], "pass", out.get("reason"))

    def test_judge_on_both_paths_image_is_byte_identical(self):
        """④′ 镜像两个路径都有 → 容器内命令与改前**逐字节相同**（Verified 回归）。"""
        stub = self._stub(probe_output=PROBE_BOTH, output=PYTEST_RA_OUTPUT)
        judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        command = self._official_exec(stub)[-1]
        self.assertEqual(
            command,
            "source /opt/miniconda3/bin/activate && conda activate testbed "
            "&& cd /testbed && pytest -rA pkg/tests/test_a.py")

    def test_judge_probe_failure_keeps_legacy_command(self):
        """④″ 探测失败 → 命令退回官方路径（**逐字节不变**，不因探测坏掉整局）。"""
        stub = self._stub(probe_output="", probe_returncode=1,
                          output=PYTEST_RA_OUTPUT)
        judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        command = self._official_exec(stub)[-1]
        self.assertEqual(
            command,
            "source /opt/miniconda3/bin/activate && conda activate testbed "
            "&& cd /testbed && pytest -rA pkg/tests/test_a.py")

    def test_judge_records_conda_layout(self):
        """④‴ 判卷结果记账 `conda_layout`（跑完看得出用的哪条路径）。"""
        self._stub(probe_output=PROBE_OPT_CONDA, output=PYTEST_RA_OUTPUT)
        out = judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        layout = out.get("conda_layout") or {}
        self.assertEqual(layout.get("root"), "/opt/conda")
        self.assertTrue(layout.get("probed"))

    def test_judge_reprobes_after_container_rebuild(self):
        """④⑤ 同名容器重建 → **重新探**（新容器里没有那条软链）。"""
        stub = self._stub(probe_output=PROBE_OPT_CONDA, output=PYTEST_RA_OUTPUT)
        judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        judgemod.judge(_question(), None, patch_text=GOLD_PATCH)
        self.assertEqual(len(stub.probe_calls()), 2, stub.argv_texts())

    def test_per_node_path_uses_probed_python(self):
        """④⑤ 逐节点 pytest 路（卷面没官方命令）→ python 路径也按探测重写。"""
        stub = self._stub(probe_output=PROBE_OPT_CONDA, output="1 passed\n")
        q = _question()
        q["material"].pop("judge_test_cmd")
        judgemod.judge(q, None, patch_text=GOLD_PATCH)
        nodes = [c for c in stub.docker_calls
                 if c[1] == "exec" and "no:cacheprovider" in c[-1]]
        self.assertTrue(nodes, stub.argv_texts())
        for call in nodes:
            self.assertTrue(call[-1].startswith(
                "P=/opt/conda/envs/testbed/bin/python; "), call[-1])

    def test_prelude_carrying_volume_is_byte_identical_and_shimmed(self):
        """④⑥ astropy 形：卷面前置带官方路径 → 命令**逐字节不变**，靠软链兼容。

        卷面里的 `source /opt/miniconda3/bin/activate` 是**官方 harness 原文**
        （本单**不改卷面**）——命令整条逐字节照旧；能不能跑，取决于判卷器在
        容器里铺的那条兼容软链（`/opt/miniconda3 → /opt/conda`）。
        """
        prelude = ("source /opt/miniconda3/bin/activate "
                   "&& conda activate astropy && cd /testbed")
        stub = self._stub(probe_output=PROBE_OPT_CONDA, output=PYTEST_RA_OUTPUT)
        q = _question(material={"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH,
                                "judge_test_cmd": OFFICIAL_CMD,
                                "judge_env_prelude": prelude})
        judgemod.judge(q, None, patch_text=GOLD_PATCH)
        command = self._official_exec(stub)[-1]
        self.assertEqual(command, f"{prelude} && {OFFICIAL_CMD}")
        # 软链是判卷器在容器里铺的（命令里带条件 ln）→ 卷面原文不改也能跑。
        probes = stub.probe_calls()
        self.assertEqual(len(probes), 1, stub.argv_texts())
        self.assertIn("ln -sfn", probes[0][-1])
        # 探测在官方命令**之前**跑（软链得先铺好）。
        self.assertLess(stub.docker_calls.index(probes[0]),
                        stub.docker_calls.index(self._official_exec(stub)))


# ══════════════════════════════════════════════════════════════════════
# ⑤ runner 侧：同款两例 ＋ python 路径 ＋ 前置逐字节不变 ＋ 端到端
# ══════════════════════════════════════════════════════════════════════

class RunnerCommandShapeTest(CondaProbeBase):
    """⑤ 工人跑测侧命令生成。"""

    def test_runner_official_cmd_on_opt_conda_only_image(self):
        """⑤ 镜像只有 /opt/conda → `CONTAINER_CONDA_ACTIVATE` 同款退 /opt/conda。"""
        layout = self._layout(PROBE_OPT_CONDA, "r-opt-conda")
        cmd = runnermod.container_test_command(_question(), "", conda=layout)
        self.assertEqual(
            cmd,
            "source /opt/conda/bin/activate && conda activate testbed "
            "&& cd /testbed && pytest -rA pkg/tests/test_a.py")
        self.assertNotIn("/opt/miniconda3", cmd)

    def test_runner_official_cmd_on_both_paths_image_is_byte_identical(self):
        """⑤′ 两个路径都有 → 与改前**逐字节相同**（Verified 回归）。"""
        layout = self._layout(PROBE_BOTH, "r-both")
        cmd = runnermod.container_test_command(_question(), "", conda=layout)
        self.assertEqual(
            cmd,
            "source /opt/miniconda3/bin/activate && conda activate testbed "
            "&& cd /testbed && pytest -rA pkg/tests/test_a.py")

    def test_runner_official_cmd_without_probe_is_byte_identical(self):
        """⑤″ 没探（老调用形）→ **逐字节不变**。"""
        cmd = runnermod.container_test_command(_question(), "")
        self.assertEqual(
            cmd,
            "source /opt/miniconda3/bin/activate && conda activate testbed "
            "&& cd /testbed && pytest -rA pkg/tests/test_a.py")

    def test_runner_python_path_fallback(self):
        """⑤‴ runner 侧 python 路径也按探测重写（缺省式）。"""
        q = _question()
        q["material"].pop("judge_test_cmd")
        layout = self._layout(PROBE_OPT_CONDA, "r-py")
        cmd = runnermod.container_test_command(q, "test_one", conda=layout)
        self.assertTrue(
            cmd.startswith('P=/opt/conda/envs/testbed/bin/python; '
                           '[ -x "$P" ] || P="$(command -v python)"; '),
            cmd)

    def test_runner_prelude_path_is_byte_identical(self):
        """⑤⑤ 卷面自带前置 → 整条命令**逐字节不变**。"""
        prelude = ("source /opt/miniconda3/bin/activate "
                   "&& conda activate testbed && cd /testbed")
        q = _question(material={"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH,
                                "judge_test_cmd": OFFICIAL_CMD,
                                "judge_env_prelude": prelude})
        layout = self._layout(PROBE_OPT_CONDA, "r-prelude")
        cmd = runnermod.container_test_command(q, "", conda=layout)
        self.assertEqual(cmd, f"{prelude} && pytest -rA pkg/tests/test_a.py")

    def test_runner_run_tests_uses_probed_conda(self):
        """⑤⑥ 端到端：run_tests 容器内命令用的是**探到的**路径。"""
        stub = self._stub(probe_output=PROBE_OPT_CONDA, output="1 passed\n")
        with tempfile.TemporaryDirectory() as td:
            runnermod.run_tests_in_container(
                "sih-session-b25-probe", Path(td), "",
                question=_question(), selector="pkg/tests/test_a.py::test_one")
        execs = [c for c in stub.docker_calls if c[1] == "exec"]
        self.assertTrue(execs, stub.argv_texts())
        command = execs[-1][-1]
        self.assertTrue(command.startswith(
            "source /opt/conda/bin/activate && conda activate testbed "
            "&& cd /testbed && "), command)
        self.assertNotIn("/opt/miniconda3", command)

    def test_runner_prelude_volume_is_byte_identical_and_shimmed(self):
        """⑤⑦ 卷面前置带官方路径 → 命令**逐字节不变**，软链在探测那一步铺。"""
        prelude = ("source /opt/miniconda3/bin/activate "
                   "&& conda activate astropy && cd /testbed")
        q = _question(material={"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH,
                                "judge_test_cmd": OFFICIAL_CMD,
                                "judge_env_prelude": prelude})
        stub = self._stub(probe_output=PROBE_OPT_CONDA, output="1 passed\n")
        with tempfile.TemporaryDirectory() as td:
            runnermod.run_tests_in_container(
                "sih-session-b25-prelude", Path(td), "",
                question=q, selector="")
        execs = [c for c in stub.docker_calls if c[1] == "exec"]
        self.assertTrue(execs, stub.argv_texts())
        self.assertEqual(execs[-1][-1], f"{prelude} && {OFFICIAL_CMD}")
        self.assertEqual(len(stub.probe_calls()), 1, stub.argv_texts())
        self.assertIn("ln -sfn", stub.probe_calls()[0][-1])


if __name__ == "__main__":
    unittest.main()

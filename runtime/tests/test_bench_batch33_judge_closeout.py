"""批㉝「判卷收尾二」：判卷路五个既有缺口＋max_tokens 清尾。

**工单**：`WORKORDER-b33.md`。**裁定依据（不变）**：
  * 「这都是机器故障，加一个探针检测就好了啊。」——探针口径延续批㉛：分类住
    数据件（`failure-class.toml`），**码里零字面量**；
  * 「我们只有这么一个 max tokens 的配置选项，其他所有的 max tokens 不应该有，
    也不能有。」——第⑤条清尾（参数整个撤掉，不是改成 0）；
  * 判卷失败五类闭集（env／collect／judged／not_found／machine）与
    `counts_as_failed` 全局语义**不许静默改**（③只做表内细分）。

**六件事（本件逐条对表）**：
  ① **安静模式假阴性**（做对了判没对）：`pytest -q` 这类**不报逐节点结果行**的
     形制，测试**全过**也判 not_found＝没过。修法：认得出安静模式总结行＋没有
     节点行 → 总结失败数＝0 ⇒ 正在判的节点按**全过**判；失败数＞0 ⇒ **fail-closed
     判失败**，理由写明「安静模式无法归节点」（不许凭空挑一个节点背锅）。
     现行 `-rA`（有节点行）路**不许变**。
  ② **起容器失败／官方测试补丁打不上，不出成绩行**：补上**带分类标签**的成绩行
     （分类册现有条目，**不许开第六类**）。
  ③ **A 类：坏补丁被「收集类」放过**：收集崩若与**补丁自身改动**有关 → 改判
     **真判**（计失败）；环境真缺包 → 照旧环境类。机械判据（判卷零 LLM）。
  ④ **D 类：本地路「判定过、理由没过」**：被跳过的节点**不得计「过」**；该题整体
     判定按**剩余节点**如实算；判定与理由必须一致。
  ⑤ **max_tokens 清尾**：引擎侧模型输出上限的参数与常量**整个删除**（不是改成
     0），调用点全部适配；会计路白名单照旧。
  ⑥ **逐节点路单次 exec 的半路死**：单次 exec 无总结行＋rc≠0＋输出内有**已识别
     的节点结果行** → 半路死 → machine（与官方路跨 exec 的半路死同一形状，口径
     一致归并）；判据①（认得出总结行→永不 machine）优先级照旧。

**考题数**：本件 **26 道**，全 mock（假 docker／假 `_run`，不连真 docker）。

跑法：cd <runtime> && PYTHONPATH=. python3 -m unittest discover -s tests \
    -p "test_bench_batch33_judge_closeout.py" -v
"""
from __future__ import annotations

import re
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(ROOT))

from bench import judge as judgemod          # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 卷面里的两个 F2P 节点＋一个回归节点（假名——零题目知识）。
NODES = ["pkg/tests/test_a.py::test_one", "pkg/tests/test_a.py::test_two"]
P2P_NODE = "pkg/tests/test_a.py::test_regress"
OFFICIAL_CMD = "pytest -rA pkg/tests/test_a.py"

#: 判卷用的假 conda 布局（给了它就不必再探一次）。
CONDA = {"root": "/opt/conda",
         "activate": "source /opt/conda/bin/activate && conda activate testbed",
         "python": "/opt/conda/envs/testbed/bin/python", "probed": True}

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
#: **坏补丁**：把被测符号 `helper` 删了（③红臂的补丁形态）。
BAD_PATCH = (
    "diff --git a/pkg/mod.py b/pkg/mod.py\n"
    "--- a/pkg/mod.py\n"
    "+++ b/pkg/mod.py\n"
    "@@ -1,3 +1,2 @@\n"
    " def f():\n"
    "-def helper():\n"
    "-    return 7\n"
)
#: 与补丁**无关**的补丁（③蓝臂：收集崩不是它造成的）。
OTHER_PATCH = (
    "diff --git a/pkg/other.py b/pkg/other.py\n"
    "--- a/pkg/other.py\n"
    "+++ b/pkg/other.py\n"
    "@@ -1,1 +1,1 @@\n"
    "-X = 1\n"
    "+X = 2\n"
)
TEST_PATCH = (
    "diff --git a/pkg/tests/test_a.py b/pkg/tests/test_a.py\n"
    "--- a/pkg/tests/test_a.py\n"
    "+++ b/pkg/tests/test_a.py\n"
    "@@ -0,0 +1,3 @@\n"
    "+def test_one():\n"
    "+    assert True\n"
)

# —— pytest 形制 ——
#: `-rA`（**有节点行**）：现行路——回归对照。
RA_PASS = ("pkg/tests/test_a.py::test_one PASSED\n"
           "pkg/tests/test_a.py::test_two PASSED\n"
           "3 passed in 0.01s\n")
RA_FAIL = ("pkg/tests/test_a.py::test_one PASSED\n"
           "pkg/tests/test_a.py::test_two FAILED\n"
           "FAILED pkg/tests/test_a.py::test_two - AssertionError: assert 0 == 1\n"
           "1 failed, 1 passed in 0.01s\n")
#: **安静模式**（`-q`：只有计数行，**没有节点行**）。
Q_PASS = ".. [100%]\n2 passed in 0.01s\n"
Q_PARTIAL = "F. [100%]\n1 failed, 1 passed in 0.01s\n"
Q_FAIL = "FF [100%]\n2 failed in 0.01s\n"
#: 收集崩（总结行是 `1 error in 0.02s`——**不是**安静模式形制）。
COLLECT_CRASH = ("/testbed/pkg/mod.py:1: in <module>\n"
                 "E   ModuleNotFoundError: No module named 'foo'\n"
                 "ERROR collecting pkg/tests/test_a.py\n"
                 "1 error in 0.02s\n")
#: **坏补丁造成的收集崩**：补丁删了 `helper`，测试 import 它 → 导不进来。
COLLECT_PATCH_CRASH = (
    "ImportError: cannot import name 'helper' from 'pkg.mod'\n"
    "ERROR collecting pkg/tests/test_a.py\n"
    "1 error in 0.02s\n"
)
#: 收集崩**崩在补丁动过的文件上**（traceback 指向那个文件）。
COLLECT_IN_PATCHED_FILE = (
    'File "/testbed/pkg/mod.py", line 3, in <module>\n'
    "    import missing_helper\n"
    "ModuleNotFoundError: No module named 'missing_helper'\n"
    "ERROR collecting pkg/tests/test_a.py\n"
    "1 error in 0.02s\n"
)
#: 环境真缺包（装包步失败）→ 环境类（照旧，不许被③抢走）。
ENV_MISSING_PKG = ("error: subprocess-exited-with-error\n"
                   "Could not install packages due to an OSError\n")
#: 半路死（单次 exec 里已打出别的节点结果行，**没有总结行**）。
HALF_RA = "pkg/tests/test_a.py::test_one PASSED\n"

#: 扫描面的三个基目录（工单的扫尾口径）。
SCAN_BASES = ("runtime", "py", "core")


def _git_ls_files(repo: Path, extra: list[str], bases: tuple[str, ...]) -> list[str]:
    """跑一条 `git ls-files`（cwd＝仓根）→ 仓根相对路径清单。

    判不出来（git 不在／不是仓／命令失败）→ **抛**——不许默认放行：扫描面判不
    出来＝红（本仓纪律：缺件即红，不跳过不默认）。
    """
    cmd = ["git", "ls-files", "-z", *extra, "--", *bases]
    proc = subprocess.run(cmd, cwd=str(repo), capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"git ls-files 失败（rc={proc.returncode}）：{proc.stderr.strip()}"
            "——扫描面判不出来＝红")
    return [rel for rel in proc.stdout.split("\0") if rel]


def _scan_surface(repo: Path, bases: tuple[str, ...] = SCAN_BASES) -> list[Path]:
    """扫描面＝**非 gitignored** 的文件（机械判据：两条 `git ls-files`）。

    * `git ls-files` → **git 跟踪**的文件（**受控树**）——跟踪件**一律扫**
      （受控优先：哪怕它命中了忽略规则，也在跟踪清单里）；
    * `git ls-files --others --exclude-standard` → **未跟踪且未被忽略**的文件；
    * 两者合起来＝**除 gitignored 以外**的全部文件。gitignored 路径（`runtime/
      .sessions/` 等 scratch／生成物）按定义不在任何一份清单里 → 整个排除，
      不再越界裁定（批㊵：扫描面越界＝治名单外那 1 红）。

    覆盖面：受控树内的 offender **照红**（有牙）；漏面：gitignored 路径不再扫
    （本单的目的），代价是「刚生出来、还没进受控清单」的 scratch 也一并放过。
    """
    rels = set(_git_ls_files(repo, [], bases))
    rels |= set(_git_ls_files(repo, ["--others", "--exclude-standard"], bases))
    paths: list[Path] = []
    for base in bases:
        prefix = base + "/"
        paths.extend(sorted(repo / rel for rel in rels if rel.startswith(prefix)))
    return [p for p in paths if p.suffix in (".toml", ".json") and p.is_file()]


def _readings(**kw) -> dict:
    """一条 `_docker()` 读数（退出码／超时标志／输出）。"""
    base = {"returncode": 0, "timed_out": False, "output": "", "argv": []}
    base.update(kw)
    return base


def _attribution(patch_text: str) -> dict:
    """补丁 → 归因素材（动过的文件／词干／删掉的符号）。

    新码用执法面的助手（`judge.patch_attribution`）；**旧码没有它**——用测试里
    的等价实现兜着，好让考题在旧码上**断言红**而不是异常红（有牙要用）。
    """
    helper = getattr(judgemod, "patch_attribution", None)
    if helper is not None:
        return helper(patch_text)
    files: list[str] = []
    symbols: list[str] = []
    for line in str(patch_text or "").splitlines():
        if line.startswith("diff --git "):
            parts = line.split()
            if len(parts) >= 4:
                rel = parts[3][2:] if parts[3].startswith("b/") else parts[3]
                if rel not in files:
                    files.append(rel)
        elif line.startswith("-") and not line.startswith("---"):
            hit = re.match(r"^-\s*(?:async\s+)?(?:def|class)\s+"
                           r"([A-Za-z_][A-Za-z0-9_]*)", line)
            if hit and hit.group(1) not in symbols:
                symbols.append(hit.group(1))
    stems: list[str] = []
    for rel in files:
        stem = rel.rsplit("/", 1)[-1]
        if stem.endswith(".py"):
            stem = stem[:-3]
        if stem and stem not in stems:
            stems.append(stem)
    return {"files": files, "stems": stems, "symbols": symbols}


def _official_kwargs(attrib: dict | None) -> dict:
    """官方命令路的调用参数（**旧码没有** `patch_attrib` 形参——不传）。"""
    import inspect
    params = inspect.signature(judgemod._judge_docker_by_official_cmd).parameters
    if attrib is not None and "patch_attrib" in params:
        return {"patch_attrib": attrib}
    return {}


def run_official(readings: dict, *, nodes: list[str] | None = None,
                 p2p: list[str] | None = None,
                 patch_attrib: dict | None = None) -> tuple[dict, list]:
    """跑一遍**容器·官方命令路**（假 docker：注入读数）→ (判卷结果, 调用录)。"""
    calls: list = []

    def fake_docker(argv, **kwargs):
        calls.append(list(argv))
        out = dict(readings)
        out["argv"] = list(argv)
        return out

    original = judgemod._docker
    judgemod._docker = fake_docker
    try:
        out = judgemod._judge_docker_by_official_cmd(
            "c0ffee", OFFICIAL_CMD, list(nodes if nodes is not None else NODES),
            list(p2p or []), timeout=60, conda=CONDA,
            **_official_kwargs(patch_attrib))
    finally:
        judgemod._docker = original
    return out, calls


def _question(**over) -> dict:
    """一道 remote-docker＋nodes_pass 的卷（**无官方跑测命令**＝走逐节点路）。"""
    q = {
        "id": "demo/demo-1",
        "judge": {"gate": "nodes_pass", "fail_to_pass": list(NODES),
                  "pass_to_pass": [P2P_NODE]},
        "env": {"form": "remote-docker", "host": "siinfer",
                "image": "demo/sweb.eval.demo:latest"},
        "material": {"gold_patch": GOLD_PATCH, "test_patch": TEST_PATCH},
    }
    q.update(over)
    return q


def run_per_node(script: list[dict], *, question: dict | None = None,
                 patch_text: str = GOLD_PATCH) -> tuple[dict, list]:
    """跑一遍**容器·逐节点路**（假 docker：按剧本逐条回读数）。"""
    calls: list = []
    test_calls: list = []

    def fake_docker(argv, **kwargs):
        argv = list(argv)
        calls.append(list(argv))
        verb = argv[0] if argv else ""
        command = argv[-1] if argv else ""
        joined = " ".join(argv)
        ok = _readings(argv=argv)
        if verb in ("run", "rm"):
            return ok
        if verb == "cp" or "git apply" in command:
            return ok
        if "checkout --" in joined:
            return ok
        if judgemod.CONDA_PROBE_MARK in command:
            return ok
        if "pytest" not in command:
            return ok                      # 其余 exec（P0-6 镜像身份解析等）＝成功读数
        out = dict(script[min(len(test_calls), len(script) - 1)])
        out["argv"] = list(argv)
        test_calls.append(argv)
        return out

    original = judgemod._docker
    judgemod._docker = fake_docker
    try:
        out = judgemod.judge_docker_nodes(question or _question(),
                                          patch_text=patch_text, session_id="t1")
    finally:
        judgemod._docker = original
    return out, calls


def run_local(script: list[dict]) -> dict:
    """跑一遍**本地·逐节点路**（假 `_run`：按剧本逐条回读数）。"""
    calls: list = []

    def fake_run(argv, cwd, timeout, python=None):
        out = dict(script[min(len(calls), len(script) - 1)])
        calls.append(list(argv))
        out.setdefault("summary", [])
        return out

    original = judgemod._run
    judgemod._run = fake_run
    try:
        with mock.patch.object(judgemod, "Path", wraps=judgemod.Path):
            import tempfile
            with tempfile.TemporaryDirectory() as td:
                out = judgemod.judge_nodes(Path(td), list(NODES))
    finally:
        judgemod._run = original
    return out


def run_docker_preflight(*, start_reading: dict | None = None,
                          test_patch_reading: dict | None = None) -> dict:
    """跑一遍**容器·逐节点路**的**前置步**（起容器／打测试补丁）→ 判卷结果。

    前置步失败**不许抛异常**（②：出带分类标签的成绩行）。
    """
    def fake_docker(argv, **kwargs):
        argv = list(argv)
        verb = argv[0] if argv else ""
        command = argv[-1] if argv else ""
        joined = " ".join(argv)
        ok = _readings(argv=argv)
        if verb == "run":
            return dict(start_reading or ok)
        if verb in ("rm", "cp"):
            return ok
        if "git apply" in command and "test.patch" in joined:
            return dict(test_patch_reading or ok)
        if "git apply" in command:
            return ok
        if "checkout --" in joined:
            return ok
        if judgemod.CONDA_PROBE_MARK in command:
            return ok
        return _readings(returncode=0, timed_out=False, output="1 passed in 0.01s\n",
                         argv=argv)

    original = judgemod._docker
    judgemod._docker = fake_docker
    try:
        return judgemod.judge_docker_nodes(_question(), patch_text=GOLD_PATCH,
                                           session_id="t1")
    finally:
        judgemod._docker = original


# ══════════════════════════════════════════════════════════════════════
# ① 安静模式假阴性（做对了判没对）
# ══════════════════════════════════════════════════════════════════════
class QuietModeTest(unittest.TestCase):
    """①：`-q` 这类**不报逐节点结果行**的形制（官方命令路）。"""

    def test_quiet_all_pass_is_pass(self):
        """①-1 **全过**的安静模式 → 判**过**（原来判 not_found＝没过＝假阴性）。"""
        out, _calls = run_official(_readings(returncode=0, output=Q_PASS))
        self.assertEqual(out["verdict"], "pass", out["reason"])
        self.assertEqual(out["failure_class"], "judged", out["reason"])
        self.assertEqual([r["status"] for r in out["nodes"]], ["passed", "passed"])
        self.assertEqual(out["passed"], 2)

    def test_quiet_partial_fail_is_fail_closed(self):
        """①-2 **部分失败**的安静模式 → fail-closed 判失败，理由写明无法归节点。"""
        out, _calls = run_official(_readings(returncode=1, output=Q_PARTIAL))
        self.assertEqual(out["verdict"], "fail", out["reason"])
        self.assertEqual(out["failure_class"], "judged", out["reason"])
        self.assertIn("安静模式", out["reason"])
        self.assertIn("无法归节点", out["reason"])

    def test_quiet_all_fail_is_fail_closed(self):
        """①-3 **全失败**的安静模式 → fail-closed 判失败（不许凭空挑一个节点背锅）。"""
        out, _calls = run_official(_readings(returncode=1, output=Q_FAIL))
        self.assertEqual(out["verdict"], "fail", out["reason"])
        self.assertEqual(out["failure_class"], "judged", out["reason"])
        self.assertIn("无法归节点", out["reason"])
        # 不许只挑一个节点背锅：两个节点都记失败（形状行各自带说明）。
        self.assertEqual([r["status"] for r in out["nodes"]], ["failed", "failed"])

    def test_ra_path_unchanged(self):
        """①-4 **回归**：`-rA`（有节点行）路逐字节不变——缺节点仍是 not_found。"""
        out, _calls = run_official(_readings(returncode=0, output=RA_PASS))
        self.assertEqual(out["verdict"], "pass", out["reason"])
        self.assertEqual([r["status"] for r in out["nodes"]], ["passed", "passed"])
        out2, _c2 = run_official(_readings(returncode=1, output=RA_FAIL))
        self.assertEqual(out2["verdict"], "fail", out2["reason"])
        self.assertEqual(out2["failure_class"], "judged", out2["reason"])
        self.assertEqual([r["status"] for r in out2["nodes"]], ["passed", "failed"])

    def test_quiet_does_not_swallow_collect_crash(self):
        """①-5 **不许误伤收集崩**：`1 error in 0.02s` 不是安静模式 → 照旧收集类。"""
        out, _calls = run_official(_readings(returncode=1, output=COLLECT_CRASH))
        self.assertEqual(out["failure_class"], "collect", out["reason"])
        self.assertEqual(out["verdict"], "fail", out["reason"])

    def test_quiet_forms_live_in_data_file(self):
        """①-6 **形制表住数据件**（码里零字面量）：`[quiet]` 节在册子里。"""
        doc = tomllib.loads(
            (ROOT / "bench" / "failure-class.toml").read_text(encoding="utf-8"))
        self.assertIn("quiet", doc)
        self.assertTrue(doc["quiet"].get("forms"))
        self.assertTrue(doc["quiet"].get("note_all_pass"))
        self.assertTrue(doc["quiet"].get("note_failed"))


# ══════════════════════════════════════════════════════════════════════
# ② 起容器失败／官方测试补丁打不上——出带分类标签的成绩行
# ══════════════════════════════════════════════════════════════════════
class PreflightScoreRowTest(unittest.TestCase):
    """②：前置步失败**出成绩行**（带分类标签），不再只留一行异常。"""

    def test_container_start_failure_gives_labeled_row(self):
        """②-1 起容器失败（镜像不在）→ **不抛异常**，出**环境类**成绩行。"""
        try:
            out = run_docker_preflight(start_reading=_readings(
                returncode=125,
                output="Unable to find image 'demo/sweb.eval.demo:latest' locally\n"))
        except judgemod.JudgeError as exc:
            self.fail(f"起容器失败不许抛异常（要出带标签的成绩行）：{exc}")
        self.assertEqual(out["failure_class"], "machine", out["reason"])
        self.assertTrue(out["reason"].startswith("[machine] "), out["reason"])
        self.assertEqual(out["verdict"], "fail")

    def test_container_start_failure_env_shaped_is_env(self):
        """②-2 起容器失败（非机器故障形制）→ 册子 `[preflight]` 的条目（环境类）。"""
        try:
            out = run_docker_preflight(start_reading=_readings(
                returncode=1, output="could not start container: no such image\n"))
        except judgemod.JudgeError as exc:
            self.fail(f"起容器失败不许抛异常（要出带标签的成绩行）：{exc}")
        self.assertEqual(out["failure_class"], "env", out["reason"])
        self.assertTrue(out["reason"].startswith("[env] "), out["reason"])
        self.assertIn("判卷没发生", out["reason"])

    def test_test_patch_failure_gives_labeled_row(self):
        """②-3 官方测试补丁打不上 → **不抛异常**，出**环境类**成绩行（不计失败）。"""
        try:
            out = run_docker_preflight(test_patch_reading=_readings(
                returncode=1, output="error: patch failed: pkg/tests/test_a.py:1\n"))
        except judgemod.JudgeError as exc:
            self.fail(f"测试补丁打不上不许抛异常（要出带标签的成绩行）：{exc}")
        self.assertEqual(out["failure_class"], "env", out["reason"])
        self.assertTrue(out["reason"].startswith("[env] "), out["reason"])
        self.assertEqual(out["verdict"], "fail")

    def test_preflight_rows_are_not_counted_as_model_failure(self):
        """②-4 前置步失败的类**不计**「验收节点没过」（全局语义不许翻转）。"""
        spec = judgemod.load_failure_class_spec()
        for key in ("container_start", "test_patch"):
            klass = spec["preflight"][key]["class"]
            self.assertFalse(spec["counts_as_failed"][klass],
                             f"{key} 的类 {klass} 不许计失败")


# ══════════════════════════════════════════════════════════════════════
# ③ A 类：坏补丁被「收集类」放过 → 改判真判
# ══════════════════════════════════════════════════════════════════════
class CollectAttributionTest(unittest.TestCase):
    """③：收集崩若与**补丁自身改动**有关 → 改判（计失败）；否则照旧。

    2026-12 裁定批：改判落点从 `judged`（批㉝③旧落点）换 **`patch_error`**——
    工人补丁弄崩收集＝**模型的问题**，自成一桶（新类闭集末尾追加）；机械判据
    三形制与「计失败」（counts_as_failed=true）的口径**一字不动**。
    """

    def test_bad_patch_collect_crash_is_judged(self):
        """③-1 **红臂**：坏补丁删了被测符号 → 收集崩改判 **patch_error**（计失败）。"""
        attrib = _attribution(BAD_PATCH)
        out, _calls = run_official(
            _readings(returncode=1, output=COLLECT_PATCH_CRASH),
            patch_attrib=attrib)
        self.assertEqual(out["failure_class"], "patch_error", out["reason"])
        self.assertEqual([r["failure_class"] for r in out["nodes"]],
                         ["patch_error", "patch_error"])

    def test_collect_crash_in_patched_file_is_judged(self):
        """③-2 **红臂**（另一条机械判据）：崩在**补丁动过的文件**上 → patch_error。"""
        attrib = _attribution(GOLD_PATCH)
        out, _calls = run_official(
            _readings(returncode=1, output=COLLECT_IN_PATCHED_FILE),
            patch_attrib=attrib)
        self.assertEqual(out["failure_class"], "patch_error", out["reason"])

    def test_unrelated_collect_crash_stays_collect(self):
        """③-3 **蓝臂**：收集崩与补丁无关 → 照旧**收集类**（全局语义不许翻转）。"""
        attrib = _attribution(OTHER_PATCH)
        out, _calls = run_official(
            _readings(returncode=1, output=COLLECT_CRASH),
            patch_attrib=attrib)
        self.assertEqual(out["failure_class"], "collect", out["reason"])

    def test_env_missing_package_stays_env(self):
        """③-4 **蓝臂**：环境真缺包 → 照旧**环境类**（不许被③抢走）。"""
        attrib = _attribution(GOLD_PATCH)
        out, _calls = run_official(
            _readings(returncode=1, output=ENV_MISSING_PKG),
            patch_attrib=attrib)
        self.assertEqual(out["failure_class"], "env", out["reason"])

    def test_attribution_table_lives_in_data_file(self):
        """③-5 **表内细分**住数据件（码里零字面量）：`[collect.attribution]` 在册。"""
        doc = tomllib.loads(
            (ROOT / "bench" / "failure-class.toml").read_text(encoding="utf-8"))
        self.assertIn("collect", doc)
        self.assertIn("attribution", doc["collect"])
        self.assertIn(doc["collect"]["attribution"]["class"],
                      doc["classes"]["names"])

    def test_global_counts_as_failed_unchanged(self):
        """③-6 **全局语义不许翻转**：env／collect／machine 仍**不计**失败。"""
        spec = judgemod.load_failure_class_spec()
        self.assertFalse(spec["counts_as_failed"]["env"])
        self.assertFalse(spec["counts_as_failed"]["collect"])
        self.assertFalse(spec["counts_as_failed"]["machine"])
        self.assertTrue(spec["counts_as_failed"]["judged"])


# ══════════════════════════════════════════════════════════════════════
# ④ D 类：本地路「判定过、理由没过」
# ══════════════════════════════════════════════════════════════════════
class SkippedNodeSemanticsTest(unittest.TestCase):
    """④：被跳过的节点不得计「过」；判定与理由必须一致。"""

    def test_one_skipped_one_passed(self):
        """④-1 跳过 1 个（另一个真过）→ 判定按**剩余节点**＝过；理由不许写没过。"""
        out = run_local([_readings(returncode=0, output="1 skipped in 0.01s\n"),
                         _readings(returncode=0, output="1 passed in 0.01s\n")])
        self.assertEqual(out["verdict"], "pass", out["reason"])
        self.assertNotIn("验收节点没过", out["reason"])
        self.assertIn("跳过", out["reason"])
        self.assertEqual(out["passed"], 1, "跳过的节点不得计「过」")

    def test_all_skipped(self):
        """④-2 **全部跳过** → 不得判过（没有节点真跑起来）→ fail-closed。"""
        out = run_local([_readings(returncode=0, output="1 skipped in 0.01s\n"),
                         _readings(returncode=0, output="1 skipped in 0.01s\n")])
        self.assertEqual(out["verdict"], "fail", out["reason"])
        self.assertIn("跳过", out["reason"])
        self.assertEqual(out["passed"], 0)

    def test_verdict_and_reason_agree(self):
        """④-3 **判定与理由必须一致**：判过就不许在理由里说没过（反向亦然）。"""
        for script in ([_readings(returncode=0, output="1 skipped in 0.01s\n"),
                        _readings(returncode=0, output="1 passed in 0.01s\n")],
                       [_readings(returncode=0, output="1 skipped in 0.01s\n"),
                        _readings(returncode=0, output="1 skipped in 0.01s\n")],
                       [_readings(returncode=1, output="1 failed in 0.01s\n"),
                        _readings(returncode=0, output="1 passed in 0.01s\n")]):
            out = run_local(script)
            reason = str(out["reason"] or "")
            if out["verdict"] == "pass":
                self.assertNotIn("验收节点没过", reason,
                                 f"判过却写没过：{reason}")
                self.assertNotIn("全被跳过", reason, reason)
            else:
                self.assertTrue("验收节点没过" in reason or "全被跳过" in reason,
                                f"判不过却没说为什么：{reason}")


# ══════════════════════════════════════════════════════════════════════
# ⑥ 逐节点路：单次 exec 内的半路死
# ══════════════════════════════════════════════════════════════════════
class SingleExecHalfwayTest(unittest.TestCase):
    """⑥：单次 exec 自己 rc≠0＋输出里有已识别的节点结果行 → 半路死 → machine。"""

    def test_single_exec_halfway_shapes_are_machine(self):
        """⑥-1 四道场景台（killed／segv／fatal／bare）→ machine。"""
        cases = {
            "killed": HALF_RA + "Killed\n",
            "segv": HALF_RA + "Segmentation fault (core dumped)\n",
            "fatal": HALF_RA + "Fatal Python error: Segmentation fault\n",
            "bare": HALF_RA,
        }
        for name, text in cases.items():
            with self.subTest(case=name):
                out, _calls = run_per_node([_readings(returncode=1, output=text)])
                self.assertEqual(out["failure_class"], "machine",
                                 f"{name}: {out['reason']}")

    def test_single_exec_no_result_line_stays_text_fallback(self):
        """⑥-2 **单次 exec 无进度行＋rc=1** → 照旧走文本兜底口径（不是半路死）。"""
        out, _calls = run_per_node([_readings(returncode=1, output="Killed\n")])
        self.assertNotEqual(out["failure_class"], "machine", out["reason"])

    def test_summary_line_still_never_machine(self):
        """⑥-3 **判据①优先级照旧**：认得出总结行 → 永不 machine。"""
        out, _calls = run_per_node(
            [_readings(returncode=1, output="pkg/tests/test_a.py::test_one FAILED\n"
                                            "1 failed in 0.01s\n")])
        self.assertNotEqual(out["failure_class"], "machine", out["reason"])

    def test_official_road_halfway_still_machine(self):
        """⑥-4 **回归**：官方路跨 exec 的半路死仍 machine（一个字不许动）。"""
        out, _calls = run_official(_readings(returncode=1, output=HALF_RA))
        self.assertEqual(out["failure_class"], "machine", out["reason"])

    def test_machine_rows_are_not_counted_as_model_failure(self):
        """⑥-5 机器故障**不计**「验收节点没过」（全局语义不许翻转）。"""
        out, _calls = run_per_node([_readings(returncode=1, output=HALF_RA + "Killed\n")])
        self.assertEqual(out["failure_class"], "machine", out["reason"])
        self.assertNotIn("验收节点没过", out["reason"])


# ══════════════════════════════════════════════════════════════════════
# ⑤ max_tokens 清尾（引擎侧上限整个撤掉；会计路白名单照旧）
# ══════════════════════════════════════════════════════════════════════
class MaxTokensCleanupTest(unittest.TestCase):
    """⑤：引擎侧输出上限的参数与常量**整个删除**；会计路照旧。"""

    def test_fill_runner_has_no_max_tokens(self):
        """⑤-1 `py/chat_fill_runner.py`：**没有**上限常量，作业协议里**没有**该键。"""
        src = (PATHS.get("file_py_chat_fill_runner_py")).read_text(encoding="utf-8")
        self.assertNotIn("DEFAULT_MAX_TOKENS", src)
        self.assertNotIn("max_tokens", src)

    def test_local_bridge_generate_takes_prompt_only(self):
        """⑤-2 `runtime/bench/local_bridges.py`：桥的 `generate` **只收 prompt**。"""
        import inspect
        from bench import local_bridges
        sig = inspect.signature(local_bridges.FillCardBridge.generate)
        self.assertEqual(list(sig.parameters), ["self", "prompt"], str(sig))

    def test_local_bridge_request_carries_no_max_tokens(self):
        """⑤-3 本地桥发给子进程的作业**不含**上限键。"""
        src = (PATHS.get("runtime_bench") / "local_bridges.py").read_text(encoding="utf-8")
        self.assertNotIn("max_tokens", src)

    def test_bank_token_ledger_still_works(self):
        """⑤-4 **会计路白名单照旧**：`bank.toml [run].max_tokens` 仍在、缺省 0。"""
        from bench import bank
        doc = tomllib.loads((ROOT / "bench" / "bank.toml").read_text(encoding="utf-8"))
        self.assertIn("max_tokens", doc.get("run") or {})
        self.assertEqual(int((doc.get("run") or {}).get("max_tokens")), 0)
        self.assertIn("max_tokens", bank.RUN_FIELDS)

    def test_no_other_generation_cap_config(self):
        """⑤-5 **受控源树**内**只许** `bank.toml [run].max_tokens` 一处「限模型输出量」的键。

        扫描面（批㊵定）＝工单的扫尾口径（`runtime/`／`py/`／`core/`）里
        **非 gitignored** 的文件（git 跟踪清单 ∪ 未跟踪未忽略清单，两条
        `git ls-files`）——gitignored 路径（`runtime/.sessions/` 等 scratch／
        生成物）整个排除：它们不在受控清单里，扫了也不作数（扫描面越界＝治
        批㊲名单外那 1 红）。**受控树内的 offender 照红**（有牙，见 `_scan_surface`）。
        考题面（`runtime/tests/**` 的夹具与断言）不算命中。
        """
        gen_cap_keys = {"max_tokens", "fill_max_tokens", "max_output_tokens",
                        "max_completion_tokens", "generation_tokens"}
        allowed = {("runtime/bench/bank.toml", "max_tokens")}
        offenders = []
        for path in _scan_surface(REPO):
            rel = str(path.relative_to(REPO))
            if rel.startswith("runtime/tests/"):
                continue
            try:
                text = path.read_text(encoding="utf-8")
                doc = tomllib.loads(text) if path.suffix == ".toml" \
                    else __import__("json").loads(text)
            except Exception:                    # noqa: BLE001——坏件不算命中
                continue
            stack = [(doc, [])]
            while stack:
                node, path_keys = stack.pop()
                if isinstance(node, dict):
                    for key, value in node.items():
                        stack.append((value, path_keys + [str(key)]))
                elif isinstance(node, list):
                    for index, value in enumerate(node):
                        stack.append((value, path_keys + [str(index)]))
                elif isinstance(node, (int, float)) and not isinstance(node, bool):
                    key = path_keys[-1] if path_keys else ""
                    if key in gen_cap_keys and (rel, key) not in allowed:
                        offenders.append(f"{rel}:{'.'.join(path_keys)} = {node}")
        self.assertEqual(offenders, [], f"限模型输出量的键只许一处：{offenders}")


# ══════════════════════════════════════════════════════════════════════
# 纪律：闭集／形制表条数不许动
# ══════════════════════════════════════════════════════════════════════
class ClosedSetDisciplineTest(unittest.TestCase):
    """纪律：五类闭集的名字／顺序、`[[pattern]]` 条数、counts_as_failed 不许动。"""

    def test_names_and_order(self):
        """闭集的名字与顺序——既有类一个字不许动，新类只许末尾追加。
        （批㉛在末尾追加 machine；2026-12 裁定批在末尾追加 patch_error——
        工人补丁弄崩收集＝模型的问题，自成一桶。）"""
        spec = judgemod.load_failure_class_spec()
        self.assertEqual(spec["names"],
                         ["env", "collect", "judged", "not_found", "machine",
                          "patch_error"])

    def test_pattern_count_unchanged(self):
        """`[[pattern]]` 条数＝25（批㉗㉛基线；本单只加节，不加条目）。"""
        doc = tomllib.loads(
            (ROOT / "bench" / "failure-class.toml").read_text(encoding="utf-8"))
        self.assertEqual(len(doc.get("pattern") or []), 25)

    def test_labels_and_counts_unchanged(self):
        """标签与 counts_as_failed——既有类照旧（③只做表内细分）；
        2026-12 裁定批追加的 patch_error＝补丁致错、计失败（模型锅）。"""
        spec = judgemod.load_failure_class_spec()
        self.assertEqual(spec["labels"], {"env": "环境类", "collect": "收集类",
                                          "judged": "真判", "not_found": "找不到",
                                          "machine": "机器故障",
                                          "patch_error": "补丁致错"})
        self.assertEqual(spec["counts_as_failed"],
                         {"env": False, "collect": False, "judged": True,
                          "not_found": True, "machine": False,
                          "patch_error": True})

    def test_ran_and_catch_all_unchanged(self):
        """`ran`／`catch_all` 照旧。"""
        spec = judgemod.load_failure_class_spec()
        self.assertEqual(spec["ran"], "judged")
        self.assertEqual(spec["catch_all"], "not_found")


if __name__ == "__main__":
    unittest.main()

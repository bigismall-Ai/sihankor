"""批 22：任务类别抽象层（哪类任务用哪套计划／预算档／判据／工具集）。

本批只做**接缝**，不接新能力。覆盖：

  一 不指定任务类别 → 计划／预算档／判据与批 21 及以前一致（回归钉死）；
  二 `--task-class bugfix` → fix_bug_pre ＋ long_horizon_bugfix ＋ tests_pass；
  三 `bugfix_nodes` → nodes_pass，且节点选择器（SIH_TEST_SELECTOR）真生效；
  四 未知类别／未知 plan／未知 profile／未知 gate／未知字段 → PolicyError；
  五 `session.opened` 记 `task_class` 与 `gate`，sessions/state 也看得到；
  六 `command` 判据：true → pass、false → fail，且输出摘要进证据；
  七 判据注册表：未知判据名失败关闭。
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


from _control_env import CONTROL_ID  # noqa: E402
from sihruntime import gates as gatesmod  # noqa: E402
from sihruntime.cli import build_parser  # noqa: E402
from sihruntime.engine import Engine, fold  # noqa: E402
from sihruntime.policy import PolicyError, load_tasks  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

DEFAULT_TASKS = RUNTIME / "agents" / "tasks.toml"

#: 批 22 前的 session.opened 键集（旧面）。新批只许加 task_class／gate 两键。
OPENED_KEYS_BEFORE = {
    "task", "plan", "source", "base_commit", "branch", "arm",
    "ctx_schema", "ctx_profile", "constraints", "test_selector",
    "provider", "provider_base", "model",
}

AGENTS_WITH_PREFLIGHT = """\
[agent.writer]
charter = "写手：先看再改。"
provider = "scripted-writer"
model = "demo"
tools = ["read_file", "search", "git_status", "git_diff", "propose_patch"]
budget = { calls = 30, tokens = 300000, context_tokens = 12000 }
max_turns = 10

[agent.preflight]
charter = "预检工（零模型）：只跑一次 preflight。"
provider = "scripted-writer"
model = "demo"
tools = ["preflight", "intent_decompose"]
budget = { calls = 2, tokens = 100, context_tokens = 1000 }
max_turns = 1

[agent.writer_self]
charter = "自验工：既改又验。"
provider = "scripted-self"
model = "demo"
tools = ["read_file", "search", "git_status", "git_diff", "propose_patch", "run_tests",
         "report_verdict"]
budget = { calls = 40, tokens = 400000, context_tokens = 12000 }
max_turns = 12

[agent.applier]
charter = "落盘员：只落已批准的补丁。"
provider = "scripted-writer"
model = "demo"
tools = ["apply_patch", "git_tree", "git_commit", "git_rollback"]
budget = { calls = 8, tokens = 100, context_tokens = 1000 }
max_turns = 1

[agent.verifier]
charter = "验收员：只跑测试、只报告判定。"
provider = "scripted-verifier"
model = "demo"
tools = ["read_file", "run_tests", "report_verdict"]
budget = { calls = 20, tokens = 200000, context_tokens = 8000 }
max_turns = 6
"""

AGENTS_FINAL = """\
[agent.writer]
charter = "一句话交卷的写手（命令判据夹具）。"
provider = "test-b22-final"
model = "demo"
tools = ["read_file"]
budget = { calls = 5, tokens = 10000, context_tokens = 4000 }
max_turns = 2
"""

PLAN_CMD = """\
[plan.p]
description = "批 22 命令判据夹具"

[[plan.p.step]]
id = "investigate"
agent = "writer"
needs = []

[[plan.p.step]]
id = "verify"
agent = "writer"
needs = ["investigate"]
gate = "tests_pass"
"""

TASKS_CMD = """\
[task.cmd_ok]
description = "命令判据：真"
plan = "p"
profile = "default"
gate = "command"
command = "true"

[task.cmd_bad]
description = "命令判据：假"
plan = "p"
profile = "default"
gate = "command"
command = "false"
"""


class _FinalProvider:
    """不发工具，第一轮就 final（命令判据只关心退出码）。"""

    def complete(self, request: dict) -> dict:
        from sihruntime.providers import _final
        return _final("已交卷")


def _register_final():
    from sihruntime.providers import PROVIDERS
    PROVIDERS.setdefault("test-b22-final", _FinalProvider)


def _clean_env():
    for key in ("SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR", "SIH_TEST_PYTHON"):
        os.environ.pop(key, None)


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _make_repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")
    (repo / "calc.py").write_text(
        "def add(a, b):\n    return a - b\n\n\ndef sub(a, b):\n    return a - b\n",
        encoding="utf-8")
    (repo / "test_calc.py").write_text(
        "import unittest\n\nfrom calc import add, sub\n\n\n"
        "class TestCalc(unittest.TestCase):\n"
        "    def test_add(self):\n"
        "        self.assertEqual(add(2, 3), 5)\n\n"
        "    def test_sub(self):\n"
        "        self.assertEqual(sub(5, 3), 2)\n\n\n"
        "if __name__ == '__main__':\n    unittest.main()\n",
        encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本（含一个回归）")
    return repo


def _agents_with_preflight(tmp: Path) -> Path:
    path = tmp / "agents.toml"
    path.write_text(AGENTS_WITH_PREFLIGHT, encoding="utf-8")
    return path


def _run(tmp: Path, *, task_class: str = "", selector: str = "") -> tuple[Engine, str]:
    repo = _make_repo(tmp)
    agents = _agents_with_preflight(tmp)
    _clean_env()
    if selector:
        os.environ["SIH_TEST_SELECTOR"] = selector
    eng = Engine(tmp / "run", agents_path=agents, demo_src=repo)
    sid = eng.create("修复 add 函数", mode="control", control_id=CONTROL_ID,
                     task_class=task_class,
                     ctx=False)  # 本族钉「类别缺省不改旧字段」——装配默认开批后显式关，免翻键集
    return eng, sid


def _opened(eng: Engine, sid: str) -> dict:
    return next(ev["payload"] for ev in eng.session(sid).ledger.events
                if ev["type"] == "session.opened")


class DefaultUnchanged(unittest.TestCase):
    """一 不指定任务类别：旧行为逐字段不变（只许新增两键）。"""

    def setUp(self):
        _clean_env()

    def tearDown(self):
        _clean_env()

    def test_default_plan_profile_gate_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sid = _run(Path(tmp))
            st = eng.state(sid)
            opened = _opened(eng, sid)
            self.assertEqual(st["plan"], "fix_bug")
            self.assertEqual(opened["ctx_profile"], "long_horizon_bugfix")
            self.assertEqual(st["gate"]["gate"], "tests_pass")
            self.assertEqual(opened["task_class"], "")
            self.assertEqual(opened["gate"], "tests_pass")
            self.assertEqual(st["done"], "completed")
            # 账本面：旧键集一个不少、一个不多（批 22 两键＋批 23 三键：
            # exec_schema／allow_self_verify 与 29A 遗留的 tool_specs_source；
            # 批 48 两键：artifact_deadline_turn／max_turns_override；
            # B3 一键：fixture（真单／夹具单标记，缺省 false））。
            self.assertEqual(set(opened),
                             OPENED_KEYS_BEFORE | {"task_class", "gate",
                                                   "runtime_commit", "tool_specs_source",
                                                   "reasoning_effort",
                                                   "exec_schema", "allow_self_verify",
                                                   "control_ref",
                                                   "require_sign_for_effects",
                                                   "artifact_deadline_turn",
                                                   "max_turns_override",
                                                   # 审批凭据随 session.opened 冻结。
                                                   "approval_auth",
                                                   "approval_nonce",
                                                   # 批 81：本单用到哪些能力面。
                                                   "capabilities_used",
                                                   # B3：真单／夹具单标记。
                                                   "fixture",
                                                   # live3（2026-11-13）：催交提醒
                                                   # 起始轮（0＝关，缺省 1）。
                                                   "wrapup_nudge_turn"})
            self.assertEqual(opened["tool_specs_source"], "builtin")
            # 批 32：不指定类别且不设环境变量 → 档位空串（不设）。
            self.assertEqual(opened["reasoning_effort"], "")
            self.assertTrue(opened["exec_schema"].startswith("exec@ctl:"))
            self.assertEqual(opened["control_ref"], CONTROL_ID)
            self.assertFalse(opened["allow_self_verify"])
            # 旧证据面不变：tests_pass 不传 detail，证据 payload 不许多出键。
            for ev in st["evidence"]:
                self.assertNotIn("detail", ev)
                self.assertEqual(ev["claim"], "tests_pass")

    def test_default_changes_nothing_when_task_class_empty(self):
        """显式传空串与不传等价（命令行缺省值就是空串）。"""
        with tempfile.TemporaryDirectory() as tmp:
            eng, sid = _run(Path(tmp), task_class="")
            self.assertEqual(eng.state(sid)["plan"], "fix_bug")


class TaskClassResolution(unittest.TestCase):
    """二／三 类别解析与节点判据。"""

    def setUp(self):
        _clean_env()

    def tearDown(self):
        _clean_env()

    def test_bugfix_resolves_plan_profile_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sid = _run(Path(tmp), task_class="bugfix")
            st = eng.state(sid)
            opened = _opened(eng, sid)
            self.assertEqual(st["plan"], "fix_bug_pre")
            self.assertEqual(opened["ctx_profile"], "long_horizon_bugfix")
            self.assertEqual(opened["gate"], "tests_pass")
            self.assertEqual(st["gate"]["gate"], "tests_pass")
            self.assertEqual(st["done"], "completed")
            # 五：状态面与 sessions 面也看得到这两个字段。
            self.assertEqual(st["task_class"], "bugfix")
            self.assertEqual(st["gate_name"], "tests_pass")
            row = next(r for r in eng.sessions() if r["id"] == sid)
            self.assertEqual((row["task_class"], row["gate"]), ("bugfix", "tests_pass"))

    def test_bugfix_nodes_uses_selector_and_nodes_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sid = _run(Path(tmp), task_class="bugfix_nodes",
                            selector="test_calc.py::TestCalc::test_add")
            st = eng.state(sid)
            opened = _opened(eng, sid)
            self.assertEqual(opened["gate"], "nodes_pass")
            self.assertEqual(opened["test_selector"], "test_calc.py::TestCalc::test_add")
            self.assertEqual(st["gate"]["gate"], "nodes_pass")
            self.assertEqual(st["gate"]["verdict"], "pass")
            ev = st["evidence"][-1]
            self.assertEqual(ev["claim"], "nodes_pass")
            self.assertEqual(ev["detail"]["selector"], "test_calc.py::TestCalc::test_add")
            self.assertEqual(ev["detail"]["returncode"], 0)
            self.assertIn("summary", ev["detail"])

    def test_task_class_env_wired_by_cli(self):
        """环境变量 SIH_TASK 与 --task-class 同口径（cli 合并，命令行优先）。"""
        from sihruntime import cli
        with tempfile.TemporaryDirectory() as tmp:
            args = build_parser().parse_args(["--root", tmp, "run", "--task", "x"])
            os.environ["SIH_TASK"] = "bugfix"
            try:
                self.assertEqual(cli._engine(args).task_class, "bugfix")
                args = build_parser().parse_args(
                    ["--root", tmp, "run", "--task", "x", "--task-class", "bugfix_nodes"])
                self.assertEqual(cli._engine(args).task_class, "bugfix_nodes")
            finally:
                os.environ.pop("SIH_TASK", None)


class Rejects(unittest.TestCase):
    """四／七 未知类别、坏数据件、未知判据一律失败关闭。"""

    def setUp(self):
        _clean_env()

    def tearDown(self):
        _clean_env()

    def _load(self, body: str) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = Engine(tmp / "run")
            path = tmp / "tasks.toml"
            path.write_text(body, encoding="utf-8")
            return load_tasks(path, eng.plans, eng.ctx_profiles, gatesmod.gate_names())

    def test_unknown_task_class_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = Engine(Path(tmp) / "run")
            with self.assertRaises(PolicyError):
                eng.create("随便", task_class="no-such-class")

    def test_unknown_plan_rejected_at_load(self):
        with self.assertRaises(PolicyError):
            self._load('[task.x]\ndescription="x"\nplan="nope"\n'
                       'profile="default"\ngate="tests_pass"\n')

    def test_unknown_profile_rejected_at_load(self):
        with self.assertRaises(PolicyError):
            self._load('[task.x]\ndescription="x"\nplan="fix_bug"\n'
                       'profile="nope"\ngate="tests_pass"\n')

    def test_unknown_gate_rejected_at_load(self):
        with self.assertRaises(PolicyError):
            self._load('[task.x]\ndescription="x"\nplan="fix_bug"\n'
                       'profile="default"\ngate="nope"\n')

    def test_unknown_field_rejected_at_load(self):
        with self.assertRaises(PolicyError):
            self._load('[task.x]\ndescription="x"\nplan="fix_bug"\n'
                       'profile="default"\ngate="tests_pass"\nbonus=1\n')

    def test_command_gate_requires_command(self):
        with self.assertRaises(PolicyError):
            self._load('[task.x]\ndescription="x"\nplan="fix_bug"\n'
                       'profile="default"\ngate="command"\n')

    def test_unknown_gate_name_fails_closed(self):
        with self.assertRaises(PolicyError):
            gatesmod.evaluate("nope", Path("."), {}, {}, lambda selector=None: {})

    def test_cli_accepts_task_class(self):
        args = build_parser().parse_args(["run", "--task", "x", "--task-class", "bugfix"])
        self.assertEqual(args.task_class, "bugfix")


class CommandGate(unittest.TestCase):
    """六 command 判据：true／false 各一次，输出摘要进证据。"""

    def setUp(self):
        _clean_env()
        _register_final()

    def tearDown(self):
        _clean_env()

    def _run_cmd(self, task_class: str) -> tuple[Engine, str]:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(tmp)]))
        repo = _make_repo(tmp)
        (tmp / "agents.toml").write_text(AGENTS_FINAL, encoding="utf-8")
        (tmp / "plan.toml").write_text(PLAN_CMD, encoding="utf-8")
        (tmp / "tasks.toml").write_text(TASKS_CMD, encoding="utf-8")
        eng = Engine(tmp / "run", agents_path=tmp / "agents.toml",
                     plans_path=tmp / "plan.toml", demo_src=repo)
        sid = eng.create("跑命令判据", mode="control", control_id=CONTROL_ID,
                         task_class=task_class)
        return eng, sid

    def test_true_command_passes(self):
        eng, sid = self._run_cmd("cmd_ok")
        st = eng.state(sid)
        self.assertEqual(st["gate"]["gate"], "command")
        self.assertEqual(st["gate"]["verdict"], "pass")
        ev = st["evidence"][-1]
        self.assertEqual(ev["detail"]["command"], "true")
        self.assertEqual(ev["detail"]["returncode"], 0)
        self.assertIn("summary", ev["detail"])

    def test_false_command_fails(self):
        eng, sid = self._run_cmd("cmd_bad")
        st = eng.state(sid)
        self.assertEqual(st["gate"]["verdict"], "fail")
        ev = st["evidence"][-1]
        self.assertEqual(ev["detail"]["command"], "false")
        self.assertNotEqual(ev["detail"]["returncode"], 0)

    def test_command_runs_in_session_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "marker.txt").write_text("x", encoding="utf-8")
            out = gatesmod.gate_command(
                work, {}, {"_gate_ctx": {"command": "test -f marker.txt"}},
                lambda selector=None: {})
            self.assertEqual(out["verdict"], "pass")
            self.assertEqual(out["detail"]["command"], "test -f marker.txt")


class TasksFileShape(unittest.TestCase):
    """数据件本体：默认 tasks.toml 能加载，且两条定义与批令一致。"""

    def test_default_tasks_has_two_entries(self):
        _clean_env()
        with tempfile.TemporaryDirectory() as tmp:
            eng = Engine(Path(tmp) / "run")
            tasks = load_tasks(DEFAULT_TASKS, eng.plans, eng.ctx_profiles,
                               gatesmod.gate_names())
            # 批 26 新增占位类别 gui_web；批 40-A 新增 task.recreate；
            # 施工类批（law/construction-class，2026-11-15）新增 task.construction。
            # 前两条定义逐字段不变。
            self.assertEqual(sorted(tasks),
                             ["bugfix", "bugfix_nodes", "gui_web",
                              "task.construction", "task.recreate"])
            self.assertEqual(tasks["bugfix"]["plan"], "fix_bug_pre")
            self.assertEqual(tasks["bugfix"]["profile"], "long_horizon_bugfix")
            self.assertEqual(tasks["bugfix"]["gate"], "tests_pass")
            self.assertEqual(tasks["bugfix_nodes"]["gate"], "nodes_pass")
            # 批 26：缺省 false；gui_web 占位类别显式 true。
            self.assertFalse(tasks["bugfix"]["require_sign_for_effects"])
            self.assertFalse(tasks["bugfix_nodes"]["require_sign_for_effects"])
            self.assertTrue(tasks["gui_web"]["require_sign_for_effects"])
            self.assertEqual(tasks["gui_web"]["gate"], "command")
            # 施工类批：plan 复用 recreate_loop、判据 command、targets 开集开。
            self.assertEqual(tasks["task.construction"]["plan"], "recreate_loop")
            self.assertEqual(tasks["task.construction"]["gate"], "command")
            self.assertTrue(tasks["task.construction"]["wo_targets_open"])


if __name__ == "__main__":
    unittest.main()

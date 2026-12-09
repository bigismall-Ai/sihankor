"""批 26：按任务类别的「副作用须人签」政策开关（默认关，新类别可开）。

覆盖七件事：

  一 数据件：`require_sign_for_effects` 缺省 false、显式 true 可加载；字符串／
    数字等非布尔值加载即拒（fail-closed）；
  二 开关为 false：网关行为**逐字节不变**（effect=true 仍走自动放行）；
  三 开关为 true：effect=true 的调用不写 `approval.auto_granted`，改走
    `approval.requested`（判定 decision=ask，via=sign-flag）；
  四 开关为 true：非副作用工具（git_status）仍自动放行；
  五 开关为 true：对照臂（control_ref）与 require_approval=False 也不许绕过；
  六 引擎：session.opened 冻结 `require_sign_for_effects`，默认会话无审批事件，
    gui_web 会话的副作用调用立刻请签；
  七 审计：政策会话的改道调用单列 `gap_auto.auto_bypassed`，不与旧 unsigned
    混算（两类会话同纪元分行读数）。
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from _control_env import CONTROL_ID  # noqa: E402

from sihruntime import devices as devicesmod  # noqa: E402
from sihruntime import exec_audit as EA  # noqa: E402
from sihruntime import gates as gatesmod  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.canon import canonical_json, sha16  # noqa: E402
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.gateway import ApprovalRequired, Gateway  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.policy import PolicyError, load_tasks  # noqa: E402
from _approval_keys import install_keyring, sign_for  # noqa: E402  P0-1 审批认证夹具
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

DEFAULT_TASKS = RUNTIME / "agents" / "tasks.toml"

AGENTS = {
    "applier": {"tools": ["run_tests", "git_status"],
                "budget": {"calls": 20, "tokens": 1000}},
}

STUBS = {
    "run_tests": lambda root, **kw: {"passed": True, "returncode": 0,
                                     "output_sha": "out", "unc": 0.0},
    "git_status": lambda root, **kw: {"branch": "main", "clean": True, "unc": 0.0},
}

#: 夹具铭牌表（本文件自己钉住，不从实现反推）。
TABLE = {
    "run_tests": {"effect": True, "risk": "auto"},
    "git_status": {"effect": False, "risk": "auto"},
}
EPOCH = "exec@2:" + sha16(canonical_json(TABLE))
SIGNERS = '[[signer]]\nname = "moc"\n'


# ---------------------------------------------------------------------------
# 一 数据件
# ---------------------------------------------------------------------------
class TasksField(unittest.TestCase):
    def _load(self, body: str) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = Engine(tmp / "run")
            path = tmp / "tasks.toml"
            path.write_text(body, encoding="utf-8")
            return load_tasks(path, eng.plans, eng.ctx_profiles,
                              gatesmod.gate_names())

    def test_default_is_false(self):
        tasks = self._load('[task.x]\ndescription="x"\nplan="fix_bug"\n'
                           'profile="default"\ngate="tests_pass"\n')
        self.assertIs(tasks["x"]["require_sign_for_effects"], False)

    def test_explicit_true_loads(self):
        tasks = self._load('[task.x]\ndescription="x"\nplan="fix_bug"\n'
                           'profile="default"\ngate="tests_pass"\n'
                           'require_sign_for_effects = true\n')
        self.assertIs(tasks["x"]["require_sign_for_effects"], True)

    def test_string_value_rejected(self):
        with self.assertRaises(PolicyError):
            self._load('[task.x]\ndescription="x"\nplan="fix_bug"\n'
                       'profile="default"\ngate="tests_pass"\n'
                       'require_sign_for_effects = "true"\n')

    def test_number_value_rejected(self):
        with self.assertRaises(PolicyError):
            self._load('[task.x]\ndescription="x"\nplan="fix_bug"\n'
                       'profile="default"\ngate="tests_pass"\n'
                       'require_sign_for_effects = 1\n')

    def test_gui_web_placeholder_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = Engine(Path(tmp) / "run")
            tasks = load_tasks(DEFAULT_TASKS, eng.plans, eng.ctx_profiles,
                               gatesmod.gate_names())
            self.assertIn("gui_web", tasks)
            self.assertTrue(tasks["gui_web"]["require_sign_for_effects"])
            self.assertEqual(tasks["gui_web"]["gate"], "command")
            self.assertEqual(tasks["gui_web"]["plan"], "fix_bug_pre")


# ---------------------------------------------------------------------------
# 二～五 网关执行面
# ---------------------------------------------------------------------------
class _GatewayCase(unittest.TestCase):
    def make(self, *, flag: bool, control_ref: str = "",
             require_approval: bool = True) -> Gateway:
        install_keyring(self)          # P0-1：临时密钥环（人签要带认证）
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        return Gateway(Ledger(root / "ledger.ndjson"), Artifacts(root / "art"),
                       AGENTS, root / "work", require_approval=require_approval,
                       control_ref=control_ref,
                       require_sign_for_effects=flag)

    def invoke(self, gw: Gateway, tool: str, args: dict | None = None) -> dict:
        with mock.patch.dict(devicesmod.IMPL, STUBS):
            return gw.invoke("applier", tool, args or {})

    def expect_ask(self, gw: Gateway, tool: str, args: dict | None = None):
        with mock.patch.dict(devicesmod.IMPL, STUBS):
            with self.assertRaises(ApprovalRequired) as ctx:
                gw.invoke("applier", tool, args or {})
        return ctx.exception, gw

    @staticmethod
    def types(gw: Gateway) -> list[str]:
        return [ev["type"] for ev in gw.ledger.events]


class DefaultUnchanged(_GatewayCase):
    def test_effect_auto_allowed_when_flag_false(self):
        gw = self.make(flag=False)
        result = self.invoke(gw, "run_tests")
        self.assertTrue(result["passed"])
        self.assertEqual(self.types(gw), ["effect.decided", "tool.invoked",
                                          "tool.returned"])
        decided = gw.ledger.events[0]["payload"]
        self.assertEqual((decided["decision"], decided["via"]), ("allow", "auto"))


class FlagOn(_GatewayCase):
    def test_effect_goes_to_requested_without_auto_grant(self):
        gw = self.make(flag=True)
        exc, _ = self.expect_ask(gw, "run_tests")
        self.assertEqual(self.types(gw), ["effect.decided", "approval.requested"])
        decided = gw.ledger.events[0]["payload"]
        self.assertEqual((decided["decision"], decided["via"]), ("ask", "sign-flag"))
        self.assertNotIn("approval.auto_granted", self.types(gw))
        self.assertNotIn("tool.invoked", self.types(gw))
        self.assertEqual(exc.approval_id, "ap:" + sha16(
            canonical_json({"tool": "run_tests", "args": {}}))[:12])

    def test_grant_then_rerun_succeeds_without_auto_grant(self):
        gw = self.make(flag=True)
        exc, _ = self.expect_ask(gw, "run_tests")
        gw.grant(exc.approval_id, "moc", "同意跑测试",
                 auth=sign_for(gw.ledger, exc.approval_id, "moc"))
        result = self.invoke(gw, "run_tests")
        self.assertTrue(result["passed"])
        self.assertNotIn("approval.auto_granted", self.types(gw))
        allows = [ev["payload"] for ev in gw.ledger.events
                  if ev["type"] == "effect.decided"
                  and ev["payload"]["decision"] == "allow"]
        self.assertEqual(len(allows), 1)
        self.assertEqual(allows[0]["via"], "packet")

    def test_non_effect_tool_still_auto(self):
        gw = self.make(flag=True)
        self.invoke(gw, "git_status")
        # 只读调用本就不写判定边（批 23 口径），也不许冒出审批事件。
        self.assertEqual(self.types(gw), ["tool.invoked", "tool.returned"])
        self.assertFalse(any(t.startswith("approval.") for t in self.types(gw)))

    def test_control_ref_does_not_bypass(self):
        gw = self.make(flag=True, control_ref="ctl-1")
        self.expect_ask(gw, "run_tests")
        self.assertNotIn("approval.auto_granted", self.types(gw))

    def test_legacy_no_approval_switch_does_not_bypass(self):
        gw = self.make(flag=True, require_approval=False)
        self.expect_ask(gw, "run_tests")
        self.assertNotIn("approval.auto_granted", self.types(gw))


# ---------------------------------------------------------------------------
# 六 引擎：session.opened 冻结 + 默认无新事件
# ---------------------------------------------------------------------------
AGENTS_ENGINE = """\
[agent.writer]
charter = "写手：先看再改。"
provider = "scripted-writer"
model = "demo"
tools = ["read_file", "search", "git_status", "git_diff", "propose_patch"]
budget = { calls = 30, tokens = 300000, context_tokens = 12000 }
max_turns = 10

[agent.preflight]
charter = "预检工（零模型）。"
provider = "scripted-writer"
model = "demo"
tools = ["preflight", "intent_decompose"]
budget = { calls = 2, tokens = 100, context_tokens = 1000 }
max_turns = 1

[agent.writer_self]
charter = "自验工（计划件需要这张工牌）。"
provider = "scripted-self"
model = "demo"
tools = ["read_file", "run_tests", "report_verdict", "propose_patch"]
budget = { calls = 20, tokens = 200000, context_tokens = 8000 }
max_turns = 6

[agent.applier]
charter = "落盘员。"
provider = "scripted-writer"
model = "demo"
tools = ["apply_patch", "git_tree", "git_commit", "git_rollback"]
budget = { calls = 8, tokens = 100, context_tokens = 1000 }
max_turns = 1

[agent.verifier]
charter = "验收员。"
provider = "scripted-verifier"
model = "demo"
tools = ["read_file", "run_tests", "report_verdict"]
budget = { calls = 20, tokens = 200000, context_tokens = 8000 }
max_turns = 6
"""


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


class EngineWiring(unittest.TestCase):
    def setUp(self):
        _clean_env()

    def tearDown(self):
        _clean_env()

    def _run(self, *, task_class: str):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(tmp)]))
        repo = _make_repo(tmp)
        (tmp / "agents.toml").write_text(AGENTS_ENGINE, encoding="utf-8")
        eng = Engine(tmp / "run", agents_path=tmp / "agents.toml", demo_src=repo)
        sid = eng.create("修复 add 函数", mode="control", control_id=CONTROL_ID,
                         task_class=task_class)
        s = eng.session(sid)
        opened = next(ev["payload"] for ev in s.ledger.events
                      if ev["type"] == "session.opened")
        return eng, sid, opened

    def test_default_session_flag_false_and_no_approval_events(self):
        eng, sid, opened = self._run(task_class="")
        events = eng.session(sid).ledger.events
        types = [ev["type"] for ev in events]
        self.assertIs(opened["require_sign_for_effects"], False)
        self.assertEqual(eng.state(sid)["done"], "completed")
        self.assertFalse(eng.state(sid)["require_sign_for_effects"])
        # 旧路径原样：对照臂的 git_commit 仍走 auto_granted（带 control_ref），
        # 政策开关的新支路（via=sign-flag）一条也不许出现，也不许多出 requested。
        self.assertEqual(types.count("approval.auto_granted"), 1)
        autos = [ev["payload"] for ev in events
                 if ev["type"] == "approval.auto_granted"]
        self.assertEqual(autos[0]["control_ref"], CONTROL_ID)
        self.assertNotIn("approval.requested", types)
        self.assertFalse(any(ev["type"] == "effect.decided"
                             and ev["payload"].get("via") == "sign-flag"
                             for ev in events))

    def test_gui_web_freezes_flag_and_asks_for_effect(self):
        eng, sid, opened = self._run(task_class="gui_web")
        s = eng.session(sid)
        types = [ev["type"] for ev in s.ledger.events]
        self.assertIs(opened["require_sign_for_effects"], True)
        self.assertEqual(opened["task_class"], "gui_web")
        self.assertEqual(opened["plan"], "fix_bug_pre")
        self.assertEqual(opened["gate"], "command")
        # 计划第一步 preflight 是 effect=true → 政策开关下立刻请签。
        self.assertIn("approval.requested", types)
        self.assertNotIn("approval.auto_granted", types)
        self.assertNotIn("tool.invoked", types)
        self.assertIsNotNone(eng.state(sid)["pending"])


# ---------------------------------------------------------------------------
# 七 审计：两类会话分开读数
# ---------------------------------------------------------------------------
def _opened(sign: bool) -> dict:
    return {"task": "t", "plan": "fix_bug", "source": "x", "base_commit": None,
            "branch": None, "arm": "D", "ctx_schema": "none",
            "exec_schema": EPOCH, "allow_self_verify": False,
            "require_sign_for_effects": sign}


def _allow(tool: str, args_hash: str, via: str) -> dict:
    payload = {"actor": "applier", "tool": tool, "decision": "allow",
               "via": via, "args_hash": args_hash, "turn": 0, "step": "s"}
    if via == "auto":
        payload["policy"] = "AGT-10/auto-class"
    else:
        payload["approval_id"] = "ap:" + args_hash[:12]
    return payload


def _invoked(tool: str, args_hash: str) -> dict:
    row = TABLE[tool]
    return {"actor": "applier", "tool": tool, "args_ref": "artifact:x.json",
            "args_hash": args_hash, "turn": 0, "step": "s",
            "effect": row["effect"], "risk": row["risk"],
            "plate_sha16": EA.plate_sha16(tool, row["effect"], row["risk"])}


def _returned(tool: str, args_hash: str) -> dict:
    return {"actor": "applier", "tool": tool, "args_hash": args_hash,
            "out_hash": "o", "unc": 0.0, "step": "s", "summary": {}}


def _write(root: Path, sid: str, events: list[tuple[str, dict]]) -> None:
    led = Ledger(root / sid / "ledger.ndjson")
    for type_, payload in events:
        led.append(type_, payload)


class AuditSplit(unittest.TestCase):
    def test_gap_auto_separates_policy_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sessions = root / "sessions"
            sessions.mkdir()
            # A：旧式会话——effect=true 自动放行 → 记进 unsigned。
            _write(sessions, "a", [
                ("session.opened", _opened(False)),
                ("effect.decided", _allow("run_tests", "h1", "auto")),
                ("tool.invoked", _invoked("run_tests", "h1")),
                ("tool.returned", _returned("run_tests", "h1")),
                ("task.completed", {"steps": [], "tokens": 0, "tool_calls": 1}),
            ])
            # B：政策会话——非 packet 副作用也须人签 → 记进 auto_bypassed。
            _write(sessions, "b", [
                ("session.opened", _opened(True)),
                ("approval.granted", {"approval_id": "ap:h2", "action_hash": "h2",
                                      "by": "moc", "reason": "r"}),
                ("effect.decided", _allow("run_tests", "h2", "packet")),
                ("tool.invoked", _invoked("run_tests", "h2")),
                ("tool.returned", _returned("run_tests", "h2")),
                ("task.completed", {"steps": [], "tokens": 0, "tool_calls": 1}),
            ])
            lock = root / "plates.lock.json"
            lock.write_text('{"%s": %s}' % (EPOCH, canonical_json(TABLE)),
                            encoding="utf-8")
            signers = root / "signers.toml"
            signers.write_text(SIGNERS, encoding="utf-8")
            roster = root / "control-sessions.txt"
            roster.write_text("# empty\n", encoding="utf-8")

            report = EA.audit_dir(sessions, lock_path=lock, signers_path=signers,
                                  roster_path=roster)
            row = next(r for r in report["epochs"] if r["epoch"] == EPOCH)
            self.assertEqual(row["sessions"], 2)
            self.assertEqual(row["gap_auto"],
                             {"unsigned": 1, "auto_bypassed": 1, "denom": 2})
            self.assertEqual(row["exits"]["E1"], 1)
            self.assertEqual(row["exits"]["E2"], 1)
            # 文本报告也要把这一列摊开（不许只藏在 JSON 里）。
            self.assertIn("auto_bypassed 1", EA.render_text(report))


if __name__ == "__main__":
    unittest.main()

"""施工类任务批（law/construction-class，换械第一步）——考题六组（先红后绿）。

一句话目标：引擎接「真活」——新任务类别 task.construction：目标不预钉（工单
output_schema.targets 开集）、验收＝验证管线全绿（包线 accept_cmds 退出码判据、
判卷零 LLM、会话工作树真跑、运行环境＝跑批进程环境）、worktree 三件套点亮上工牌；
`sih run --workorder` 真跑档全链通＋成绩落账一行。

判据住数据件：类别住 runtime/agents/tasks.toml（wo_targets_open），护栏住
core/law/budget-policy.toml（[scene."task.construction".run]，0＝不设）；本件只求值
——期望值从政策件/册子现读，不抄闭集进断言字面量。

跑法：cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests \\
      -p "test_construction_class.py"
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME))

from sihruntime import workorder as womod                       # noqa: E402
from sihruntime.devices import DeviceError, present             # noqa: E402
from sihruntime.engine import DEFAULT_TASKS, Engine, EngineError  # noqa: E402
from sihruntime.gateway import ApprovalRequired, Gateway        # noqa: E402
from sihruntime.ledger import Ledger                            # noqa: E402
from sihruntime.policy import load_capability_set, load_tasks   # noqa: E402
from sihruntime.providers import PROVIDERS                      # noqa: E402
from _approval_keys import install_keyring, sign_for  # noqa: E402  P0-1 审批认证夹具

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

INTENT_OPENED = "intent.hypothesis.opened"
INTENT_TRANSITIONED = "intent.hypothesis.transitioned"

#: 验证管线两条（施工图定死的命令文本——由工单快照带，类别校验只验「command 形且非空」）。
PIPE_CMDS = [
    "cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests",
    "env PYTHONPATH=src python3 py/gates.py",
]


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _seed_intents(path: Path) -> None:
    """造意图事件账（与 py/intent_events.py 同链式）：假设 h1 认准（state=C）。"""
    from sihruntime.canon import canonical_json
    rows = [
        (INTENT_OPENED, {"h": "h1", "kappa": "1/2", "state": "U"}),
        (INTENT_TRANSITIONED, {"h": "h1", "kappa": "1/2", "state": "C"}),
    ]
    prev = "0" * 16
    lines: list[str] = []
    for type_, payload in rows:
        body = canonical_json(payload)
        import hashlib
        digest = hashlib.sha256((prev + "|" + type_ + "|" + body)
                                .encode("utf-8")).hexdigest()[:16]
        lines.append(canonical_json({"type": type_, "payload": payload,
                                     "t": len(lines), "prev": prev, "hash": digest}))
        prev = digest
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _repo(tmp: Path, *, pipeline: bool = False) -> Path:
    """夹具仓：pipeline=True 时带验证管线的最小布景（runtime/tests＋py/gates.py）。"""
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")
    (repo / "out.txt").write_text("old content\n", encoding="utf-8")
    if pipeline:
        (repo / "runtime" / "tests").mkdir(parents=True)
        (repo / "runtime" / "tests" / "test_pipeline.py").write_text(
            "import unittest\n\n\n"
            "class TestPipeline(unittest.TestCase):\n"
            "    def test_green(self):\n"
            "        self.assertTrue(True)\n\n\n"
            "if __name__ == '__main__':\n    unittest.main()\n",
            encoding="utf-8")
        (repo / "py").mkdir()
        (repo / "py" / "gates.py").write_text(
            "print(\"gates ok\")\nraise SystemExit(0)\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本")
    return repo


class _Env:
    """测试内临时环境变量（addCleanup 自动还原）。"""

    def __init__(self, test: unittest.TestCase, **kv):
        for key, value in kv.items():
            old = os.environ.get(key)
            if old is not None:
                test.addCleanup(os.environ.__setitem__, key, old)
            else:
                test.addCleanup(os.environ.pop, key, None)
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = str(value)


def _prov(marker: str) -> str:
    """来源标记从政策件闭集现读（不抄字面量）。"""
    policy = womod.load_policy()
    return marker if marker in policy["provenance"] else str(policy["provenance"][0])


def _wo(cmds=None, targets=None, prov: str = "user", h: str = "h1") -> dict:
    """照政策件造合法封口形包线（P0-4 收口：钉现行法版＋子句表逐条对上 covers；
    sealed_hash＝除哈希自身外 canonical JSON 全文哈希）。

    targets=None（→空表）＝施工形的「目标不预钉」；cmds 缺省一条恒真命令。"""
    policy = womod.load_policy()
    tv = womod.task_validity(policy)
    rows = [dict(r) for r in (cmds if cmds is not None
                              else [{"cmd": "true", "provenance": _prov(prov)}])]
    if tv:
        for i, row in enumerate(rows, 1):
            row.setdefault(tv["covers_field"], [f"C{i}"])
    envelope = {
        "source_hyp": h,
        "kappa_at_seal": 1.0,
        "accept_cmds": rows,
        "output_schema": {"targets": list(targets or [])},
    }
    if tv and rows:
        envelope[tv["clauses_field"]] = [
            {tv["clause_id_field"]: f"C{i}", "text": f"夹具验收要求 {i}"}
            for i in range(1, len(rows) + 1)]
    if tv:
        envelope["policy_fp"] = policy["policy_version"]
    envelope["sealed_hash"] = womod.envelope_sha16(envelope)
    return envelope


AGENTS = """\
[agent.builder]
charter = "施工工：写文件、present、task_done。"
provider = "{provider}"
model = "demo"
tools = ["write_file", "present", "task_done"]
budget = {{ calls = 20, tokens = 20000, context_tokens = 4000 }}
max_turns = 12

[agent.writer]
charter = "占位写手（create 记端口三元组用）。"
provider = "{provider}"
model = "demo"
tools = ["read_file"]
budget = {{ calls = 2, tokens = 1000, context_tokens = 1000 }}
max_turns = 1
"""

PLAN = """\
[plan.recreate_loop]
description = "施工类夹具：构建工交付并收尾"
profile = "long_horizon_bugfix"
{retry_line}

[[plan.recreate_loop.step]]
id = "build"
agent = "builder"
needs = []
"""


def _register(name: str, cls) -> None:
    PROVIDERS.setdefault(name, cls)


def _tool(tool: str, args: dict) -> dict:
    return {"action": "tool", "tool": tool, "args": args, "unc": 0.0}


def _final(text: str) -> dict:
    return {"action": "final", "text": text, "unc": 0.0}


class _TwoFileBuilder:
    """施工夹具工：交付两个文件 → present 声明＝实际改动 → task_done 收尾。"""

    name = "construction-two@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        tools = [h.get("tool") for h in history]
        written = [(h.get("args") or {}).get("path") for h in history
                   if h.get("tool") == "write_file"]
        if "src_a.txt" not in written:
            return _tool("write_file", {"path": "src_a.txt", "content": "A\n"})
        if "src_b.txt" not in written:
            return _tool("write_file", {"path": "src_b.txt", "content": "B\n"})
        if "present" not in tools:
            return _tool("present", {"files": [{"path": "src_a.txt"},
                                               {"path": "src_b.txt"}],
                                     "note": "施工交付"})
        if "task_done" not in tools:
            return _tool("task_done", {"summary": "src_a.txt／src_b.txt 已交付"})
        return _final("交付完成。")


class _DeliverMdBuilder:
    """施工夹具工（管线绿夹具）：写 DELIVERY.md → present → task_done。"""

    name = "construction-green@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        tools = [h.get("tool") for h in history]
        if "write_file" not in tools:
            return _tool("write_file",
                         {"path": "DELIVERY.md",
                          "content": "# 施工交付\n\n管线绿夹具交付物。\n"})
        if "present" not in tools:
            return _tool("present", {"files": [{"path": "DELIVERY.md"}],
                                     "note": "施工交付"})
        if "task_done" not in tools:
            return _tool("task_done", {"summary": "DELIVERY.md 已交付"})
        return _final("交付完成。")


class _RedTestBuilder:
    """施工夹具工（管线红夹具）：改坏一个测试文件；打回后照通知重写同一红件，
    让验收连续 fail 耗尽（量「终局 reason 点名红命令」的打回耗尽路径）。"""

    name = "construction-red@1"
    BROKEN = ("import unittest\n\n\n"
              "class TestPipeline(unittest.TestCase):\n"
              "    def test_green(self):\n"
              "        self.fail(\"施工夹具故意改红\")\n")

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        tools = [h.get("tool") for h in history]
        kicked = any("【验收打回】" in str(n)
                     for n in (request.get("notices") or []))
        if kicked or "write_file" not in tools:
            return _tool("write_file",
                         {"path": "runtime/tests/test_pipeline.py",
                          "content": self.BROKEN})
        last_write = max(i for i, t in enumerate(tools) if t == "write_file")
        after = tools[last_write + 1:]
        if not after:
            return _tool("present",
                         {"files": [{"path": "runtime/tests/test_pipeline.py"}],
                          "note": "改坏一个测试"})
        if after == ["present"]:
            return _tool("task_done", {"summary": "改坏了测试文件"})
        return _final("交付完成。")


# ---------------------------------------------------------------------------
# 考题①工单校验：construction targets 空→封口成功；同形 bugfix 类 targets 空→照旧拒；
# accept_cmds 空→拒。
# ---------------------------------------------------------------------------
class Exam1Admission(unittest.TestCase):
    """考题①：包线校验按类别放行（targets 开集只认施工类）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.repo = _repo(self.tmp)
        self.intents = self.tmp / "intent-events.ndjson"
        _seed_intents(self.intents)
        _Env(self, SIH_INTENT_EVENTS=str(self.intents),
             SIH_TASK=None, SIH_PLAN=None, SIH_TEST_SELECTOR=None)
        self.agents = self.tmp / "agents.toml"
        self.agents.write_text(AGENTS.format(provider=_TwoFileBuilder.name),
                               encoding="utf-8")
        self.plan = self.tmp / "plan.toml"
        self.plan.write_text(PLAN.format(retry_line=""), encoding="utf-8")
        _register(_TwoFileBuilder.name, _TwoFileBuilder)

    def tearDown(self):
        self._tmp.cleanup()

    def _eng(self) -> Engine:
        return Engine(self.tmp / "run", agents_path=self.agents,
                      plans_path=self.plan, tasks_path=DEFAULT_TASKS,
                      demo_src=self.repo)

    def test_class_declared_in_tasks_toml(self):
        """类别住数据件：plan=recreate_loop、gate=command、wo_targets_open=true。"""
        eng = self._eng()
        tasks = eng.tasks
        defn = tasks["task.construction"]
        self.assertEqual(defn["plan"], "recreate_loop")
        self.assertEqual(defn["gate"], "command")
        self.assertTrue(defn["wo_targets_open"])
        # 其余类别不开集（负例的判据面）。
        self.assertFalse(tasks["bugfix"].get("wo_targets_open", False))
        self.assertFalse(tasks["task.recreate"].get("wo_targets_open", False))

    def test_construction_empty_targets_admitted(self):
        eng = self._eng()
        envelope = _wo()
        sid = eng.create("施工：目标不预钉", arm="D",
                         task_class="task.construction", workorder=envelope)
        s = eng.session(sid)
        types = [ev["type"] for ev in s.ledger.events]
        self.assertIn(womod.event_kinds(womod.load_policy())["sealed"], types)
        opened = s.ledger.events[0]["payload"]
        self.assertEqual(opened["workorder"], envelope["sealed_hash"])
        self.assertEqual(opened["task_class"], "task.construction")

    def test_bugfix_empty_targets_rejected(self):
        eng = self._eng()
        with self.assertRaises(EngineError) as ctx:
            eng.create("同形 bugfix 单", arm="D", task_class="bugfix",
                       workorder=_wo())
        self.assertIn("targets", str(ctx.exception))

    def test_recreate_empty_targets_rejected(self):
        eng = self._eng()
        with self.assertRaises(EngineError) as ctx:
            eng.create("同形 recreate 单", arm="D", task_class="task.recreate",
                       workorder=_wo())
        self.assertIn("targets", str(ctx.exception))

    def test_unclassified_empty_targets_old_behavior(self):
        """不指定类别＝旧行为（targets 空＝空判，旧工单不误伤）。"""
        eng = self._eng()
        sid = eng.create("无类别旧工单", arm="D", plan_id="recreate_loop",
                         workorder=_wo())
        self.assertTrue(sid)

    def test_empty_accept_cmds_rejected(self):
        eng = self._eng()
        with self.assertRaises(EngineError) as ctx:
            eng.create("施工单", arm="D", task_class="task.construction",
                       workorder=_wo(cmds=[]))
        self.assertIn("accept_cmds", str(ctx.exception))


# ---------------------------------------------------------------------------
# 考题②targets 开集交付：scripted 交付两文件→present 声明=实际改动→过闸；
# 多报少报照拒（对账纪律不因开集松动）。
# ---------------------------------------------------------------------------
class Exam2TargetsOpenDelivery(unittest.TestCase):
    """考题②：开集不松对账——present 等式纪律照旧；施工类空 targets 不钉落点。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.repo = _repo(self.tmp)
        self.intents = self.tmp / "intent-events.ndjson"
        _seed_intents(self.intents)
        _Env(self, SIH_INTENT_EVENTS=str(self.intents),
             SIH_TASK=None, SIH_PLAN=None, SIH_TEST_SELECTOR=None)
        self.agents = self.tmp / "agents.toml"
        self.agents.write_text(AGENTS.format(provider=_TwoFileBuilder.name),
                               encoding="utf-8")
        self.plan = self.tmp / "plan.toml"
        self.plan.write_text(PLAN.format(retry_line=""), encoding="utf-8")
        _register(_TwoFileBuilder.name, _TwoFileBuilder)

    def tearDown(self):
        self._tmp.cleanup()

    def _eng(self) -> Engine:
        return Engine(self.tmp / "run", agents_path=self.agents,
                      plans_path=self.plan, tasks_path=DEFAULT_TASKS,
                      demo_src=self.repo)

    def test_two_file_delivery_passes_gate(self):
        """两文件改动 → present 声明=实际改动 → task_done → 判卷过 → completed。"""
        eng = self._eng()
        sid = eng.create("施工：两文件交付", arm="D", source=self.repo,
                         task_class="task.construction", workorder=_wo())
        st = eng.state(sid)
        s = eng.session(sid)
        self.assertEqual(st["done"], "completed",
                         [e["type"] for e in s.ledger.events])
        presented = [e for e in s.ledger.events if e["type"] == "evidence.presented"]
        self.assertTrue(presented)
        paths = {row["path"] for row in presented[-1]["payload"]["files"]}
        self.assertEqual(paths, {"src_a.txt", "src_b.txt"})
        judged = [e["payload"] for e in s.ledger.events
                  if e["type"] == womod.event_kinds(womod.load_policy())["judged"]]
        self.assertTrue(judged)
        self.assertEqual(judged[-1]["verdict"], "pass")

    def test_overdeclare_rejected(self):
        """多报（声明没有实际改动的文件）照拒。"""
        base = _git(self.repo, "rev-parse", "HEAD")
        ledger = Ledger(self.tmp / "ledger.ndjson")
        ledger.append("session.opened", {"task": "夹具", "base_commit": base})
        (self.repo / "src_a.txt").write_text("A\n", encoding="utf-8")
        with self.assertRaises(DeviceError) as ctx:
            present(self.repo,
                    [{"path": "src_a.txt"}, {"path": "out.txt"}],
                    ledger=ledger)
        self.assertIn("out.txt", str(ctx.exception))

    def test_underdeclare_rejected(self):
        """少报（改了两件只声明一件）照拒。"""
        base = _git(self.repo, "rev-parse", "HEAD")
        ledger = Ledger(self.tmp / "ledger.ndjson")
        ledger.append("session.opened", {"task": "夹具", "base_commit": base})
        (self.repo / "src_a.txt").write_text("A\n", encoding="utf-8")
        (self.repo / "src_b.txt").write_text("B\n", encoding="utf-8")
        with self.assertRaises(DeviceError) as ctx:
            present(self.repo, [{"path": "src_a.txt"}], ledger=ledger)
        self.assertIn("src_b.txt", str(ctx.exception))


# ---------------------------------------------------------------------------
# 考题③管线验收：scripted 交付后 judge 在会话工作树跑两条 accept_cmds——
# 全绿夹具→pass；改坏一个测试文件→诚实 fail 且 reason 点名红命令。
# ---------------------------------------------------------------------------
class Exam3PipelineJudge(unittest.TestCase):
    """考题③：验收执行面——退出码判据、判卷零 LLM、会话工作树、环境照实继承。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.repo = _repo(self.tmp, pipeline=True)
        self.intents = self.tmp / "intent-events.ndjson"
        _seed_intents(self.intents)
        _Env(self, SIH_INTENT_EVENTS=str(self.intents),
             SIH_TASK=None, SIH_PLAN=None, SIH_TEST_SELECTOR=None)
        _register(_DeliverMdBuilder.name, _DeliverMdBuilder)
        _register(_RedTestBuilder.name, _RedTestBuilder)

    def tearDown(self):
        self._tmp.cleanup()

    def _eng(self, provider: str, retry: bool = False) -> Engine:
        agents = self.tmp / f"agents-{provider}-{retry}.toml"
        agents.write_text(AGENTS.format(provider=provider), encoding="utf-8")
        plan = self.tmp / f"plan-{provider}-{retry}.toml"
        plan.write_text(
            PLAN.format(retry_line="accept_retry_max = 1" if retry else ""),
            encoding="utf-8")
        return Engine(self.tmp / "run", agents_path=agents, plans_path=plan,
                      tasks_path=DEFAULT_TASKS, demo_src=self.repo)

    def _pipeline_envelope(self) -> dict:
        return _wo(cmds=[{"cmd": cmd, "provenance": _prov("compiled")}
                         for cmd in PIPE_CMDS])

    def test_green_pipeline_passes_and_runs_in_session_worktree(self):
        """全绿夹具：两条管线命令在会话工作树真跑、全过 → completed。"""
        eng = self._eng(_DeliverMdBuilder.name)
        envelope = self._pipeline_envelope()
        sid = eng.create("施工：管线全绿", arm="D", source=self.repo,
                         task_class="task.construction", workorder=envelope)
        st = eng.state(sid)
        s = eng.session(sid)
        self.assertEqual(st["done"], "completed",
                         [e["type"] for e in s.ledger.events])
        judged = [e["payload"] for e in s.ledger.events
                  if e["type"] == womod.event_kinds(womod.load_policy())["judged"]]
        self.assertEqual(len(judged), 2)
        self.assertEqual([row["verdict"] for row in judged], ["pass", "pass"])
        self.assertEqual([row["exit_code"] for row in judged], [0, 0])
        # 会话工作树真跑：交付物只在会话克隆里，命令看得见它（cwd＝s.work 的铁证）。
        evidence = s.artifacts.get(
            judged[0]["evidence_ref"][len("artifact:"):-len(".json")])
        self.assertEqual(evidence["cmd"], PIPE_CMDS[0])
        self.assertEqual(evidence["provenance"], _prov("compiled"))

    def test_red_pipeline_fail_names_red_command(self):
        """改坏一个测试文件 → 诚实 fail；打回耗尽后 reason 点名红命令。"""
        eng = self._eng(_RedTestBuilder.name, retry=True)
        envelope = self._pipeline_envelope()
        sid = eng.create("施工：管线红", arm="D", source=self.repo,
                         task_class="task.construction", workorder=envelope)
        st = eng.state(sid)
        s = eng.session(sid)
        self.assertEqual(st["done"], "failed",
                         [e["type"] for e in s.ledger.events])
        judged = [e["payload"] for e in s.ledger.events
                  if e["type"] == womod.event_kinds(womod.load_policy())["judged"]]
        self.assertEqual(len(judged), 4)          # 两组判卷（打回一次、耗尽终局）
        fails = [row for row in judged if row["verdict"] == "fail"]
        self.assertTrue(fails)
        failed = [e["payload"] for e in s.ledger.events
                  if e["type"] == "task.failed"]
        self.assertTrue(failed)
        reason = str(failed[-1].get("reason") or "")
        self.assertIn("验收不过", reason)
        self.assertIn(PIPE_CMDS[0], reason)       # reason 点名红命令

    def test_accept_cmd_runs_in_session_worktree(self):
        """cwd＝会话工作树：交付物在会话克隆里，命令 test 得到它。"""
        eng = self._eng(_DeliverMdBuilder.name)
        sid = eng.create("施工：cwd 铁证", arm="D", source=self.repo,
                         task_class="task.construction", workorder=_wo(
                             cmds=[{"cmd": "test -s DELIVERY.md",
                                    "provenance": _prov("user")}]))
        st = eng.state(sid)
        self.assertEqual(st["done"], "completed",
                         [e["type"] for e in eng.session(sid).ledger.events])

    def test_timeout_is_honest_unknown(self):
        """某命令超时＝诚实记 unknown（环境错≠题没做对——bench-law 语义）。"""
        eng = self._eng(_DeliverMdBuilder.name)
        sid = eng.create("施工：超时语义", arm="D", source=self.repo,
                         task_class="task.construction", workorder=_wo())
        s = eng.session(sid)
        verdict, receipt = eng._run_accept_cmd(s, "sleep 3", timeout_s=1)
        self.assertEqual(verdict, "unknown")
        self.assertTrue(receipt.get("timed_out"))

    def test_accept_cmd_inherits_batch_env(self):
        """管线命令的运行环境＝**白名单继承**（C-2 钥匙清洗，fv 一期改口）：
        白名单成员（探针用 LC_FV1_PROBE——LC_* 前缀族）照实到子进程；SIH_* 全族
        不再透传（旧考题用 SIH_CONSTRUCTION_PROBE 探「继承真的落地」，本意是
        验收环境批的 -c 修复——继承面到子进程；C-2 后换白名单成员当探针，
        「SIH_* 照实继承」的旧断言改为反向：SIH_ 探针必须**不在**场）。"""
        eng = self._eng(_DeliverMdBuilder.name)
        sid = eng.create("施工：环境继承", arm="D", source=self.repo,
                         task_class="task.construction", workorder=_wo())
        s = eng.session(sid)
        _Env(self, LC_FV1_PROBE="1", SIH_CONSTRUCTION_PROBE="1")
        verdict, receipt = eng._run_accept_cmd(
            s, 'test "$LC_FV1_PROBE" = "1" -a -z "$SIH_CONSTRUCTION_PROBE"')
        self.assertEqual(verdict, "pass", receipt)


# ---------------------------------------------------------------------------
# 考题④worktree 三件：create/list 走通＋worktree.created 落账；remove 未合并→拒
# （既有纪律）；force→人签 packet 落账（夹具签照 devices.py 现行形制走）。
# ---------------------------------------------------------------------------
class Exam4WorktreeBadges(unittest.TestCase):
    """考题④：worktree 三件套点亮上工牌（施工类工具面＋既有纪律照走）。"""

    def setUp(self):
        install_keyring(self, owner="fixture-signer")  # P0-1：夹具签要带认证
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.repo = _repo(self.tmp)
        _register(_DeliverMdBuilder.name, _DeliverMdBuilder)
        self.agents = {
            "builder": {
                "id": "builder", "charter": "施工工", "provider": "scripted-writer",
                "model": "demo",
                "tools": ["worktree_create", "worktree_list", "worktree_remove"],
                "budget": {"calls": 10, "tokens": 5000, "context_tokens": 4000},
                "max_turns": 6,
            },
        }
        plan = self.tmp / "plan.toml"
        plan.write_text(PLAN.format(retry_line=""), encoding="utf-8")

    def tearDown(self):
        for path in sorted(self.tmp.glob("sih-wt-*")):
            subprocess.run(["git", "worktree", "remove", "--force", str(path)],
                           cwd=self.repo, capture_output=True, text=True)
        self._tmp.cleanup()

    def test_class_tool_face_carries_worktree_three(self):
        """施工类的工具面＝builder 现役＋worktree 三件（builder 工牌承）。"""
        eng = Engine(self.tmp / "run", plans_path=self.tmp / "plan.toml",
                     tasks_path=DEFAULT_TASKS, demo_src=self.repo)
        defn = eng.tasks["task.construction"]
        self.assertEqual(defn["plan"], "recreate_loop")
        capabilities, _notice = load_capability_set(RUNTIME / "agents")
        builder_tools = set(capabilities["builder"]["tools"])
        for name in ("worktree_create", "worktree_list", "worktree_remove"):
            self.assertIn(name, builder_tools)

    def _gateway(self) -> tuple[Gateway, Ledger]:
        ledger = Ledger(self.tmp / "ledger.ndjson")
        from sihruntime.artifacts import Artifacts
        return Gateway(ledger, Artifacts(self.tmp / "art"), self.agents,
                       self.repo), ledger

    def test_create_list_walk_and_created_logged(self):
        gw, ledger = self._gateway()
        out = gw.invoke("builder", "worktree_create", {"name": "alpha"})
        self.assertTrue(Path(out["path"]).is_dir())
        self.assertIn("worktree.created", [e["type"] for e in ledger.events])
        listing = gw.invoke("builder", "worktree_list", {})
        paths = {Path(row["path"]).resolve() for row in listing["worktrees"]}
        self.assertIn(Path(out["path"]).resolve(), paths)
        self.assertIn(self.repo.resolve(), paths)

    def test_remove_uncommitted_rejected(self):
        """未合并（有未提交改动）→ 拒（既有纪律；网关把设备拒落 tool.rejected）。"""
        gw, ledger = self._gateway()
        out = gw.invoke("builder", "worktree_create", {"name": "dirty"})
        (Path(out["path"]) / "work.txt").write_text("未合并的活\n", encoding="utf-8")
        result = gw.invoke("builder", "worktree_remove", {"path": out["path"]})
        self.assertTrue(result.get("rejected"), result)
        self.assertIn("work.txt", str(result.get("error")))
        self.assertTrue(Path(out["path"]).exists())
        self.assertIn("tool.rejected", [e["type"] for e in ledger.events])
        # 设备直调面：既有纪律原样拒（DeviceError 原文点名脏文件）。
        with self.assertRaises(DeviceError) as ctx:
            from sihruntime.devices import worktree_remove
            worktree_remove(self.repo, out["path"])
        self.assertIn("work.txt", str(ctx.exception))

    def test_force_removal_needs_sign_and_logs(self):
        """force=True → 人签 packet（夹具签照现行形制：ask→grant→重调执行）；
        落 worktree.force_removed。"""
        gw, ledger = self._gateway()
        out = gw.invoke("builder", "worktree_create", {"name": "forced"})
        (Path(out["path"]) / "work.txt").write_text("未合并的活\n", encoding="utf-8")
        with self.assertRaises(ApprovalRequired) as ctx:
            gw.invoke("builder", "worktree_remove",
                      {"path": out["path"], "force": True})
        decided = [e for e in ledger.events if e["type"] == "effect.decided"]
        self.assertEqual(decided[-1]["payload"].get("danger"), ["worktree-force"])
        # 夹具签（人签 packet 纪律——不简化掉）。
        gw.grant(ctx.exception.approval_id, "fixture-signer", "夹具签：强删实验地",
                 auth=sign_for(gw.ledger, ctx.exception.approval_id,
                               "fixture-signer"))
        result = gw.invoke("builder", "worktree_remove",
                           {"path": out["path"], "force": True})
        self.assertTrue(result["removed"])
        self.assertFalse(Path(out["path"]).exists())
        self.assertIn("worktree.force_removed",
                      [e["type"] for e in ledger.events])


# ---------------------------------------------------------------------------
# 考题⑤真跑档 CLI：sih run --workorder <construction 快照> --provider scripted
# 全链通＋成绩落账一行（字段闭集照抄 runner.append_score）；无 provider 不落账。
# ---------------------------------------------------------------------------
class Exam5CliRealRun(unittest.TestCase):
    """考题⑤：CLI 真跑档全链＋成绩账一行；无 provider 不落账不硬凑。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.repo = _repo(self.tmp, pipeline=True)
        self.intents = self.tmp / "intent-events.ndjson"
        _seed_intents(self.intents)
        self.bench_root = self.tmp / "bench-root"
        _Env(self, SIH_INTENT_EVENTS=str(self.intents),
             SIH_BENCH_ROOT=str(self.bench_root),
             SIH_TASK=None, SIH_PLAN=None, SIH_TEST_SELECTOR=None,
             SIH_PROVIDER=None, SIH_BASE_URL=None)

    def tearDown(self):
        self._tmp.cleanup()

    def _snapshot(self) -> Path:
        envelope = _wo(cmds=[{"cmd": cmd, "provenance": _prov("compiled")}
                             for cmd in PIPE_CMDS])
        path = self.tmp / "workorder-construction.json"
        path.write_text(json.dumps(envelope, ensure_ascii=False, sort_keys=True) + "\n",
                        encoding="utf-8")
        return path

    def _argv(self, snapshot: Path, *, provider: str | None) -> list[str]:
        # `--root` 是 sih 的顶层旗标（在 run 之前）。
        argv = ["--root", str(self.tmp / "run"),
                "run", "--workorder", str(snapshot),
                "--source", str(self.repo),
                "--task-class", "task.construction", "--fixture"]
        if provider:
            argv += ["--provider", provider]
        return argv

    def _score_rows(self) -> list[dict]:
        from bench import runner as benchrun
        path = benchrun.scorecard_path(None)
        if not path.is_file():
            return []
        return [json.loads(line) for line in
                path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def _main(self, argv: list[str]) -> tuple[int, dict]:
        from sihruntime import cli
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli.main(argv)
        lines = [ln for ln in out.getvalue().splitlines() if ln.strip()]
        last = json.loads(lines[-1]) if lines else {}
        return rc, last

    def test_full_chain_scores_one_row(self):
        from bench import runner as benchrun
        from sihruntime.providers import make_provider
        # 真跑档的端口＝内置剧本施工工（providers.py 注册面）。
        make_provider("scripted")
        snapshot = self._snapshot()
        envelope = json.loads(snapshot.read_text(encoding="utf-8"))
        rc, last = self._main(self._argv(snapshot, provider="scripted"))
        self.assertEqual(rc, 0, last)
        self.assertEqual(last.get("status"), "completed", last)
        rows = self._score_rows()
        self.assertEqual(len(rows), 1, rows)
        row = rows[0]
        self.assertEqual(tuple(row), benchrun.SCORECARD_FIELDS)   # 字段闭集照抄
        self.assertEqual(row["question"], envelope["sealed_hash"])
        self.assertEqual(row["verdict"], "pass")
        self.assertEqual(row["session_id"], last["detail"]["session"])
        self.assertIsNone(row["abort_kind"])

    def test_no_provider_no_score(self):
        from sihruntime.providers import make_provider
        make_provider("scripted")
        snapshot = self._snapshot()
        rc, last = self._main(self._argv(snapshot, provider=None))
        self.assertEqual(last.get("status"), "failed", last)      # 内置剧本工交付不了
        self.assertEqual(self._score_rows(), [])                  # 无 provider 不落账


# ---------------------------------------------------------------------------
# 考题⑥预算：construction 段 0=不设生效；正值照判（读预算册）。
# ---------------------------------------------------------------------------
class Exam6SceneGuard(unittest.TestCase):
    """考题⑥：施工类场景护栏读预算册——0＝不设；正值照判（越线即中止如实落行）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.repo = _repo(self.tmp, pipeline=True)
        self.intents = self.tmp / "intent-events.ndjson"
        _seed_intents(self.intents)
        self.bench_root = self.tmp / "bench-root"
        _Env(self, SIH_INTENT_EVENTS=str(self.intents),
             SIH_BENCH_ROOT=str(self.bench_root),
             SIH_TASK=None, SIH_PLAN=None, SIH_TEST_SELECTOR=None,
             SIH_PROVIDER=None, SIH_BASE_URL=None)
        self._budget_backup = None

    def tearDown(self):
        self._tmp.cleanup()

    def _snapshot(self) -> Path:
        envelope = _wo(cmds=[{"cmd": "true", "provenance": _prov("compiled")}])
        path = self.tmp / "workorder-construction.json"
        path.write_text(json.dumps(envelope, ensure_ascii=False, sort_keys=True) + "\n",
                        encoding="utf-8")
        return path

    def _argv(self, snapshot: Path) -> list[str]:
        # `--root` 是 sih 的顶层旗标（在 run 之前）。
        return ["--root", str(self.tmp / "run"),
                "run", "--workorder", str(snapshot),
                "--source", str(self.repo),
                "--task-class", "task.construction", "--fixture",
                "--provider", "scripted"]

    def _main(self, argv: list[str]) -> tuple[int, dict]:
        from sihruntime import cli
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli.main(argv)
        lines = [ln for ln in out.getvalue().splitlines() if ln.strip()]
        last = json.loads(lines[-1]) if lines else {}
        return rc, last

    def _score_rows(self) -> list[dict]:
        from bench import runner as benchrun
        path = benchrun.scorecard_path(None)
        if not path.is_file():
            return []
        return [json.loads(line) for line in
                path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def test_zero_means_unlimited(self):
        """0＝不设（读册）：护栏面读出 (0, 0)；真跑档照常跑到底（考题⑤同链）。"""
        from sihruntime.budget_policy import scene_budget
        budget = scene_budget("task.construction", "run")
        self.assertEqual(budget.get("calls"), 0)
        self.assertEqual(budget.get("tokens"), 0)
        from sihruntime.cli import _scene_run_guard
        self.assertEqual(_scene_run_guard("task.construction"), (0, 0))

    def test_positive_guard_judged(self):
        """正值照判：正值档掐进工牌预算（bench 同款机制），网关 AGT-06 逐调用
        执法——越线即 task.failed 如实终局；成绩行 verdict=fail、reason 点名预算。"""
        from sihruntime.providers import make_provider
        make_provider("scripted")
        # 册子拷贝：construction 段 calls 0→1（数值住册，测试只改册不改码）。
        real = (PATHS.get("core_law") / "budget-policy.toml").read_text(
            encoding="utf-8")
        block = '[scene."task.construction".run]\nbudget = { calls = 0, tokens = 0 }'
        self.assertIn(block, real)
        copy = self.tmp / "budget-policy.toml"
        copy.write_text(real.replace(block, block.replace("calls = 0", "calls = 1")),
                        encoding="utf-8")
        _Env(self, SIH_BUDGET_POLICY=str(copy))
        rc, last = self._main(self._argv(self._snapshot()))
        self.assertEqual(rc, 1, last)
        self.assertNotEqual(last.get("status"), "completed")
        self.assertEqual(last["detail"]["state"], "failed", last)
        rows = self._score_rows()
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["verdict"], "fail")
        self.assertIn("超预算", str(rows[0]["reason"]))
        # 数据件一字不动（掐的是内存副本）。
        self.assertIn(
            block,
            (PATHS.get("core_law") / "budget-policy.toml").read_text(
                encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

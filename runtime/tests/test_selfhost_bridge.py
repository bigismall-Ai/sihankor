"""自举二批（law/selfhost-bridge）——考题九组（轮尽自动交卷五题＋会话面四题）。

一句话目标：拆自举试点两处结构性拦路虎——①交付型步 AGT-07 轮尽时引擎机械把已
落盘改动交付给管线判（auto=true 落账、诚实判无重试、空卷照旧判死、模型已 present
不重复）；②会话安全验收面 gates --face session（跳 4 跑 20、明标、跳过清单住
core/law/gate-faces.toml 装载即验、缺省全量面逐字节不变）。shell 牢笼落正回归归
test_shell_jail.py（随批 cherry-pick 两笔）。

跑法：cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests \\
      -p "test_selfhost_bridge.py"
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1]
REPO_ROOT = RUNTIME.parent
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(REPO_ROOT / "py"))

from sihruntime import workorder as womod                       # noqa: E402
from sihruntime.engine import DEFAULT_TASKS, Engine             # noqa: E402
from sihruntime.providers import PROVIDERS                      # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

INTENT_OPENED = "intent.hypothesis.opened"
INTENT_TRANSITIONED = "intent.hypothesis.transitioned"

#: 施工类验证管线两条（construction-class 定死的通行形——考题②的红管线用它）。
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
        digest = hashlib.sha256((prev + "|" + type_ + "|" + body)
                                .encode("utf-8")).hexdigest()[:16]
        lines.append(canonical_json({"type": type_, "payload": payload,
                                     "t": len(lines), "prev": prev, "hash": digest}))
        prev = digest
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _repo(tmp: Path) -> Path:
    """夹具仓：带验证管线最小布景（runtime/tests＋py/gates.py 桩）＋两件被改件。"""
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")
    (repo / "out.txt").write_text("old content\n", encoding="utf-8")
    (repo / "old.txt").write_text("to be deleted\n", encoding="utf-8")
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
    """照政策件造合法封口形包线（P0-4 收口：钉现行法版＋子句表逐条对上 covers——
    夹具关心的是别的闸，覆盖表给最小合法形：每条命令一子句；
    sealed_hash＝除哈希自身外 canonical JSON 全文哈希）。"""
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
tools = ["write_file", "shell", "present", "task_done"]
budget = {{ calls = 30, tokens = 20000, context_tokens = 4000 }}
max_turns = {max_turns}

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
description = "自举二批夹具：构建工交付并收尾"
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


def _judged(s) -> list[dict]:
    kind = womod.event_kinds(womod.load_policy())["judged"]
    return [e["payload"] for e in s.ledger.events if e["type"] == kind]


# ---------------------------------------------------------------------------
# 轮尽自动交卷五题（设计①）——夹具工剧本
# ---------------------------------------------------------------------------
class _NeverDeliver:
    """夹具工（考题①）：落盘改动但全程不 present／task_done——轮尽撞 AGT-07。"""

    name = "selfhost-never-deliver@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        written = [(h.get("args") or {}).get("path") for h in history
                   if h.get("tool") == "write_file"]
        if "deliver.txt" not in written:
            return _tool("write_file", {"path": "deliver.txt", "content": "货\n"})
        if "notes.txt" not in written:
            return _tool("write_file", {"path": "notes.txt", "content": "账\n"})
        return _tool("shell", {"cmd": "true"})


class _BadCoder:
    """夹具工（考题②）：写坏既有测试，全程不交付——轮尽→自动交付→管线 fail。"""

    name = "selfhost-bad-coder@1"
    BROKEN = ("import unittest\n\n\n"
              "class TestPipeline(unittest.TestCase):\n"
              "    def test_green(self):\n"
              "        self.fail(\"自举二批夹具故意改红\")\n")

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        if not any(h.get("tool") == "write_file" for h in history):
            return _tool("write_file", {"path": "runtime/tests/test_pipeline.py",
                                        "content": self.BROKEN})
        return _tool("shell", {"cmd": "true"})


class _EmptyWorker:
    """夹具工（考题③）：零改动空转——轮尽照旧 task.failed（无假交付）。"""

    name = "selfhost-empty-worker@1"

    def complete(self, request: dict) -> dict:
        return _tool("shell", {"cmd": "true"})


class _PresentThenDrift:
    """夹具工（考题④）：自己 present 过，此后只打磨不收尾——轮尽不重复自动交付。"""

    name = "selfhost-present-drift@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        tools = [h.get("tool") for h in history]
        if "write_file" not in tools:
            return _tool("write_file", {"path": "DELIVERY.md",
                                        "content": "# 交付\n"})
        if "present" not in tools:
            return _tool("present", {"files": [{"path": "DELIVERY.md"}],
                                     "note": "模型自己声明的交付"})
        return _tool("shell", {"cmd": "true"})


class _Mutator:
    """夹具工（考题⑤）：改一件、删一件、增一件——自动面 targets＝git 实况三态。"""

    name = "selfhost-mutator@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        tools = [h.get("tool") for h in history]
        writes = [(h.get("args") or {}).get("path") for h in history
                  if h.get("tool") == "write_file"]
        if "out.txt" not in writes:
            return _tool("write_file", {"path": "out.txt", "content": "改过的内容\n"})
        if "shell" not in tools:
            return _tool("shell", {"cmd": "rm old.txt"})
        if "new.txt" not in writes:
            return _tool("write_file", {"path": "new.txt", "content": "新增\n"})
        return _tool("shell", {"cmd": "true"})


class ExamAutoDeliver(unittest.TestCase):
    """设计①考题：轮尽自动交卷的触发、对账、诚实判与边界。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = _repo(self.tmp)
        self.intents = self.tmp / "intent-events.ndjson"
        _seed_intents(self.intents)
        _Env(self, SIH_INTENT_EVENTS=str(self.intents),
             SIH_TASK=None, SIH_PLAN=None, SIH_TEST_SELECTOR=None)

    def _eng(self, builder, *, retry: bool = False, cmds: list | None = None):
        _register(builder.name, builder)
        agents = self.tmp / f"agents-{builder.name}-{retry}.toml"
        agents.write_text(AGENTS.format(provider=builder.name, max_turns=3),
                          encoding="utf-8")
        plan = self.tmp / f"plan-{builder.name}-{retry}.toml"
        plan.write_text(
            PLAN.format(retry_line="accept_retry_max = 1" if retry else ""),
            encoding="utf-8")
        envelope = _wo(cmds=cmds)
        eng = Engine(self.tmp / "run", agents_path=agents, plans_path=plan,
                     tasks_path=DEFAULT_TASKS, demo_src=self.repo)
        sid = eng.create("自举二批夹具单", arm="D", source=self.repo,
                         task_class="task.construction", workorder=envelope)
        return eng, sid

    def _invoked(self, s, tool: str) -> list[dict]:
        return [e["payload"] for e in s.ledger.events
                if e["type"] == "tool.invoked" and e["payload"].get("tool") == tool]

    def _presented_rows(self, s) -> list[dict]:
        return [e["payload"]["files"] for e in s.ledger.events
                if e["type"] == "evidence.presented"]

    def test_exhausted_writes_auto_deliver_and_pass(self):
        """考题①：写文件不交付 → 轮尽 → 自动 present（auto=true 落账）→ 管线 pass
        → completed；targets＝实际改动集合；task_done summary 报机械兜底。"""
        eng, sid = self._eng(_NeverDeliver, cmds=[
            {"cmd": "test -s deliver.txt", "provenance": _prov("user")}])
        st = eng.state(sid)
        s = eng.session(sid)
        self.assertEqual(st["done"], "completed",
                         [e["type"] for e in s.ledger.events])
        # auto=true 落账：present 与 task_done 两条 tool.invoked 都带开放键标记。
        present_rows = self._invoked(s, "present")
        self.assertEqual(len(present_rows), 1)
        self.assertTrue(present_rows[0].get("auto"))
        done_rows = self._invoked(s, "task_done")
        self.assertEqual(len(done_rows), 1)
        self.assertTrue(done_rows[0].get("auto"))
        summary = s.artifacts.get(done_rows[0]["args_ref"]).get("summary") or ""
        self.assertTrue(str(summary).startswith("轮尽自动交卷（机械兜底）"), summary)
        # targets＝实际改动（git 实况两件全 created）。
        presented = self._presented_rows(s)
        self.assertEqual(len(presented), 1)
        self.assertEqual({row["path"]: row["kind"] for row in presented[0]},
                         {"deliver.txt": "created", "notes.txt": "created"})
        # 管线真判过且 pass。
        judged = _judged(s)
        self.assertEqual(len(judged), 1)
        self.assertEqual(judged[-1]["verdict"], "pass")
        self.assertIn("task.completed", [e["type"] for e in s.ledger.events])

    def test_exhausted_bad_code_fails_without_retry(self):
        """考题②：写坏既有测试 → 轮尽 → 自动交付 → 管线 fail → task.failed
        reason 点名红命令；打回已耗尽（AGT-07）——无重试、无第二批判卷。"""
        eng, sid = self._eng(_BadCoder, retry=True, cmds=[
            {"cmd": cmd, "provenance": _prov("compiled")} for cmd in PIPE_CMDS])
        st = eng.state(sid)
        s = eng.session(sid)
        self.assertEqual(st["done"], "failed",
                         [e["type"] for e in s.ledger.events])
        judged = _judged(s)
        self.assertEqual(len(judged), 2)          # 一批两命令（打回重试未发生）
        self.assertEqual([row["verdict"] for row in judged], ["fail", "pass"])
        failed = [e["payload"] for e in s.ledger.events
                  if e["type"] == "task.failed"]
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0].get("rule"), "AGT-07")
        reason = str(failed[0].get("reason") or "")
        self.assertIn("轮尽自动交卷", reason)
        self.assertIn("无重试", reason)
        self.assertIn(PIPE_CMDS[0], reason)       # reason 点名红命令
        # 打回通知没有投（轮尽点不产生新 attempt——打回重试语义不动）。
        kicks = [e for e in s.ledger.events if e["type"] == "model.requested"
                 and e["payload"].get("retry_kick")]
        self.assertEqual(kicks, [])

    def test_exhausted_empty_tree_still_fails(self):
        """考题③：零改动轮尽 → 照旧 task.failed AGT-07（空卷不冒充交付）。"""
        eng, sid = self._eng(_EmptyWorker)
        st = eng.state(sid)
        s = eng.session(sid)
        self.assertEqual(st["done"], "failed",
                         [e["type"] for e in s.ledger.events])
        failed = [e["payload"] for e in s.ledger.events
                  if e["type"] == "task.failed"]
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0].get("rule"), "AGT-07")
        self.assertIn("超过最大轮数", str(failed[0].get("reason") or ""))
        self.assertEqual(self._presented_rows(s), [])   # 无假交付
        self.assertEqual(self._invoked(s, "present"), [])
        self.assertEqual(self._invoked(s, "task_done"), [])

    def test_exhausted_after_model_present_no_duplicate(self):
        """考题④：模型已 present → 轮尽不重复自动交付（无第二条 evidence.presented、
        无 auto=true 的 present），只机械补 task_done → 管线 pass → completed。"""
        eng, sid = self._eng(_PresentThenDrift, cmds=[
            {"cmd": "test -s DELIVERY.md", "provenance": _prov("user")}])
        st = eng.state(sid)
        s = eng.session(sid)
        self.assertEqual(st["done"], "completed",
                         [e["type"] for e in s.ledger.events])
        presented = self._presented_rows(s)
        self.assertEqual(len(presented), 1)               # 模型自己那一次，不重复
        present_rows = self._invoked(s, "present")
        self.assertEqual(len(present_rows), 1)
        self.assertIsNone(present_rows[0].get("auto"))    # 模型亲手调用，无 auto 标记
        done_rows = self._invoked(s, "task_done")
        self.assertEqual(len(done_rows), 1)
        self.assertTrue(done_rows[0].get("auto"))         # 机械补的收尾带标记
        judged = _judged(s)
        self.assertEqual(judged[-1]["verdict"], "pass")

    def test_auto_targets_match_git_reality_three_kinds(self):
        """考题⑤：自动面 targets＝实际改动（created／modified／deleted 三态照
        git diff --name-status 派生——多报少报被 present 对账闸天然挡住）。"""
        eng, sid = self._eng(_Mutator)
        st = eng.state(sid)
        s = eng.session(sid)
        self.assertEqual(st["done"], "completed",
                         [e["type"] for e in s.ledger.events])
        presented = self._presented_rows(s)
        self.assertEqual(len(presented), 1)
        self.assertEqual({row["path"]: row["kind"] for row in presented[0]},
                         {"new.txt": "created", "old.txt": "deleted",
                          "out.txt": "modified"})


# ---------------------------------------------------------------------------
# 会话面四题（设计②）
# ---------------------------------------------------------------------------
def _fake_run(returncodes):
    """造 subprocess.run 替身：按命令路径尾段给退出码（缺省 0），并留调用记录。"""
    calls: list[tuple[list, dict]] = []

    def run(cmd, **kwargs):
        calls.append((list(cmd), kwargs))
        code = 0
        for tail, rc in returncodes.items():
            if str(cmd[1]).endswith(tail):
                code = rc
        return SimpleNamespace(returncode=code, stdout="ok\n", stderr="")

    run.calls = calls
    return run


class ExamSessionFace(unittest.TestCase):
    """设计②考题：gates --face session 的跳 4 跑 20、明标、拒载与 reject 照旧。"""

    def setUp(self):
        self.faces_path = PATHS.get("core_law") / "gate-faces.toml"

    def _main(self, argv, returncodes=None):
        """夹具跑 gates.main：替换 subprocess（不真跑门）与台账写手（不真落行）。"""
        import gates as gatesmod
        # 待开口：gates 的函数级读面（GATES 表／load_gate_faces／gates_for_face／
        # alignment_problems／main）无命令口——CLI 注册表「gates」行只有 --face 单参，
        # 给不出门表读面；待设备开口「导出门表与对齐读面的命令口」。
        fake = _fake_run(returncodes or {})
        ledger_mock = mock.MagicMock()
        out = io.StringIO()
        with mock.patch.object(gatesmod, "subprocess") as sub, \
                mock.patch.object(gatesmod.ereg, "append_ledger_row", ledger_mock), \
                contextlib.redirect_stdout(out):
            sub.run = fake
            rc = gatesmod.main(list(argv))
        return rc, out.getvalue(), fake.calls, ledger_mock

    def test_face_session_skips_exactly_four_with_banner(self):
        """考题①：--face session 跳过恰 4 道（跳过清单住数据件）且输出带明标；
        台账不落行（会话克隆里的台账行无执法位、还会污染交付对账集合）。

        门数现算（正式台账门批改）：跳过清单照数据件逐字点名（四道是语义钉），
        跑几道＝GATES 总数减跳过数，不再手抄死数——门表增门考题不回红。
        """
        import gates as gatesmod
        faces, problems = gatesmod.load_gate_faces(self.faces_path)
        self.assertEqual(problems, [])
        self.assertEqual(set(faces), {"session"})
        skip = faces["session"]
        self.assertEqual(set(skip),
                         {"执法登记", "核签", "提交门", "自报"})   # 施工图定死四道
        selected, skipped = gatesmod.gates_for_face("session", faces)
        self.assertEqual(len(selected), len(gatesmod.GATES) - len(skip))
        self.assertEqual(skipped, skip)
        self.assertTrue({g[0] for g in selected}.isdisjoint(skip))
        rc, output, calls, ledger = self._main(["--face", "session"])
        self.assertEqual(rc, 0, output)
        self.assertEqual(len(calls), len(selected))
        self.assertIn(f"会话面：跳过 {len(skip)} 道", output)
        self.assertIn("（合并时点跑全量面）", output)
        last = json.loads(output.strip().splitlines()[-1])
        self.assertEqual(last["status"], "ok")
        self.assertEqual(last["detail"]["face"], "session")
        self.assertEqual(last["detail"]["skipped"], skip)
        ledger.assert_not_called()                        # 会话面不落台账行

    def test_default_face_unchanged(self):
        """考题②：缺省全量面行为逐字节不变——GATES 全表命令原序原参、台账照落、
        JSON detail 形不变、无会话面明标（门数现算，正式台账门批改）。"""
        import gates as gatesmod
        rows, problems = gatesmod.cr.load()
        self.assertEqual(problems, [])
        by_name = {r["name"]: r for r in rows}
        expected = [gatesmod._gate_cmd(by_name[cli]["path"], args)
                    for _, cli, args in gatesmod.GATES]
        rc, output, calls, ledger = self._main([])
        self.assertEqual(rc, 0, output)
        self.assertEqual(len(calls), len(gatesmod.GATES))
        self.assertEqual([cmd for cmd, _ in calls], expected)   # 命令与顺序不变
        self.assertEqual(calls[0][1].get("cwd"), gatesmod.ROOT)
        self.assertEqual(calls[0][1].get("timeout"), 1800)
        self.assertNotIn("会话面", output)
        total = len(gatesmod.GATES)
        self.assertIn(f"  {total} 道门：{total}/{total} 绿", output)
        last = json.loads(output.strip().splitlines()[-1])
        self.assertEqual(last["detail"], {"failed": []})        # detail 形逐键不变
        self.assertEqual(ledger.call_count, 1)                  # 台账照落
        self.assertEqual(set(ledger.call_args[0][0]), {g[0] for g in gatesmod.GATES})

    def test_unknown_gate_in_faces_rejected(self):
        """考题③：gate-faces.toml 点名不存在的门 → 拒载（fail-closed，一道门都不跑）。"""
        import gates as gatesmod
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "gate-faces.toml"
            bad.write_text('[face.session]\nskip = ["不存在门"]\n', encoding="utf-8")
            faces, problems = gatesmod.load_gate_faces(bad)
            self.assertEqual(faces, {})
            self.assertTrue(any("点名不存在" in p for p in problems))
            with mock.patch.object(gatesmod, "GATE_FACES_PATH", bad):
                rc, output, calls, _ = self._main(["--face", "session"])
        self.assertEqual(rc, 1, output)
        self.assertEqual(calls, [])                       # 拒载先于任何一道门
        self.assertIn("门面册", output)
        last = json.loads(output.strip().splitlines()[-1])
        self.assertEqual(last["status"], "reject")

    def test_red_gate_still_rejects_whole_face(self):
        """考题④：面内某门红 → 整体 reject 照旧（failed 点名红门、台账不落行；
        跑门数现算＝GATES 总数减跳过清单，正式台账门批改）。"""
        import gates as gatesmod
        rc, output, calls, ledger = self._main(
            ["--face", "session"], returncodes={"py/coverage.py": 1})
        self.assertEqual(rc, 1, output)
        self.assertEqual(len(calls), len(gatesmod.GATES) - 4)
        self.assertIn("[FAIL] 覆盖", output)
        last = json.loads(output.strip().splitlines()[-1])
        self.assertEqual(last["status"], "reject")
        self.assertEqual(last["detail"]["failed"], ["覆盖"])
        self.assertEqual(last["detail"]["skipped"],
                         ["核签", "提交门", "自报", "执法登记"])
        ledger.assert_not_called()

    def test_usage_contract_unchanged(self):
        """用法面不回退：非 --face 形的 argv 照旧 usage 2；--face 缺参同。"""
        import gates as gatesmod
        for argv in (["bogus"], ["--face"], ["--face", "session", "extra"]):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = gatesmod.main(list(argv))
            self.assertEqual(rc, 2, argv)
            self.assertEqual(json.loads(out.getvalue().strip().splitlines()[-1])
                             ["status"], "usage")


if __name__ == "__main__":
    unittest.main()

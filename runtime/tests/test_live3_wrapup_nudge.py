"""live3 真跑修复批（2026-11-13，会话 sdd48cbc08d）：催交提醒＋recreate 预算提档。

现场：模型第 24 轮测试即绿、工单目标产物已齐，此后 13 轮只打磨不交卷，
第 38 轮 AGT-06 预算熄火（builder tokens 80 万耗尽）——零交付收场。

修法两件（判据住数据件，代码只求值）：
一 催交提醒（照批 48「产物截止」＋批 44「只投一次」先例做对称件）：
   触发全满足才投——①带工单（workorder.sealed）且 output_schema.targets 非空；
   ②targets 各文件已在工作区存在（每轮现算，批 51 同款查件）；③最近一次
   run_tests（tool.returned）passed=true；④present／task_done 尚未发生（账本判）；
   ⑤本步能力面持有 present＋task_done；⑥第 turn+1 轮 ≥ wrapup_nudge_turn
   （0＝关；任务类别 > 计划 > 默认 1，配置住 tasks.toml／plan.toml）；
   ⑦本会话还没投过——投递标记＝账上 model.requested.wrapup_nudge（恰投一次，
   重放账本得同一答案）。文本三句：该交卷了／交卷走 present→task_done
   （validation 逐项 out_hash 或 {label, out_hash}）／工单外改动要么撤销要么
   在 present 里如实声明否则对账会被拒。
二 task.recreate 的 builder 预算档 tokens 800,000→1,200,000（live3 现场裁定；
   只动 builder 这一档，别的类不动）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import workorder as womod  # noqa: E402
from sihruntime.canon import canonical_json  # noqa: E402
from sihruntime.engine import (DEFAULT_CAPABILITIES, Engine, fold)  # noqa: E402
from sihruntime.policy import (PolicyError, load_agents,  # noqa: E402
                               load_capability_set, load_plan,
                               load_tasks)
from sihruntime.providers import PROVIDERS  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

DEFAULT_TASKS = RUNTIME / "agents" / "tasks.toml"
INTENT_OPENED = "intent.hypothesis.opened"
INTENT_TRANSITIONED = "intent.hypothesis.transitioned"


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=Path(cwd), capture_output=True,
                          text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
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


class WrapupNudgeConfig(unittest.TestCase):
    """一（配置面）：wrapup_nudge_turn 住 tasks.toml／plan.toml，加载即验。"""

    def setUp(self):
        os.environ.pop("SIH_TASK", None)
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _load(self, text: str) -> dict:
        path = self.tmp / "tasks.toml"
        path.write_text(text, encoding="utf-8")
        return load_tasks(path, {"p": {}, "loop": {}, "recreate_loop": {}},
                          {"dft": {}, "long_horizon_bugfix": {}},
                          ["tests_pass", "nodes_pass", "command"])

    def test_field_loads_from_tasks_toml(self):
        tasks = self._load(
            '[task.loop]\ndescription = "夹具"\nplan = "loop"\n'
            'profile = "dft"\ngate = "tests_pass"\nwrapup_nudge_turn = 3\n')
        self.assertEqual(tasks["loop"]["wrapup_nudge_turn"], 3)

    def test_rejects_non_int(self):
        with self.assertRaises(PolicyError):
            self._load(
                '[task.loop]\ndescription = "夹具"\nplan = "loop"\n'
                'profile = "dft"\ngate = "tests_pass"\n'
                'wrapup_nudge_turn = "3"\n')

    def test_missing_means_none(self):
        tasks = self._load(
            '[task.loop]\ndescription = "夹具"\nplan = "loop"\n'
            'profile = "dft"\ngate = "tests_pass"\n')
        self.assertIsNone(tasks["loop"]["wrapup_nudge_turn"])

    def test_real_plan_declares_knob_for_recreate(self):
        """生产面判据落位：wrapup_nudge_turn=1 住 plan.toml 的 recreate_loop
        （不落 tasks.toml——该件被资产 A4 签核钉住文件 sha，改动须随人签重签，
        本批不签；与 artifact_deadline_turn 同一条「任务类别>计划」接缝）。"""
        agents, _notice = load_capability_set(DEFAULT_CAPABILITIES.parent)
        plans = load_plan(DEFAULT_CAPABILITIES.parent / "plan.toml", agents)
        self.assertEqual(plans["recreate_loop"]["wrapup_nudge_turn"], 1)


def _seed_intents(path: Path) -> None:
    """造意图事件账：假设 h1 认准（state=C）——工单开工的前置。"""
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
                                     "t": len(lines), "prev": prev,
                                     "hash": digest}))
        prev = digest
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _envelope(targets: list[str]) -> dict:
    """照政策件造合法封口形包线（P0-4 收口：钉现行法版＋子句表逐条对上 covers；
    sealed_hash＝除哈希自身外 canonical JSON 全文哈希）。"""
    policy = womod.load_policy()
    tv = womod.task_validity(policy)
    rows = [{"cmd": "true", "provenance": "user"}]
    env = {
        "source_hyp": "h1",
        "kappa_at_seal": 1.0,
        "accept_cmds": rows,
        "output_schema": {"targets": targets},
    }
    if tv:
        rows[0][tv["covers_field"]] = ["C1"]
        env[tv["clauses_field"]] = [{tv["clause_id_field"]: "C1",
                                     "text": "夹具验收要求 1"}]
        env["policy_fp"] = policy["policy_version"]
    env["sealed_hash"] = womod.envelope_sha16(env)
    return env


BUILDER = {"id": "builder", "tools": ["read_file", "write_file", "run_tests",
                                      "present", "task_done"]}
PLAIN_READER = {"id": "reader", "tools": ["read_file", "run_tests"]}


class WrapupNoticeConditions(unittest.TestCase):
    """一（判据面）：触发条件逐项求值——全满足才投、恰投一次、负例不投。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        self.intents = self.tmp / "intent-events.ndjson"
        _seed_intents(self.intents)
        _Env(self, SIH_INTENT_EVENTS=str(self.intents))
        self.eng = Engine(self.tmp / "run", demo_src=self.repo)
        self._seq = 0

    def _session(self, extra_opened: dict | None = None) -> object:
        """开一个空会话目录（只用来在账本上摆事件，不跑模型；批 44 同款）。"""
        self._seq += 1
        sdir = self.eng.sessions_dir / f"live3{self._seq}"
        sdir.mkdir(parents=True, exist_ok=True)
        sess = self.eng.session(sdir.name)
        sess.work.mkdir(parents=True, exist_ok=True)
        opened = {
            "task": "live3 夹具", "plan": "recreate_loop", "arm": "D",
            "ctx_schema": "none", "base_commit": "0" * 40,
            "branch": "sih/live3",
        }
        opened.update(extra_opened or {})
        sess.ledger.append("session.opened", opened)
        return sess

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- 摆账面：工单封口＋targets 落地＋run_tests 绿 ----
    def _seal(self, targets: list[str]) -> None:
        # 事件名用字面量（L1 闭集扫描器盯动态 append 点；批 44 夹具同款做法）——
        # 名字本体与 core/law/workorder-policy.toml [events] 一致，由
        # test_workorder 的政策件现读断言另行盯住。
        env = _envelope(targets)
        env["snapshot_ref"] = "artifact:0.json"
        self.sess.ledger.append("workorder.sealed", env)

    def _write_target(self, rel: str, text: str = "v1\n") -> None:
        (self.sess.work / rel).write_text(text, encoding="utf-8")

    def _run_tests(self, passed: bool) -> None:
        self.sess.ledger.append("tool.returned", {
            "actor": "builder", "tool": "run_tests", "args_hash": "0" * 16,
            "out_hash": "1" * 16, "unc": 0.0, "step": "build",
            "summary": {"passed": passed, "returncode": 0 if passed else 1,
                        "output_sha": "a1b2c3d4e5f60718"},
        })

    def _nudge(self, agent: dict = BUILDER, turn: int = 0):
        return self.eng._wrapup_notice(self.sess, fold(self.sess), agent, turn)

    def test_fires_when_all_conditions_hold(self):
        self.sess = self._session()
        self._seal(["utils.py"])
        self._write_target("utils.py")
        self._run_tests(True)
        text = self._nudge()
        self.assertIsNotNone(text)
        # 三句都得在：该交卷／怎么交（present→task_done＋validation 形）／工单外改动
        self.assertIn("【催交】", text)
        self.assertIn("测试已绿", text)
        self.assertIn("该交卷了", text)
        self.assertIn("present", text)
        self.assertIn("task_done", text)
        self.assertIn("out_hash", text)
        self.assertIn("{label, out_hash}", text)
        self.assertIn("README", text)
        self.assertIn("对账会被拒", text)

    def test_delivered_exactly_once(self):
        """①全满足→恰投一次：账上出现带标记的 model.requested 后不再投。"""
        self.sess = self._session()
        self._seal(["utils.py"])
        self._write_target("utils.py")
        self._run_tests(True)
        self.assertIsNotNone(self._nudge())
        # 投递＝随下一次模型请求发出（批 44 同款：请求即投递证据）。
        self.sess.ledger.append("model.requested", {
            "actor": "builder", "turn": 1, "ctx_hash": "0" * 16,
            "input_tokens": 1, "token_source": "estimate",
            "estimate_tokens": 1, "wrapup_nudge": True,
        })
        self.assertIsNone(self._nudge(turn=1))
        self.assertIsNone(self._nudge(turn=2))

    def test_no_nudge_when_target_missing(self):
        """②targets 缺件→不投。"""
        self.sess = self._session()
        self._seal(["utils.py", "test_utils.py"])
        self._write_target("utils.py")
        self._run_tests(True)
        self.assertIsNone(self._nudge())

    def test_no_nudge_when_tests_not_green(self):
        """②测试未绿→不投：一次失败、一次没跑，都不投。"""
        self.sess = self._session()
        self._seal(["utils.py"])
        self._write_target("utils.py")
        self._run_tests(False)
        self.assertIsNone(self._nudge())
        # 没跑过测试同样不投（另开干净账本验证）。

    def test_no_nudge_without_any_run_tests(self):
        self.sess = self._session()
        self._seal(["utils.py"])
        self._write_target("utils.py")
        self.assertIsNone(self._nudge())

    def test_later_failed_run_cancels_earlier_pass(self):
        """最近一次 run_tests 定胜负：先绿后红→不投。"""
        self.sess = self._session()
        self._seal(["utils.py"])
        self._write_target("utils.py")
        self._run_tests(True)
        self._run_tests(False)
        self.assertIsNone(self._nudge())

    def test_no_nudge_after_present(self):
        """③已 present→不投（task_done 同理）。"""
        self.sess = self._session()
        self._seal(["utils.py"])
        self._write_target("utils.py")
        self._run_tests(True)
        self.sess.ledger.append("evidence.presented", {
            "files": [{"path": "utils.py", "kind": "created",
                       "sha": "0" * 16}],
            "note": "", "proof": "git-verified",
        })
        self.assertIsNone(self._nudge())

    def test_no_nudge_after_task_done(self):
        self.sess = self._session()
        self._seal(["utils.py"])
        self._write_target("utils.py")
        self._run_tests(True)
        self.sess.ledger.append("task.done", {
            "summary": "done", "files": [], "validation": [],
            "gate": None, "proof": "mechanical",
        })
        self.assertIsNone(self._nudge())

    def test_no_nudge_without_workorder(self):
        """④无工单会话→不投（targets 空表同判）。"""
        self.sess = self._session()
        self._write_target("utils.py")
        self._run_tests(True)
        self.assertIsNone(self._nudge())

    def test_no_nudge_with_empty_targets(self):
        self.sess = self._session()
        self._seal([])
        self._write_target("utils.py")
        self._run_tests(True)
        self.assertIsNone(self._nudge())

    def test_start_turn_gate(self):
        """⑥起始轮：wrapup_nudge_turn=3 时第 1/2 轮不投、第 3 轮起投。"""
        self.sess = self._session({"wrapup_nudge_turn": 3})
        self._seal(["utils.py"])
        self._write_target("utils.py")
        self._run_tests(True)
        self.assertIsNone(self._nudge(turn=0))
        self.assertIsNone(self._nudge(turn=1))
        self.assertIsNotNone(self._nudge(turn=2))

    def test_zero_disables(self):
        self.sess = self._session({"wrapup_nudge_turn": 0})
        self._seal(["utils.py"])
        self._write_target("utils.py")
        self._run_tests(True)
        self.assertIsNone(self._nudge(turn=5))

    def test_no_nudge_for_agent_without_delivery_tools(self):
        """⑤能力面没有 present＋task_done（如验收员）→不催它。"""
        self.sess = self._session()
        self._seal(["utils.py"])
        self._write_target("utils.py")
        self._run_tests(True)
        self.assertIsNone(self._nudge(agent=PLAIN_READER))


class _ScriptedProvider:
    """live3 夹具演员：落两件产物→跑测试（真跑）→之后只读不收工。"""

    name = "live3-scripted"
    calls: list[dict] = []

    def complete(self, request: dict) -> dict:
        type(self).calls.append({
            "turn": int(request.get("turn", -1)),
            "notices": list(request.get("notices") or []),
        })
        turn = int(request.get("turn", -1))
        if turn == 0:
            return {"action": "tool", "tool": "write_file",
                    "args": {"path": "utils.py",
                             "content": "def two():\n    return 2\n"},
                    "unc": 0.0}
        if turn == 1:
            return {"action": "tool", "tool": "write_file",
                    "args": {"path": "test_utils.py",
                             "content": ("import unittest\n\n"
                                         "from utils import two\n\n\n"
                                         "class T(unittest.TestCase):\n"
                                         "    def test_two(self):\n"
                                         "        self.assertEqual(two(), 2)\n")},
                    "unc": 0.0}
        if turn == 2:
            return {"action": "tool", "tool": "run_tests", "args": {},
                    "unc": 0.0}
        return {"action": "tool", "tool": "read_file",
                "args": {"path": "base.txt"}, "unc": 0.0}


AGENTS = """\
[agent.builder]
charter = "live3 夹具：落产物、跑测试、然后只读不收工。"
provider = "{provider}"
model = "demo"
tools = ["read_file", "write_file", "run_tests", "present", "task_done"]
budget = {{ calls = 200, tokens = 20000000, context_tokens = 8000 }}
max_turns = {max_turns}

[agent.writer]
charter = "占位写手。"
provider = "{provider}"
model = "demo"
tools = ["read_file"]
budget = {{ calls = 2, tokens = 1000, context_tokens = 1000 }}
max_turns = 1
"""

PLAN = """\
[plan.loop]
description = "live3 夹具：单步构建、无门"
profile = "long_horizon_bugfix"

[[plan.loop.step]]
id = "build"
agent = "builder"
needs = []
"""

TASKS = """\
[task.loop]
description = "live3 夹具类别"
plan = "loop"
profile = "long_horizon_bugfix"
gate = "command"
command = "true"
wrapup_nudge_turn = 1
"""


class WrapupNudgeEndToEnd(unittest.TestCase):
    """一（投递面）：真会话里提醒恰在一轮出现，账上恰一条带标记的请求。"""

    def setUp(self):
        os.environ.pop("SIH_TASK", None)
        os.environ.pop("SIH_PLAN", None)
        os.environ.pop("SIH_TEST_SELECTOR", None)

    def test_nudge_rides_exactly_one_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = _repo(tmp)
            intents = tmp / "intent-events.ndjson"
            _seed_intents(intents)
            _Env(self, SIH_INTENT_EVENTS=str(intents))
            PROVIDERS.setdefault(_ScriptedProvider.name, _ScriptedProvider)
            agents = tmp / "agents.toml"
            agents.write_text(
                AGENTS.format(provider=_ScriptedProvider.name, max_turns=8),
                encoding="utf-8")
            (tmp / "plan.toml").write_text(PLAN, encoding="utf-8")
            (tmp / "tasks.toml").write_text(TASKS, encoding="utf-8")
            eng = Engine(tmp / "run", agents_path=agents,
                         plans_path=tmp / "plan.toml", demo_src=repo)
            _ScriptedProvider.calls = []
            sid = eng.create("产出 utils.py", task_class="loop", ctx=False,
                             workorder=_envelope(["utils.py", "test_utils.py"]))
            sess = eng.session(sid)
            calls = list(_ScriptedProvider.calls)

            # 测试真的绿了（第 2 轮 run_tests 通过），否则夹具本身失效。
            runs = [ev["payload"] for ev in sess.ledger.events
                    if ev["type"] == "tool.returned"
                    and ev["payload"].get("tool") == "run_tests"]
            self.assertTrue(runs and runs[-1]["summary"]["passed"],
                            "夹具的 run_tests 没绿，催交前置不成立")
            self.assertGreaterEqual(len(calls), 5)

            # 恰一轮带催交提醒（第 3 轮起条件才全满足），之后不再重复。
            nudged = [c for c in calls
                      if any("【催交】" in n for n in c["notices"])]
            self.assertEqual(len(nudged), 1, [c["turn"] for c in calls])
            self.assertEqual(nudged[0]["turn"], 3)
            # 账面恰一条带 wrapup_nudge 标记的 model.requested（第 3 轮）。
            marked = [ev["payload"] for ev in sess.ledger.events
                      if ev["type"] == "model.requested"
                      and ev["payload"].get("wrapup_nudge")]
            self.assertEqual(len(marked), 1)
            self.assertEqual(marked[0]["turn"], 3)
            # 提醒文本三要素齐（该交卷／交卷路径＋validation 形／工单外改动）。
            # 包线执法批起，同轮 notices 里另有常驻的【工单包线】注入——按
            # 【催交】标记择取，不再假设它是第 0 条。
            text = next(n for n in nudged[0]["notices"] if "【催交】" in n)
            self.assertIn("该交卷了", text)
            self.assertIn("present", text)
            self.assertIn("{label, out_hash}", text)
            self.assertIn("README", text)


class RecreateBudgetUpgrade(unittest.TestCase):
    """二：builder 预算档 tokens 800,000→1,200,000（live3 现场裁定；只此一档）。

    批㉚（2026-11-25 用户裁定「撤 token 钱包」）后：六张工牌的 tokens 档全归 0
    ＝该档不设——live3 那次「加到 120 万」的现场裁定被后续裁定撤销。**沿革注释
    仍在法册里**（`core/law/budget-policy.toml` builder 段上方：不删不改），
    本件改为钉「现行值 0 ＋ 其它预算键照旧」。
    """

    def test_builder_tokens_upgraded(self):
        """现行值：builder 的 tokens 档＝0（批㉚裁定；live3 的 120 万已被撤销）。"""
        caps, _notice = load_capability_set(DEFAULT_CAPABILITIES.parent)
        self.assertEqual(caps["builder"]["budget"]["tokens"], 0)

    def test_other_capabilities_unchanged(self):
        """六张工牌的 tokens 档现均 0；**其它预算键一律照旧**（本单不碰）。"""
        caps, _notice = load_capability_set(DEFAULT_CAPABILITIES.parent)
        for name in ("writer", "writer_self", "applier", "verifier", "preflight"):
            self.assertEqual(caps[name]["budget"]["tokens"], 0)
        # builder 其它预算键照后续裁定：calls 也归零（0＝不设）。
        self.assertEqual(caps["builder"]["budget"]["calls"], 0)
        self.assertEqual(caps["builder"]["budget"]["context_tokens"], 12_000)
        # 2026-11-25 用户裁定：外部调用两档**默认 0＝不设**（引擎不替用户定钱数；
        # 此前是观测值 150k／270k，撤）。
        self.assertEqual(caps["builder"]["budget"]["external_call_tokens"], 0)
        self.assertEqual(caps["builder"]["budget"]["external_session_tokens"], 0)

    def test_agents_mirror_same_value(self):
        """agents.toml 兼容别名与 capabilities.toml 同批同值（其件头自述）。"""
        agents = load_agents(DEFAULT_CAPABILITIES.parent / "agents.toml")
        self.assertEqual(agents["builder"]["budget"]["tokens"], 0)


if __name__ == "__main__":
    unittest.main()

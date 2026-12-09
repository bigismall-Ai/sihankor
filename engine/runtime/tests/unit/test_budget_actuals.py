"""预算口径批（实付制）考题（2026-11-15）。

裁定：预算归一方案「一本账（实付制，估算只预警不判死）」用户已裁「同意」
（2026-11-14）；「逐轮实付相加」口径立法（context-ledger）。

病根（真跑冒烟 s9f68ad1c22 实证）：``gateway._spent_tokens`` 现行把每轮
``model.requested`` 的 ``input_tokens``（含全部历史估算）逐轮相加＝O(n²) 滚雪球——
30 万实付能被 120 万估算线掐死。本批改判死只吃每轮 ``model.responded`` 账面实付
usage 相加；估算只进预警读数（照 wrapup_nudge marks 先例挂 ``model.requested``
载荷，不新增事件型），绝不判死。

六考题（照施工图，先红后绿）：
  ①金标滚雪球：估算含全史滚雪球超线而账面实付低于线 → 现行必红（AGT-06 估算
    线掐死）、新口径放行跑满零 AGT-06（网关面＋scripted 会话面各一臂）；
  ②实付真超线：闸没拆——实付越过 tokens 线仍判死（AGT-06，现行绿）；判死轮次
    如实＝实付越线后的第一次模型调用（现行按估算早死一轮，本考题钉住新轮次）；
  ③O(n²) 消失：60+ 轮长剧本，spent 读数＝逐轮实付和（不许含估算），按实付线性；
  ④估算预警：估算超线的会话跑满后预警读数在场（投递标记＋notice 一行，恰投
    一次），零判死行；
  ⑤零回归：test_budget_zero 全绿；test_budget_manifest 全绿且迁移 parity 断言
    未动（本件程序化跑两件验之）；
  ⑥搭车件：bank.py [terminals] 终态名（映射键——落成绩行 verdict 列的字面量）
    越 [run].verdicts 闭集 → BankError 拒载；合法值→装载过；空段→照旧。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

（零真模型调用——全用夹具 provider／剧本演员。）
"""
from __future__ import annotations

import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime.artifacts import Artifacts            # noqa: E402
from sihruntime.engine import Engine                  # noqa: E402
from sihruntime.gateway import Gateway, Reject        # noqa: E402
from sihruntime.ledger import Ledger                  # noqa: E402
from sihruntime.providers import PROVIDERS            # noqa: E402

from bench import bank as bankmod                     # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")
# 待开口：bench 的函数级读面（runner／bank／judge／semantic_gate／local_bridges 等）
# 无命令口——CLI 注册表「bench」行只有 list／prepare／selfcheck／gate／run／
# scorecard／report 七口（题库与跑批级），给不出模块级函数；待设备开口
# 「可指定模块与夹具的分命令口」。

#: 估算超线的投递标记（照 wrapup_nudge／retry_kick 先例：挂在既有
#: ``model.requested`` 载荷上，「已投」唯一靠账本判——不新增事件型）。
ESTIMATE_OVER_MARK = "budget_estimate_over"

#: 预警 notice 的识别词（随请求喂回的一行如实读数——恰投一次）。
ESTIMATE_OVER_NOTICE = "预算预警"


# ---------------------------------------------------------------------------
# 共用夹具
# ---------------------------------------------------------------------------
def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True,
                          text=True, check=True)
    return proc.stdout.strip()


def _repo(tmp: Path, name: str = "repo") -> Path:
    """夹具靶仓：提交日期钉死（起点 commit 逐次可比）。"""
    repo = tmp / name
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    (repo / "add.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    env = dict(os.environ, GIT_AUTHOR_DATE="2026-01-01T00:00:00+00:00",
               GIT_COMMITTER_DATE="2026-01-01T00:00:00+00:00")
    subprocess.run(["git", "commit", "-q", "-m", "初始版本"], cwd=str(repo),
                   env=env, check=True)
    return repo


class _Paid:
    """一次成交的模型替身：账面实付 usage 恒 ``paid`` token（动作＝final）。"""

    def __init__(self, paid: int, seen: list | None = None):
        self.paid = int(paid)
        self.seen = seen if seen is not None else []

    def complete(self, request: dict) -> dict:
        self.seen.append(request)
        return {"action": "final", "text": "好", "unc": 0.0,
                "usage": {"tokens": self.paid}}


class _LoopPaid:
    """剧本演员：每轮重复同一个搜索、从不提补丁；账面实付恒 50 token/轮。

    与 test_budget_zero 的 _LoopSearch 同款动作形（用于 scripted 会话面），
    但带真 usage——实付口径的演员。
    """

    name = "budget-actuals-loop"

    def __init__(self, paid: int = 50):
        self.paid = int(paid)

    def complete(self, request: dict) -> dict:
        return {"action": "tool", "tool": "search",
                "args": {"pattern": "add", "glob": "*.py"}, "unc": 0.0,
                "usage": {"tokens": self.paid}}


PLAN = """\
[plan.budget_zero]
description = "预算口径夹具：单步调查"
profile = "long_horizon_bugfix"

[[plan.budget_zero.step]]
id = "investigate"
capability = "implementer"
needs = []
"""


def _caps(budget: str, provider: str, max_turns: int = 35) -> str:
    """夹具能力面件：一张写手工牌（预算行现给）。"""
    return (
        '[capability.writer]\ncharter = "夹具写手。"\n'
        f'provider = "{provider}"\nmodel = "demo"\n'
        'tools = ["read_file", "search"]\n'
        f"budget = {budget}\n"
        f"max_turns = {max_turns}\n"
    )


def _gateway(tmp: Path, tokens: int, calls: int = 100) -> Gateway:
    work = tmp / "work"
    work.mkdir(parents=True, exist_ok=True)
    agents = {"writer": {"tools": ["search"],
                         "budget": {"calls": calls, "tokens": tokens}}}
    return Gateway(Ledger(tmp / "ledger.ndjson"),
                   Artifacts(tmp / "artifacts"), agents, work)


def _sum_requested(events: list[dict]) -> int:
    """估算读数（账面机械和）：全部 model.requested 的 input_tokens 相加。"""
    return sum(int(ev["payload"].get("input_tokens", 0)) for ev in events
               if ev["type"] == "model.requested")


def _sum_responded(events: list[dict]) -> int:
    """实付读数（账面机械和）：全部 model.responded 的 tokens 相加。"""
    return sum(int(ev["payload"].get("tokens", 0)) for ev in events
               if ev["type"] == "model.responded")


def _agt06(events: list[dict]) -> list[dict]:
    return [ev for ev in events
            if ev["type"] == "task.failed"
            and ev["payload"].get("rule") == "AGT-06"]


# ---------------------------------------------------------------------------
# ①金标滚雪球：估算线掐不死实付低于线的会话
# ---------------------------------------------------------------------------
class SnowballEstimatesMustNotKill(unittest.TestCase):
    """① 每轮估算含全史（滚雪球）而账面实付低于线：现行必红，新口径放行跑满。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_gateway_snowball_runs_full_with_zero_agt06(self):
        """网关面：35 轮估算滚雪球（合计 297.5 万）超 30 万线，实付 7 万——零 AGT-06。"""
        gw = _gateway(self.tmp, tokens=300000)
        for turn in range(35):
            gw.model_call("writer", turn, _Paid(2000), {"agent": "writer"},
                          ctx={"tokens": 5000 * turn})
        events = gw.ledger.events
        self.assertEqual(len([ev for ev in events
                              if ev["type"] == "model.requested"]), 35)
        # 实付读数＝逐轮账面实付和（7 万）；估算读数（297.5 万）绝不混进判死面。
        self.assertEqual(_sum_responded(events), 35 * 2000)
        self.assertEqual(_sum_requested(events), 5000 * (34 * 35 // 2))
        self.assertEqual(gw._spent_tokens("writer"), 35 * 2000)
        self.assertEqual(_agt06(events), [], events)

    def test_scripted_session_snowball_runs_full(self):
        """scripted 会话面：实付 50/轮跑满 35 轮，估算滚雪球不再掐死（零 AGT-06）。"""
        actor = _LoopPaid.name
        PROVIDERS.setdefault(actor, _LoopPaid)
        repo = _repo(self.tmp)
        (self.tmp / "plan.toml").write_text(PLAN, encoding="utf-8")
        (self.tmp / "caps.toml").write_text(
            _caps("{ calls = 40, tokens = 8000, context_tokens = 12000 }",
                  provider=actor), encoding="utf-8")
        engine = Engine(self.tmp / "run", agents_path=self.tmp / "caps.toml",
                        plans_path=self.tmp / "plan.toml", demo_src=repo,
                        provider_override=actor)
        sid = engine.create("预算口径夹具：调查一下", plan_id="budget_zero",
                            source=repo, ctx=False)
        ledger = engine.session(sid).ledger
        events = ledger.events
        requested = [ev for ev in events if ev["type"] == "model.requested"]
        self.assertEqual(len(requested), 35, "写手没跑满 35 轮")
        failed = [ev for ev in events if ev["type"] == "task.failed"]
        self.assertTrue(failed, "轮数用尽应当按 AGT-07 收口")
        self.assertEqual(_agt06(events), [], failed)


# ---------------------------------------------------------------------------
# ②实付真超线：闸没拆，判死轮次如实
# ---------------------------------------------------------------------------
class ActualsOverLineStillKills(unittest.TestCase):
    """② 实付越过 tokens 线仍 AGT-06 判死（现行绿）；判死轮次＝越线后第一次调用。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_actual_over_line_still_kills(self):
        """网关面：实付 2 万/轮 × 30 万线——越线即 AGT-06（闸没拆；现行也绿）。"""
        gw = _gateway(self.tmp, tokens=300000)
        with self.assertRaises(Reject) as ctx:
            for turn in range(35):
                gw.model_call("writer", turn, _Paid(20000), {"agent": "writer"},
                              ctx={"tokens": 1000})
        self.assertEqual(ctx.exception.rule, "AGT-06")
        self.assertIn("token", ctx.exception.detail)
        # 实付真到了线（现行按估算可能死得更早；新口径死在实付越线后——见下一题）。
        events = gw.ledger.events
        requested = [ev for ev in events if ev["type"] == "model.requested"]
        self.assertGreaterEqual(_sum_responded(events), 300000)
        self.assertLessEqual(len(requested), 16)

    def test_death_turn_follows_actuals_not_estimates(self):
        """判死轮次钉在实付越线后的第一次模型调用（第 17 次尝试＝账上 16 请求）。"""
        gw = _gateway(self.tmp, tokens=300000)
        with self.assertRaises(Reject) as ctx:
            for turn in range(35):
                gw.model_call("writer", turn, _Paid(20000), {"agent": "writer"},
                              ctx={"tokens": 1000})
        self.assertEqual(ctx.exception.rule, "AGT-06")
        events = gw.ledger.events
        self.assertEqual(len([ev for ev in events
                              if ev["type"] == "model.requested"]), 16,
                         "判死轮次漂了：应死在实付越线（16 轮实付）后的第一次调用")

    def test_scripted_session_actual_over_line_kills(self):
        """scripted 会话面：实付 200/轮 × 千元线——跑几轮即 AGT-06 判死。"""
        actor = _LoopPaid.name
        PROVIDERS.setdefault(actor, _LoopPaid)
        repo = _repo(self.tmp, "repo-kill")
        (self.tmp / "plan-kill.toml").write_text(PLAN, encoding="utf-8")
        (self.tmp / "caps-kill.toml").write_text(
            _caps("{ calls = 40, tokens = 1000, context_tokens = 12000 }",
                  provider=actor), encoding="utf-8")
        engine = Engine(self.tmp / "run-kill",
                        agents_path=self.tmp / "caps-kill.toml",
                        plans_path=self.tmp / "plan-kill.toml", demo_src=repo,
                        provider_override=actor)
        sid = engine.create("预算口径夹具：实付超线", plan_id="budget_zero",
                            source=repo, ctx=False)
        events = engine.session(sid).ledger.events
        self.assertEqual(len(_agt06(events)), 1, "实付越线该判死（闸没拆）")


# ---------------------------------------------------------------------------
# ③O(n²) 消失：spent＝逐轮实付和，按实付线性
# ---------------------------------------------------------------------------
class QuadraticGone(unittest.TestCase):
    """③ 60+ 轮长剧本：spent 读数＝逐轮实付和（不许含估算），按实付线性。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_spent_is_linear_sum_of_actuals_over_60_rounds(self):
        """60 轮：每轮估算 1000×轮次（含全史），实付恒 100——spent 必须恰为 6000。"""
        gw = _gateway(self.tmp, tokens=1200000)
        rounds = 60
        for turn in range(rounds):
            gw.model_call("writer", turn, _Paid(100), {"agent": "writer"},
                          ctx={"tokens": 1000 * turn})
        events = gw.ledger.events
        self.assertEqual(len([ev for ev in events
                              if ev["type"] == "model.responded"]), rounds)
        # 线性恒等式：spent＝逐轮实付和（100×轮数），一分估算都不许混进。
        self.assertEqual(gw._spent_tokens("writer"), 100 * rounds)
        self.assertEqual(_sum_responded(events), 100 * rounds)
        self.assertEqual(_sum_requested(events), 1000 * (59 * 60 // 2))
        self.assertGreater(_sum_requested(events), 10 * 100 * rounds,
                           "估算面必须显著大于实付面（滚雪球形），否则夹具失真")
        self.assertEqual(_agt06(events), [])


# ---------------------------------------------------------------------------
# ④估算预警：读数在场、零判死行
# ---------------------------------------------------------------------------
class EstimateWarningReading(unittest.TestCase):
    """④ 估算超线而实付未超线：预警读数在场（标记＋notice 恰投一次），零判死。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_estimate_over_line_warning_present_no_kill(self):
        """跑满后：超线轮次带投递标记；notice 一行恰投一次；零判死行。"""
        seen: list[dict] = []
        gw = _gateway(self.tmp, tokens=300000)
        for turn in range(35):
            gw.model_call("writer", turn, _Paid(2000, seen), {"agent": "writer"},
                          ctx={"tokens": 5000 * turn})
        events = gw.ledger.events
        self.assertEqual(_agt06(events), [], "只预警，不判死")
        marked = [ev for ev in events if ev["type"] == "model.requested"
                  and ev["payload"].get(ESTIMATE_OVER_MARK)]
        self.assertTrue(marked, "估算超线的轮次没有预警读数（投递标记不在场）")
        # 如实：标记轮次的估算读数确实越线（第 11 轮起 5000×k(k+1)/2 > 30 万）。
        first_marked_turn = min(int(ev["payload"]["turn"]) for ev in marked)
        self.assertGreater(
            5000 * first_marked_turn * (first_marked_turn + 1) // 2, 300000)
        # 恰投一次：notice 一行只随第一次超线轮的请求喂回。
        notices = [str(r.get("notices") or []) for r in seen
                   if any(ESTIMATE_OVER_NOTICE in str(n)
                          for n in (r.get("notices") or []))]
        self.assertEqual(len(notices), 1, f"预警 notice 该恰投一次，实投 {len(notices)}")
        self.assertIn("估算", notices[0])
        self.assertIn(str(300000), notices[0])


# ---------------------------------------------------------------------------
# ⑤零回归：两件既有预算套全绿、迁移 parity 断言未动
# ---------------------------------------------------------------------------
def _run_probe_module(name: str, path: Path):
    """程序化跑一件既有套（跨件装载；失败原样带回）。"""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    suite = unittest.defaultTestLoader.loadTestsFromModule(module)
    result = unittest.TextTestRunner(verbosity=0, stream=io.StringIO()).run(suite)
    return result, module


class ZeroRegression(unittest.TestCase):
    """⑤ test_budget_zero 全绿；test_budget_manifest 全绿且 parity 断言未动。"""

    #: 迁移 parity 三考题（本批零触碰——在册且全绿即「断言未动」的机械证）。
    PARITY_TESTS = ("test_pointer_form_matches_inline_form_byte_for_byte",
                    "test_ledger_matches_pre_change_baseline",
                    "test_agt06_death_timing_zero_drift")

    def test_budget_suites_all_green_with_parity_intact(self):
        result_zero, _ = _run_probe_module(
            "test_budget_zero_actuals_probe", RUNTIME / "tests" / "test_budget_zero.py")
        self.assertTrue(result_zero.wasSuccessful(),
                        f"test_budget_zero 红了：{result_zero.errors} {result_zero.failures}")
        result_manifest, manifest_mod = _run_probe_module(
            "test_budget_manifest_actuals_probe",
            RUNTIME / "tests" / "test_budget_manifest.py")
        self.assertTrue(result_manifest.wasSuccessful(),
                        f"test_budget_manifest 红了：{result_manifest.errors} "
                        f"{result_manifest.failures}")
        # 迁移 parity 断言未动：三支 parity 考题仍在册且全绿（本批零触碰）。
        for parity in self.PARITY_TESTS:
            self.assertIsNotNone(getattr(manifest_mod.MigrationParity, parity, None),
                                 f"迁移 parity 考题不在册：{parity}")


# ---------------------------------------------------------------------------
# ⑥搭车件：[terminals] 终态名越 [run].verdicts 闭集＝拒载
# ---------------------------------------------------------------------------
MINI_SCHEMA = """\
[bank]
id = "probe-bank"
ruling = "bench-law"

[schema]
categories = ["bugfix_nodes", "bugfix", "gui_web", "recreate"]
env_forms = ["local-venv", "remote-docker"]
gates = ["nodes_pass", "command"]
source_fields = ["origin", "license", "fingerprint"]
gate_params = { nodes_pass = ["fail_to_pass"], command = ["accept_cmds"] }
env_params = { local-venv = ["repo_url", "base_commit", "install_cmd"], remote-docker = ["host", "image"] }
category_map = { bugfix_nodes = "bugfix_nodes", bugfix = "bugfix", gui_web = "gui_web", recreate = "task.recreate" }

[run]
max_tokens = 1500000
max_rounds = 60
scorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "ts"]
abort_kinds = ["crash", "guardrail", "copy_pollution"]
skip_terminals = []
verdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]

[terminals]
{TERMINALS}
"""

MINI_QUESTION = """\
[question]
id = "probe/mini"
source = { origin = "self:probe", license = "MIT", fingerprint = "sha256:deadbeef" }
category = "bugfix_nodes"
enabled = true

[question.judge]
gate = "nodes_pass"
fail_to_pass = ["test_calc.py::TestAdd::test_add"]

[question.env]
form = "local-venv"
repo_url = "file:///probe/mini"
base_commit = "0000000000000000000000000000000000000000"
install_cmd = "true"

[task]
text = "calc.add 应做加法，现在做的是减法；请修好它。"

[material]
gold_dir = "{gold_dir}"
"""


def _write_bank(tmp: Path, terminals_line: str, with_terminals: bool = True) -> Path:
    """探针题库：[terminals] 段现给（with_terminals=False＝空段照旧面）。"""
    book_dir = tmp / "questions"
    book_dir.mkdir(parents=True, exist_ok=True)
    gold_dir = tmp / "gold" / "mini"
    gold_dir.mkdir(parents=True, exist_ok=True)
    (gold_dir / "calc.py").write_text("def add(a, b):\n    return a + b\n",
                                      encoding="utf-8")
    (book_dir / "mini.toml").write_text(
        MINI_QUESTION.replace("{gold_dir}", str(gold_dir)), encoding="utf-8")
    schema = MINI_SCHEMA.replace("{TERMINALS}", terminals_line)
    if not with_terminals:
        schema = schema.split("[terminals]")[0]
    path = tmp / "bank.toml"
    path.write_text(schema
                    + '\n[[question]]\nid = "probe/mini"\n'
                      'book = "questions/mini.toml"\n', encoding="utf-8")
    return path


class TerminalsMappingClosedSet(unittest.TestCase):
    """⑥ [terminals] 终态名（映射键——落成绩行 verdict 列的字面量）越闭集＝拒载。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_legal_mapping_loads(self):
        """合法值（终态名 ∈ verdicts）→ 装载过，映射原样在册。"""
        path = _write_bank(self.tmp,
                           'states = { pending = "pending", '
                           'awaiting_input = "pending_input" }')
        bank = bankmod.load_bank(path)
        self.assertEqual(bank.terminals,
                         {"pending": "pending", "awaiting_input": "pending_input"})

    def test_out_of_set_terminal_rejected(self):
        """越集终态名 → BankError 拒载点名（终态名与闭集都在报错里）。"""
        path = _write_bank(self.tmp,
                           'states = { pending = "pending", paused = "paused" }')
        with self.assertRaises(bankmod.BankError) as ctx:
            bankmod.load_bank(path)
        self.assertIn("paused", str(ctx.exception))
        self.assertIn("verdicts", str(ctx.exception))

    def test_missing_terminals_section_unchanged(self):
        """空段（[terminals] 缺席）→ 照旧拒载（本批不改既有口径）。"""
        path = _write_bank(self.tmp, "", with_terminals=False)
        with self.assertRaises(bankmod.BankError) as ctx:
            bankmod.load_bank(path)
        self.assertIn("[terminals]", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()

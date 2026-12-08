"""批㉞考题（2026-11-25 用户裁定：内层过程限制全撤——工位 calls／max_turns 归 0＝不设）。

用户裁定原话（工单 WORKORDER-b34.md §裁定，逐字）：

  「轮数上限也是要取消的，防止无限跑，或者模型内部幻觉死循环，是引擎的防故障
   机制，而不是你说的设置一个拍脑袋的机制来兜底。如果我有一个超长程任务，比如
   监控一个系统一个月的波动，轮次必定超 60 几十倍，你这里设置了兜底，那么长程
   任务都做不了。」

主编排按 2026-11-09「裁定权下放」④直行：**同一原则覆盖内层**——工位自己的
calls／max_turns 与外层轮数同性质，一并归 0＝不设。防故障由引擎侧探活承担
（识别侧另单施工）；落地前空窗如实存在（跑飞跑到请求时限，席卡 timeout_s 现 900 秒）。

本件考六件事（照工单 §考题 1..6）：

  1 册面：六张工牌 calls 全归 0＝不设；chat 会话 calls 归 0；两件能力面件
    （capabilities.toml／agents.toml）各 6 条 max_turns 归 0；tasks.toml 的
    交付类放宽（max_turns_override 150）归 0；每处翻转带裁定注释。
  2 消费面（calls 档）：0＝不设上限＋**账照记**＋denied=0（抽查 writer／builder
    两个工位）；负例：正档照旧 AGT-06 判死；负数／非整数／布尔照旧拒载。
  3 消费面（max_turns 档）：0＝不限轮（跑 40 轮，远超原值 30；**改前语义：
    range(0)＝一轮都不跑**）；负例：正档轮尽照旧 AGT-07；负数／非整数／布尔
    照旧拒载。
  4 tasks.toml 交付类放宽失效（0）后：builder 长任务不被内层掐停；override=0
    语义＝不覆盖工牌（工牌亦 0＝不限轮，两读数在「不限轮」处汇合）。
  5 chat 会话 calls 4→0：多问几轮不被掐（py 面 SessionBudget 缺省读册）。
  6 回归：批㉚（test_bench_batch30_budget_rounds.py）＋批㉖ token 三件＋budget
    家族＋transport 三件全绿（另件跑，见 out-b34.md）。

跑法：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests
-p "test_b34_inner_limits_zero.py" -v`
（零真模型调用——全用夹具 provider／剧本演员。）
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime.artifacts import Artifacts            # noqa: E402
from sihruntime.budget_policy import (BudgetPolicyError,  # noqa: E402
                                      agent_budget, chat_session_budget,
                                      load_budget_policy)
from sihruntime.engine import DEFAULT_CAPABILITIES, Engine  # noqa: E402
from sihruntime.gateway import Gateway, Reject        # noqa: E402
from sihruntime.ledger import Ledger                  # noqa: E402
from sihruntime.policy import (PolicyError, load_capability_set,  # noqa: E402
                               load_tasks)
from sihruntime.providers import PROVIDERS            # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 生产面件（法源根）。
REAL_BOOK = PATHS.get("core_law") / "budget-policy.toml"
REAL_CAPS = DEFAULT_CAPABILITIES
REAL_ALIAS = RUNTIME / "agents" / "agents.toml"
REAL_TASKS = RUNTIME / "agents" / "tasks.toml"

#: 六张工牌（六张能力面工牌的 [[agent]] 段）。
SIX_AGENTS = ("writer", "writer_self", "applier", "verifier", "builder", "preflight")

#: 裁定原话（语义锚——数据件须原样记着）。
RULING_QUOTE = "轮数上限也是要取消的"
RULING_DATE = "2026-11-25"


# ---------------------------------------------------------------------------
# 共用夹具
# ---------------------------------------------------------------------------
def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True,
                          text=True, check=True)
    return proc.stdout.strip()


def _repo(tmp: Path) -> Path:
    """夹具靶仓（提交日期钉死）。"""
    repo = tmp / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    (repo / "add.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    env = dict(os.environ, GIT_AUTHOR_DATE="2026-01-01T00:00:00+00:00",
               GIT_COMMITTER_DATE="2026-01-01T00:00:00+00:00")
    subprocess.run(["git", "commit", "-q", "-m", "初始版本"], cwd=str(repo),
                   env=env, check=True)
    return repo


PLAN = """\
[plan.b34_probe]
description = "批㉞夹具：单步调查"
profile = "long_horizon_bugfix"

[[plan.b34_probe.step]]
id = "investigate"
capability = "implementer"
needs = []
"""


class _LoopSearch:
    """剧本演员：每轮重复同一个搜索、从不提补丁——用来数轮数。

    `limit`＝跑够这么多轮就交卷（0＝永不自交，用于正档轮尽负例）。
    """

    name = "b34-loop-search"

    def complete(self, request: dict) -> dict:
        turn = int(request.get("turn", 0) or 0)
        limit = int(getattr(self, "limit", 0) or 0)
        if limit and turn >= limit:
            return {"action": "final", "text": "好", "unc": 0.0}
        return {"action": "tool", "tool": "search",
                "args": {"pattern": "add", "glob": "*.py"}, "unc": 0.0}


class _LoopSearch40(_LoopSearch):
    """跑满 40 轮再交卷（远超被撤的 max_turns 原值 30）。"""

    name = "b34-loop-search-40"
    limit = 40


class _LoopForever(_LoopSearch):
    """永不自交（正档轮尽负例用）。"""

    name = "b34-loop-forever"
    limit = 0


def _caps_inline(budget: str, max_turns: str) -> str:
    """夹具能力面件（内联预算形——不走册指针，便于负例造形状）。"""
    return (
        '[capability.writer]\ncharter = "夹具写手。"\n'
        'provider = "b34-loop-search"\nmodel = "demo"\n'
        'tools = ["read_file", "search"]\n'
        f"budget = {budget}\n"
        f"max_turns = {max_turns}\n"
    )


def _note_blocks(text: str, prefix: str) -> list[str]:
    """按前缀收集裁定注释块（首行＋其后的续行——本批注释分两行写）。"""
    lines = text.splitlines()
    blocks = []
    for idx, ln in enumerate(lines):
        if not ln.strip().startswith(prefix):
            continue
        block = ln
        nxt = idx + 1
        while nxt < len(lines) and lines[nxt].strip().startswith("#"):
            block += "\n" + lines[nxt]
            nxt += 1
        blocks.append(block)
    return blocks


def _write_caps(root: Path, budget: str, max_turns: str, tag: str) -> Path:
    """把夹具能力面件写进独立子目录（装载面 load_capability_set 按目录解析）。"""
    d = root / tag
    d.mkdir(parents=True, exist_ok=True)
    (d / "capabilities.toml").write_text(_caps_inline(budget, max_turns),
                                         encoding="utf-8")
    return d


def _load_py_face(name: str, filename: str):
    """按路径装载 py 面模块（测试面跨面装载；代码面不跨面 import）。"""
    py_dir = str(PATHS.get("toolkit_devices"))
    if py_dir not in sys.path:
        sys.path.insert(0, py_dir)
    spec = importlib.util.spec_from_file_location(
        f"py_face_{name}", REPO / "py" / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"py_face_{name}"] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# 考题 1（册面）：内层两道数字全归 0，每处带裁定注释
# ---------------------------------------------------------------------------
class InnerLimitsZeroed(unittest.TestCase):
    """册面：calls 全 0、max_turns 全 0、交付类放宽归 0；注释逐处留痕。"""

    def test_six_agent_calls_are_zero(self):
        """考题 1a：六张工牌的 budget.calls 全为 0（＝不设）。"""
        for name in SIX_AGENTS:
            self.assertEqual(agent_budget(name)["calls"], 0,
                             f"{name} 的 calls 档没归零")
        policy = load_budget_policy()
        self.assertEqual(sorted(policy["agent"]), sorted(SIX_AGENTS))

    def test_chat_session_calls_zeroed(self):
        """考题 1b：[scene.chat.session] 的 calls 归 0＝不设（多问几轮不被掐）。"""
        self.assertEqual(chat_session_budget()["calls"], 0)

    def test_bench_and_construction_scenes_untouched(self):
        """考题 1c：另两段场景档本单不碰（已是 0，回归防漂）。"""
        policy = load_budget_policy()
        self.assertEqual(policy["scene"]["bench"]["writer"],
                         {"calls": 0, "tokens": 0})
        self.assertEqual(policy["scene"]["task.construction"]["run"],
                         {"calls": 0, "tokens": 0})

    def test_capability_cards_max_turns_all_zero(self):
        """考题 1d：两件能力面件各 6 条 max_turns 全归 0。"""
        for path in (REAL_CAPS, REAL_ALIAS):
            text = path.read_text(encoding="utf-8")
            lines = [ln for ln in text.splitlines()
                     if ln.strip().startswith("max_turns =")]
            self.assertEqual(len(lines), 6, f"{path} 的 max_turns 条数不对")
            for ln in lines:
                self.assertEqual(ln.strip(), "max_turns = 0", f"{path}: {ln}")

    def test_no_positive_max_turns_left_in_agents_dir(self):
        """考题 1e：runtime/agents/ 下不得再有正数 max_turns（按工单硬读数）。"""
        hits = []
        for path in sorted((RUNTIME / "agents").glob("*.toml")):
            for idx, ln in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if ln.strip().startswith("max_turns = "):
                    try:
                        val = int(ln.split("=", 1)[1].strip())
                    except ValueError:
                        continue
                    if val > 0:
                        hits.append(f"{path.name}:{idx} {ln.strip()}")
        self.assertEqual(hits, [], hits)

    def test_task_override_zeroed(self):
        """考题 1f：tasks.toml 的交付类放宽（max_turns_override）归 0。"""
        text = REAL_TASKS.read_text(encoding="utf-8")
        self.assertIn("max_turns_override = 0", text)
        self.assertNotIn("max_turns_override = 150", text)

    def test_each_flip_carries_ruling_note(self):
        """考题 1g：每处翻转带裁定注释（照批㉚的注释样式）。"""
        book = REAL_BOOK.read_text(encoding="utf-8")
        notes = _note_blocks(book, "# calls 2026-11-25 用户裁定归零")
        self.assertEqual(len(notes), 7, notes)
        for note in notes:
            self.assertIn("0＝不设", note)
            self.assertIn("归零不是不记，是不限", note)
            self.assertIn("原值", note)
            self.assertIn("未校准值", note)
        for path in (REAL_CAPS, REAL_ALIAS):
            text = path.read_text(encoding="utf-8")
            mnotes = _note_blocks(text, "# max_turns 2026-11-25 用户裁定归零")
            self.assertEqual(len(mnotes), 6, f"{path}: {len(mnotes)}")
            for note in mnotes:
                self.assertIn("0＝不设", note)
                self.assertIn("归零不是不记，是不限", note)
                self.assertIn("原值", note)
                self.assertIn("未校准值", note)

    def test_ruling_quote_recorded(self):
        """考题 1h：裁定原话与日期在册面留痕（语义不许走样）。"""
        text = REAL_BOOK.read_text(encoding="utf-8")
        self.assertIn(RULING_QUOTE, text)
        self.assertIn(RULING_DATE, text)


# ---------------------------------------------------------------------------
# 考题 2（消费面·calls 档）：0＝不设上限＋账照记＋denied=0
# ---------------------------------------------------------------------------
class CallsZeroEnforcement(unittest.TestCase):
    """消费面：calls=0 不掐停；账照记；负例照旧判死／拒载。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="b34-calls-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _gateway(self, calls: int, actor: str = "writer") -> Gateway:
        work = self.tmp / "work"
        work.mkdir(parents=True, exist_ok=True)
        agents = {actor: {"tools": ["search"],
                           "budget": {"calls": calls, "tokens": 0}}}
        return Gateway(Ledger(self.tmp / "ledger.ndjson"),
                       Artifacts(self.tmp / "artifacts"), agents, work)

    def test_zero_calls_never_denies_and_ledger_records(self):
        """考题 2a：calls=0 跑 40 次工具调用：denied=0，tool.invoked=40（账照记）。"""
        gw = self._gateway(0)
        for turn in range(40):
            gw.invoke("writer", "search", {"pattern": "add"}, turn=turn,
                      step="investigate")
        invoked = [ev for ev in gw.ledger.events if ev["type"] == "tool.invoked"]
        denied = [ev for ev in gw.ledger.events if ev["type"] == "denied"]
        self.assertEqual(len(invoked), 40, "账没照记（消耗／调用须逐次入账）")
        self.assertEqual(len(denied), 0, denied)

    def test_two_agents_from_real_book_are_unlimited(self):
        """考题 2b：抽查两个工位（writer／builder）——册面 calls=0 连跑远超原值。

        原值：writer 30 次、builder 80 次——现值 0＝不设，两处各跑 40／90 次，
        denied 皆 0，账皆照记。
        """
        for actor, rounds in (("writer", 40), ("builder", 90)):
            gw = self._gateway(agent_budget(actor)["calls"], actor=actor)
            for turn in range(rounds):
                gw.invoke(actor, "search", {"pattern": "add"}, turn=turn,
                          step="investigate")
            invoked = [ev for ev in gw.ledger.events
                       if ev["type"] == "tool.invoked" and ev["payload"].get("actor") == actor]
            denied = [ev for ev in gw.ledger.events if ev["type"] == "denied"]
            self.assertEqual(len(invoked), rounds, f"{actor} 账没照记")
            self.assertEqual(len(denied), 0, f"{actor}: {denied}")

    def test_positive_calls_still_kills(self):
        """负例（闸可杀）：正档 3 次 → 第 4 次照旧 AGT-06 判死。"""
        gw = self._gateway(3)
        for turn in range(3):
            gw.invoke("writer", "search", {"pattern": "add"}, turn=turn,
                      step="investigate")
        with self.assertRaises(Reject) as ctx:
            gw.invoke("writer", "search", {"pattern": "add"}, turn=3,
                      step="investigate")
        self.assertEqual(ctx.exception.rule, "AGT-06")

    def test_negative_and_bool_calls_rejected(self):
        """负例：负数／布尔 calls 照旧拒载（fail-closed）。"""
        for bad in ("-1", "true"):
            with self.assertRaises(PolicyError, msg=bad):
                self._load_caps(f"{{ calls = {bad}, tokens = 0, context_tokens = 12000 }}")

    def _load_caps(self, budget: str):
        d = _write_caps(self.tmp, budget, "35", f"caps{abs(hash(budget))}")
        caps, _notice = load_capability_set(d)
        return caps

    def test_book_rejects_negative_calls(self):
        """负例：册面 calls 负数照旧拒载（两面孔同款 fail-closed）。"""
        path = self.tmp / "book.toml"
        path.write_text(
            '[meta]\nruling_date = "2026-01-01"\nruling_quotes = ["x"]\n'
            'calibration = "v1"\nzero_semantics = "0＝不设"\n\n'
            '[[agent]]\nname = "writer"\n'
            'budget = { calls = -1, tokens = 0, context_tokens = 12000 }\n',
            encoding="utf-8")
        with self.assertRaises(BudgetPolicyError):
            load_budget_policy(path)


# ---------------------------------------------------------------------------
# 考题 3（消费面·max_turns 档）：0＝不限轮
# ---------------------------------------------------------------------------
class MaxTurnsZeroEnforcement(unittest.TestCase):
    """消费面：max_turns=0 不限轮；负例：正档轮尽／坏值拒载。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="b34-turns-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        PROVIDERS.setdefault(_LoopSearch.name, _LoopSearch)
        PROVIDERS.setdefault(_LoopSearch40.name, _LoopSearch40)
        PROVIDERS.setdefault(_LoopForever.name, _LoopForever)

    def _run(self, caps_path: Path, provider: str) -> list[dict]:
        repo = _repo(self.tmp)
        (self.tmp / "plan.toml").write_text(PLAN, encoding="utf-8")
        engine = Engine(self.tmp / "run", agents_path=caps_path,
                        plans_path=self.tmp / "plan.toml", demo_src=repo,
                        provider_override=provider)
        sid = engine.create("批㉞夹具：调查一下", plan_id="b34_probe",
                            source=repo, ctx=False)
        return engine.session(sid).ledger.events

    def test_zero_max_turns_runs_beyond_old_cap(self):
        """考题 3a：max_turns=0 跑满 40 轮（远超原值 30），无 AGT-07 轮尽判死。

        改前语义：`range(0)`＝一轮都不跑（工单点名的「预算 0＝一次都不许用」）。
        """
        d = _write_caps(self.tmp,
                        "{ calls = 0, tokens = 0, context_tokens = 12000 }", "0",
                        "caps0")
        events = self._run(d / "capabilities.toml", _LoopSearch40.name)
        requested = [ev for ev in events if ev["type"] == "model.requested"]
        invoked = [ev for ev in events if ev["type"] == "tool.invoked"]
        failed = [ev for ev in events if ev["type"] == "task.failed"]
        self.assertEqual(len(invoked), 40, "max_turns=0 没跑到 40 轮")
        self.assertEqual(len(requested), 41, "模型请求数不对（40 轮＋1 次交卷）")
        self.assertEqual([ev for ev in failed
                          if ev["payload"].get("rule") == "AGT-07"], [],
                         "max_turns=0 不该有轮尽判死")

    def test_real_cards_run_beyond_old_cap(self):
        """考题 3b：生产能力面件（writer 原 30／builder 原 30）现 0＝不限轮。"""
        caps, _notice = load_capability_set(REAL_CAPS.parent)
        self.assertEqual(caps["writer"]["max_turns"], 0)
        self.assertEqual(caps["builder"]["max_turns"], 0)
        repo = _repo(self.tmp)
        (self.tmp / "plan.toml").write_text(PLAN, encoding="utf-8")
        engine = Engine(self.tmp / "run", agents_path=REAL_CAPS,
                        plans_path=self.tmp / "plan.toml", demo_src=repo,
                        provider_override=_LoopSearch40.name)
        sid = engine.create("批㉞夹具：生产工牌", plan_id="b34_probe",
                            source=repo, ctx=False)
        events = engine.session(sid).ledger.events
        requested = [ev for ev in events if ev["type"] == "model.requested"]
        invoked = [ev for ev in events if ev["type"] == "tool.invoked"]
        self.assertEqual(len(invoked), 40, "生产工牌没跑到 40 轮")
        self.assertEqual(len(requested), 41, "模型请求数不对（40 轮＋1 次交卷）")

    def test_positive_max_turns_still_exhausts(self):
        """负例（闸可杀）：正档 5 轮 → 第 5 轮后照旧 AGT-07 判死。"""
        d = _write_caps(self.tmp,
                        "{ calls = 0, tokens = 0, context_tokens = 12000 }", "5",
                        "caps5")
        events = self._run(d / "capabilities.toml", _LoopForever.name)
        requested = [ev for ev in events if ev["type"] == "model.requested"]
        failed = [ev for ev in events if ev["type"] == "task.failed"]
        self.assertEqual(len(requested), 5, "正档没按 5 轮掐停")
        self.assertTrue(any(ev["payload"].get("rule") == "AGT-07" for ev in failed),
                        failed)

    def test_loader_accepts_zero_max_turns(self):
        """考题 3c：装载面放行 max_turns = 0（改前：0 与负数一律拒载）。"""
        d = _write_caps(self.tmp,
                        "{ calls = 0, tokens = 0, context_tokens = 12000 }", "0",
                        "caps_ok")
        loaded, _notice = load_capability_set(d)
        self.assertEqual(loaded["writer"]["max_turns"], 0)

    def test_loader_rejects_negative_max_turns(self):
        """负例：负数 max_turns 照旧拒载（fail-closed）。"""
        d = _write_caps(self.tmp,
                        "{ calls = 0, tokens = 0, context_tokens = 12000 }", "-1",
                        "caps_neg")
        with self.assertRaises(PolicyError):
            load_capability_set(d)

    def test_loader_rejects_non_integer_and_bool_max_turns(self):
        """负例：非整数／布尔 max_turns 照旧拒载（fail-closed）。"""
        for bad in ('"30"', "true"):
            d = _write_caps(self.tmp,
                            "{ calls = 0, tokens = 0, context_tokens = 12000 }",
                            bad, f"caps_bad_{abs(hash(bad))}")
            with self.assertRaises(PolicyError, msg=bad):
                load_capability_set(d)


# ---------------------------------------------------------------------------
# 考题 4：tasks.toml 交付类放宽失效（0）→ builder 长任务不被内层掐停
# ---------------------------------------------------------------------------
class TaskOverrideZero(unittest.TestCase):
    """override 归 0：装载放行；0＝不覆盖工牌；长任务不被内层掐停。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="b34-override-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        PROVIDERS.setdefault(_LoopSearch.name, _LoopSearch)
        PROVIDERS.setdefault(_LoopSearch40.name, _LoopSearch40)

    def _engine(self):
        from sihruntime import gates as gatesmod
        return Engine(self.tmp / "plain"), gatesmod

    def _tasks_text(self, override: str) -> str:
        return (
            '[task."task.recreate"]\ndescription = "交付/重建类"\n'
            'plan = "recreate_loop"\nprofile = "long_horizon_bugfix"\n'
            'gate = "command"\ncommand = "true"\n'
            f"max_turns_override = {override}\n"
        )

    def test_loader_accepts_zero_override(self):
        """考题 4a：装载面放行 max_turns_override = 0（改前：minimum=1，0 拒载）。"""
        path = self.tmp / "tasks.toml"
        path.write_text(self._tasks_text("0"), encoding="utf-8")
        eng, gatesmod = self._engine()
        tasks = load_tasks(path, eng.plans, eng.ctx_profiles,
                           gatesmod.gate_names())
        self.assertEqual(tasks["task.recreate"]["max_turns_override"], 0)

    def test_loader_rejects_negative_and_bool_override(self):
        """负例：负数／布尔 override 照旧拒载。"""
        eng, gatesmod = self._engine()
        for bad in ("-1", "true"):
            path = self.tmp / f"tasks_{abs(hash(bad))}.toml"
            path.write_text(self._tasks_text(bad), encoding="utf-8")
            with self.assertRaises(PolicyError, msg=bad):
                load_tasks(path, eng.plans, eng.ctx_profiles,
                           gatesmod.gate_names())

    def test_real_tasks_file_override_is_zero(self):
        """考题 4b：生产 tasks.toml 的交付类放宽＝0（原 150）。"""
        eng, gatesmod = self._engine()
        tasks = load_tasks(REAL_TASKS, eng.plans, eng.ctx_profiles,
                           gatesmod.gate_names())
        self.assertEqual(tasks["task.recreate"]["max_turns_override"], 0)

    def test_override_zero_falls_back_to_card_and_card_zero_is_unlimited(self):
        """考题 4c：override=0＝不覆盖工牌；工牌亦 0＝不限轮——两读数汇合。

        夹具：工牌 max_turns=0（不限轮）＋任务类别 override=0 → 跑满 40 轮不被掐停。
        """
        d = _write_caps(self.tmp,
                        "{ calls = 0, tokens = 0, context_tokens = 12000 }", "0",
                        "caps")
        repo = _repo(self.tmp)
        (self.tmp / "plan.toml").write_text(PLAN, encoding="utf-8")
        engine = Engine(self.tmp / "run", agents_path=d / "capabilities.toml",
                        plans_path=self.tmp / "plan.toml", demo_src=repo,
                        provider_override=_LoopSearch40.name)
        sid = engine.create("批㉞夹具：交付类长任务", plan_id="b34_probe",
                            source=repo, ctx=False)
        events = engine.session(sid).ledger.events
        invoked = [ev for ev in events if ev["type"] == "tool.invoked"]
        self.assertEqual(len(invoked), 40, "override=0＋工牌=0 没跑到 40 轮")


# ---------------------------------------------------------------------------
# 考题 5：chat 会话 calls 4→0——多问几轮不被掐（py 面消费）
# ---------------------------------------------------------------------------
class ChatSessionCallsZero(unittest.TestCase):
    """py 面：SessionBudget 缺省读册 [scene.chat.session]；0＝不掐停、账照记。"""

    def test_py_book_reads_zero_calls(self):
        """考题 5a：py 面读册器读到的 chat 会话 calls＝0。"""
        pymod = _load_py_face("budget_policy_b34", "budget_policy.py")
        self.assertEqual(pymod.chat_session_budget()["calls"], 0)

    def test_session_budget_zero_never_over_line(self):
        """考题 5b：缺省 SessionBudget 的 calls 档 0＝不设——连问 10 轮不被掐。"""
        cw = _load_py_face("chat_worker_b34", "chat_worker.py")
        budget = cw.SessionBudget()
        self.assertEqual(budget.budget_calls, 0)
        for _ in range(10):
            budget.spend(100)
        self.assertFalse(budget.over_line(), "calls=0 还被掐停")
        self.assertEqual(budget.calls, 10, "账没照记（调用次数须逐次入账）")

    def test_session_budget_positive_still_over_line(self):
        """负例（闸可杀）：正档 4 次 → 第 4 次照旧越线。"""
        cw = _load_py_face("chat_worker_b34", "chat_worker.py")
        budget = cw.SessionBudget(budget_calls=4, budget_tokens=0)
        for _ in range(3):
            budget.spend(100)
        self.assertFalse(budget.over_line())
        budget.spend(100)
        self.assertTrue(budget.over_line())


if __name__ == "__main__":
    unittest.main()

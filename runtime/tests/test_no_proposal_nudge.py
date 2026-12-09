"""无提案收口提醒批（2026-11-14）——治「只调查不交卷」。

病根＝20 题首分实证：5 单空补丁（16-21 轮全程 read/search，一次成功补丁提案都
没提），而模型全程都在看新文件——现有三道提醒的触发域都不含这个失败模式：

  · 催交提醒（wrapup_nudge）：要「测试已绿＋工单目标产物已齐」——空补丁单两样
    都没有，不进它的域；
  · 收敛提醒（converge_nudge）：要「步内预算过 2/3」——空补丁单在 30 轮上限内
    自然收口，2/3（第 20 轮起）比该催的时点晚；
  · 停滞提醒（stall_nudge）：要「连续 N 轮无新证据」——模型一直在看新文件，不打转。

谁都不催它交卷，于是轮尽空卷收场。

修法（本批）：**产提案步**（能力面持有 propose_patch 的步——investigate／build 类）
轮数过半仍无一次**成功**补丁提案 → 恰投一次【收口提醒】；轮尽仍无提案照旧按空卷
判（AGT-07／AGT-06 终局照旧，提醒不延长任何上限）。

判据住数据件（`runtime/agents/plan.toml` 的 `[plan.recreate_loop]`
`no_proposal_nudge_ratio = "1/2"`）：值 0／缺段＝关（行为逐字节不变）。

预期红绿点（先红后绿双阶段；红＝修前跑本件必红——无此提醒机制）：
  * 红（修前）：`Engine` 没有 `_no_proposal_notice` → 判据面各条 ERROR；
    `plan.toml` 没有 `no_proposal_nudge_ratio` 键 → 配置面各条 ERROR；
    真跑面「收口提醒须且只须在第 15 轮投出」FAIL（模型全程收不到提醒）；
    坏比例形未被拒载 → FAIL。
  * 绿（修后）：全绿 21 条；关态（值 "0"／缺键）请求流与基线逐字节一致。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime.engine import DEFAULT_CAPABILITIES, Engine, fold  # noqa: E402
from sihruntime.policy import (PolicyError, load_capability_set,  # noqa: E402
                               load_plan, parse_ratio)
from sihruntime.providers import PROVIDERS  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

#: 生产面能力面件（权威）与计划件。
REAL_CAPS = DEFAULT_CAPABILITIES
REAL_PLAN = RUNTIME / "agents" / "plan.toml"

#: 夹具计划件：比例行可插拔（开／关／缺）。
PLAN_TMPL = """\
[plan.nudge]
description = "无提案收口夹具：单步调查"
profile = "long_horizon_bugfix"
{ratio_line}
[[plan.nudge.step]]
id = "investigate"
capability = "implementer"
needs = []
"""

#: 修前基线（冻结自**加本机制之前**的代码——HEAD 版 runtime 实跑「关态」请求流
#: 的 sha256）：关态下模型可见的请求流必须逐字节等于它。改能力面工牌／计划件／
#: 请求装配都会让这条红——那是漂移，不是回归。
# 基线随批换血（2026-11-18 写饥饿触发域换装批）：写饥饿提醒首次在「只读不写」
# 的 30 轮会话发声（考题⑤形态正是写饥饿——发声合法），请求流随之合法漂移。
# B27 全量回归：工具面继续进化后关态请求流合法漂移，重新冻结实测哈希。
BASELINE_SHA256 = "8a0c18ab8992cf7801302b52a6c5ee19eb32015dcdf7af8baa1f6d6283e57756"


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


def _stream_sha(calls: list[dict]) -> str:
    """请求流摘要（会话名抹掉——会话名每次随机，其余逐字节可比）。"""
    body = json.dumps([call["request"] for call in calls],
                      ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# 一（配置面）：比例住数据件，加载即验
# ---------------------------------------------------------------------------
class RatioPlate(unittest.TestCase):
    """判据住 plan.toml：比例是分数串，值 0／缺段＝关。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _caps(self):
        caps, _notice = load_capability_set(REAL_CAPS.parent)
        return caps

    def _load(self, ratio_line: str):
        path = self.tmp / "plan.toml"
        path.write_text(PLAN_TMPL.format(ratio_line=ratio_line), encoding="utf-8")
        return load_plan(path, self._caps())

    def test_production_ratio_lives_in_plan(self):
        """生产面：比例住 plan.toml 的 [plan.recreate_loop]（不是代码里的常量）。"""
        plans = load_plan(REAL_PLAN, self._caps())
        self.assertEqual(plans["recreate_loop"]["no_proposal_nudge_ratio"], "1/2")

    def test_uncalibrated_note_present(self):
        """生产件标「未校准 v1」＋20 题首分读数出处（校准依据写进数据件）。"""
        text = REAL_PLAN.read_text(encoding="utf-8")
        self.assertIn("未校准 v1", text, "plan.toml 缺未校准注记")
        self.assertIn("20 题首分", text, "plan.toml 缺 20 题首分读数出处")

    def test_valid_ratio_accepted(self):
        """合法分数串照收（1/2、2/3 都认）。"""
        for value in ("1/2", "2/3", "3/4"):
            plans = self._load(f'no_proposal_nudge_ratio = "{value}"\n')
            self.assertEqual(plans["nudge"]["no_proposal_nudge_ratio"], value)

    def test_zero_accepted_and_means_off(self):
        """值 0 是合法的「关」写法（不许当坏形拒载）。"""
        plans = self._load('no_proposal_nudge_ratio = "0"\n')
        self.assertEqual(plans["nudge"]["no_proposal_nudge_ratio"], "0")

    def test_bad_shapes_rejected(self):
        """坏形即拒载（失败关闭，不猜）。"""
        for bad in ('"x/y"', '"2"', '"2/0"', '"1/0"', '"-1/2"', "2", "1.5", "true"):
            with self.assertRaises(PolicyError, msg=f"坏比例未被拒：{bad}"):
                self._load(f"no_proposal_nudge_ratio = {bad}\n")

    def test_absent_means_off(self):
        """缺键＝关（读出来是 None，引擎按关处理）。"""
        plans = self._load("")
        self.assertIsNone(plans["nudge"]["no_proposal_nudge_ratio"])

    def test_parse_ratio_semantics(self):
        """比例口径：整数比，不走浮点（0/2、2/0 一律不认）。"""
        self.assertEqual(parse_ratio("1/2"), (1, 2))
        self.assertIsNone(parse_ratio("0/2"))
        self.assertIsNone(parse_ratio("2/0"))


# ---------------------------------------------------------------------------
# 二（判据面）：触发条件（账本夹具：只摆事件、不跑模型）
# ---------------------------------------------------------------------------
class _NudgeFixture(unittest.TestCase):
    """账本夹具：照 live3／live4 提醒夹具同款做法。"""

    #: 比例行（子类可改：开／关／缺）。
    RATIO_LINE = 'no_proposal_nudge_ratio = "1/2"\n'

    def setUp(self):
        os.environ.pop("SIH_TASK", None)
        os.environ.pop("SIH_PLAN", None)
        os.environ.pop("SIH_TEST_SELECTOR", None)
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        self.plan_path = self.tmp / "plan.toml"
        self.plan_path.write_text(PLAN_TMPL.format(ratio_line=self.RATIO_LINE),
                                  encoding="utf-8")
        self.eng = Engine(self.tmp / "run", agents_path=REAL_CAPS,
                          plans_path=self.plan_path, demo_src=self.repo)
        sdir = self.eng.sessions_dir / "nudge-1"
        sdir.mkdir(parents=True, exist_ok=True)
        self.sess = self.eng.session(sdir.name)
        self.sess.work.mkdir(parents=True, exist_ok=True)
        self.sess.ledger.append("session.opened", {
            "task": "无提案收口夹具", "plan": "nudge", "arm": "D",
            "ctx_schema": "none", "base_commit": "0" * 40, "branch": "sih/nudge",
        })

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- 摆账 ----
    def _step_started(self, step: str = "investigate") -> None:
        self.sess.ledger.append("step.started", {"step": step, "agent": "writer"})

    def _propose_ok(self, turn: int, step: str = "investigate") -> None:
        """成功提案：tool.invoked ＋ tool.returned，结果带 path（成功口径）。"""
        args_ref = self.sess.artifacts.put({"path": "base.txt", "new_content": "x\n"})
        self.sess.ledger.append("tool.invoked", {
            "actor": "writer", "tool": "propose_patch", "args_ref": args_ref,
            "args_hash": "1" * 16, "turn": turn, "step": step,
        })
        out = self.sess.artifacts.put({
            "path": "base.txt", "kind": "replace", "old_sha": "0" * 16,
            "new_sha": "1" * 16, "diff": "", "changed": True,
        })
        self.sess.ledger.append("tool.returned", {
            "actor": "writer", "tool": "propose_patch", "args_hash": "1" * 16,
            "out_hash": out, "unc": 0.0, "step": step, "summary": {},
        })

    def _propose_rejected(self, turn: int, step: str = "investigate") -> None:
        """被拒提案：tool.rejected，结果无 path（不算成功）。"""
        args_ref = self.sess.artifacts.put({"path": "base.txt", "new_content": "x\n"})
        self.sess.ledger.append("tool.invoked", {
            "actor": "writer", "tool": "propose_patch", "args_ref": args_ref,
            "args_hash": "2" * 16, "turn": turn, "step": step,
        })
        out = self.sess.artifacts.put({"error": "拒了", "tool": "propose_patch",
                                       "rejected": True})
        self.sess.ledger.append("tool.rejected", {
            "actor": "writer", "tool": "propose_patch", "args_hash": "2" * 16,
            "out_hash": out, "rule": "AGT-03", "detail": "拒了", "step": step,
        })

    def _delivered(self, turn: int, mark: str = "no_proposal_nudge") -> None:
        """提醒已随某轮请求发出（model.requested 带投递标记）。"""
        self.sess.ledger.append("model.requested", {
            "actor": "writer", "turn": turn, "ctx_hash": "0" * 16,
            "input_tokens": 1, "token_source": "estimate",
            "estimate_tokens": 1, mark: True,
        })

    # ---- 求值 ----
    def _writer(self) -> dict:
        return self.eng.agents["writer"]

    def _step(self, sid: str = "investigate") -> dict:
        return {"id": sid, "agent": "writer", "capability": "implementer",
                "needs": []}

    def _notice(self, turn: int, max_turns: int = 30, agent: dict | None = None,
                step: dict | None = None):
        return self.eng._no_proposal_notice(self.sess, fold(self.sess),
                                            agent or self._writer(),
                                            step or self._step(), turn, max_turns)


class NudgeTrigger(_NudgeFixture):
    """考题①②③④：触发条件与四件套内容。"""

    def test_fires_at_half_turn_budget(self):
        """考题①：30 轮上限 × 1/2 ＝ 第 15 轮起投（第 14 轮不投）。"""
        self.assertIsNone(self._notice(13))
        text = self._notice(14)
        self.assertIsNotNone(text, "第 15 轮应投收口提醒")
        self.assertIn("15/30", text, "提醒须写清已调查轮数（当前/上限）")
        self.assertIn("剩余 15", text, "提醒须写清剩余轮数")
        self.assertIn("尚无补丁提案", text, "提醒须写清尚无补丁提案")
        self.assertIn("空卷将按失败判", text, "提醒须写清空卷后果")
        self.assertIn("让验收管线判定", text, "提醒须引导进交付→管线判→打回迭代循环")
        self.assertNotIn("部分修复也可交付", text, "诱导空交的措辞已按用户 2026-11-14 纠偏清除")

    def test_not_before_threshold(self):
        """阈值前不投（1/2 之前一轮都不许提前催）。"""
        for turn in range(14):
            self.assertIsNone(self._notice(turn), f"第 {turn + 1} 轮不该投")

    def test_successful_proposal_blocks_nudge(self):
        """考题②：15 轮内已有一次成功提案 → 不投。"""
        self._propose_ok(3)
        self.assertIsNone(self._notice(14))
        self.assertIsNone(self._notice(20))

    def test_rejected_proposal_does_not_block(self):
        """考题③：被拒提案（无 path）不算成功 → 照投。"""
        self._propose_rejected(3)
        self.assertIsNotNone(self._notice(14))

    def test_delivered_once_per_step(self):
        """考题④：同一步第二次满足不重投（恰一次）。"""
        self.assertIsNotNone(self._notice(14))
        self._delivered(14)
        self.assertIsNone(self._notice(15))
        self.assertIsNone(self._notice(19))

    def test_new_step_resets_counter(self):
        """考题④：新步（step.started）计数重置 → 新步可再投一次。"""
        self.assertIsNotNone(self._notice(14))
        self._delivered(14)
        self._step_started("build")
        self.assertIsNotNone(self._notice(14, step=self._step("build")))

    def test_step_without_proposal_tool_not_nudged(self):
        """不是产提案步（能力面没有 propose_patch）→ 不投。"""
        agent = dict(self._writer())
        agent["tools"] = ["read_file", "search"]
        self.assertIsNone(self._notice(14, agent=agent))

    def test_effective_budget_used(self):
        """阈值按**本步实际轮数上限**算（override 150 → 第 75 轮起）。"""
        self.assertIsNone(self._notice(73, max_turns=150))
        self.assertIsNotNone(self._notice(74, max_turns=150))


class NudgeSwitchOff(_NudgeFixture):
    """考题⑤：值 0＝关（提醒不投）。"""

    RATIO_LINE = 'no_proposal_nudge_ratio = "0"\n'

    def test_ratio_zero_means_off(self):
        self.assertIsNone(self._notice(14))
        self.assertIsNone(self._notice(29))


class NudgeSwitchAbsent(_NudgeFixture):
    """考题⑤：缺段／缺键＝关（提醒不投）。"""

    RATIO_LINE = ""

    def test_absent_ratio_means_off(self):
        self.assertIsNone(self._notice(14))
        self.assertIsNone(self._notice(29))


# ---------------------------------------------------------------------------
# 三（真跑面）：真引擎＋真工牌，提醒随请求恰投一次
# ---------------------------------------------------------------------------
class _NoProposalProbe:
    """每轮搜同一个模式、从不提补丁——用来观察收口提醒。"""

    name = "nudge-probe"
    calls: list[dict] = []

    def complete(self, request: dict) -> dict:
        type(self).calls.append({
            "turn": int(request.get("turn", -1)),
            "notices": list(request.get("notices") or []),
            "request": {k: v for k, v in request.items() if k != "session"},
        })
        turn = int(request.get("turn", -1))
        if turn >= 45:
            # 【批㉞】生产工牌 max_turns 归 0＝不限轮——演员须自己交卷，
            # 否则会话真无限跑（收口提醒在第 15 轮前投出，早于交卷，不受影响）。
            return {"action": "final", "text": "好", "unc": 0.0}
        return {"action": "tool", "tool": "search",
                "args": {"pattern": "add", "glob": "*.py"}, "unc": 0.0}


#: 小预算夹具（token 档压到极低）：预算先尽 → AGT-06 终局。
TIGHT_AGENTS = """\
[agent.writer]
charter = "夹具。"
provider = "scripted-writer"
model = "demo"
tools = ["read_file", "search"]
budget = { calls = 30, tokens = 700, context_tokens = 1000 }
max_turns = 30
"""


#: 【批㉞（2026-11-25 用户裁定：内层过程限制全撤）】生产工牌 max_turns 归 0＝不设
#: ——收口提醒按「轮数占比」投（无上限即无占比基准，该道提醒在 0 档不投，见
#: engine._no_proposal_notice 的 max_turns<=0 分支）。本段端到端用例因此改用
#: **正数上限的夹具工牌**（30）继续盯「提醒随第 15 轮投出」与「轮尽 AGT-07 收口」
#: 两条机制面；生产工牌 0＝不限轮的面由 test_b34_inner_limits_zero 盯。
def _capped_caps(dest: Path, max_turns: int = 30) -> Path:
    """生产工牌副本：只把 max_turns 改回正数，**其余逐字节同生产件**。

    【批㉞（2026-11-25 用户裁定：内层过程限制全撤）】生产工牌 max_turns 归 0＝
    不设——带「轮数占比」语义的两道提醒需要上限才有占比基准（0 档不投，见
    engine._no_proposal_notice／_delivery_notice 的 max_turns<=0 分支）。
    机制面用例（提醒随第 15 轮投出／轮尽 AGT-07 收口／关态基线指纹）改用这份
    副本承载：除 max_turns 外与生产件逐字节同，故请求流与修前基线仍逐字节可比。
    生产工牌 0＝不限轮的面由 test_b34_inner_limits_zero 盯。
    """
    text = REAL_CAPS.read_text(encoding="utf-8")
    text = text.replace("max_turns = 0", f"max_turns = {max_turns}")
    dest.write_text(text, encoding="utf-8")
    return dest


class EndToEndNoProposal(unittest.TestCase):
    """真引擎跑一遍：上限机制面（夹具工牌 30 轮）生效；收口提醒恰随第 15 轮投出一次。"""

    def setUp(self):
        os.environ.pop("SIH_TASK", None)
        os.environ.pop("SIH_PLAN", None)
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        PROVIDERS.setdefault(_NoProposalProbe.name, _NoProposalProbe)
        # 【批㉞】端到端段用正数上限的夹具工牌（生产工牌现 0＝不限轮）。
        self.capped_agents = _capped_caps(self.tmp / "agents-capped.toml")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, ratio_line: str = 'no_proposal_nudge_ratio = "1/2"\n',
             root: str = "run", agents_path: Path | None = None):
        plan_path = self.tmp / f"plan-{root}.toml"
        plan_path.write_text(PLAN_TMPL.format(ratio_line=ratio_line),
                             encoding="utf-8")
        engine = Engine(self.tmp / root,
                        agents_path=agents_path or self.capped_agents,
                        plans_path=plan_path, demo_src=self.repo,
                        provider_override=_NoProposalProbe.name)
        _NoProposalProbe.calls = []
        sid = engine.create("无提案收口夹具", plan_id="nudge", source=self.repo,
                            ctx=False)
        return engine, sid

    @staticmethod
    def _notices(calls: list[dict], needle: str) -> list[int]:
        return [call["turn"] for call in calls
                if any(needle in n for n in call["notices"])]

    def test_notice_delivered_once_at_turn_15(self):
        """考题①（真跑）：提醒随第 15 轮请求投出，恰一次（账上带投递标记）。"""
        engine, sid = self._run()
        turns = self._notices(_NoProposalProbe.calls, "【收口】")
        self.assertEqual(turns, [14], "收口提醒须且只须在第 15 轮投出")
        text = next(n for call in _NoProposalProbe.calls if call["turn"] == 14
                    for n in call["notices"] if "【收口】" in n)
        self.assertIn("15/30", text)
        self.assertIn("剩余 15", text)
        ledger = engine.session(sid).ledger
        marked = [ev for ev in ledger.events
                  if ev["type"] == "model.requested"
                  and ev["payload"].get("no_proposal_nudge")]
        self.assertEqual(len(marked), 1, "投递标记须恰落一次")
        self.assertEqual(marked[0]["payload"].get("turn"), 14)

    def test_turn_cap_still_applies(self):
        """提醒不延长任何上限：轮尽仍按 AGT-07 终局（空卷判）。"""
        engine, sid = self._run()
        ledger = engine.session(sid).ledger
        requests = [ev for ev in ledger.events
                    if ev["type"] == "model.requested"
                    and ev["payload"].get("actor") == "writer"]
        self.assertEqual(len(requests), 30, "写手正好跑 30 轮")
        failed = [ev for ev in ledger.events if ev["type"] == "task.failed"]
        self.assertTrue(any(ev["payload"].get("rule") == "AGT-07" for ev in failed),
                        "轮尽仍须按 AGT-07 终局")

    def test_zero_ratio_byte_identical_baseline(self):
        """考题⑤：值 0／缺段 → 现行行为逐字节不变（对照基线请求流）。"""
        _engine, _sid = self._run(ratio_line='no_proposal_nudge_ratio = "0"\n',
                                  root="run-off")
        off = list(_NoProposalProbe.calls)
        _engine, _sid = self._run(ratio_line="", root="run-absent")
        absent = list(_NoProposalProbe.calls)
        self.assertEqual(off, absent, "值 0 与缺键两条关法须逐字节一致")
        self.assertEqual(self._notices(off, "【收口】"), [], "关态不许有收口提醒")
        if BASELINE_SHA256:
            self.assertEqual(_stream_sha(off), BASELINE_SHA256,
                             "关态请求流与修前基线漂了")

    def test_budget_exhausted_wins_over_nudge(self):
        """考题⑥：预算先尽 → AGT-06 终局优先、无提醒注入。"""
        agents_path = self.tmp / "agents-tight.toml"
        agents_path.write_text(TIGHT_AGENTS, encoding="utf-8")
        engine, sid = self._run(root="run-tight", agents_path=agents_path)
        ledger = engine.session(sid).ledger
        failed = [ev for ev in ledger.events if ev["type"] == "task.failed"]
        self.assertTrue(any(ev["payload"].get("rule") == "AGT-06" for ev in failed),
                        "预算先尽须按 AGT-06 终局")
        marked = [ev for ev in ledger.events
                  if ev["type"] == "model.requested"
                  and ev["payload"].get("no_proposal_nudge")]
        self.assertEqual(marked, [], "预算先尽时提醒不许注入（不许留下投递标记）")
        self.assertEqual(self._notices(_NoProposalProbe.calls, "【收口】"), [],
                         "预算先尽时提醒不许进任何一轮请求")

    def test_production_plan_wires_the_step(self):
        """生产面接线：用**生产计划件**（默认 runtime/agents/plan.toml）跑交付型
        计划的 build 步（产提案步）→ 第 15 轮照投收口提醒（比例取自
        [plan.recreate_loop] 的 "1/2"，不是代码里的常量）。"""
        # 【批㉞】生产工牌现 0＝不限轮（无占比基准→提醒不投）；本例盯的是**生产
        # 计划件**的比例落位，故用正数上限的夹具工牌承载，生产计划件照用。
        engine = Engine(self.tmp / "run-prod", agents_path=self.capped_agents,
                        demo_src=self.repo, provider_override=_NoProposalProbe.name)
        self.assertEqual(
            engine.plans["recreate_loop"]["no_proposal_nudge_ratio"], "1/2",
            "生产计划件的比例没落位")
        _NoProposalProbe.calls = []
        sid = engine.create("无提案收口生产接线夹具", plan_id="recreate_loop",
                            source=self.repo, ctx=False)
        turns = self._notices(_NoProposalProbe.calls, "【收口】")
        self.assertEqual(turns, [14], "生产面接线下提醒须在第 15 轮恰投一次")
        ledger = engine.session(sid).ledger
        marked = [ev for ev in ledger.events
                  if ev["type"] == "model.requested"
                  and ev["payload"].get("no_proposal_nudge")]
        self.assertEqual(len(marked), 1)
        self.assertEqual(marked[0]["payload"].get("turn"), 14)


if __name__ == "__main__":
    unittest.main()

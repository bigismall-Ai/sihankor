"""交付面收口提醒批（law/delivery-nudge，2026-11-15）——治「交付面拖沓」。

病根＝真活冒烟 s5da56876e1（2026-11-15）：MiniMax 建筑工 30 轮 24 次 shell 只写
1 文件零交付，AGT-07 轮尽空卷——无提案收口提醒批当时点名的遗留（「交付型任务走
write_file/present 而不提补丁，现有提醒不覆盖」）正是此病：催交（要测试绿＋产物
齐）、收敛／停滞（要调查步）、无提案收口（要 propose_patch）四道提醒的触发域都
不含这个失败模式——builder 全程 write_file／shell，谁都不催它交付。

修法（本批）：**交付型步**（能力面持有 present＋task_done——能力面判据，同
no_proposal 用工牌认 propose_patch 的形）轮数过半仍无一次 present 声明（被拒
不算交付声明——被拒＝没声明成）→ 恰投一次【交付提醒】，把它推进
「交付→管线判→红了打回迭代」的正常循环。

措辞纪律（红线）：正文不得含「部分完成也可交付」「最佳猜测」类诱导空交的话
（用户 2026-11-14 纠偏原话「正常的修复不是应该先交一版，跑一轮测试再迭代吗」）；
正文只引导进循环：声明交付 → 验收管线判定 → 红了打回按失败点迭代。

恰投一次/步：mark 落账（model.requested.delivery_nudge，照 no_proposal 先例
不新增事件型）；同一步第二次满足不重投；attempt 边界重置（打回重试＝新 attempt，
计数归零——attempt 边界实测钉在最后一批 batch.judged 之后，与 retry_notice
「最后一批判卷之后」同款读法；照 no_proposal 新步重置的形）。

判据住数据件（`runtime/agents/plan.toml` 的 `[plan.recreate_loop]`
`delivery_nudge_ratio = "1/2"`）：值 0／缺段＝关（行为逐字节不变）。

预期红绿点（先红后绿双阶段；红＝修前跑本件必红——无此提醒机制）：
  * 红（修前）：`Engine` 没有 `_delivery_notice` → 判据面各条 ERROR；
    `plan.toml` 没有 `delivery_nudge_ratio` 键 → 配置面各条 ERROR；
    真跑面「交付提醒须且只须在第 15 轮投出」FAIL；attempt 边界重置 FAIL。
  * 绿（修后）：全绿；关态（值 "0"／缺段）请求流与基线逐字节一致。

七考题（照施工图）：
  ① scripted 会话：builder 无 present 跑到第 ceil(30×1/2)=15 轮 → 提醒恰投
    一次、mark 落账、正文含「15/30」与「剩余」且不含诱导语；
  ② 第 15 轮前已有一次 present（tool.invoked 成功）→ 不投；
  ③ present 被拒（tool.rejected）不算声明 → 照投；
  ④ 同一步继续到 20 轮 → 不重投；打回重试（attempt 边界）→ 计数重置、
    新 attempt 过半再投；
  ⑤ `delivery_nudge_ratio = 0` → 现行行为逐字节不变（对照基线输出 sha）；
  ⑥ 预算先尽 → AGT-06 终局优先、无提醒注入；
  ⑦ 非交付工牌（writer 无 present）→ 永不投（触发域钉死）。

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

from sihruntime.engine import (DEFAULT_CAPABILITIES, Engine,  # noqa: E402
                               fold, wo_event_kinds)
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

#: 交付提醒的投递标记与正文钉面（与 engine.DELIVERY_NUDGE_MARK 同字面——
#: 考题件不 import 该常量，钉的就是字面本身）。
MARK = "delivery_nudge"
HEAD = "【交付】"
#: 措辞纪律（红线）：诱导空交的话一律不许出现在提醒正文里。
BANNED = ("部分完成也可交付", "部分修复也可交付", "最佳猜测", "也可交付")

#: 夹具计划件：交付比例行可插拔（开／关／缺）。计划段带一步交付步
#: （capability = "builder"——生产面持 present＋task_done 的能力面）。
PLAN_TMPL = """\
[plan.nudge]
description = "交付收口夹具：单步交付"
profile = "long_horizon_bugfix"
{ratio_line}
[[plan.nudge.step]]
id = "build"
capability = "builder"
needs = []
"""

#: 修前基线（冻结自**加本机制之前**的代码——基线 975e1fb 版 runtime 实跑
#: 「关态」请求流的 sha256）：关态下模型可见的请求流必须逐字节等于它。
#: 改能力面工牌／计划件／请求装配都会让这条红——那是漂移，不是回归。
BASELINE_SHA256 = "027deee392db2f8f9f1502a561f36a42e8ea0180e33a0edbb576590127f13471"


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
    """判据住 plan.toml：交付比例是分数串，值 0／缺段＝关。"""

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
        """生产面：交付比例住 plan.toml 的 [plan.recreate_loop]（不是代码常量）。"""
        plans = load_plan(REAL_PLAN, self._caps())
        self.assertEqual(plans["recreate_loop"]["delivery_nudge_ratio"], "1/2")

    def test_uncalibrated_note_present(self):
        """生产件标「未校准 v1」＋真活冒烟 s5da56876e1 读数出处（校准依据进数据件）。"""
        text = REAL_PLAN.read_text(encoding="utf-8")
        self.assertIn("未校准 v1", text, "plan.toml 缺未校准注记")
        self.assertIn("s5da56876e1", text, "plan.toml 缺真活冒烟读数出处")

    def test_valid_ratio_accepted(self):
        """合法分数串照收（1/2、2/3、3/4 都认）。"""
        for value in ("1/2", "2/3", "3/4"):
            plans = self._load(f'delivery_nudge_ratio = "{value}"\n')
            self.assertEqual(plans["nudge"]["delivery_nudge_ratio"], value)

    def test_zero_accepted_and_means_off(self):
        """值 0 是合法的「关」写法（不许当坏形拒载）。"""
        plans = self._load('delivery_nudge_ratio = "0"\n')
        self.assertEqual(plans["nudge"]["delivery_nudge_ratio"], "0")

    def test_bad_shapes_rejected(self):
        """坏形即拒载（失败关闭，不猜）。"""
        for bad in ('"x/y"', '"2"', '"2/0"', '"1/0"', '"-1/2"', "2", "1.5", "true"):
            with self.assertRaises(PolicyError, msg=f"坏比例未被拒：{bad}"):
                self._load(f"delivery_nudge_ratio = {bad}\n")

    def test_absent_means_off(self):
        """缺键＝关（读出来是 None，引擎按关处理）。"""
        plans = self._load("")
        self.assertIsNone(plans["nudge"]["delivery_nudge_ratio"])

    def test_parse_ratio_semantics(self):
        """比例口径：整数比，不走浮点（0/2、2/0 一律不认）。"""
        self.assertEqual(parse_ratio("1/2"), (1, 2))
        self.assertIsNone(parse_ratio("0/2"))
        self.assertIsNone(parse_ratio("2/0"))


# ---------------------------------------------------------------------------
# 二（判据面）：触发条件（账本夹具：只摆事件、不跑模型）
# ---------------------------------------------------------------------------
class _DeliveryFixture(unittest.TestCase):
    """账本夹具：照 test_no_proposal_nudge／live3 提醒夹具同款做法。"""

    #: 比例行（子类可改：开／关／缺）。
    RATIO_LINE = 'delivery_nudge_ratio = "1/2"\n'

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
            "task": "交付收口夹具", "plan": "nudge", "arm": "D",
            "ctx_schema": "none", "base_commit": "0" * 40, "branch": "sih/nudge",
        })

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- 摆账 ----
    def _step_started(self, step: str = "build") -> None:
        self.sess.ledger.append("step.started", {"step": step, "agent": "builder"})

    def _present_ok(self, turn: int, step: str = "build") -> None:
        """成功交付声明：tool.invoked ＋ tool.returned（网关口径：成功落
        tool.returned；设备另落 evidence.presented，这里不摆——判据只认回执）。"""
        self.sess.ledger.append("tool.invoked", {
            "actor": "builder", "tool": "present", "args_hash": "1" * 16,
            "turn": turn, "step": step,
        })
        self.sess.ledger.append("tool.returned", {
            "actor": "builder", "tool": "present", "args_hash": "1" * 16,
            "out_hash": "a" * 16, "unc": 0.0, "step": step, "summary": {},
        })

    def _present_rejected(self, turn: int, step: str = "build") -> None:
        """被拒交付声明：tool.invoked ＋ tool.rejected（被拒＝没声明成）。"""
        self.sess.ledger.append("tool.invoked", {
            "actor": "builder", "tool": "present", "args_hash": "2" * 16,
            "turn": turn, "step": step,
        })
        self.sess.ledger.append("tool.rejected", {
            "actor": "builder", "tool": "present", "args_hash": "2" * 16,
            "out_hash": "b" * 16, "rule": "AGT-03", "detail": "拒了", "step": step,
        })

    def _delivered(self, turn: int, mark: str = MARK) -> None:
        """提醒已随某轮请求发出（model.requested 带投递标记）。"""
        self.sess.ledger.append("model.requested", {
            "actor": "builder", "turn": turn, "ctx_hash": "0" * 16,
            "input_tokens": 1, "token_source": "estimate",
            "estimate_tokens": 1, mark: True,
        })

    def _judged_fail(self) -> None:
        """验收判卷 fail 落账（attempt 边界——打回重试＝新 attempt）。"""
        self.sess.ledger.append(wo_event_kinds()["judged"],
                                {"verdict": "fail", "exit_code": 1})

    # ---- 求值 ----
    def _builder(self) -> dict:
        return self.eng.agents["builder"]

    def _writer(self) -> dict:
        return self.eng.agents["writer"]

    def _step(self, sid: str = "build") -> dict:
        return {"id": sid, "agent": "builder", "capability": "builder",
                "needs": []}

    def _notice(self, turn: int, max_turns: int = 30, agent: dict | None = None,
                step: dict | None = None):
        return self.eng._delivery_notice(self.sess, fold(self.sess),
                                         agent or self._builder(),
                                         step or self._step(), turn, max_turns)


class DeliveryTrigger(_DeliveryFixture):
    """考题①②③④⑦：触发条件与正文纪律。"""

    def setUp(self):
        super().setUp()
        self._step_started("build")

    def test_fires_at_half_turn_budget(self):
        """考题①：30 轮上限 × 1/2 ＝ 第 15 轮起投（第 14 轮不投）。"""
        self.assertIsNone(self._notice(13))
        text = self._notice(14)
        self.assertIsNotNone(text, "第 15 轮应投交付提醒")
        self.assertTrue(text.startswith(HEAD), "提醒标题须是【交付】")
        self.assertIn("15/30", text, "提醒须写清已用轮数（当前/上限）")
        self.assertIn("剩余", text, "提醒须写清剩余轮数")
        self.assertIn("尚无交付声明", text, "提醒须写清尚无交付声明（present）")
        self.assertIn("present", text, "提醒须点名 present 交卷口")
        self.assertIn("task_done", text, "提醒须点名 task_done 收尾口")
        self.assertIn("验收管线", text, "提醒须引导交给验收管线判定")
        self.assertIn("打回重试", text, "提醒须写明红了会打回重试")
        self.assertIn("迭代", text, "提醒须引导按失败点迭代")
        self.assertIn("如实写进 summary", text, "提醒须要求没做完的部分如实写进 summary")
        # 措辞纪律（红线）：不得含诱导空交的话。
        for banned in BANNED:
            self.assertNotIn(banned, text, f"正文含诱导语：{banned}")

    def test_not_before_threshold(self):
        """阈值前不投（1/2 之前一轮都不许提前催）。"""
        for turn in range(14):
            self.assertIsNone(self._notice(turn), f"第 {turn + 1} 轮不该投")

    def test_successful_present_blocks_nudge(self):
        """考题②：15 轮内已有一次成功 present 声明 → 不投。"""
        self._present_ok(3)
        self.assertIsNone(self._notice(14))
        self.assertIsNone(self._notice(20))

    def test_rejected_present_does_not_block(self):
        """考题③：present 被拒（tool.rejected）不算交付声明 → 照投。"""
        self._present_rejected(3)
        self.assertIsNotNone(self._notice(14))

    def test_delivered_once_per_attempt(self):
        """考题④（前半）：同一 attempt 第二次满足不重投（恰一次——继续到
        第 20 轮也不重投）。"""
        self.assertIsNotNone(self._notice(14))
        self._delivered(14)
        self.assertIsNone(self._notice(15))
        self.assertIsNone(self._notice(19))

    def test_new_step_resets_counter(self):
        """考题④：新步（step.started）计数重置 → 新步可再投一次
        （照 no_proposal 新步重置的形）。"""
        self.assertIsNotNone(self._notice(14))
        self._delivered(14)
        self._step_started("build2")
        self.assertIsNotNone(self._notice(14, step=self._step("build2")))

    def test_retry_attempt_resets_counter(self):
        """考题④（后半）：打回重试（attempt 边界＝最后一批 batch.judged 之后）
        → 计数重置、新 attempt 再投；attempt 内已投的标记与已 present 的声明
        都不再拦。"""
        # attempt 1：第 15 轮投过一次、第 16 轮成功 present 过。
        self.assertIsNotNone(self._notice(14))
        self._delivered(14)
        self._present_ok(15)
        self.assertIsNone(self._notice(19), "attempt 1 内已投已声明，不重投")
        # 打回重试：判卷 fail 落账 ＝ attempt 边界。
        self._judged_fail()
        text = self._notice(19)
        self.assertIsNotNone(text, "新 attempt 过半（第 20 轮）须再投")
        self.assertIn("20/30", text, "新 attempt 的提醒照写已用/上限轮数")

    def test_step_without_delivery_tools_not_nudged(self):
        """考题⑦：非交付工牌（writer 无 present）→ 永不投（触发域钉死）。"""
        for turn in range(14, 30):
            self.assertIsNone(self._notice(turn, agent=self._writer()),
                              f"writer 第 {turn + 1} 轮不该投")

    def test_effective_budget_used(self):
        """阈值按**本步实际轮数上限**算（override 150 → 第 75 轮起）。"""
        self.assertIsNone(self._notice(73, max_turns=150))
        self.assertIsNotNone(self._notice(74, max_turns=150))


class DeliverySwitchOff(_DeliveryFixture):
    """考题⑤（判据面）：值 0＝关（提醒不投）。"""

    RATIO_LINE = 'delivery_nudge_ratio = "0"\n'

    def test_ratio_zero_means_off(self):
        self.assertIsNone(self._notice(14))
        self.assertIsNone(self._notice(29))


class DeliverySwitchAbsent(_DeliveryFixture):
    """考题⑤（判据面）：缺段／缺键＝关（提醒不投）。"""

    RATIO_LINE = ""

    def test_absent_ratio_means_off(self):
        self.assertIsNone(self._notice(14))
        self.assertIsNone(self._notice(29))


# ---------------------------------------------------------------------------
# 三（真跑面）：真引擎＋真工牌，提醒随请求恰投一次
# ---------------------------------------------------------------------------
class _StallProbe:
    """交付面夹具演员：每轮写一个文件、从不 present——真活冒烟 s5da56876e1
    的形状（30 轮 24 shell 1 write 零交付）。"""

    name = "delivery-stall@1"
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
            # 否则会话真无限跑（交付提醒在第 15 轮投出，早于交卷，不受影响）。
            return {"action": "final", "text": "好", "unc": 0.0}
        return {"action": "tool", "tool": "write_file",
                "args": {"path": "out.txt", "content": "progress\n"}, "unc": 0.0}


#: 夹具能力面件（builder 只给交付三手，不给 propose_patch——隔离无提案提醒，
#: 专观察交付提醒）。
AGENTS = """\
[agent.builder]
charter = "交付提醒夹具：构建工只落盘、从不声明交付。"
provider = "{provider}"
model = "demo"
tools = ["read_file", "write_file", "present", "task_done"]
budget = {{ calls = 200, tokens = {tokens}, context_tokens = 4000 }}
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
description = "交付提醒夹具：构建工产出并收尾"
profile = "long_horizon_bugfix"
{delivery_line}
[[plan.recreate_loop.step]]
id = "build"
agent = "builder"
needs = []
"""

#: 小预算夹具（token 档压到极低）：预算先尽 → AGT-06 终局。
TIGHT_AGENTS = """\
[agent.builder]
charter = "交付提醒夹具（预算紧）：构建工只落盘、从不声明交付。"
provider = "{provider}"
model = "demo"
tools = ["read_file", "write_file", "present", "task_done"]
budget = {{ calls = 30, tokens = 700, context_tokens = 1000 }}
max_turns = 30

[agent.writer]
charter = "占位写手。"
provider = "{provider}"
model = "demo"
tools = ["read_file"]
budget = {{ calls = 2, tokens = 1000, context_tokens = 1000 }}
max_turns = 1
"""


class _EndToEnd(unittest.TestCase):
    """真引擎面夹具：临时仓＋临时计划＋临时能力面件。"""

    max_turns = 30
    tokens = 2000000

    def setUp(self):
        os.environ.pop("SIH_TASK", None)
        os.environ.pop("SIH_PLAN", None)
        os.environ.pop("SIH_TEST_SELECTOR", None)
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        PROVIDERS.setdefault(_StallProbe.name, _StallProbe)
        self.agents_path = self.tmp / "agents.toml"
        self.agents_path.write_text(
            AGENTS.format(provider=_StallProbe.name, tokens=self.tokens,
                          max_turns=self.max_turns), encoding="utf-8")
        self.plan_path = self.tmp / "plan.toml"

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, delivery_line: str = 'delivery_nudge_ratio = "1/2"\n',
             root: str = "run", agents_path: Path | None = None):
        self.plan_path.write_text(PLAN.format(delivery_line=delivery_line),
                                  encoding="utf-8")
        engine = Engine(self.tmp / root, agents_path=agents_path or self.agents_path,
                        plans_path=self.plan_path, demo_src=self.repo,
                        provider_override=_StallProbe.name)
        _StallProbe.calls = []
        sid = engine.create("交付提醒夹具单", plan_id="recreate_loop",
                            source=self.repo, ctx=False)
        return engine, sid

    @staticmethod
    def _notices(calls: list[dict], needle: str) -> list[int]:
        return [call["turn"] for call in calls
                if any(needle in n for n in call["notices"])]

    @staticmethod
    def _marks(ledger, mark: str = MARK) -> list[dict]:
        return [ev["payload"] for ev in ledger.events
                if ev["type"] == "model.requested" and ev["payload"].get(mark)]


class EndToEndDelivery(_EndToEnd):
    """真引擎跑一遍：轮数上限 30 生效；交付提醒恰随第 15 轮请求投出一次。"""

    def test_notice_delivered_once_at_turn_15(self):
        """考题①（真跑）：提醒随第 15 轮请求投出，恰一次（账上带投递标记）。"""
        engine, sid = self._run()
        turns = self._notices(_StallProbe.calls, HEAD)
        self.assertEqual(turns, [14], "交付提醒须且只须在第 15 轮投出")
        text = next(n for call in _StallProbe.calls if call["turn"] == 14
                    for n in call["notices"] if HEAD in n)
        self.assertIn("15/30", text)
        self.assertIn("剩余", text)
        for banned in BANNED:
            self.assertNotIn(banned, text, f"正文含诱导语：{banned}")
        marked = self._marks(engine.session(sid).ledger)
        self.assertEqual(len(marked), 1, "投递标记须恰落一次")
        self.assertEqual(marked[0].get("turn"), 14)

    def test_no_refire_and_turn_cap_still_applies(self):
        """考题④（前半，真跑）＋上限照旧：同一步继续到第 20 轮及以后不重投；
        轮数上限照旧生效（恰 30 轮请求）。

        终局随 law/selfhost-bridge（自举二批，2026-11-15）换法：探针每轮落盘
        改动、从不交付——旧法轮尽按 AGT-07 空卷判死；新法交付型步轮尽且有实际
        改动 → 引擎机械交卷（auto=true 落账）→ 非工单会话直收 completed。
        空卷（零改动）才照旧 AGT-07 判死（test_selfhost_bridge 考题③）。"""
        engine, sid = self._run()
        self.assertEqual(self._notices(_StallProbe.calls, HEAD), [14],
                         "同一步只许第 15 轮投一次")
        marked = self._marks(engine.session(sid).ledger)
        self.assertEqual([p.get("turn") for p in marked], [14])
        ledger = engine.session(sid).ledger
        requests = [ev for ev in ledger.events
                    if ev["type"] == "model.requested"
                    and ev["payload"].get("actor") == "builder"]
        self.assertEqual(len(requests), 30, "构建工正好跑 30 轮")
        # 机械兜底交卷：present／task_done 由引擎代执行（auto=true 落账），
        # 无 AGT-07 空卷判死。
        invoked = [ev["payload"] for ev in ledger.events
                   if ev["type"] == "tool.invoked"
                   and ev["payload"].get("tool") in ("present", "task_done")]
        self.assertEqual([p["tool"] for p in invoked],
                         ["present", "task_done"])
        self.assertTrue(all(p.get("auto") for p in invoked), "机械调用须带 auto 标记")
        self.assertNotIn("task.failed", [ev["type"] for ev in ledger.events])
        self.assertIn("task.completed", [ev["type"] for ev in ledger.events])

    def test_zero_ratio_byte_identical_baseline(self):
        """考题⑤（真跑）：值 0／缺段 → 现行行为逐字节不变（对照基线请求流）。"""
        _engine, _sid = self._run(delivery_line='delivery_nudge_ratio = "0"\n',
                                  root="run-off")
        off = list(_StallProbe.calls)
        _engine, _sid = self._run(delivery_line="", root="run-absent")
        absent = list(_StallProbe.calls)
        self.assertEqual(off, absent, "值 0 与缺段两条关法须逐字节一致")
        self.assertEqual(self._notices(off, HEAD), [], "关态不许有交付提醒")
        if BASELINE_SHA256:
            self.assertEqual(_stream_sha(off), BASELINE_SHA256,
                             "关态请求流与修前基线漂了")

    def test_budget_exhausted_wins_over_nudge(self):
        """考题⑥（真跑）：预算先尽 → AGT-06 终局优先、无提醒注入。"""
        agents_path = self.tmp / "agents-tight.toml"
        agents_path.write_text(
            TIGHT_AGENTS.format(provider=_StallProbe.name), encoding="utf-8")
        engine, sid = self._run(root="run-tight", agents_path=agents_path)
        ledger = engine.session(sid).ledger
        failed = [ev for ev in ledger.events if ev["type"] == "task.failed"]
        self.assertTrue(any(ev["payload"].get("rule") == "AGT-06" for ev in failed),
                        "预算先尽须按 AGT-06 终局")
        self.assertEqual(self._marks(ledger), [],
                         "预算先尽时提醒不许留下投递标记")
        self.assertEqual(self._notices(_StallProbe.calls, HEAD), [],
                         "预算先尽时提醒不许进任何一轮请求")

    def test_production_plan_wires_the_step(self):
        """生产面接线：用**生产计划件**（默认 runtime/agents/plan.toml）跑交付型
        计划的 build 步（交付型步）→ 第 15 轮照投交付提醒（比例取自
        [plan.recreate_loop] 的 "1/2"，不是代码里的常量）。"""
        # 【批㉞（2026-11-25 用户裁定：内层过程限制全撤）】生产工牌 max_turns 现
        # 0＝不限轮——交付提醒按「轮数占比」投，无上限即无占比基准（该道提醒在 0 档
        # 不投）。本例盯的是**生产计划件**的比率落位，故用正数上限的夹具工牌承载
        # （生产计划件照用）。
        capped = self.tmp / "agents-capped-prod.toml"
        capped.write_text(
            REAL_CAPS.read_text(encoding="utf-8").replace(
                "max_turns = 0", "max_turns = 30"), encoding="utf-8")
        engine = Engine(self.tmp / "run-prod", agents_path=capped,
                        demo_src=self.repo, provider_override=_StallProbe.name)
        self.assertEqual(
            engine.plans["recreate_loop"]["delivery_nudge_ratio"], "1/2",
            "生产计划件的比例没落位")
        _StallProbe.calls = []
        sid = engine.create("交付提醒生产接线夹具", plan_id="recreate_loop",
                            source=self.repo, ctx=False)
        turns = self._notices(_StallProbe.calls, HEAD)
        self.assertEqual(turns, [14], "生产面接线下提醒须在第 15 轮恰投一次")
        marked = self._marks(engine.session(sid).ledger)
        self.assertEqual(len(marked), 1)
        self.assertEqual(marked[0].get("turn"), 14)


# ---------------------------------------------------------------------------
# 四（attempt 边界真跑面）：打回重试 → 计数重置、新 attempt 再投
# ---------------------------------------------------------------------------
def _tool(tool: str, args: dict) -> dict:
    return {"action": "tool", "tool": tool, "args": args, "unc": 0.0}


class _StallThenRetry:
    """打回重试夹具演员：先拖满 15 轮不声明（交付提醒第 15 轮投出）→ 声明交付、
    task_done（验收 fail 打回）→ 新 attempt 拖着不声明（第 18 轮请求再投一次）
    → 修好复交过闸。"""

    name = "delivery-retry@1"
    calls: list[dict] = []

    def complete(self, request: dict) -> dict:
        type(self).calls.append({
            "turn": int(request.get("turn", -1)),
            "notices": list(request.get("notices") or []),
        })
        history = request.get("history") or []
        notices = request.get("notices") or []
        kicked = any("【验收打回】" in n for n in notices)
        writes = [i for i, h in enumerate(history) if h.get("tool") == "write_file"]
        presents = [i for i, h in enumerate(history) if h.get("tool") == "present"]
        dones = [i for i, h in enumerate(history) if h.get("tool") == "task_done"]
        good = any("GOOD" in str((history[i].get("args") or {}).get("content") or "")
                   for i in writes)
        if not writes:
            return _tool("write_file", {"path": "out.txt", "content": "BAD\n"})
        if kicked and not good:
            return _tool("write_file", {"path": "out.txt", "content": "GOOD\n"})
        if len(writes) < 15:
            return _tool("write_file", {"path": "out.txt", "content": "BAD\n"})
        # present 要对齐最后一次写（改了就得重报，否则 task_done 判交付物陈旧）。
        if not presents or presents[-1] < writes[-1]:
            return _tool("present", {"files": [{"path": "out.txt"}], "note": "交付"})
        # task_done 要在最后一次 present 之后。
        if not dones or dones[-1] < presents[-1]:
            return _tool("task_done", {"summary": "out.txt 已交付"})
        return {"action": "final", "text": "已完成", "unc": 0.0}


#: 打回重试夹具（工单五格照政策件；accept_cmds 一条 grep）。
RETRY_PLAN = """\
[plan.recreate_loop]
description = "交付提醒打回重试夹具：构建工交付并收尾"
profile = "long_horizon_bugfix"
accept_retry_max = 2
delivery_nudge_ratio = "1/2"

[[plan.recreate_loop.step]]
id = "build"
agent = "builder"
needs = []
"""

RETRY_AGENTS = """\
[agent.builder]
charter = "打回重试夹具：构建工先拖沓、后交付、被打回后迭代。"
provider = "{provider}"
model = "demo"
tools = ["read_file", "write_file", "present", "task_done"]
budget = {{ calls = 200, tokens = 2000000, context_tokens = 4000 }}
max_turns = 30

[agent.writer]
charter = "占位写手。"
provider = "{provider}"
model = "demo"
tools = ["read_file"]
budget = {{ calls = 2, tokens = 1000, context_tokens = 1000 }}
max_turns = 1
"""


def _wo(cmds=None, targets=None) -> dict:
    """照政策件造合法封口形包线（与 test_accept_retry_loop 同款；P0-4 收口：
    钉现行法版＋子句表逐条对上 covers；工单开工的意图前置）。"""
    from sihruntime import workorder as womod
    policy = womod.load_policy()
    tv = womod.task_validity(policy)
    rows = [dict(r) for r in (cmds if cmds is not None else [
        {"cmd": "grep -q GOOD out.txt", "provenance": "user"}])]
    if tv:
        for i, row in enumerate(rows, 1):
            row.setdefault(tv["covers_field"], [f"C{i}"])
    envelope = {
        "source_hyp": "h1",
        "kappa_at_seal": 0.5,
        "accept_cmds": rows,
        "output_schema": {"targets": targets if targets is not None else ["out.txt"]},
    }
    if tv and rows:
        envelope[tv["clauses_field"]] = [
            {tv["clause_id_field"]: f"C{i}", "text": f"夹具验收要求 {i}"}
            for i in range(1, len(rows) + 1)]
    if tv:
        envelope["policy_fp"] = policy["policy_version"]
    envelope["sealed_hash"] = womod.envelope_sha16(envelope)
    return envelope


def _seed_intents(path: Path) -> None:
    """造意图事件账：假设 h1 已认准（state=C）——工单开工的前置（AGT-17）。"""
    from sihruntime.canon import canonical_json
    opened, transitioned = "intent.hypothesis.opened", "intent.hypothesis.transitioned"
    rows = [
        (opened, {"h": "h1", "kappa": "1/2", "state": "U"}),
        (transitioned, {"h": "h1", "kappa": "1/2", "state": "C"}),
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


class AttemptResetEndToEnd(unittest.TestCase):
    """考题④（后半，真跑）：打回重试（attempt 边界）→ 计数重置、新 attempt
    再投——「交付→管线判→红了打回迭代」循环在账上看得见。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        self.intents = self.tmp / "intent-events.ndjson"
        _seed_intents(self.intents)
        _Env(self, SIH_INTENT_EVENTS=str(self.intents))
        for key in ("SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR", "SIH_MODEL"):
            os.environ.pop(key, None)
        PROVIDERS.setdefault(_StallThenRetry.name, _StallThenRetry)
        self.agents_path = self.tmp / "agents.toml"
        self.agents_path.write_text(
            RETRY_AGENTS.format(provider=_StallThenRetry.name), encoding="utf-8")
        self.plan_path = self.tmp / "plan.toml"
        self.plan_path.write_text(RETRY_PLAN, encoding="utf-8")
        _StallThenRetry.calls = []

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_retry_resets_counter_and_refires(self):
        engine = Engine(self.tmp / "run", agents_path=self.agents_path,
                        plans_path=self.plan_path, demo_src=self.repo)
        sid = engine.create("交付提醒打回重试夹具单", plan_id="recreate_loop",
                            source=self.repo, ctx=False, workorder=_wo())
        sess = engine.session(sid)
        # 终局 completed：打回后自纠过闸（循环闭环）。
        self.assertEqual(engine.state(sid)["done"], "completed",
                         [e["type"] for e in sess.ledger.events])
        # 交付提醒恰投两次：第 15 轮（attempt 1）＋打回后下一轮（attempt 2）。
        marked = [ev["payload"] for ev in sess.ledger.events
                  if ev["type"] == "model.requested"
                  and ev["payload"].get(MARK)]
        self.assertEqual([p.get("turn") for p in marked], [14, 17],
                         "attempt 边界须重置计数：attempt 1 第 15 轮投一次，"
                         "打回后新 attempt 再投一次")
        # 打回确实发生：账上两组判卷（fail→pass）。
        from sihruntime import workorder as womod
        kinds = womod.event_kinds(womod.load_policy())
        judged = [ev["payload"] for ev in sess.ledger.events
                  if ev["type"] == kinds["judged"]]
        self.assertEqual([row["verdict"] for row in judged],
                         ["fail", "pass"], "验收 fail 打回→迭代→pass")


if __name__ == "__main__":
    unittest.main()

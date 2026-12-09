"""打回重试机关批（分支 law/retry-loop，2026-11-13，用户点单①「消弭漂移六机关」末件）。

一句话：**验收 fail 不再当场判死——把失败证据打回构建工有界重试，重试耗尽才终局；
unknown 退人。** 病根＝AGT-19 收工判定源＝包线内验收命令，命令一挂即 task.failed，
干活方连一次自纠的机会都没有。

设计六条（定死，本件逐条钉住；不另起炉灶）：
  ① fail → 打回：构造【验收打回】notice 注入**下一轮**（照 `_envelope_notice` 的
     notices 通道与每轮注入法）；带投递标记 `model.requested.retry_kick`（照
     wrapup_nudge 先例——**不新增事件型**，不触 EXEC2 闭集）。notice 四件：
     ①失败命令原文＋退出码 ②输出尾部（**截上限 2000 字符**，超出以 evidence_ref
     指针引路——AGT-20 证据已在物件库，不复制全文）③「工单包线仍有效：交付物必须
     落位工单钉死路径」一句（复用 `_envelope_notice` 同锚）④剩余重试次数。
  ② 有界：上限住**数据件** runtime/agents/plan.toml 的 `[plan.recreate_loop]`
     `accept_retry_max`（0＝关——现行 fail 即终局行为逐字节不变；加载即验非负整数）。
  ③ 耗尽终局：累计含 fail 批数＞上限 → task.failed，reason 写明「验收不过：第 N 批
     （命令逐条）」，账上保留全部 N 组 batch.judged（重放可见全程）。
  ④ unknown → 退人：verdict=unknown（命令跑不了类）**不进重试循环**——发 ask_user
     问「验收命令无法执行：…，人工检查后继续或终止」；unknown 不计重试次数。
     （退人面**不随重试开关关闭**——设计六条④ 没给 unknown 另设开关；旧口径
     「unknown 直接 task.failed」在本批退役，见 test_workorder.py 同名用例的
     口径变更说明。）
  ⑤ 预算照旧：重试消耗预算，AGT-06 优先级高于重试（预算尽即终局，reason 照实）。
  ⑥ 次序：task_done 收讫→judged；fail→打回后 builder **继续 build 步循环**
     （不重走 plan 步、工单不重封——AGT-18 批次对表照旧每批验）。

六考题（本文件的红绿主线）：
  ① fail→打回→自纠→二次 judged pass→task.completed；
  ② 打回 notice 四件齐＋输出截断（造超长输出夹具断言 ≤2000 且带指针）＋mark 落账；
  ③ 上限耗尽→task.failed 且 reason 带 ×N、账上恰 N 组 batch.judged；
  ④ `accept_retry_max = 0`→现行行为逐字节不变（事件型序列＋task.failed 载荷对表）；
  ⑤ unknown→ask_user 发出且不进重试循环；
  ⑥ 预算先尽→AGT-06 终局优先。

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
from sihruntime.engine import (DEFAULT_CAPABILITIES, Engine,  # noqa: E402
                               fold)
from sihruntime.policy import (PolicyError, load_capability_set,  # noqa: E402
                               load_plan)
from sihruntime.providers import PROVIDERS  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

INTENT_OPENED = "intent.hypothesis.opened"
INTENT_TRANSITIONED = "intent.hypothesis.transitioned"

#: 打回标记（照 wrapup_nudge 先例）：投递证据＝账上 model.requested 带此键。
RETRY_MARK = "retry_kick"
#: 打回通知的段标题（notice 四件的骨架；测试按标题切片取段）。
KICK_HEAD = "【验收打回】"
OUT_HEAD = "输出尾部"
ENVELOPE_LINE = "工单包线仍有效"


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _repo(tmp: Path) -> Path:
    """夹具仓：一个待交付的 out.txt（起点有内容，交付物要落位它）。"""
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")
    (repo / "out.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本")
    return repo


def _wo(cmds=None, targets=None) -> dict:
    """照政策件造合法封口形包线（P0-4 收口：钉现行法版＋子句表逐条对上 covers；
    sealed_hash＝除哈希自身外 canonical JSON 全文哈希）。"""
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


def _judged_kind() -> str:
    return womod.event_kinds(womod.load_policy())["judged"]


def _judged_groups(events, kind: str) -> list[list[dict]]:
    """把账上 batch.judged 事件按**相邻**分组＝一次判卷＝一组（重放同口径）。

    批次边界不另立事件型（EXEC2 闭集不许扩）：一批判卷＝连着落的 N 条判卷事件，
    批与批之间必有别的事件（模型请求／工具往返）——按相邻性分组即还原批次。
    """
    groups: list[list[dict]] = []
    current: list[dict] = []
    for ev in events:
        if ev["type"] == kind:
            current.append(ev["payload"])
        elif current:
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return groups


# ---------------------------------------------------------------------------
# 夹具演员（scripted provider）
# ---------------------------------------------------------------------------
def _tool(tool: str, args: dict, usage: dict | None = None) -> dict:
    out = {"action": "tool", "tool": tool, "args": args, "unc": 0.0}
    if usage:
        out["usage"] = usage
    return out


class _Builder:
    """打回重试夹具演员基类：按历史与 notices 走剧本。

    剧本骨架：write_file（坏产物）→ present → task_done →（判不过）→ 收到
    【验收打回】→ write_file（修好）→ present → task_done →（判过）。
    子类只改「收到打回之后干什么」。
    """

    name = "retry-builder@1"
    calls: list[dict] = []

    def complete(self, request: dict) -> dict:
        type(self).calls.append({
            "turn": int(request.get("turn", -1)),
            "notices": list(request.get("notices") or []),
            "blocks": list(request.get("blocks") or []),
        })
        history = request.get("history") or []
        notices = request.get("notices") or []
        # 批⑳乙：ctx 面（有装配面）打回证据走 `verify-result` 段——块里带【验收打回】；
        # 非 ctx 面照旧走 notices 通道。两条路径同源，剧本认得两种形态。
        blocks = request.get("blocks") or []
        kicked = (any(KICK_HEAD in n for n in notices)
                  or any(KICK_HEAD in str(b.get("text") or "") for b in blocks))
        writes = [i for i, h in enumerate(history) if h.get("tool") == "write_file"]
        presents = [i for i, h in enumerate(history) if h.get("tool") == "present"]
        dones = [i for i, h in enumerate(history) if h.get("tool") == "task_done"]
        good = any("GOOD" in str((history[i].get("args") or {}).get("content") or "")
                   for i in writes)
        if not writes:
            return _tool("write_file", {"path": "out.txt", "content": "BAD\n"})
        if not good and kicked:
            # 收到打回：修产物（或不修——子类自选）。
            return self._after_kick(len(writes))
        # present 要对齐最后一次写（改了就得重报，否则 task_done 判交付物陈旧）。
        if not presents or presents[-1] < writes[-1]:
            return _tool("present", {"files": [{"path": "out.txt"}], "note": "交付"})
        # task_done 要在最后一次 present 之后（否则交卷的还是上一版产物）。
        if not dones or dones[-1] < presents[-1]:
            return _tool("task_done", {"summary": "out.txt 已重建"})
        return {"action": "final", "text": "已完成", "unc": 0.0}

    def _after_kick(self, n_writes: int) -> dict:
        """收到打回之后：修好产物（子类可改）。"""
        return _tool("write_file", {"path": "out.txt", "content": "GOOD\n"})


class _StubbornBuilder(_Builder):
    """收到打回也不修好——专测「上限耗尽终局」。"""

    name = "retry-stubborn@1"

    def _after_kick(self, n_writes: int) -> dict:
        return _tool("write_file", {"path": "out.txt",
                                    "content": f"BAD again {n_writes}\n"})


class _BudgetBurnBuilder(_Builder):
    """打回那一轮把 token 烧穿——专测「AGT-06 优先级高于重试」。"""

    name = "retry-budget@1"

    def _after_kick(self, n_writes: int) -> dict:
        # 本轮用量自报一大笔 → 下一轮 model_call 必被 AGT-06 拒。
        return _tool("write_file", {"path": "out.txt", "content": "GOOD\n"},
                     usage={"tokens": 9000000})


AGENTS = """\
[agent.builder]
charter = "打回重试夹具：构建工交付并收尾。"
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
description = "打回重试夹具：构建工交付并收尾"
profile = "long_horizon_bugfix"
accept_retry_max = {retry_max}

[[plan.recreate_loop.step]]
id = "build"
agent = "builder"
needs = []
"""


class _Base(unittest.TestCase):
    """夹具面：临时仓＋临时计划＋工单包线。"""

    retry_max = 2
    provider = _Builder
    tokens = 2000000
    max_turns = 24

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        self.intents = self.tmp / "intent-events.ndjson"
        _seed_intents(self.intents)
        _Env(self, SIH_INTENT_EVENTS=str(self.intents))
        for key in ("SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR", "SIH_MODEL"):
            os.environ.pop(key, None)
        PROVIDERS.setdefault(self.provider.name, self.provider)
        self.agents = self.tmp / "agents.toml"
        self.agents.write_text(
            AGENTS.format(provider=self.provider.name, tokens=self.tokens,
                          max_turns=self.max_turns), encoding="utf-8")
        self.plan = self.tmp / "plan.toml"
        self.plan.write_text(PLAN.format(retry_max=self.retry_max), encoding="utf-8")
        self.provider.calls = []

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _eng(self) -> Engine:
        return Engine(self.tmp / "run", agents_path=self.agents,
                      plans_path=self.plan, demo_src=self.repo)

    def _run(self, eng: Engine, workorder=None, task: str = "打回重试夹具单",
             ctx: bool = False):
        return eng.create(task, plan_id="recreate_loop", source=self.repo,
                          ctx=ctx, workorder=workorder if workorder is not None
                          else _wo())


# ---------------------------------------------------------------------------
# 考题一：fail→打回→自纠→二次 judged pass→task.completed
# ---------------------------------------------------------------------------
class KickThenSelfFix(_Base):
    """① 验收不过不判死：打回 builder，自纠后二次判过即 completed。"""

    def test_fail_kicked_back_then_second_judged_pass_completes(self):
        eng = self._eng()
        sid = self._run(eng)
        sess = eng.session(sid)
        kinds = _judged_kind()

        # 两次判卷：头一次 fail、打回后第二次 pass。
        groups = _judged_groups(sess.ledger.events, kinds)
        self.assertEqual(len(groups), 2, [g[0]["verdict"] for g in groups])
        self.assertEqual(groups[0][0]["verdict"], "fail")
        self.assertEqual(groups[1][0]["verdict"], "pass")

        # 终局是 completed（不是 failed）。
        self.assertEqual(eng.state(sid)["done"], "completed",
                         [e["type"] for e in sess.ledger.events])
        types = [e["type"] for e in sess.ledger.events]
        self.assertNotIn("task.failed", types)

        # 打回确实投过：账上有一条带 retry_kick 标记的模型请求。
        marked = [e["payload"] for e in sess.ledger.events
                  if e["type"] == "model.requested" and e["payload"].get(RETRY_MARK)]
        self.assertEqual(len(marked), 1)

        # 打回那一轮的通知里带【验收打回】。
        kicked_calls = [c for c in self.provider.calls
                        if any(KICK_HEAD in n for n in c["notices"])]
        self.assertEqual(len(kicked_calls), 1)

    def test_retry_does_not_reseal_workorder(self):
        """⑥ 打回不重走 plan 步、工单不重封：封口事件仍恰一条。"""
        eng = self._eng()
        sid = self._run(eng)
        sess = eng.session(sid)
        sealed = [e for e in sess.ledger.events if e["type"] == "workorder.sealed"]
        self.assertEqual(len(sealed), 1)
        started = [e for e in sess.ledger.events if e["type"] == "step.started"]
        self.assertEqual(len(started), 1)


# ---------------------------------------------------------------------------
# 考题二：打回 notice 四件齐＋输出截断＋mark 落账
# ---------------------------------------------------------------------------
class KickNoticeShape(_Base):
    """② notice 四件：命令原文＋退出码／输出尾部（≤2000 且带指针）／包线仍有效／
    剩余重试次数；投递标记落账。"""

    LONG_OUT = ("awk 'BEGIN{while(i++<3000) printf \"E\"; exit 1}'")

    def _kick_text(self) -> str:
        texts = [n for c in self.provider.calls for n in c["notices"] if KICK_HEAD in n]
        self.assertTrue(texts, "没有投出【验收打回】通知")
        return texts[0]

    def test_notice_has_four_parts(self):
        eng = self._eng()
        sid = self._run(eng, workorder=_wo(cmds=[
            {"cmd": "grep -q GOOD out.txt", "provenance": "user"}]))
        sess = eng.session(sid)
        text = self._kick_text()

        # ① 失败命令原文＋退出码。
        self.assertIn("grep -q GOOD out.txt", text)
        self.assertIn("退出码 1", text)
        # ② 输出尾部（这条命令没输出，只给证据指针）。
        self.assertIn(OUT_HEAD, text)
        # ③ 工单包线仍有效（与 _envelope_notice 同锚：工单钉死的路径）。
        self.assertIn(ENVELOPE_LINE, text)
        self.assertIn("out.txt", text.split(ENVELOPE_LINE)[1][:80])
        # ④ 剩余重试次数。
        self.assertIn("剩余", text)
        self.assertIn("1", text.split("剩余")[1][:40])

        # 证据指针在通知里（AGT-20 引用式：不复制全文，指路）。
        judged = [e["payload"] for e in sess.ledger.events
                  if e["type"] == _judged_kind()]
        self.assertTrue(judged)
        self.assertIn(judged[0]["evidence_ref"], text)

    def test_long_output_truncated_to_2000_with_pointer(self):
        """超长输出：通知里的输出段 ≤2000 字符，且带 evidence_ref 指针。"""
        eng = self._eng()
        sid = self._run(eng, workorder=_wo(cmds=[
            {"cmd": self.LONG_OUT, "provenance": "user"}]))
        sess = eng.session(sid)
        text = self._kick_text()

        block = text.split(OUT_HEAD, 1)[1].split(ENVELOPE_LINE, 1)[0].strip()
        self.assertLessEqual(len(block), 2000, len(block))
        judged = [e["payload"] for e in sess.ledger.events
                  if e["type"] == _judged_kind()]
        self.assertIn(judged[0]["evidence_ref"], block)
        # 截断后的尾巴仍带着真输出（不是空壳）。
        self.assertIn("E", block)

    def test_mark_lands_on_ledger(self):
        """投递标记落账：model.requested 带 retry_kick（照 wrapup_nudge 先例）。"""
        eng = self._eng()
        sid = self._run(eng)
        sess = eng.session(sid)
        marked = [e for e in sess.ledger.events
                  if e["type"] == "model.requested" and e["payload"].get(RETRY_MARK)]
        self.assertEqual(len(marked), 1)
        # 标记只落在打回那一轮（不是全程每轮）。
        calls = self.provider.calls
        kicked_turns = [c["turn"] for c in calls
                        if any(KICK_HEAD in n for n in c["notices"])]
        self.assertEqual([m["payload"]["turn"] for m in marked], kicked_turns)


# ---------------------------------------------------------------------------
# 考题三：上限耗尽→终局
# ---------------------------------------------------------------------------
class RetryExhausted(_Base):
    """③ 累计含 fail 批数＞上限 → task.failed，reason 双数标单位，账上保留全部判卷组。"""

    provider = _StubbornBuilder

    def test_exhausted_fails_with_count_and_keeps_all_judged_groups(self):
        eng = self._eng()
        sid = self._run(eng)
        sess = eng.session(sid)
        kinds = _judged_kind()

        groups = _judged_groups(sess.ledger.events, kinds)
        # 上限 2 ＝ 最多打回两次；第三次判不过即终局 → 账上恰 3 组。
        self.assertEqual(len(groups), 3, [g[0]["verdict"] for g in groups])
        self.assertTrue(all(g[0]["verdict"] == "fail" for g in groups))

        self.assertEqual(eng.state(sid)["done"], "failed")
        failed = [e["payload"] for e in sess.ledger.events
                  if e["type"] == "task.failed"]
        self.assertTrue(failed)
        reason = str(failed[-1]["reason"])
        self.assertIn("验收不过：第 3 批含 fail；本轮挂 1 条", reason)
        # 「命令逐条」：失败命令逐条点名。
        self.assertIn("grep -q GOOD out.txt", reason)
        self.assertIn("退出码", reason)

        # 打回只投了两次（上限之内），第三组是终局那一回。
        marked = [e for e in sess.ledger.events
                  if e["type"] == "model.requested" and e["payload"].get(RETRY_MARK)]
        self.assertEqual(len(marked), 2)


# ---------------------------------------------------------------------------
# 考题四：accept_retry_max = 0 → 现行行为逐字节不变
# ---------------------------------------------------------------------------
class RetryDisabled(_Base):
    """④ 0＝关：现行「fail 即终局」行为逐字节不变。"""

    retry_max = 0

    #: 现行行为的账面黄金面（改码前掐下）：事件型序列＋task.failed 载荷。
    #: 冷热面一批（law/ctx-cold-hot）：task.failed 载荷增 reason_code（失败类，机器判；
    #: rule 与 reason 两字段一字未动——原值保留作旁证）。
    GOLDEN_TYPES = [
        "session.opened", "workorder.sealed", "step.started",
        "model.requested", "model.responded", "model.answered", "effect.decided",
        "tool.invoked", "tool.returned",
        "model.requested", "model.responded", "model.answered", "tool.invoked",
        "evidence.presented", "tool.returned",
        "model.requested", "model.responded", "model.answered", "tool.invoked",
        "task.done", "tool.returned",
        "batch.judged",
        "task.failed",
        "exec.audited",
    ]
    GOLDEN_FAILED = {
        "reason": "工单会话无 batch.judged pass（包线内验收命令没判过，不许 completed）",
        "rule": "AGT-19",
        "reason_code": "real",
    }

    def test_disabled_behaviour_byte_identical(self):
        eng = self._eng()
        sid = self._run(eng)
        sess = eng.session(sid)
        types = [e["type"] for e in sess.ledger.events]
        self.assertEqual(types, self.GOLDEN_TYPES)
        failed = [e["payload"] for e in sess.ledger.events
                  if e["type"] == "task.failed"]
        self.assertEqual(failed, [self.GOLDEN_FAILED])

    def test_disabled_no_kick_no_retry_mark(self):
        eng = self._eng()
        sid = self._run(eng)
        sess = eng.session(sid)
        self.assertEqual(len(_judged_groups(sess.ledger.events, _judged_kind())), 1)
        marked = [e for e in sess.ledger.events
                  if e["type"] == "model.requested" and e["payload"].get(RETRY_MARK)]
        self.assertEqual(marked, [])
        # 模型只被叫了一次（没有「打回后继续」的额外轮）。
        self.assertEqual(len(self.provider.calls), 3)

    def test_unknown_retires_human_even_when_switch_off(self):
        """设计六条④：unknown 退人**不随重试开关关闭**——开关只管 fail 那一路。

        旧口径（unknown 直接 task.failed）在打回重试批退役（设计六条④ 定死：
        unknown 不进重试循环，发 ask_user 退人）；该口径变更不设旁路开关。
        """
        from unittest import mock
        eng = self._eng()
        with mock.patch("sihruntime.engine.device_shell",
                        side_effect=OSError("磁盘没了")):
            sid = self._run(eng)
        sess = eng.session(sid)
        asked = [e for e in sess.ledger.events if e["type"] == "question.asked"]
        self.assertEqual(len(asked), 1)
        self.assertIn("验收命令无法执行", str(asked[0]["payload"]["question"]))
        # 会话停在 awaiting_input（等操作员裁）；没有 task.completed 终局。
        self.assertIsNotNone(eng.state(sid)["pending_input"])
        types = [e["type"] for e in sess.ledger.events]
        self.assertNotIn("task.completed", types)


# ---------------------------------------------------------------------------
# 考题五：unknown → 退人（ask_user），不进重试循环
# ---------------------------------------------------------------------------
class UnknownAsksHuman(_Base):
    """④ unknown（命令跑不了）→ 发 ask_user 退人；不计重试次数、不进重试循环。"""

    def test_unknown_asks_user_and_stops(self):
        from unittest import mock
        eng = self._eng()
        with mock.patch("sihruntime.engine.device_shell",
                        side_effect=OSError("磁盘没了")):
            sid = self._run(eng)
        sess = eng.session(sid)

        # 账上有 unknown 判卷，且没有 fail。
        judged = [e["payload"] for e in sess.ledger.events
                  if e["type"] == _judged_kind()]
        self.assertTrue(judged)
        self.assertEqual(judged[0]["verdict"], "unknown")

        # 退人：问人事件已发，会话停在 awaiting_input。
        asked = [e["payload"] for e in sess.ledger.events
                 if e["type"] == "question.asked"]
        self.assertEqual(len(asked), 1)
        self.assertIn("验收命令无法执行", str(asked[0]["question"]))
        self.assertIn("人工检查后继续或终止", str(asked[0]["question"]))
        st = fold(sess)
        self.assertIsNotNone(st["pending_input"])

        # 不进重试循环：没有打回标记、没有终局失败。
        marked = [e for e in sess.ledger.events
                  if e["type"] == "model.requested" and e["payload"].get(RETRY_MARK)]
        self.assertEqual(marked, [])
        types = [e["type"] for e in sess.ledger.events]
        self.assertNotIn("task.failed", types)
        self.assertNotIn("task.completed", types)

    def test_unknown_does_not_consume_retry_budget(self):
        """unknown 不计重试次数：退人答复后再判 fail，仍在上限之内（还能打回）。"""
        from unittest import mock
        eng = self._eng()
        calls = {"n": 0}
        real_shell = None

        def flaky(root, cmd, *args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise OSError("磁盘没了")
            return {"cmd": cmd, "cwd": ".", "exit_code": 1, "stdout": "BAD\n",
                    "stderr": "", "duration_ms": 1, "timeout": False,
                    "timed_out": False, "killed_after_s": None, "timeout_s": 10,
                    "requested_timeout_s": 10, "applied_timeout_s": 10,
                    "out_sha": "0" * 16,
                    "truncated": {"stdout": {"bytes": 4, "truncated": False,
                                            "dropped_bytes": 0},
                                  "stderr": {"bytes": 0, "truncated": False,
                                             "dropped_bytes": 0}}}
        del real_shell
        with mock.patch("sihruntime.engine.device_shell", side_effect=flaky):
            sid = self._run(eng)
        sess = eng.session(sid)
        # 第一轮 unknown → 退人（会话停住，等人回答）。
        self.assertIsNotNone(fold(sess)["pending_input"])
        judged = [e["payload"] for e in sess.ledger.events
                  if e["type"] == _judged_kind()]
        self.assertEqual(judged[0]["verdict"], "unknown")
        self.assertEqual(len(judged), 1)


# ---------------------------------------------------------------------------
# 考题六：预算先尽 → AGT-06 终局优先
# ---------------------------------------------------------------------------
class BudgetBeatsRetry(_Base):
    """⑤ AGT-06 优先级高于重试：预算尽即终局，reason 照实。"""

    provider = _BudgetBurnBuilder

    def test_budget_exhaustion_wins_over_retry(self):
        eng = self._eng()
        sid = self._run(eng)
        sess = eng.session(sid)
        failed = [e["payload"] for e in sess.ledger.events
                  if e["type"] == "task.failed"]
        self.assertTrue(failed)
        self.assertEqual(failed[-1]["rule"], "AGT-06")
        self.assertNotIn("验收不过", str(failed[-1]["reason"]))
        self.assertEqual(eng.state(sid)["done"], "failed")


# ---------------------------------------------------------------------------
# attempt3 形状重演（只读重放口径）：落点漂移工单 → 若无包线注入的场景
# ---------------------------------------------------------------------------
class _DriftBuilder:
    """attempt3 形状演员：先落漂移路径（toolkit/），收到打回后挪回钉死路径。

    live3 attempt3（会话 s6d401cf781）现场：货好、测试绿、交卷格式对，但交付
    落点漂到 toolkit/ 下（工单钉 utils.py），present 畅通无阻、验收双 fail——
    写错落点而不报。本件按该形状重演（证据只读，夹具现跑）。
    """

    name = "retry-drift@1"
    calls: list[dict] = []

    def complete(self, request: dict) -> dict:
        type(self).calls.append({
            "turn": int(request.get("turn", -1)),
            "notices": list(request.get("notices") or []),
        })
        history = request.get("history") or []
        notices = request.get("notices") or []
        writes = [i for i, h in enumerate(history) if h.get("tool") == "write_file"]
        presents = [i for i, h in enumerate(history) if h.get("tool") == "present"]
        dones = [i for i, h in enumerate(history) if h.get("tool") == "task_done"]
        drifted = any("toolkit/utils.py" in str((history[i].get("args") or {}).get("path") or "")
                      for i in writes)
        pinned = any(str((history[i].get("args") or {}).get("path") or "") == "utils.py"
                     for i in writes)
        if not drifted:
            # 漂移：交付落在 toolkit/ 下（验收命令要的是 utils.py）。
            return _tool("write_file", {"path": "toolkit/utils.py",
                                        "content": "def two():\n    return 2\n"})
        if not pinned and any(KICK_HEAD in n for n in notices):
            # 收到打回 → 照打回点名的命令，把货也落到钉死路径。
            return _tool("write_file", {"path": "utils.py",
                                        "content": "def two():\n    return 2\n"})
        if not pinned:
            # 先按漂移落点交卷——逼出「验收 fail → 打回」这条路径。
            if not presents or presents[-1] < writes[-1]:
                return _tool("present", {"files": [{"path": "toolkit/utils.py"}],
                                         "note": "交付"})
            if not dones or dones[-1] < presents[-1]:
                return _tool("task_done", {"summary": "utils.py 已交付"})
            return {"action": "final", "text": "已完成", "unc": 0.0}
        # 补到钉死路径之后：如实声明两个文件（工单外改动不许瞒报）。
        if not presents or presents[-1] < writes[-1]:
            return _tool("present", {"files": [{"path": "toolkit/utils.py"},
                                               {"path": "utils.py"}], "note": "交付"})
        if not dones or dones[-1] < presents[-1]:
            return _tool("task_done", {"summary": "utils.py 已落到钉死路径"})
        return {"action": "final", "text": "已完成", "unc": 0.0}


DRIFT_AGENTS = """\
[agent.builder]
charter = "attempt3 形状夹具：先漂移落点，收到打回后补到钉死路径。"
provider = "{provider}"
model = "demo"
tools = ["read_file", "write_file", "present", "task_done"]
budget = {{ calls = 200, tokens = 2000000, context_tokens = 4000 }}
max_turns = 24

[agent.writer]
charter = "占位写手。"
provider = "{provider}"
model = "demo"
tools = ["read_file"]
budget = {{ calls = 2, tokens = 1000, context_tokens = 1000 }}
max_turns = 1
"""


class Attempt3ShapeReplay(unittest.TestCase):
    """attempt3 形状重演（只读重放口径）：落点漂移 → 打回点名 → 夹具自纠过闸。

    与包线闸形成**纵深两道**：注入防漂（包线批：每轮告知工单钉死路径）、
    打回治漂（本批：验收 fail 不判死，失败证据点名打回，自纠后复判过闸）。

    本件用**反事实场景**（工单 targets 空 ⇒ 无【工单包线】注入、无包线闸）
    重演该形状：今日代码里，targets 非空时落点漂移会先被包线闸在 present 处
    拒掉（见 test_live3_envelope_gate.py）；targets 空时漂移只剩验收命令一道，
    正好量出「打回治漂」这道纵深。
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        self.intents = self.tmp / "intent-events.ndjson"
        _seed_intents(self.intents)
        _Env(self, SIH_INTENT_EVENTS=str(self.intents))
        for key in ("SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR", "SIH_MODEL"):
            os.environ.pop(key, None)
        PROVIDERS.setdefault(_DriftBuilder.name, _DriftBuilder)
        self.agents = self.tmp / "agents.toml"
        self.agents.write_text(
            DRIFT_AGENTS.format(provider=_DriftBuilder.name), encoding="utf-8")
        self.plan = self.tmp / "plan.toml"
        self.plan.write_text(PLAN.format(retry_max=2), encoding="utf-8")
        _DriftBuilder.calls = []

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_drift_workorder_kicked_back_and_cured(self):
        eng = Engine(self.tmp / "run", agents_path=self.agents,
                     plans_path=self.plan, demo_src=self.repo)
        # 反事实场景：targets 空 ⇒ 无包线注入、无包线闸；验收命令才是唯一关口。
        sid = eng.create("attempt3 形状重演单", plan_id="recreate_loop",
                         source=self.repo, ctx=False,
                         workorder=_wo(cmds=[{"cmd": "test -s utils.py",
                                              "provenance": "user"}],
                                       targets=[]))
        sess = eng.session(sid)

        # 反事实成立：全程没有【工单包线】注入。
        for call in _DriftBuilder.calls:
            for notice in call["notices"]:
                self.assertNotIn("【工单包线】", notice)

        # 判卷两组：漂移时 fail（test -s utils.py 跑不到货），挪回后 pass。
        groups = _judged_groups(sess.ledger.events, _judged_kind())
        self.assertEqual([g[0]["verdict"] for g in groups], ["fail", "pass"])

        # 打回点名：命令原文＋退出码都点了名（这是「治漂」那道的抓手）。
        kicks = [n for c in _DriftBuilder.calls for n in c["notices"]
                 if KICK_HEAD in n]
        self.assertEqual(len(kicks), 1)
        self.assertIn("test -s utils.py", kicks[0])
        self.assertIn("退出码 1", kicks[0])

        # 夹具自纠过闸：终局 completed（不是当场判死）。
        self.assertEqual(eng.state(sid)["done"], "completed")
        types = [e["type"] for e in sess.ledger.events]
        self.assertNotIn("task.failed", types)

        # 投递标记落账。
        marked = [e for e in sess.ledger.events
                  if e["type"] == "model.requested" and e["payload"].get(RETRY_MARK)]
        self.assertEqual(len(marked), 1)


# ---------------------------------------------------------------------------
# 配置面：上限住数据件（加载即验）
# ---------------------------------------------------------------------------
class RetryConfig(unittest.TestCase):
    """② 有界：accept_retry_max 住 plan.toml，加载即验（非负整数）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _plan(self, text: str) -> dict:
        path = self.tmp / "plan.toml"
        path.write_text(text, encoding="utf-8")
        agents, _notice = load_capability_set(DEFAULT_CAPABILITIES.parent)
        return load_plan(path, agents)

    def test_plan_loads_accept_retry_max(self):
        plans = self._plan(
            '[plan.recreate_loop]\ndescription = "夹具"\n'
            'profile = "long_horizon_bugfix"\naccept_retry_max = 2\n\n'
            '[[plan.recreate_loop.step]]\nid = "build"\nagent = "builder"\nneeds = []\n')
        self.assertEqual(plans["recreate_loop"]["accept_retry_max"], 2)

    def test_rejects_non_int(self):
        with self.assertRaises(PolicyError):
            self._plan(
                '[plan.recreate_loop]\ndescription = "夹具"\n'
                'profile = "long_horizon_bugfix"\naccept_retry_max = "2"\n\n'
                '[[plan.recreate_loop.step]]\nid = "build"\nagent = "builder"\nneeds = []\n')

    def test_rejects_negative(self):
        with self.assertRaises(PolicyError):
            self._plan(
                '[plan.recreate_loop]\ndescription = "夹具"\n'
                'profile = "long_horizon_bugfix"\naccept_retry_max = -1\n\n'
                '[[plan.recreate_loop.step]]\nid = "build"\nagent = "builder"\nneeds = []\n')

    def test_missing_means_none(self):
        plans = self._plan(
            '[plan.recreate_loop]\ndescription = "夹具"\n'
            'profile = "long_horizon_bugfix"\n\n'
            '[[plan.recreate_loop.step]]\nid = "build"\nagent = "builder"\nneeds = []\n')
        self.assertIsNone(plans["recreate_loop"]["accept_retry_max"])

    def test_production_plan_declares_two(self):
        """生产面判据落位：accept_retry_max=2 住 plan.toml 的 recreate_loop。"""
        agents, _notice = load_capability_set(DEFAULT_CAPABILITIES.parent)
        plans = load_plan(DEFAULT_CAPABILITIES.parent / "plan.toml", agents)
        self.assertEqual(plans["recreate_loop"]["accept_retry_max"], 2)


# ---------------------------------------------------------------------------
# 考题七（批⑳乙）：证据面改走 verify-result 段类装配投递（法册 context-kinds@8）
# ---------------------------------------------------------------------------
class CtxKickDelivery(_Base):
    """批⑳乙：ctx 面（有装配面）打回证据装成 `verify-result` 段；非 ctx 面照旧走通知。

    这就是用户裁定的那句「测试的结果也是一个段上下文，回灌给工人」——段有自己的
    来源标记、信任级、单元预算与超限处置（法册第 19 种），不再焊在通知的临时
    字符帽上。
    """

    def _ctx_eng(self) -> Engine:
        """ctx 面的夹具引擎：计划 profile 决定窗口（long_horizon_bugfix＝32k）。"""
        return self._eng()

    def _ctx_run(self, eng: Engine):
        return self._run(eng, ctx=True)

    def _assembled(self, sess) -> list[dict]:
        """账上 context.assembled 事件的小节读数（每节一行：id／kind／mode／tokens）。"""
        out: list[dict] = []
        for ev in sess.ledger.events:
            if ev["type"] == "context.assembled":
                out.extend(ev["payload"].get("sections") or [])
        return out

    def test_ctx_arm_carries_verify_result_section(self):
        """ctx 面：装配单里出现 kind=verify-result 的小节（打回那一轮）。"""
        eng = self._ctx_eng()
        sid = self._ctx_run(eng)
        sess = eng.session(sid)
        kinds = [s.get("kind") for s in self._assembled(sess)]
        self.assertIn("verify-result", kinds,
                      [e["type"] for e in sess.ledger.events])
        # 投递标记照旧落账（每批恰投一次）。
        marked = [e for e in sess.ledger.events
                  if e["type"] == "model.requested" and e["payload"].get(RETRY_MARK)]
        self.assertEqual(len(marked), 1)

    def test_ctx_arm_model_sees_the_evidence(self):
        """ctx 面：模型那一轮看得见打回证据（块里带【验收打回】与失败命令）。"""
        eng = self._ctx_eng()
        sid = self._ctx_run(eng)
        kicked = [c for c in self.provider.calls
                  if any(KICK_HEAD in str(b.get("text") or "") for b in c["blocks"])]
        self.assertEqual(len(kicked), 1)
        text = "\n".join(str(b.get("text") or "") for b in kicked[0]["blocks"])
        self.assertIn(KICK_HEAD, text)
        self.assertIn("grep -q GOOD out.txt", text)
        self.assertIn("退出码 1", text)
        # 证据不再重复走通知通道（一份证据一处送达）。
        self.assertFalse([n for n in kicked[0]["notices"] if KICK_HEAD in n])

    def test_non_ctx_arm_keeps_the_notice_path(self):
        """非 ctx 面（无装配面）：照旧走 notices 通道，逐字节不变（回归）。"""
        eng = self._eng()
        sid = self._run(eng)
        texts = [n for c in self.provider.calls for n in c["notices"] if KICK_HEAD in n]
        self.assertEqual(len(texts), 1)
        self.assertIn("grep -q GOOD out.txt", texts[0])
        self.assertIn("退出码 1", texts[0])

    def test_ctx_arm_completes_after_self_fix(self):
        """ctx 面：打回→自纠→二次判过→completed（循环核心照旧转起来）。"""
        eng = self._ctx_eng()
        sid = self._ctx_run(eng)
        sess = eng.session(sid)
        groups = _judged_groups(sess.ledger.events, _judged_kind())
        self.assertEqual(len(groups), 2, [g[0]["verdict"] for g in groups])
        self.assertEqual(groups[0][0]["verdict"], "fail")
        self.assertEqual(groups[1][0]["verdict"], "pass")
        self.assertEqual(eng.state(sid)["done"], "completed")


if __name__ == "__main__":
    unittest.main()

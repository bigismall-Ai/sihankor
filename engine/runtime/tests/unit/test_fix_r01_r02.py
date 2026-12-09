"""R-01/R-02 修红批考题件（分支 fix/gate-ledger，2026-11-15，施工图 exp-fv-fix-r01r02）。

一句话：**收工闸从「无 fail 且有 pass」收紧为「最后一次判卷批全过」（R-01）；
非 dict 验收命令行不静默跳——判 unknown 退人＋留痕（R-09 搭车）；账本链计算
移进锁内、真源改盘上尾行（R-02 并发断链）。**

修前实录（本机 macOS，基线 1a4ec77，探针现跑）：
  - R-01 混合批（一条 pass 一条 fail，重试关）：终局已 是 task.failed——施工图
    所引的裸 `any()` 口子在基线里已被施工类批（cee9b27）先行收紧为
    「无 fail 且有 pass」；仍红的两位＝①reason 不点名挂的那条（只给与混合批
    不实的默认句「无 batch.judged pass」）②混合批若含 unknown 直击收工口仍
    可放行（本件考题①直击面钉住）。
  - R-09 混入非 dict 行（直击判卷口）：**现行真会放行**——非 dict 行被静默跳，
    判卷只落 dict 行的 pass，终局 task.completed（假绿＋无痕实录）。
  - R-02 两进程并发各 append 20 条：盘上 40 行 t=[0,0,1,1,…]，加载抛
    LedgerError（哈希链校验失败）——整本账打不开（本机复现成功）。

六考题（红绿主线）：
  ① R-01 混合批：一条 pass 一条 fail → 拒收工且 reason 点名挂的那条；
  ② R-01 不误伤＋最后一轮语义：全过照旧 completed；首轮一挂一过→打回→
     二轮全过 → completed（历史 fail 批不翻旧账）；
  ③ R-09 非 dict 行 → unknown（退人）不静默跳，包线命令一条不少全落账；
  ④ R-02 并发：两进程各 append 20 → 加载零错、40 行链完整、t 唯一；
  ⑤ 单进程回归：append/head/render 与修前同序列同哈希（oracle＝canon 现算）；
  ⑥ 空验收命令（accept_cmds=[]）→ 维持现行拒（all([]) 不放行——空＝没判过）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

discover -s tests -p "test_fix_r01_r02.py" -v`
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from multiprocessing import get_context
from pathlib import Path

import _control_env  # noqa: F401,E402

from sihruntime import workorder as womod  # noqa: E402
from sihruntime.canon import (GENESIS, canonical_json, chain_hash)  # noqa: E402
from sihruntime.engine import Engine, EngineError  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.providers import PROVIDERS  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

INTENT_OPENED = "intent.hypothesis.opened"
INTENT_TRANSITIONED = "intent.hypothesis.transitioned"
KICK_HEAD = "【验收打回】"


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _repo(tmp: Path) -> Path:
    """夹具仓：一个待交付的 out.txt。"""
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


def _judged_kind() -> str:
    return womod.event_kinds(womod.load_policy())["judged"]


def _judged_groups(events, kind: str) -> list[list[dict]]:
    """账上 batch.judged 事件按相邻分组＝一次判卷＝一组（与 engine.judged_batches
    同口径；本件自带一份避免直接 import 私产）。"""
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


def _tool(tool: str, args: dict) -> dict:
    return {"action": "tool", "tool": tool, "args": args, "unc": 0.0}


# ---------------------------------------------------------------------------
# 夹具演员
# ---------------------------------------------------------------------------
class _GoodBuilder:
    """一次交好：write GOOD → present → task_done → final。

    配「test -s out.txt」过（文件非空）、「grep -q NOPE out.txt」挂——混合批
    的 pass 侧来源。
    """

    name = "fixr-good@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        tools = [h.get("tool") for h in history]
        if "write_file" not in tools:
            return _tool("write_file", {"path": "out.txt", "content": "GOOD\n"})
        if "present" not in tools:
            return _tool("present", {"files": [{"path": "out.txt"}], "note": "交付"})
        if "task_done" not in tools:
            return _tool("task_done", {"summary": "out.txt 已重建"})
        return {"action": "final", "text": "已完成", "unc": 0.0}


class _KickBuilder:
    """打回翻案演员：先交 BAD（一挂一过）→ 收【验收打回】→ 修 GOOD → 全过。"""

    name = "fixr-kick@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        notices = request.get("notices") or []
        kicked = any(KICK_HEAD in n for n in notices)
        writes = [i for i, h in enumerate(history) if h.get("tool") == "write_file"]
        presents = [i for i, h in enumerate(history) if h.get("tool") == "present"]
        dones = [i for i, h in enumerate(history) if h.get("tool") == "task_done"]
        good = any("GOOD" in str((history[i].get("args") or {}).get("content") or "")
                   for i in writes)
        if not writes:
            return _tool("write_file", {"path": "out.txt", "content": "BAD\n"})
        if not good and kicked:
            return _tool("write_file", {"path": "out.txt", "content": "GOOD\n"})
        if not presents or presents[-1] < writes[-1]:
            return _tool("present", {"files": [{"path": "out.txt"}], "note": "交付"})
        if not dones or dones[-1] < presents[-1]:
            return _tool("task_done", {"summary": "out.txt 已重建"})
        return {"action": "final", "text": "已完成", "unc": 0.0}


AGENTS = """\
[agent.builder]
charter = "修红批夹具：构建工交付并收尾。"
provider = "{provider}"
model = "demo"
tools = [{tools}]
budget = {{ calls = 200, tokens = 2000000, context_tokens = 4000 }}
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
description = "修红批夹具：构建工交付并收尾"
profile = "long_horizon_bugfix"
accept_retry_max = {retry_max}

[[plan.recreate_loop.step]]
id = "build"
agent = "builder"
needs = []
"""


class _Base(unittest.TestCase):
    """夹具面：临时仓＋临时计划＋工单包线。"""

    provider = _GoodBuilder
    retry_max = 0
    max_turns = 24
    builder_tools = '"read_file", "write_file", "present", "task_done"'

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        self.intents = self.tmp / "intent-events.ndjson"
        _seed_intents(self.intents)
        os.environ["SIH_INTENT_EVENTS"] = str(self.intents)
        old = os.environ.get("SIH_INTENT_EVENTS")
        self.addCleanup(os.environ.__setitem__, "SIH_INTENT_EVENTS", old)
        for key in ("SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR", "SIH_MODEL"):
            os.environ.pop(key, None)
        PROVIDERS.setdefault(self.provider.name, self.provider)
        self.agents = self.tmp / "agents.toml"
        self.agents.write_text(
            AGENTS.format(provider=self.provider.name, max_turns=self.max_turns,
                          tools=self.builder_tools),
            encoding="utf-8")
        self.plan = self.tmp / "plan.toml"
        self.plan.write_text(PLAN.format(retry_max=self.retry_max),
                             encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _eng(self) -> Engine:
        return Engine(self.tmp / "run", agents_path=self.agents,
                      plans_path=self.plan, demo_src=self.repo)

    def _run(self, eng: Engine, workorder: dict) -> str:
        return eng.create("修红批考题单", plan_id="recreate_loop", source=self.repo,
                          ctx=False, workorder=workorder)

    def _judged(self, sess):
        return [e["payload"] for e in sess.ledger.events
                if e["type"] == _judged_kind()]

    def _failed(self, sess) -> list[dict]:
        return [e["payload"] for e in sess.ledger.events
                if e["type"] == "task.failed"]


# ---------------------------------------------------------------------------
# 考题①：R-01 混合批——一条 pass 一条 fail → 拒收工＋reason 点名挂的那条
# ---------------------------------------------------------------------------
class MixedBatchRefused(_Base):
    """① 全过语义：一条挂即整单挂；reason 必须点名红命令（修前不点名——红位）。"""

    def test_mixed_batch_refused_and_reason_names_the_red_cmd(self):
        eng = self._eng()
        sid = self._run(eng, _wo(cmds=[
            {"cmd": "test -s out.txt", "provenance": "user"},      # pass
            {"cmd": "grep -q NOPE out.txt", "provenance": "user"},  # fail
        ]))
        sess = eng.session(sid)
        self.assertEqual(eng.state(sid)["done"], "failed",
                         [e["type"] for e in sess.ledger.events])
        self.assertFalse(any(e["type"] == "task.completed"
                             for e in sess.ledger.events))
        # 两条命令都判了（一条不少），verdict 如实。
        self.assertEqual([p["verdict"] for p in self._judged(sess)],
                         ["pass", "fail"])
        # reason 点名挂的那条（修前只有与混合批不实的默认句——不点名即红）。
        failed = self._failed(sess)
        self.assertTrue(failed)
        reason = str(failed[-1]["reason"])
        self.assertIn("grep -q NOPE out.txt", reason)
        self.assertIn("退出码 1", reason)


# ---------------------------------------------------------------------------
# 考题②：R-01 不误伤＋最后一轮语义（打回翻案）
# ---------------------------------------------------------------------------
class AllPassAndReversal(_Base):
    """② 两条全 pass → completed；首轮一挂一过→打回→二轮全过 → completed。"""

    def test_all_pass_completes(self):
        eng = self._eng()
        sid = self._run(eng, _wo(cmds=[
            {"cmd": "test -s out.txt", "provenance": "user"},
            {"cmd": "grep -q GOOD out.txt", "provenance": "user"},
        ]))
        sess = eng.session(sid)
        self.assertEqual(eng.state(sid)["done"], "completed",
                         [e["type"] for e in sess.ledger.events])
        self.assertEqual([p["verdict"] for p in self._judged(sess)],
                         ["pass", "pass"])


class KickThenReversal(_Base):
    """② 的打回翻案面：首轮一挂一过→打回→二轮全过 → completed（最后一轮语义）。"""

    provider = _KickBuilder
    retry_max = 2

    def test_kick_then_all_pass_reversal_completes(self):
        eng = self._eng()
        sid = self._run(eng, _wo(cmds=[
            {"cmd": "test -s out.txt", "provenance": "user"},       # 首轮 pass
            {"cmd": "grep -q GOOD out.txt", "provenance": "user"},  # 首轮 fail
        ]))
        sess = eng.session(sid)
        groups = _judged_groups(sess.ledger.events, _judged_kind())
        self.assertEqual([[p["verdict"] for p in g] for g in groups],
                         [["pass", "fail"], ["pass", "pass"]])
        # 终局 completed：最后一轮全过，历史 fail 批不算数（打回重试后翻案）。
        self.assertEqual(eng.state(sid)["done"], "completed",
                         [str(p.get("reason")) for p in self._failed(sess)])
        self.assertFalse(self._failed(sess))


# ---------------------------------------------------------------------------
# 考题③：R-09 非 dict 行 → unknown（退人）不静默跳
# ---------------------------------------------------------------------------
class NonDictRowUnknown(_Base):
    """③ 包线命令表混入非 dict 行：判 unknown 退人＋一行如实记（修前静默跳＋
    放行 completed——本批修前实录的现行真红）。

    开仓校验（AGT-17）会拒非 dict 行，能到判卷面的非 dict 行只有直击判卷口
    一条路（与 test_workorder neg4 直击收工口同款单径探针）。
    """

    def _evil_envelope(self) -> dict:
        return {
            "source_hyp": "h1", "kappa_at_seal": 0.5,
            "accept_cmds": [{"cmd": "test -s out.txt", "provenance": "user"},
                            "grep -q NOPE out.txt"],   # ← 非 dict 行
            "output_schema": {"targets": ["out.txt"]},
            "sealed_hash": "probe0",
        }

    def test_non_dict_row_judged_unknown_and_asks_human(self):
        eng = self._eng()
        sid = self._run(eng, _wo(cmds=[
            {"cmd": "test -s out.txt", "provenance": "user"}]))
        sess = eng.session(sid)
        judged_before = len(self._judged(sess))
        events_before = len(sess.ledger.events)
        st = dict(eng.state(sid))
        st["workorder_sealed"] = "probe-r09"
        st["workorder"] = self._evil_envelope()
        st["task_done"] = {"accepted": True, "done": True}
        st["done"] = None
        outcome = eng._judge_and_finish(sess, st)
        # unknown → 退人（ask_user），不判死也不放行。
        self.assertEqual(outcome, "ask_user")
        judged = self._judged(sess)
        self.assertEqual(len(judged), judged_before + 2,
                         "包线命令一条不少全落账（修前非 dict 行被静默跳）")
        self.assertEqual(judged[-2]["verdict"], "pass")
        self.assertEqual(judged[-1]["verdict"], "unknown")
        # 一行如实记：证据里写明行不合形（AGT-20 引用式——正文在物件库）。
        ev = sess.artifacts.get(
            judged[-1]["evidence_ref"][len("artifact:"):-len(".json")])
        self.assertIn("非 dict", str(ev.get("receipt", {}).get("error") or ""))
        # 退人面：question.asked 已发、探针之后没有新的 completed（打底会话的
        # 终局不计——只看直击判卷口之后落账的事件）。
        tail = sess.ledger.events[events_before:]
        asked = [e for e in tail if e["type"] == "question.asked"]
        self.assertTrue(asked)
        self.assertIn("验收命令无法执行", str(asked[-1]["payload"]["question"]))
        self.assertFalse(any(e["type"] == "task.completed" for e in tail))


# ---------------------------------------------------------------------------
# 考题④：R-02 并发——两进程各 append 20 → 加载零错、链完整、t 唯一
# ---------------------------------------------------------------------------
def _ledger_worker(path: str, barrier, tag: str, n: int) -> None:
    led = Ledger(Path(path))
    barrier.wait(timeout=60)
    for i in range(n):
        led.append("probe.append", {"worker": tag, "i": i})


class ConcurrentAppend(unittest.TestCase):
    """④ 修前实录：并发后加载抛 LedgerError（t=[0,0,1,1,…]）——整本账打不开；
    修后：加载零错、40 行链完整、t 唯一。"""

    N = 20

    def test_two_processes_append_then_load_clean(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        path = str(tmp / "ledger.ndjson")
        ctx = get_context("spawn")
        barrier = ctx.Barrier(2)
        procs = [ctx.Process(target=_ledger_worker, args=(path, barrier, tag, self.N))
                 for tag in ("A", "B")]
        for p in procs:
            p.start()
        for p in procs:
            p.join(60)
        for p in procs:
            self.assertEqual(p.exitcode, 0)

        led = Ledger(Path(path))            # 修前：这里抛 LedgerError（红）
        self.assertEqual(len(led.events), 2 * self.N)
        ts = [ev["t"] for ev in led.events]
        self.assertEqual(sorted(ts), list(range(2 * self.N)), ts)
        self.assertEqual(len(set(ts)), 2 * self.N)
        self.assertTrue(led.verify())
        self.assertEqual(led.head, led.events[-1]["hash"])


# ---------------------------------------------------------------------------
# 考题⑤：单进程回归——append/head/render 与修前同序列同哈希
# ---------------------------------------------------------------------------
class SingleProcessRegression(unittest.TestCase):
    """⑤ oracle＝canon 现算（账本无时间戳无随机，同输入重放同字节）。"""

    SEQUENCE = [
        ("session.opened", {"task": "t"}),
        ("model.requested", {"actor": "builder", "turn": 0}),
        ("tool.invoked", {"tool": "write_file", "args": {"path": "out.txt"}}),
        ("batch.judged", {"verdict": "pass", "exit_code": 0}),
        ("task.completed", {"steps": ["build"], "tokens": 12}),
    ]

    def test_append_head_render_match_canon_oracle(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        path = tmp / "ledger.ndjson"

        expected_lines: list[str] = []
        prev = GENESIS
        for t, (type_, payload) in enumerate(self.SEQUENCE):
            digest = chain_hash(prev, type_, payload)
            expected_lines.append(canonical_json(
                {"type": type_, "payload": payload, "t": t,
                 "prev": prev, "hash": digest}))
            prev = digest
        expected_render = "".join(line + "\n" for line in expected_lines)

        led = Ledger(path)
        for type_, payload in self.SEQUENCE:
            led.append(type_, payload)

        self.assertEqual([ev["t"] for ev in led.events],
                         list(range(len(self.SEQUENCE))))
        self.assertEqual(led.head, prev)
        self.assertEqual(led.render(), expected_render)
        # 盘上字节＝render()（append 逐行落盘、canonical 形）。
        self.assertEqual(path.read_text(encoding="utf-8"), led.render())
        # 重开一本同路径账：逐字节同一份（加载面不添不改）。
        again = Ledger(path)
        self.assertEqual(again.render(), expected_render)
        self.assertEqual(again.head, prev)


# ---------------------------------------------------------------------------
# 考题⑥：空验收命令 → 维持现行拒（all([]) 不放行）
# ---------------------------------------------------------------------------
class _NoTaskDoneBuilder:
    """没有 task_done 工具的构建工：写完即 final——判卷永远不发生。"""

    name = "fixr-notdone@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        tools = [h.get("tool") for h in history]
        if "write_file" not in tools:
            return _tool("write_file", {"path": "out.txt", "content": "GOOD\n"})
        return {"action": "final", "text": "写完了", "unc": 0.0}


class EmptyCmdsStillRefused(_Base):
    """⑥ accept_cmds=[] 开仓即拒（AGT-17 包线非空）；封口后零判卷批也拒。"""

    def test_create_refuses_empty_accept_cmds(self):
        eng = self._eng()
        with self.assertRaises(EngineError) as ctx:
            self._run(eng, _wo(cmds=[]))
        self.assertIn("accept_cmds", str(ctx.exception))
        self.assertIn("AGT-17", str(ctx.exception))

    def test_sealed_session_with_zero_judged_refuses(self):
        """封口会话一步没判过（工牌无 task_done → 判卷永不发生）→ AGT-19 拒：
        空批＝没判过＝不过——不因 all([]) 翻案放行（收工闸的空面直钉）。"""
        self.provider = _NoTaskDoneBuilder
        self.builder_tools = '"read_file", "write_file"'
        self.agents.write_text(
            AGENTS.format(provider=self.provider.name, max_turns=self.max_turns,
                          tools=self.builder_tools),
            encoding="utf-8")
        PROVIDERS.setdefault(self.provider.name, self.provider)
        eng = self._eng()
        sid = self._run(eng, _wo(cmds=[
            {"cmd": "test -s out.txt", "provenance": "user"}]))
        sess = eng.session(sid)
        self.assertEqual(self._judged(sess), [], "本夹具一步判卷都不该发生")
        self.assertEqual(eng.state(sid)["done"], "failed",
                         [e["type"] for e in sess.ledger.events])
        failed = self._failed(sess)
        self.assertTrue(failed, "零判卷批不许 completed")
        self.assertEqual(failed[-1]["rule"], "AGT-19")
        self.assertFalse(any(e["type"] == "task.completed"
                             for e in sess.ledger.events))


if __name__ == "__main__":
    unittest.main()

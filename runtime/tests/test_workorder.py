"""工单批执法面（AGT-17~20，分支 law/workorder-roundtable）：负例五型＋正例三型。

法源：core/mathematical-model/agent-runtime.toml AGT-17~20；
判据住 core/law/workorder-policy.toml（包线字段闭集／来源标记／事件词表／verdict 三值）
——测试里的期望值全部从政策件现读（`sihruntime.workorder`），不抄闭集进断言字面量。

负例五型（每型必须红得起来——断言「拒」而不是「没发生」）：
  ① 封口后改工单一字 → 网关批次对表拒＋workorder.voided＋任务失败（AGT-18）；
  ② 空 accept_cmds 的工单 → 开仓拒（AGT-17 包线非空）；
  ③ 来源假设 state≠认准（intent.C）→ 开仓拒（AGT-17 没认准不许开工）；
  ④ task_done 全过但无 batch.judged pass → 收工拒（AGT-19 验收即心跳）；
  ⑤ 验收命令缺 provenance 字段 → 开仓拒（accept_cmd 字段闭集）。
另：旧 str 任务白名单 fail-closed（变量不设＝一律拒；登记了才放行）。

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
from sihruntime import workorder as womod  # noqa: E402
from sihruntime.canon import canonical_json, sha16  # noqa: E402
from sihruntime.engine import Engine, EngineError, fold  # noqa: E402
from sihruntime.gateway import Gateway, Reject  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.providers import PROVIDERS  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

BASE = "old content\n"
INTENT_OPENED = "intent.hypothesis.opened"
INTENT_TRANSITIONED = "intent.hypothesis.transitioned"


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _repo(tmp: Path) -> Path:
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
        "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n\n"
        "    def test_sub(self):\n        self.assertEqual(sub(5, 3), 2)\n\n\n"
        "if __name__ == '__main__':\n    unittest.main()\n",
        encoding="utf-8")
    (repo / "out.txt").write_text(BASE, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本")
    return repo


def _wo(cmds=None, h: str = "h1", kappa: float = 0.5, schema=None) -> dict:
    """照政策件造合法封口形包线（P0-4 收口：钉现行法版＋子句表逐条对上 covers——
    夹具关心的是别的闸，覆盖表给最小合法形：每条命令一子句；
    sealed_hash＝除哈希自身外 canonical JSON 全文哈希）。"""
    policy = womod.load_policy()
    tv = womod.task_validity(policy)
    rows = [dict(r) for r in (cmds if cmds is not None
                              else [{"cmd": "true", "provenance": "user"}])]
    if tv:
        for i, row in enumerate(rows, 1):
            row.setdefault(tv["covers_field"], [f"C{i}"])
    envelope = {
        "source_hyp": h,
        "kappa_at_seal": kappa,
        "accept_cmds": rows,
        "output_schema": schema if schema is not None else {"targets": ["out.txt"]},
    }
    if tv and rows:
        envelope[tv["clauses_field"]] = [
            {tv["clause_id_field"]: f"C{i}", "text": f"夹具验收要求 {i}"}
            for i in range(1, len(rows) + 1)]
    if tv:
        envelope["policy_fp"] = policy["policy_version"]
    envelope["sealed_hash"] = womod.envelope_sha16(envelope)
    return envelope


def _seed_intents(path: Path, rows: list[tuple[str, dict]]) -> None:
    """造意图事件账（与 py/intent_events.py 同链式：sha16(prev|type|canon(payload))）。"""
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


def _kinds() -> dict[str, str]:
    return womod.event_kinds(womod.load_policy())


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


class Admission(unittest.TestCase):
    """改动 2：create() 吃工单＋旧 str 任务白名单（fail-closed）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        self.intents = self.tmp / "intent-events.ndjson"
        _Env(self, SIH_INTENT_EVENTS=str(self.intents))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _eng(self) -> Engine:
        return Engine(self.tmp / "run", demo_src=self.repo)

    def test_workorder_object_opens_and_seals(self):
        _seed_intents(self.intents, [
            (INTENT_OPENED, {"h": "h1", "kappa": "1/2", "state": "U"}),
            (INTENT_TRANSITIONED, {"h": "h1", "kappa": "1/2", "state": "C"}),
        ])
        eng = self._eng()
        sid = eng.create("修复 add 函数", arm="D", workorder=_wo())
        s = eng.session(sid)
        types = [ev["type"] for ev in s.ledger.events]
        self.assertIn(_kinds()["sealed"], types)
        opened = s.ledger.events[0]["payload"]
        self.assertEqual(opened["workorder"], _wo()["sealed_hash"])
        sealed = next(e["payload"] for e in s.ledger.events
                      if e["type"] == _kinds()["sealed"])
        self.assertEqual(sealed["sealed_hash"], _wo()["sealed_hash"])
        self.assertTrue(sealed["snapshot_ref"].startswith("artifact:"))
        # 快照物件可取回且重算对上（账只记引用，正文在物件库）。
        snapshot = s.artifacts.get(sealed["snapshot_ref"][len("artifact:"):-len(".json")])
        self.assertEqual(womod.envelope_sha16(snapshot), snapshot["sealed_hash"])

    def test_workorder_file_reference_recorded(self):
        _seed_intents(self.intents, [
            (INTENT_TRANSITIONED, {"h": "h1", "kappa": "1", "state": "C"}),
        ])
        wo_file = self.tmp / "wo.json"
        wo_file.write_text(json.dumps(_wo(), ensure_ascii=False, sort_keys=True) + "\n",
                           encoding="utf-8")
        eng = self._eng()
        sid = eng.create("修复 add 函数", arm="D", workorder=wo_file)
        opened = eng.session(sid).ledger.events[0]["payload"]
        self.assertEqual(opened["wo_ref"], str(wo_file))

    def test_str_task_without_whitelist_rejected(self):
        """fail-closed：变量不设＝白名单空＝旧任务一律拒（AGT-17）。"""
        _Env(self, SIH_WO_LEGACY_WHITELIST=None)
        eng = self._eng()
        with self.assertRaises(EngineError) as ctx:
            eng.create("修复 add 函数", arm="D")
        self.assertIn("AGT-17", str(ctx.exception))
        # 会话目录一个字节不落（开仓前拒）。
        self.assertFalse((self.tmp / "run" / ".sessions").exists())

    def test_str_task_whitelisted_allowed(self):
        ok, _by = womod.legacy_task_allowed("修复 add 函数")   # 夹具白名单（_control_env）
        self.assertTrue(ok)

    def test_str_task_not_in_whitelist_rejected(self):
        # 任务文本用拼接构造：夹具白名单扫的是 create("字面量")——不登记进白名单
        # 的文本必须拒（字面量写死会被 _control_env 扫进白名单，测试就假绿了）。
        task = "全新的" + "没登记过的任务文本"
        eng = self._eng()
        with self.assertRaises(EngineError):
            eng.create(task, arm="D")


class NegativeFive(unittest.TestCase):
    """负例五型——每型断言「拒」。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        self.intents = self.tmp / "intent-events.ndjson"
        _Env(self, SIH_INTENT_EVENTS=str(self.intents))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _eng(self) -> Engine:
        return Engine(self.tmp / "run", demo_src=self.repo)

    # ① 封口后改工单一字 → 网关批次对表拒＋voided＋任务失败（AGT-18）
    def test_neg1_tampered_workorder_voided_at_batch(self):
        _seed_intents(self.intents, [
            (INTENT_TRANSITIONED, {"h": "h1", "kappa": "1", "state": "C"}),
        ])
        wo_file = self.tmp / "wo.json"
        envelope = _wo(cmds=[{"cmd": "true", "provenance": "user"}])
        wo_file.write_text(json.dumps(envelope, ensure_ascii=False, sort_keys=True) + "\n",
                           encoding="utf-8")
        eng = self._eng()
        sid = eng.create("修复 add 函数", arm="D", workorder=wo_file)
        self.assertEqual(eng.state(sid)["done"], None)          # 停在待签（未终局）
        # 封口后改工单一字（cmd 文本 true→trxe）。
        wo_file.write_text(
            json.dumps(envelope, ensure_ascii=False, sort_keys=True)
            .replace('"true"', '"trxe"') + "\n", encoding="utf-8")
        eng.advance(sid)
        st = eng.state(sid)
        types = [ev["type"] for ev in eng.session(sid).ledger.events]
        self.assertIn(_kinds()["voided"], types, "对不上必须落 workorder.voided")
        self.assertEqual(st["done"], "failed", "不静默继续")
        failed = next(e["payload"] for e in eng.session(sid).ledger.events
                      if e["type"] == "task.failed")
        self.assertEqual(failed["rule"], "AGT-18")

    # ② 空 accept_cmds → 封口拒（AGT-17 包线非空）
    def test_neg2_empty_accept_cmds_rejected(self):
        _seed_intents(self.intents, [
            (INTENT_TRANSITIONED, {"h": "h1", "kappa": "1", "state": "C"}),
        ])
        eng = self._eng()
        with self.assertRaises(EngineError) as ctx:
            eng.create("修复 add 函数", arm="D",
                       workorder=_wo(cmds=[]))          # sealed_hash 是对的——拒在闭集
        self.assertIn("accept_cmds", str(ctx.exception))
        self.assertIn("AGT-17", str(ctx.exception))

    # ③ 来源假设 state≠认准（intent.C）→ 封口拒
    def test_neg3_hypothesis_not_confirmed_rejected(self):
        _seed_intents(self.intents, [
            (INTENT_OPENED, {"h": "h1", "kappa": "1/2", "state": "U"}),  # 停在 U
        ])
        eng = self._eng()
        with self.assertRaises(EngineError) as ctx:
            eng.create("修复 add 函数", arm="D", workorder=_wo(h="h1"))
        self.assertIn("AGT-17", str(ctx.exception))
        self.assertIn("认准", str(ctx.exception))

    def test_neg3b_hypothesis_absent_rejected(self):
        """假设根本不在账（意图链没跑过）＝无从认准 → 同样拒（fail-closed 不猜）。"""
        eng = self._eng()
        with self.assertRaises(EngineError):
            eng.create("修复 add 函数", arm="D", workorder=_wo(h="ghost"))

    # ④ task_done 全过但无 batch.judged pass → 收工拒（AGT-19）
    def test_neg4_finish_without_judged_pass_refused(self):
        _seed_intents(self.intents, [
            (INTENT_TRANSITIONED, {"h": "h1", "kappa": "1", "state": "C"}),
        ])
        eng = self._eng()
        sid = eng.create("修复 add 函数", arm="D", workorder=_wo())
        s = eng.session(sid)
        st = eng.state(sid)
        self.assertIsNotNone(st["pending"])                     # 停在待签，未收工
        # 直击收工口：task_done 已过但账上无 batch.judged pass（绕过判卷的旁路）。
        st = dict(st)
        st["task_done"] = {"accepted": True, "done": True}
        st["done"] = None
        eng._finish(s, st)
        failed = [e["payload"] for e in s.ledger.events if e["type"] == "task.failed"]
        self.assertTrue(failed, "无 batch.judged pass 不许 completed")
        self.assertEqual(failed[-1]["rule"], "AGT-19")
        self.assertFalse(any(e["type"] == "task.completed" for e in s.ledger.events))

    # ⑤ 验收命令缺 provenance 字段 → 开仓拒（accept_cmd 字段闭集）
    def test_neg5_accept_cmd_without_provenance_rejected(self):
        _seed_intents(self.intents, [
            (INTENT_TRANSITIONED, {"h": "h1", "kappa": "1", "state": "C"}),
        ])
        bad = _wo(cmds=[{"cmd": "true"}])        # 缺 provenance；哈希照样算对
        eng = self._eng()
        with self.assertRaises(EngineError) as ctx:
            eng.create("修复 add 函数", arm="D", workorder=bad)
        self.assertIn("accept_cmds", str(ctx.exception))
        self.assertIn("provenance", str(ctx.exception))

    def test_neg5b_bad_provenance_value_rejected(self):
        _seed_intents(self.intents, [
            (INTENT_TRANSITIONED, {"h": "h1", "kappa": "1", "state": "C"}),
        ])
        policy = womod.load_policy()
        self.assertNotIn("llm-guessed", policy["provenance"])
        eng = self._eng()
        with self.assertRaises(EngineError) as ctx:
            eng.create("修复 add 函数", arm="D",
                       workorder=_wo(cmds=[{"cmd": "true", "provenance": "llm-guessed"}]))
        self.assertIn("provenance", str(ctx.exception))

    def test_neg5c_sealed_hash_mismatch_rejected(self):
        """封口哈希重算对不上（改了内容没重封）→ 开仓拒。"""
        _seed_intents(self.intents, [
            (INTENT_TRANSITIONED, {"h": "h1", "kappa": "1", "state": "C"}),
        ])
        envelope = _wo()
        envelope["accept_cmds"] = [{"cmd": "false", "provenance": "user"}]  # 改了没重封
        eng = self._eng()
        with self.assertRaises(EngineError) as ctx:
            eng.create("修复 add 函数", arm="D", workorder=envelope)
        self.assertIn("sealed_hash", str(ctx.exception))


class _WoBuilder:
    """真跑一遍：write_file 交付 → present 声明 → task_done 收尾（工单会话）。"""

    name = "wo-builder@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        tools = [h.get("tool") for h in history]
        if "write_file" not in tools:
            return {"action": "tool", "tool": "write_file",
                    "args": {"path": "out.txt", "content": "new content\n"},
                    "unc": 0.0}
        if "present" not in tools:
            return {"action": "tool", "tool": "present",
                    "args": {"files": [{"path": "out.txt"}], "note": "交付"},
                    "unc": 0.0}
        if "task_done" not in tools:
            return {"action": "tool", "tool": "task_done",
                    "args": {"summary": "out.txt 已重建"}, "unc": 0.0}
        return {"action": "final", "text": "已完成", "unc": 0.0}


AGENTS = """\
[agent.builder]
charter = "构建工：写文件、present、task_done。"
provider = "wo-builder"
model = "demo"
tools = ["write_file", "present", "task_done"]
budget = { calls = 10, tokens = 10000, context_tokens = 4000 }
max_turns = 5

[agent.writer]
charter = "占位写手（create 记端口三元组用）。"
provider = "wo-builder"
model = "demo"
tools = ["read_file"]
budget = { calls = 2, tokens = 1000, context_tokens = 1000 }
max_turns = 1
"""

PLAN = """\
[plan.recreate_loop]
description = "工单批夹具：构建工交付并收尾"
profile = "long_horizon_bugfix"

[[plan.recreate_loop.step]]
id = "build"
agent = "builder"
needs = []
"""


class JudgedCompletion(unittest.TestCase):
    """改动 4：收工判定源＝包线内验收命令（batch.judged）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        self.intents = self.tmp / "intent-events.ndjson"
        _Env(self, SIH_INTENT_EVENTS=str(self.intents))
        _seed_intents(self.intents, [
            (INTENT_TRANSITIONED, {"h": "h1", "kappa": "1", "state": "C"}),
        ])
        PROVIDERS.setdefault("wo-builder", _WoBuilder)
        self.agents = self.tmp / "agents.toml"
        self.agents.write_text(AGENTS, encoding="utf-8")
        self.plan = self.tmp / "plan.toml"
        self.plan.write_text(PLAN, encoding="utf-8")
        for key in ("SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR"):
            os.environ.pop(key, None)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _eng(self) -> Engine:
        return Engine(self.tmp / "run", agents_path=self.agents, plans_path=self.plan,
                      demo_src=self.repo)

    def test_judged_pass_completes(self):
        eng = self._eng()
        sid = eng.create("重建 out.txt", plan_id="recreate_loop", source=self.repo,
                         ctx=False, workorder=_wo(cmds=[
                             {"cmd": "test -s out.txt", "provenance": "user"}]))
        st = eng.state(sid)
        self.assertEqual(st["done"], "completed", [e["type"] for e in
                         eng.session(sid).ledger.events])
        judged = [e["payload"] for e in eng.session(sid).ledger.events
                  if e["type"] == _kinds()["judged"]]
        self.assertTrue(judged)
        self.assertEqual(judged[-1]["verdict"], "pass")
        self.assertEqual(judged[-1]["exit_code"], 0)
        # AGT-20 引用式：命令全文＋输出进物件库，账上只存引用。
        ev = eng.session(sid).artifacts.get(
            judged[-1]["evidence_ref"][len("artifact:"):-len(".json")])
        self.assertEqual(ev["cmd"], "test -s out.txt")
        self.assertEqual(ev["receipt"]["exit_code"], 0)

    def test_neg4_judged_fail_refuses_completion(self):
        """task_done 全过、验收命令退出码非 0 → batch.judged fail → 不许 completed，
        失败证据（命令＋输出）只存引用（AGT-20）。"""
        eng = self._eng()
        sid = eng.create("重建 out.txt", plan_id="recreate_loop", source=self.repo,
                         ctx=False, workorder=_wo(cmds=[
                             {"cmd": "test -s nope.txt", "provenance": "user"}]))
        st = eng.state(sid)
        self.assertEqual(st["done"], "failed")
        types = [ev["type"] for ev in eng.session(sid).ledger.events]
        self.assertNotIn("task.completed", types)
        judged = [e["payload"] for e in eng.session(sid).ledger.events
                  if e["type"] == _kinds()["judged"]]
        self.assertEqual(judged[-1]["verdict"], "fail")
        self.assertNotEqual(judged[-1]["exit_code"], 0)
        # 账上无命令正文（只存引用）；物件库里的证据带命令全文与输出。
        self.assertNotIn("test -s nope.txt",
                         json.dumps(judged[-1], ensure_ascii=False))
        ev = eng.session(sid).artifacts.get(
            judged[-1]["evidence_ref"][len("artifact:"):-len(".json")])
        self.assertEqual(ev["cmd"], "test -s nope.txt")
        self.assertEqual(ev["rule"], "AGT-20")
        failed = [e["payload"] for e in eng.session(sid).ledger.events
                  if e["type"] == "task.failed"]
        self.assertEqual(failed[-1]["rule"], "AGT-19")

    def test_judged_unknown_on_unrunnable_cmd(self):
        """命令跑不了（设备面抛异常）＝unknown——**退人**，不许 completed（AGT-19/20）。

        口径变更（打回重试机关批，2026-11-13，设计六条④ 定死）：unknown 不进
        重试循环，改为发 ask_user 问「验收命令无法执行：…，人工检查后继续或终止」
        ——旧口径（unknown 直接 task.failed）在本批退役。本件本计划未声明
        `accept_retry_max`（＝0＝关），但设计六条④ 没给 unknown 另设开关，故
        退人面**不随重试开关关闭**（fail 那一路才随开关关，见
        test_accept_retry_loop.py 的 ④ 逐字节用例）。

        设备真抛面（OS 级故障）在测试里以桩代之；verdict 三值口径照 EVI-01。
        """
        from unittest import mock
        eng = self._eng()
        with mock.patch("sihruntime.engine.device_shell",
                        side_effect=OSError("磁盘没了")):
            sid = eng.create("重建 out.txt", plan_id="recreate_loop", source=self.repo,
                             ctx=False, workorder=_wo(cmds=[
                                 {"cmd": "test -s out.txt", "provenance": "user"}]))
        st = eng.state(sid)
        judged = [e["payload"] for e in eng.session(sid).ledger.events
                  if e["type"] == _kinds()["judged"]]
        self.assertEqual(judged[-1]["verdict"], "unknown")
        self.assertIsNone(judged[-1]["exit_code"])
        ev = eng.session(sid).artifacts.get(
            judged[-1]["evidence_ref"][len("artifact:"):-len(".json")])
        self.assertIn("磁盘没了", str(ev["receipt"].get("error", "")))
        # 退人：问人事件已发，会话停在 awaiting_input（等操作员裁）。
        asked = [e["payload"] for e in eng.session(sid).ledger.events
                 if e["type"] == "question.asked"]
        self.assertEqual(len(asked), 1)
        self.assertIn("验收命令无法执行", str(asked[0]["question"]))
        self.assertIsNotNone(st["pending_input"])
        types = [e["type"] for e in eng.session(sid).ledger.events]
        self.assertNotIn("task.completed", types)
        self.assertNotIn("task.failed", types)


class GatewayBatchCheck(unittest.TestCase):
    """改动 3：网关批次对表（AGT-18）——网关级单元。"""

    def test_check_ok_when_intact(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            work = tmp / "work"
            work.mkdir()
            ledger = Ledger(tmp / "ledger.ndjson")
            arts = Artifacts(tmp / "artifacts")
            gw = Gateway(ledger, arts, {}, work)
            envelope = _wo()
            sealed = dict(envelope)
            sealed["snapshot_ref"] = "artifact:" + arts.put(dict(envelope)) + ".json"
            gw.check_workorder(sealed)                # 不抛＝对得上

    def test_check_red_and_voids_on_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            work = tmp / "work"
            work.mkdir()
            ledger = Ledger(tmp / "ledger.ndjson")
            arts = Artifacts(tmp / "artifacts")
            gw = Gateway(ledger, arts, {}, work)
            envelope = _wo()
            sealed = dict(envelope)
            sealed["snapshot_ref"] = "artifact:" + arts.put(dict(envelope)) + ".json"
            sealed["sealed_hash"] = "0" * 16          # 篡改：封口哈希对不上
            with self.assertRaises(Reject) as ctx:
                gw.check_workorder(sealed, opened_hash=envelope["sealed_hash"])
            self.assertEqual(ctx.exception.rule, "AGT-18")
            self.assertIn(_kinds()["voided"],
                          [ev["type"] for ev in ledger.events])

    def test_check_red_when_file_gone(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            work = tmp / "work"
            work.mkdir()
            ledger = Ledger(tmp / "ledger.ndjson")
            arts = Artifacts(tmp / "artifacts")
            gw = Gateway(ledger, arts, {}, work)
            envelope = _wo()
            with self.assertRaises(Reject):
                gw.check_workorder(dict(envelope), wo_ref=str(tmp / "absent.json"),
                                   opened_hash=envelope["sealed_hash"])


class BatchMidAdvanceRecheck(unittest.TestCase):
    """批内复核（AGT-18）：封口对表不许只在批次开头——同一 advance 内、第一步
    之后篡改工单，必须在下一步开工前被阻断（第二步实际工具执行不许发生）；
    无工单旧臂行为不变。

    夹具＝两个只读工具步（read_file 探针）的最小计划：步骤是否真跑过以账本
    step.finished／tool.invoked 为准；篡改面＝工单件真被重写（只动这一个外部
    事实，不动对表链——advance→批次对表件→网关三道对表全是真链路）。
    """

    AGENTS = """\
[agent.builder]
charter = "批内复核夹具：只读探针工。"
provider = "wo-probe-stub"
model = "demo"
tools = ["read_file"]
budget = { calls = 5, tokens = 5000, context_tokens = 4000 }
max_turns = 2

[agent.writer]
charter = "占位写手（create 记端口三元组用）。"
provider = "wo-probe-stub"
model = "demo"
tools = ["read_file"]
budget = { calls = 2, tokens = 1000, context_tokens = 1000 }
max_turns = 1
"""

    PLAN = """\
[plan.wo_recheck]
description = "批内复核夹具：两个只读工具步"

[[plan.wo_recheck.step]]
id = "probe1"
agent = "builder"
tool = "read_file"
args = { path = "out.txt" }
needs = []

[[plan.wo_recheck.step]]
id = "probe2"
agent = "builder"
tool = "read_file"
args = { path = "out.txt" }
needs = ["probe1"]
"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        self.intents = self.tmp / "intent-events.ndjson"
        _Env(self, SIH_INTENT_EVENTS=str(self.intents))
        for key in ("SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR", "SIH_MODEL"):
            os.environ.pop(key, None)
        self.agents = self.tmp / "agents.toml"
        self.agents.write_text(self.AGENTS, encoding="utf-8")
        self.plan = self.tmp / "plan.toml"
        self.plan.write_text(self.PLAN, encoding="utf-8")
        self._orig_run_tool = Engine._run_tool_step
        self.tool_steps_run: list[str] = []

    def tearDown(self):
        Engine._run_tool_step = self._orig_run_tool
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _eng(self) -> Engine:
        return Engine(self.tmp / "run", agents_path=self.agents,
                      plans_path=self.plan, demo_src=self.repo)

    def _tamper_after_first_tool_step(self, wo_file: Path) -> None:
        """第一步工具步真跑完后，在同一批内重写工单件（考题变了没重封）。

        篡改面＝json.loads 后**显式改一个非判据字段**（kappa_at_seal：封口时的
        置信度，不碰 accept_cmds 判据本身）再 json.dumps——只改工单内容、改动
        不依赖任何字符串在文中的位置；封口哈希盖全包线，改一字即对不上。
        """
        original = Engine._run_tool_step

        def wrapped(engine, s, st, step):
            original(engine, s, st, step)
            self.tool_steps_run.append(step["id"])
            if len(self.tool_steps_run) == 1:
                tampered = json.loads(wo_file.read_text(encoding="utf-8"))
                tampered["kappa_at_seal"] = \
                    float(tampered["kappa_at_seal"]) + 0.1
                wo_file.write_text(
                    json.dumps(tampered, ensure_ascii=False, sort_keys=True)
                    + "\n", encoding="utf-8")
        Engine._run_tool_step = wrapped

    def test_tamper_after_first_step_blocks_before_next_step(self):
        _seed_intents(self.intents, [
            (INTENT_TRANSITIONED, {"h": "h1", "kappa": "1", "state": "C"}),
        ])
        envelope = _wo(cmds=[{"cmd": "true", "provenance": "user"}])
        wo_file = self.tmp / "wo.json"
        wo_file.write_text(
            json.dumps(envelope, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8")
        eng = self._eng()
        self._tamper_after_first_tool_step(wo_file)
        # create() 末尾就跑第一批（advance）：批内第一步之后篡改工单——阻断必须
        # 发生在同一 advance 的第二步开工之前。
        sid = eng.create("修复 add 函数", plan_id="wo_recheck",
                         source=self.repo, workorder=wo_file)
        s = eng.session(sid)
        types = [ev["type"] for ev in s.ledger.events]
        st = eng.state(sid)
        # ① 工单作废＋任务失败，死因是 AGT-18（不是跑到收工才被 AGT-19 拦下）。
        self.assertIn(_kinds()["voided"], types, "批内篡改必须落 workorder.voided")
        self.assertEqual(st["done"], "failed", "批内篡改不许静默继续")
        failed = [e["payload"] for e in s.ledger.events
                  if e["type"] == "task.failed"]
        self.assertTrue(failed, "批内篡改必须落 task.failed")
        self.assertEqual(failed[-1]["rule"], "AGT-18")
        # ② 第二步一步都没真跑：账上只有第一步的收尾与真实工具执行。
        finished = [e["payload"]["step"] for e in s.ledger.events
                    if e["type"] == "step.finished"]
        self.assertEqual(finished, ["probe1"], finished)
        invoked_steps = [e["payload"].get("step") for e in s.ledger.events
                         if e["type"] == "tool.invoked"]
        self.assertTrue(invoked_steps, "第一步的工具应该真执行过")
        self.assertNotIn("probe2", invoked_steps, "第二步的工具不许真执行")
        # ③ 阻断点在批内：voided 落在第一步收尾之后（不是批首对表拦的）。
        self.assertGreater(types.index(_kinds()["voided"]),
                           types.index("step.finished"),
                           "voided 必须落在第一步之后（批内），不是批首")
        # ④ 终局审计照既有路径收口（fold 见 done=failed 即停，不死循环）。
        self.assertEqual([e["type"] for e in s.ledger.events].count("exec.audited"),
                         1, "终局 exec.audited 恰一条")

    def test_no_workorder_session_unaffected(self):
        """无工单旧臂零变化：同夹具两步照跑完（completed），账上无工单事件。"""
        eng = self._eng()
        sid = eng.create("修复 add 函数", plan_id="wo_recheck", source=self.repo)
        s = eng.session(sid)
        st = eng.state(sid)
        self.assertEqual(st["done"], "completed",
                         [e["type"] for e in s.ledger.events])
        finished = [e["payload"]["step"] for e in s.ledger.events
                    if e["type"] == "step.finished"]
        self.assertEqual(finished, ["probe1", "probe2"], finished)
        types = [ev["type"] for ev in s.ledger.events]
        self.assertNotIn(_kinds()["voided"], types)
        self.assertFalse([e for e in s.ledger.events if e["type"] == "task.failed"])
        self.assertEqual(st["workorder_sealed"], "")


class PolicySourced(unittest.TestCase):
    """判据住法源：闭集全部从政策件读（抄一个字面量进断言即违例——本组只读不断言）。"""

    def test_policy_loads_and_covers_protocol_values(self):
        policy = womod.load_policy()
        self.assertEqual(len(policy["envelope_fields"]), 5)
        self.assertIn("pass", policy["verdict_values"])
        self.assertIn("fail", policy["verdict_values"])
        self.assertIn("unknown", policy["verdict_values"])
        kinds = _kinds()
        self.assertEqual(len(kinds), 3)

    def test_envelope_hash_formula(self):
        """sealed_hash＝除哈希自身外 canonical JSON 全文哈希（sha16 口径）。"""
        envelope = _wo()
        body = {k: v for k, v in envelope.items() if k != "sealed_hash"}
        self.assertEqual(envelope["sealed_hash"], sha16(canonical_json(body)))


if __name__ == "__main__":
    unittest.main()

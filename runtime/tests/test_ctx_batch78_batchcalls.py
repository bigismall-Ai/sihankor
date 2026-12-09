"""批 78：一轮多工具调用（方案 B）——引擎按顺序逐个执行，不碰脚本执行。

覆盖：
  解析层：多条 tool_calls 全收（id／name／arguments 保留）；单条 JSON 不完整时
          先按批 62 重问一次，仍坏则只跳过该条；单调用响应形状不变。
  引擎层：3 条全执行且顺序正确；7 条只跑前 5 并留 notice；第 2 条被拒其余照跑；
          第 2 条 packet 挂起→tools.deferred→审批后下一轮恢复；参数坏条跳过；
          calls 预算按条扣；单调用旧路径一字不变。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import providers  # noqa: E402
from sihruntime.engine import Engine, fold  # noqa: E402
from sihruntime.providers import PROVIDERS  # noqa: E402
from _approval_keys import install_keyring, sign_for  # noqa: E402  P0-1 审批认证夹具
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


def _reply(*calls):
    """OpenAI 形回复：calls＝(name, arguments 字符串, id?) 三元组。"""
    rows = []
    for idx, row in enumerate(calls):
        name, arguments = row[0], row[1]
        call_id = row[2] if len(row) > 2 else f"call_{idx}"
        rows.append({
            "id": call_id,
            "type": "function",
            "function": {"name": name, "arguments": arguments},
        })
    return {"choices": [{"message": {"content": "", "tool_calls": rows}}],
            "usage": {"total_tokens": 9}}


# ---------------------------------------------------------------------------
# 一、适配器：多 tool_calls 解析
# ---------------------------------------------------------------------------
class ProviderMultiCalls(unittest.TestCase):
    def _provider(self, replies):
        seen = []
        queue = list(replies)

        def fake(url, headers, payload, timeout=120):
            seen.append(payload)
            return queue.pop(0)

        return providers.OpenAICompatible("http://x/v1", "k", "m",
                                          transport=fake), seen

    def test_three_calls_all_kept_with_ids_names_arguments(self):
        reply = _reply(
            ("read_file", '{"path": "a.txt"}', "call_a"),
            ("read_file", '{"path": "b.txt"}', "call_b"),
            ("search", '{"pattern": "x"}', "call_c"),
        )
        provider, _ = self._provider([reply])
        resp = provider.complete({"agent": "builder", "charter": "c",
                                  "task": "t", "history": [],
                                  "tools": ["read_file", "search"]})
        self.assertEqual(resp["action"], "tool")
        self.assertEqual(len(resp["calls"]), 3)
        self.assertEqual([r["id"] for r in resp["calls"]],
                         ["call_a", "call_b", "call_c"])
        self.assertEqual([r["name"] for r in resp["calls"]],
                         ["read_file", "read_file", "search"])
        self.assertEqual(resp["calls"][1]["arguments"], '{"path": "b.txt"}')
        self.assertEqual(resp["calls"][1]["args"], {"path": "b.txt"})
        self.assertFalse(any(r["skipped"] for r in resp["calls"]))

    def test_single_call_shape_is_unchanged(self):
        provider, _ = self._provider([
            _reply(("read_file", '{"path": "a.txt"}', "call_a"))])
        resp = provider.complete({"agent": "builder", "charter": "c",
                                  "task": "t", "history": [],
                                  "tools": ["read_file"]})
        self.assertEqual(resp["action"], "tool")
        self.assertEqual(resp["tool"], "read_file")
        self.assertEqual(resp["args"], {"path": "a.txt"})
        self.assertNotIn("calls", resp)

    def test_one_bad_argument_retried_then_only_that_call_skipped(self):
        bad = _reply(
            ("read_file", '{"path": "a.txt"}', "call_a"),
            ("read_file", '{"path": "b.txt"', "call_b"),   # 截断
            ("read_file", '{"path": "c.txt"}', "call_c"),
        )
        provider, seen = self._provider([bad, bad])
        resp = provider.complete({"agent": "builder", "charter": "c",
                                  "task": "t", "history": [],
                                  "tools": ["read_file"]})
        self.assertTrue(resp.get("tool_args_retried"))
        self.assertEqual(len(seen), 2)             # 首发＋批 62 的一次重问
        self.assertIn("工具参数被截断", seen[1]["messages"][-1]["content"])
        self.assertFalse(resp["calls"][0]["skipped"])
        self.assertTrue(resp["calls"][1]["skipped"])
        self.assertIn("不是完整 JSON", resp["calls"][1]["error"])
        self.assertFalse(resp["calls"][2]["skipped"])

    def test_all_bad_after_retry_are_marked_not_fatal(self):
        bad = _reply(
            ("read_file", '{"path": "a.txt"', "call_a"),
            ("read_file", '{"path": "b.txt"', "call_b"),
        )
        provider, seen = self._provider([bad, bad])
        resp = provider.complete({"agent": "builder", "charter": "c",
                                  "task": "t", "history": [],
                                  "tools": ["read_file"]})
        self.assertEqual(len(seen), 2)
        self.assertTrue(all(r["skipped"] for r in resp["calls"]))
        self.assertEqual(len(resp["calls"]), 2)


# ---------------------------------------------------------------------------
# 二、引擎：多调用按顺序执行／上限／拒绝／挂起
# ---------------------------------------------------------------------------
class _ScriptedProvider:
    """按脚本逐轮回答；脚本空即 final 收工。"""
    name = "b78-scripted"
    script: list[dict] = []
    requests: list[dict] = []

    @classmethod
    def reset(cls, script):
        cls.script = list(script)
        cls.requests = []

    def complete(self, request: dict) -> dict:
        type(self).requests.append(dict(request))
        if type(self).script:
            return type(self).script.pop(0)
        return {"action": "final", "text": "收工", "unc": 0.0}


PROVIDERS.setdefault("b78-scripted", _ScriptedProvider)


def _call(name: str, args: dict, call_id: str = "", skipped: bool = False,
          error: str = "") -> dict:
    row = {
        "id": call_id or f"call_{name}_{abs(hash((name, json.dumps(args, sort_keys=True)))) % 10000}",
        "name": name,
        "arguments": json.dumps(args, ensure_ascii=False, sort_keys=True),
        "args": args,
        "skipped": skipped,
    }
    if error:
        row["error"] = error
    return row


def _batch(calls: list[dict]) -> dict:
    first = next((c for c in calls if not c.get("skipped")), calls[0])
    return {
        "action": "tool", "tool": first["name"], "args": first["args"],
        "say": "", "calls": calls, "usage": {"tokens": 12}, "unc": 0.2,
    }


def _final() -> dict:
    return {"action": "final", "text": "收工", "unc": 0.0}


AGENTS = """\
[agent.batcher]
charter = "批 78 夹具：一轮多调用。"
provider = "b78-scripted"
model = "demo"
tools = ["read_file", "shell"]
budget = { calls = %d, tokens = 50000, context_tokens = 4000 }
max_turns = %d

[agent.writer]
charter = "占位写手（create() 读它的端口三元组）。"
provider = "b78-scripted"
model = "demo"
tools = ["read_file"]
budget = { calls = 2, tokens = 1000, context_tokens = 1000 }
max_turns = 1
"""

PLAN = """\
[plan.batch_loop]
description = "批 78 夹具：一轮多调用"
profile = "long_horizon_bugfix"

[[plan.batch_loop.step]]
id = "build"
agent = "batcher"
needs = []
"""


class _EngineCase(unittest.TestCase):
    N_FILES = 8

    def setUp(self):
        install_keyring(self)          # P0-1：临时密钥环（人签要带认证）
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        for i in range(self.N_FILES):
            (self.repo / f"{chr(ord('a') + i)}.txt").write_text(
                f"file {chr(ord('a') + i)}\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _engine(self, script, calls_budget=30, max_turns=4):
        _ScriptedProvider.reset(script)
        (self.tmp / "agents.toml").write_text(
            AGENTS % (calls_budget, max_turns), encoding="utf-8")
        (self.tmp / "plan.toml").write_text(PLAN, encoding="utf-8")
        return Engine(self.tmp / "run", agents_path=self.tmp / "agents.toml",
                      plans_path=self.tmp / "plan.toml", demo_src=self.repo)

    @staticmethod
    def _events(session, kind):
        return [ev["payload"] for ev in session.ledger.events
                if ev["type"] == kind]

    @staticmethod
    def _tool_names(session):
        return [p["tool"] for p in
                _EngineCase._events(session, "tool.invoked")]


class ThreeCalls(_EngineCase):
    def test_three_calls_execute_in_order_and_ledger(self):
        calls = [_call("read_file", {"path": "a.txt"}, "call_a"),
                 _call("read_file", {"path": "b.txt"}, "call_b"),
                 _call("read_file", {"path": "c.txt"}, "call_c")]
        eng = self._engine([_batch(calls), _final()])
        sid = eng.create("三条一起读", plan_id="batch_loop",
                         source=self.repo, ctx=False)
        st = eng.state(sid)
        self.assertEqual(st["done"], "completed")
        s = eng.session(sid)
        self.assertEqual(self._tool_names(s), ["read_file"] * 3)
        invoked = self._events(s, "tool.invoked")
        self.assertEqual([p["turn"] for p in invoked], [0, 0, 0])
        # 结果按调用顺序进 history（fold 从账本重建）。
        self.assertEqual([h["args"]["path"] for h in st["history"]["batcher"]],
                         ["a.txt", "b.txt", "c.txt"])
        batched = self._events(s, "tools.batched")
        self.assertEqual(len(batched), 1)
        self.assertEqual(batched[0]["requested"], 3)
        self.assertEqual(batched[0]["executed"], 3)
        self.assertEqual(batched[0]["rejected"], 0)
        self.assertEqual(batched[0]["skipped"], 0)


class SevenCalls(_EngineCase):
    def test_only_first_five_run_and_notice_names_dropped(self):
        calls = [_call("read_file", {"path": f"{chr(ord('a') + i)}.txt"})
                 for i in range(7)]
        eng = self._engine([_batch(calls), _final()])
        sid = eng.create("七条一起读", plan_id="batch_loop",
                         source=self.repo, ctx=False)
        s = eng.session(sid)
        self.assertEqual([h["args"]["path"] for h in
                          eng.state(sid)["history"]["batcher"]],
                         ["a.txt", "b.txt", "c.txt", "d.txt", "e.txt"])
        batched = self._events(s, "tools.batched")[0]
        self.assertEqual(batched["requested"], 7)
        self.assertEqual(batched["executed"], 5)
        self.assertEqual(batched["skipped"], 2)
        self.assertEqual(batched["dropped"], ["read_file", "read_file"])
        self.assertIn("只执行了前 5 个", batched["notice"])
        # 下一轮请求真的带着这条提示。
        self.assertTrue(any("只执行了前 5 个" in n
                            for n in _ScriptedProvider.requests[1]["notices"]))


class RejectedOne(_EngineCase):
    def test_second_call_rejected_others_continue(self):
        calls = [_call("read_file", {"path": "a.txt"}),
                 _call("git_commit", {"message": "x"}),   # 工牌上没有
                 _call("read_file", {"path": "c.txt"})]
        eng = self._engine([_batch(calls), _final()])
        sid = eng.create("第二条被拒", plan_id="batch_loop",
                         source=self.repo, ctx=False)
        s = eng.session(sid)
        self.assertEqual(self._tool_names(s), ["read_file", "read_file"])
        second_turn = _ScriptedProvider.requests[1]["history"]
        self.assertEqual(len(second_turn), 3)
        self.assertTrue(second_turn[1]["result"]["rejected"])
        self.assertEqual(second_turn[1]["result"]["rule"], "AGT-02")
        self.assertEqual(second_turn[2]["tool"], "read_file")
        batched = self._events(s, "tools.batched")[0]
        self.assertEqual((batched["requested"], batched["executed"],
                          batched["rejected"], batched["skipped"]),
                         (3, 2, 1, 0))


class PacketDefersRest(_EngineCase):
    def test_packet_pauses_and_next_round_resumes(self):
        rest = [_call("shell", {"cmd": "sudo -n true"}),
                _call("read_file", {"path": "c.txt"})]
        first = [_call("read_file", {"path": "a.txt"})] + rest
        eng = self._engine([_batch(first), _batch(rest), _final()])
        sid = eng.create("第二条要人签", plan_id="batch_loop",
                         source=self.repo, ctx=False)
        st = eng.state(sid)
        self.assertIsNotNone(st["pending"])
        self.assertEqual(self._tool_names(eng.session(sid)), ["read_file"])
        deferred = self._events(eng.session(sid), "tools.deferred")
        self.assertEqual(len(deferred), 1)
        self.assertEqual(deferred[0]["reason"], "approval")
        self.assertEqual([r["name"] for r in deferred[0]["deferred"]],
                         ["shell", "read_file"])
        self.assertEqual(deferred[0]["approval_id"],
                         st["pending"]["approval_id"])
        # 第二轮还没跑：第三、四条都没执行。
        self.assertEqual(len(_ScriptedProvider.requests), 1)

        st = eng.approve(sid, st["pending"]["approval_id"], by="moc",
                         reason="批 78 夹具",
                         auth=sign_for(eng.session(sid).ledger,
                                       st["pending"]["approval_id"], "moc"))
        self.assertEqual(st["done"], "completed")
        self.assertEqual(self._tool_names(eng.session(sid)),
                         ["read_file", "shell", "read_file"])
        # 恢复后的第一轮请求带「审批挂起、剩余未执行」提示。
        resume = _ScriptedProvider.requests[1]
        self.assertTrue(any("审批挂起" in n for n in resume["notices"]))
        self.assertTrue(any("重新发出" in n for n in resume["notices"]))


class BudgetPerCall(_EngineCase):
    def test_three_calls_deduct_three_from_calls_budget(self):
        calls = [_call("read_file", {"path": f"{x}.txt"}) for x in "abc"]
        eng = self._engine([_batch(calls), _final()], calls_budget=3)
        sid = eng.create("预算按条", plan_id="batch_loop",
                         source=self.repo, ctx=False)
        self.assertEqual(len(self._events(eng.session(sid), "tool.invoked")), 3)
        batched = self._events(eng.session(sid), "tools.batched")[0]
        self.assertEqual((batched["executed"], batched["rejected"]), (3, 0))

    def test_budget_exhaustion_rejects_only_extra_call(self):
        calls = [_call("read_file", {"path": f"{x}.txt"}) for x in "abc"]
        eng = self._engine([_batch(calls), _final()], calls_budget=2)
        sid = eng.create("预算只够两个", plan_id="batch_loop",
                         source=self.repo, ctx=False)
        s = eng.session(sid)
        self.assertEqual(len(self._events(s, "tool.invoked")), 2)
        batched = self._events(s, "tools.batched")[0]
        self.assertEqual((batched["requested"], batched["executed"],
                          batched["rejected"], batched["skipped"]),
                         (3, 2, 1, 0))
        third = _ScriptedProvider.requests[1]["history"][2]
        self.assertEqual(third["result"]["rule"], "AGT-06")


class SingleCallRegression(_EngineCase):
    def test_single_call_uses_old_path_without_batched_event(self):
        eng = self._engine([
            {"action": "tool", "tool": "read_file",
             "args": {"path": "a.txt"}, "unc": 0.2},
            _final(),
        ])
        sid = eng.create("单调用回归", plan_id="batch_loop",
                         source=self.repo, ctx=False)
        s = eng.session(sid)
        self.assertEqual(self._tool_names(s), ["read_file"])
        self.assertEqual(self._events(s, "tools.batched"), [])
        self.assertEqual(len(_ScriptedProvider.requests[1]["history"]), 1)


class ParseSkippedCall(_EngineCase):
    def test_bad_argument_call_skipped_others_unaffected(self):
        calls = [_call("read_file", {"path": "a.txt"}),
                 _call("read_file", {}, skipped=True,
                       error="工具参数不是完整 JSON：Expecting value"),
                 _call("read_file", {"path": "b.txt"})]
        eng = self._engine([_batch(calls), _final()])
        sid = eng.create("坏条跳过", plan_id="batch_loop",
                         source=self.repo, ctx=False)
        s = eng.session(sid)
        self.assertEqual(self._tool_names(s), ["read_file", "read_file"])
        batched = self._events(s, "tools.batched")[0]
        self.assertEqual((batched["executed"], batched["rejected"],
                          batched["skipped"]), (2, 0, 1))
        hist = _ScriptedProvider.requests[1]["history"]
        self.assertTrue(hist[1]["result"]["skipped"])
        self.assertIn("不是完整 JSON", hist[1]["result"]["error"])
        self.assertEqual(hist[2]["args"]["path"], "b.txt")


if __name__ == "__main__":
    unittest.main()

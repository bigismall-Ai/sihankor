"""B6（2026-11-10）：意图拆解的外部用量接进 B3 记账面（回执记账）。

B5 真设备验收的三处缺口：`gateway.external_call()` 全仓零调用者，于是
`external.*`／`intent.*` 一条没有、外部 token 记 0、`intent_report.connected` 恒
false。本件钉住修复后的语义：

  一 成功落树：`external.requested` → `external.called`（token 进 `spend_total`）
     → `intent.compiled`；`tool.returned.summary` 也不再是 `{}`；
  二 同题缓存：`intent.reused`，**不**再记外部调用、不重复计费；
  三 超单次上限：先拒后账（`intent.budget.exceeded{fatal:true}`、无 `called`、
     无 `intent.compiled`、会话 `task.failed{AGT-06}`）；
  四 设备失败：`intent.degraded` 带 reason，会话照旧 `task.failed`；
  五 读数三种写法（cloud_*／通用 tokens_*／只有总数）都能算出 token。

上游一律用假命令扮演（只走 `intentpipe.adapter` 的子进程协议，不调云端）。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import engine as engine_mod  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.engine import Engine, Session, _intent_usage, spend_total  # noqa: E402
from sihruntime.providers import ScriptedWriter  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

TREE = {
    "nodes": [
        {"id": "root", "title": "修登录超时的回退路径", "leaf": False},
        {"id": "a", "title": "定位超时分支", "leaf": True},
    ],
    "edges": [{"from": "root", "to": "a"}],
}

AGENTS = """\
[agent.preflight]
charter = "零模型工具步演员：只递设备，不调模型。"
provider = "scripted-writer"
model = "demo"
tools = ["intent_decompose"]
budget = { calls = 2, tokens = 1000000, context_tokens = 2000 }
max_turns = 1

[agent.writer]
charter = "写手（本夹具不跑这一面）。"
provider = "scripted-writer"
model = "demo"
tools = ["read_file"]
budget = { calls = 2, tokens = 50000, context_tokens = 32000 }
max_turns = 2

[agent.applier]
charter = "落盘员（本夹具不跑这一面）。"
provider = "scripted-writer"
model = "demo"
tools = ["apply_patch"]
budget = { calls = 2, tokens = 2000, context_tokens = 2000 }
max_turns = 1

[agent.verifier]
charter = "验收员（本夹具不跑这一面）。"
provider = "scripted-verifier"
model = "demo"
tools = ["run_tests"]
budget = { calls = 2, tokens = 5000, context_tokens = 4000 }
max_turns = 1
"""

PLAN = """\
[plan.p]
description = "B6 夹具：只跑意图拆解一步"
profile = "long_horizon_bugfix"

[[plan.p.step]]
id = "intent_decompose"
agent = "preflight"
tool = "intent_decompose"
needs = []
"""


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
    (repo / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本（含一个回归）")
    return repo


def _upstream(tmp: Path, readings: dict, *, exit_code: int = 0) -> str:
    script = tmp / "fake_intent_upstream.py"
    script.write_text(
        "import json, sys\n"
        f"TREE = json.loads({json.dumps(json.dumps(TREE, ensure_ascii=False))})\n"
        f"READINGS = json.loads({json.dumps(json.dumps(readings, ensure_ascii=False))})\n"
        "def main():\n"
        "    sys.stdin.read()\n"
        f"    if {exit_code}:\n"
        "        sys.stderr.write('上游爆炸\\n')\n"
        f"        return {exit_code}\n"
        "    out = {'ok': True, 'mode': 'decompose', 'tree': TREE,\n"
        "           'readings': READINGS, 'rejected': [], 'errors': [],\n"
        "           'pipeline_sha': 'pipe-b6'}\n"
        "    print(json.dumps(out, ensure_ascii=False))\n"
        "    return 0\n"
        "sys.exit(main())\n",
        encoding="utf-8")
    return f"{sys.executable} {script}"


class _FakeProvider:
    def __init__(self, inner):
        self.inner = inner

    def complete(self, request: dict) -> dict:
        return self.inner.complete(request)


def _fake_make(name, **options):
    if name in ("scripted-writer", "scripted-verifier", "scripted-self"):
        return _FakeProvider({"scripted-writer": ScriptedWriter,
                              "scripted-verifier": ScriptedWriter,
                              "scripted-self": ScriptedWriter}[name]())
    raise AssertionError(f"夹具不认的端口：{name}")


def _write_policy(tmp: Path, agents_text: str | None = None) -> tuple[Path, Path]:
    agents = tmp / "agents.toml"
    agents.write_text(agents_text if agents_text is not None else AGENTS, encoding="utf-8")
    plan = tmp / "plan.toml"
    plan.write_text(PLAN, encoding="utf-8")
    return agents, plan


def _run(tmp: Path, readings: dict, *, exit_code: int = 0,
         agents: str | None = None) -> tuple[Engine, str]:
    repo = _repo(tmp)
    agents, plan = _write_policy(tmp, agents)
    cmd = _upstream(tmp, readings, exit_code=exit_code)
    eng = Engine(tmp / "run", agents_path=agents, plans_path=plan, demo_src=repo)
    with mock.patch.dict(os.environ, {"SIH_INTENTPIPE_CMD": cmd}, clear=False), \
            mock.patch.object(engine_mod, "make_provider", _fake_make):
        sid = eng.create("修登录超时的回退路径", plan_id="p", arm="C", ctx=True)
        eng.advance(sid, max_steps=4)
    return eng, sid


def _payloads(sess: Session, kind: str) -> list[dict]:
    return [e["payload"] for e in sess.ledger.events if e["type"] == kind]


def _types(sess: Session) -> list[str]:
    return [e["type"] for e in sess.ledger.events]


class SuccessBooking(unittest.TestCase):
    """一：成功落树 → requested／called／compiled，token 进同一本花费账。"""

    def setUp(self):
        for key in ("SIH_FIXTURE", "SIH_PLAN", "SIH_TASK", "SIH_INTENTPIPE_LIVE"):
            os.environ.pop(key, None)

    def test_external_and_intent_events_land(self):
        readings = {"cloud_calls": 17, "cloud_tokens_in": 9429,
                    "cloud_tokens_out": 65628, "cloud_tokens": 75057,
                    "case_id": "K-340", "case_seq": 2, "cache_hit": False,
                    "nodes": 2, "depth": 1, "edges": 1,
                    "tree_sha16": "abc123", "driver_sec": 636.7}
        with tempfile.TemporaryDirectory() as td:
            eng, sid = _run(Path(td), readings)
            sess = eng.session(sid)
            types = _types(sess)
            self.assertIn("external.requested", types)
            self.assertIn("external.called", types)
            self.assertIn("intent.compiled", types)
            called = _payloads(sess, "external.called")[0]
            self.assertEqual(called["tokens"], 75_057)
            self.assertEqual(called["tokens_in"], 9_429)
            self.assertEqual(called["tokens_out"], 65_628)
            self.assertEqual(called["meta"]["calls"], 17)
            compiled = _payloads(sess, "intent.compiled")[0]
            self.assertEqual(compiled["tokens"], 75_057)
            self.assertEqual(compiled["nodes"], 2)
            self.assertEqual(compiled["case_id"], "K-340")
            self.assertEqual(compiled["pipeline_sha"], "pipe-b6")
            # 外部 token 与模型 token 同一本账（本单没有模型调用，故恰好相等）。
            self.assertEqual(spend_total(sess), 75_057)
            # 回执摘要也不再是 `{}`（B5 实测旧账只有空表）。
            ret = _payloads(sess, "tool.returned")[0]
            self.assertEqual(ret["summary"]["cloud_tokens"], 75_057)
            self.assertEqual(ret["summary"]["nodes"], 2)

    def test_cache_hit_books_reused_without_external_call(self):
        readings = {"cloud_calls": 0, "cloud_tokens": 0, "cache_hit": True,
                    "case_id": "K-340", "nodes": 2}
        with tempfile.TemporaryDirectory() as td:
            eng, sid = _run(Path(td), readings)
            sess = eng.session(sid)
            types = _types(sess)
            self.assertIn("intent.reused", types)
            self.assertNotIn("external.called", types)
            self.assertNotIn("external.requested", types)
            self.assertNotIn("intent.compiled", types)
            self.assertEqual(spend_total(sess), 0)

    def test_generic_tokens_readings_are_understood(self):
        # 契约没固定用量字段：只给 tokens_in／tokens_out 也要算出来。
        readings = {"tokens_in": 1200, "tokens_out": 300, "calls": 4}
        with tempfile.TemporaryDirectory() as td:
            _eng, sid = _run(Path(td), readings)
            sess = _eng.session(sid)
            called = _payloads(sess, "external.called")[0]
            self.assertEqual(called["tokens"], 1_500)
            self.assertEqual(called["meta"]["calls"], 4)


class BudgetReject(unittest.TestCase):
    """三：外部调用档的执法面（2026-11-25 裁定：**缺省 0＝不设**）。

    工牌上**写死了正数**上限 → 超单次上限先拒后账（与 B3 同一条口径）；
    缺省（0）→ 不拒（引擎不替用户定钱数）。
    """

    def test_zero_external_tier_does_not_reject(self):
        """缺省 0＝该档不设：20 万 token 的外部调用照常记账，不判死。"""
        readings = {"cloud_calls": 1, "cloud_tokens_in": 200_000,
                    "cloud_tokens_out": 0, "cloud_tokens": 200_000}
        with tempfile.TemporaryDirectory() as td:
            eng, sid = _run(Path(td), readings)
            sess = eng.session(sid)
            types = _types(sess)
            self.assertIn("external.requested", types)
            self.assertIn("external.called", types)        # 照常记账
            self.assertNotIn("intent.budget.exceeded", types)

    def test_over_single_cap_rejects_before_booking(self):
        """用户显式写死单次上限 → 超限先拒后账（拒的调用不落 external.called）。"""
        readings = {"cloud_calls": 1, "cloud_tokens_in": 200_000,
                    "cloud_tokens_out": 0, "cloud_tokens": 200_000}
        with tempfile.TemporaryDirectory() as td:
            eng, sid = _run(Path(td), readings,
                            agents=AGENTS.replace(
                                "budget = { calls = 2, tokens = 1000000, context_tokens = 2000 }",
                                "budget = { calls = 2, tokens = 1000000, context_tokens = 2000, "
                                "external_call_tokens = 100000 }"))
            sess = eng.session(sid)
            types = _types(sess)
            self.assertIn("external.requested", types)
            self.assertIn("intent.budget.exceeded", types)
            self.assertNotIn("external.called", types)
            self.assertNotIn("intent.compiled", types)
            exceeded = _payloads(sess, "intent.budget.exceeded")[-1]
            self.assertEqual(exceeded["kind"], "single_call")
            self.assertTrue(exceeded["fatal"])
            rules = [p.get("rule") for p in _payloads(sess, "task.failed")]
            self.assertIn("AGT-06", rules)
            # 拒的调用一分钱不进账（模型调用为 0）。
            self.assertEqual(spend_total(sess), 0)


class DeviceFailure(unittest.TestCase):
    """四：设备失败 → `intent.degraded`（报表看得见「做了但没成」）。"""

    def test_device_failure_emits_intent_degraded(self):
        with tempfile.TemporaryDirectory() as td:
            eng, sid = _run(Path(td), {}, exit_code=3)
            sess = eng.session(sid)
            degraded = _payloads(sess, "intent.degraded")
            self.assertEqual(len(degraded), 1)
            self.assertIn("意图管线拆解失败", degraded[0]["reason"])
            self.assertNotIn("external.called", _types(sess))
            rules = [p.get("rule") for p in _payloads(sess, "task.failed")]
            self.assertTrue(rules)


class UsageParser(unittest.TestCase):
    """五：读数解析的三种写法与边界。"""

    def test_cloud_fields(self):
        self.assertEqual(_intent_usage({"cloud_calls": 2, "cloud_tokens_in": 10,
                                        "cloud_tokens_out": 5, "cloud_tokens": 15}),
                         (10, 5, 2))

    def test_total_only_goes_to_out(self):
        self.assertEqual(_intent_usage({"cloud_tokens": 900}), (0, 900, 0))

    def test_total_larger_than_split_is_preserved(self):
        self.assertEqual(_intent_usage({"tokens_in": 100, "tokens_out": 50,
                                        "tokens": 400}), (100, 300, 0))

    def test_bad_values_do_not_raise(self):
        self.assertEqual(_intent_usage({"cloud_tokens_in": "x", "cloud_calls": None,
                                        "tokens_out": 7}), (0, 7, 0))


class WorkcardBudget(unittest.TestCase):
    """接线必须的数据面：零模型步的工牌也得付得起一次外部调用。

    B6 实测教训：`preflight` 原 `tokens=100`（只按「零模型」定），接上外部记账后
    第一次真拆解（7 万 token 量级）就被 AGT-06/workcard 判死——树拿到了、钱也花了，
    会话却失败。这里钉住两件定义件同值且不低于单次外部上限。
    """

    def test_preflight_budget_covers_one_external_call(self):
        """preflight 工牌付得起一次外部调用。

        批㉚（2026-11-25 用户裁定「撤 token 钱包」）后 preflight 的 tokens 档
        归 0＝**该档不设**（无上限＝当然付得起一次外部调用）；正档则仍须
        ≥ 单次外部上限。两件定义件（capabilities／agents 别名）同值照旧。
        """
        from sihruntime.gateway import DEFAULT_EXTERNAL_CALL_TOKENS
        from sihruntime.policy import load_agents, load_capability_set
        caps, _notice = load_capability_set(RUNTIME / "agents")
        legacy = load_agents(RUNTIME / "agents" / "agents.toml")
        for name, table in (("capabilities", caps), ("agents(alias)", legacy)):
            tokens = int(table["preflight"]["budget"]["tokens"])
            self.assertTrue(tokens == 0 or tokens >= DEFAULT_EXTERNAL_CALL_TOKENS,
                            f"{name}: preflight 工牌付不起一次外部调用")
        self.assertEqual(caps["preflight"]["budget"]["tokens"],
                         legacy["preflight"]["budget"]["tokens"])


class SpendSession(unittest.TestCase):
    """口径小件：`spend_total` 认 external.called（B3 已改，这里从账本侧复核）。"""

    def test_spend_total_counts_external_called(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            sdir = tmp / "s" / "artifacts"
            sdir.mkdir(parents=True)
            from sihruntime.ledger import Ledger
            ledger = Ledger(tmp / "s" / "ledger.ndjson")
            ledger.append("external.requested", {"tokens": 999})
            ledger.append("external.called", {"tokens": 123})
            sess = Session(tmp / "s", Artifacts(sdir))
            self.assertEqual(spend_total(sess), 123)


if __name__ == "__main__":
    unittest.main()

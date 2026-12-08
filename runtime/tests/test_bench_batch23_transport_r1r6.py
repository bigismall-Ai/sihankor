"""批㉓考题（甲 R1–R5 ＋ 丙三开关）：传输层修复与开关翻转的机械钉桩。

判据出处：2026-11-24 用户总授权「该修的修该改的改，务必真正发动」＋
AUDIT-G 开关家族审计；规格草案见 out-b22.md §六（R1–R5 逐条对表）。

十四道题（**零真端点**：全部 mock／本地假端口）：

  R1 判别位三态
    ① 正常回包（finish_reason=stop）→ `model.responded` 载荷带三判别位；
    ② 推理烧穿回包（finish_reason=length＋reasoning 有）→ 判别位落账且分得开；
    ③ 服务端拒答／空回（content 空、无 reasoning）→ 判别位落在**死因**载荷里。
  R2 零输出两子类
    ④ 推理烧穿 → 死因类 `truncated`；
    ⑤ 服务端空回 → 死因类 `empty`（父类 `zero_output` 仍在闭集里）。
  R3 熔断签名换请求身份
    ⑥ 同一 `ctx_ref`＋`ctx_version` 连续 2 次零输出 → 熔断（只开 2 局）；
    ⑦ 不同 `ctx_ref` → 不熔断（照旧重放，重试有用不许误杀）。
  R4 两层分家
    ⑧ 429 → **请求级**退避重试（≤3 次，进程内；次数随死因落账）；
    ⑨ 请求级（`request_retries`）与整题级（成绩行「传输重试N:」）**各记各账**。
  R5 席卡模型名 ＋ probe
    ⑩ 模型名不在 `/v1/models` 清单 → **fail-closed 拒跑**；
    ⑪ 席卡 `model` 生效（请求里的模型名＝端口服务着的那个名字）。
  丙 三开关
    ⑫ `ctx_first` 开 → 装配模式 ctx-first（投影集在场）；
    ⑬ `intent_loop_seat` 启用 → 语义门接席（不再是缺席卡）；
    ⑭ `freeze_split` 留关 → 回归面照旧（不拆批）。

跑法：`cd runtime && PYTHONPATH=. python3 -m unittest discover -s tests \
          -p "test_bench_batch23_transport_r1r6.py" -v`
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1]
ROOT = RUNTIME.parent
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sihruntime import providers                       # noqa: E402
# 待开口：sihruntime 的函数级读面（Engine／Session／Ledger／Gateway／Artifacts／
# devices／providers／context／workorder 等）无命令口——CLI 注册表只有「runtime」
# 行（runtime/bin/sih，总台转发面），没有按设备分列的子命令；待设备开口
# 「可传仓根与账路的分设备命令口」。
from sihruntime.artifacts import Artifacts             # noqa: E402
from sihruntime.engine import Engine                   # noqa: E402
from sihruntime.gateway import Gateway                 # noqa: E402
from sihruntime.ledger import Ledger                  # noqa: E402
from bench import runner as runnermod                  # noqa: E402


REQUEST = {"task": "t", "history": [], "charter": "c", "tools": [],
           "agent": "builder", "turn": 0, "step": "s"}


def _prov(transport, model="m"):
    return providers.OpenAICompatible("http://example.invalid/v1", "k", model,
                                      transport=transport)


def _raw(content="好", finish="stop", reasoning=None, usage=None):
    """造一份 OpenAI 兼容回包（形状照真服务端）。"""
    message = {"role": "assistant", "content": content}
    if reasoning is not None:
        message["reasoning_content"] = reasoning
    return {"choices": [{"message": message, "finish_reason": finish}],
            "usage": usage if usage is not None else {"total_tokens": 7,
                                                      "prompt_tokens": 3,
                                                      "completion_tokens": 4}}


# ══════════════════════════════════════════════════════════════════════
# R1 回包判别位落账
# ══════════════════════════════════════════════════════════════════════

class DiscriminatorLedgerTest(unittest.TestCase):
    """R1：三判别位（finish_reason／reasoning_content 有无／usage）进账本。"""

    def _gateway(self, tmp: Path) -> Gateway:
        agents = {"writer": {"id": "writer",
                             "budget": {"calls": 100, "tokens": 10_000_000}}}
        return Gateway(Ledger(tmp / "ledger.ndjson"), Artifacts(tmp / "artifacts"),
                       agents, tmp)

    def _responded(self, raw: dict) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            gw = self._gateway(Path(tmp))
            gw.model_call("writer", 0, _prov(lambda *a, **k: raw), {"agent": "writer"})
            return [e["payload"] for e in gw.ledger.events
                    if e["type"] == "model.responded"][-1]

    def _failed(self, raw: dict) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            gw = self._gateway(Path(tmp))
            with self.assertRaises(Exception):
                gw.model_call("writer", 0, _prov(lambda *a, **k: raw), {"agent": "writer"})
            return [e["payload"] for e in gw.ledger.events
                    if e["type"] == "model.failed"][-1]

    def test_normal_response_lands_three_discriminators(self):
        """① 正常回包：finish_reason＋reasoning 有无＋usage 三样都在账上。"""
        payload = self._responded(_raw(content="好", finish="stop"))
        disc = payload.get("responded")
        self.assertIsInstance(disc, dict, payload)
        self.assertEqual(disc.get("finish_reason"), "stop", disc)
        self.assertFalse(disc.get("reasoning_present"), disc)
        self.assertEqual(disc.get("reasoning_len"), 0, disc)
        # usage 判别位（服务端给的数照抄，不倒推）。
        self.assertEqual(disc.get("prompt_tokens"), 3, disc)
        self.assertEqual(disc.get("completion_tokens"), 4, disc)

    def test_truncated_response_lands_reasoning_discriminator(self):
        """② 推理烧穿回包：finish_reason=length＋reasoning 有 ⇒ 判别位分得开。"""
        payload = self._responded(_raw(content="出了半句", finish="length",
                                       reasoning="想了很多"))
        disc = payload.get("responded")
        self.assertIsInstance(disc, dict, payload)
        self.assertEqual(disc.get("finish_reason"), "length", disc)
        self.assertTrue(disc.get("reasoning_present"), disc)
        self.assertGreater(int(disc.get("reasoning_len") or 0), 0, disc)

    def test_refusal_response_lands_discriminator_on_death_payload(self):
        """③ 服务端拒答／空回：content 空且无 reasoning ⇒ 判别位落**死因**载荷。"""
        payload = self._failed(_raw(content="", finish="stop"))
        disc = payload.get("responded")
        self.assertIsInstance(disc, dict, payload)
        self.assertFalse(disc.get("reasoning_present"), disc)
        self.assertNotEqual(disc.get("finish_reason"), "length", disc)


# ══════════════════════════════════════════════════════════════════════
# R2 零输出拆两子类
# ══════════════════════════════════════════════════════════════════════

class ZeroOutputSubclassTest(unittest.TestCase):
    """R2：`zero_output` 拆 `truncated`／`empty`；闭集同步扩（现读）。"""

    def _kind(self, raw: dict) -> str:
        with self.assertRaises(providers.TransportError) as ctx:
            _prov(lambda *a, **k: raw).complete(dict(REQUEST))
        self.assertIn(ctx.exception.kind, providers.TRANSPORT_ERROR_KINDS)
        return ctx.exception.kind

    def test_truncated_subclass_is_reasoning_burnout(self):
        """④ 推理烧穿（finish_reason=length＋reasoning 有）→ `truncated`。"""
        kind = self._kind(_raw(content="", finish="length", reasoning="烧穿了"))
        self.assertEqual(kind, providers.ZERO_OUTPUT_TRUNCATED, kind)
        self.assertEqual(kind, "truncated", kind)

    def test_empty_subclass_is_real_empty(self):
        """⑤ 服务端空回（两者全空）→ `empty`；父类 `zero_output` 仍在闭集。"""
        kind = self._kind(_raw(content="", finish="stop"))
        self.assertEqual(kind, providers.ZERO_OUTPUT_EMPTY, kind)
        self.assertEqual(kind, "empty", kind)
        self.assertIn("zero_output", providers.TRANSPORT_ERROR_KINDS)
        for name in ("truncated", "empty"):
            self.assertIn(name, providers.TRANSPORT_ERROR_KINDS)


# ══════════════════════════════════════════════════════════════════════
# R3 熔断签名换请求身份 ＋ R4 两层分家
# ══════════════════════════════════════════════════════════════════════

def _session(root: Path, name: str, *, ctx_ref: str = "", ctx_version: str = "",
             error: str = "[empty] 模型零输出：content 空且无 tool_calls",
             request_retries: int | None = None) -> Path:
    """造一份会话账：带 `model.requested`（请求身份）＋ `model.failed`（死因）。"""
    session = root / "sessions" / name
    session.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(session / "ledger.ndjson")
    ledger.append("model.requested", {"actor": "builder", "turn": 1,
                                       "ctx_ref": ctx_ref, "ctx_version": ctx_version,
                                       "input_tokens": 4321})
    failed = {"actor": "builder", "turn": 1, "error": error}
    if request_retries is not None:
        failed["request_retries"] = int(request_retries)
    else:
        failed["request_retries"] = 2
    ledger.append("model.failed", failed)
    ledger.append("task.failed", {"rule": "AGT-05", "reason": "模型调用失败",
                                   "reason_code": "network",
                                   "transport_kind": "empty",
                                   "transport_error": "模型零输出：content 空且无 tool_calls"})
    return session


class _ScriptedDeath:
    """run_real 替身：每局造一份会话账（请求身份可钉），如实回执。"""

    def __init__(self, root: Path, identities: list[tuple[str, str]],
                 error: str = "[empty] 模型零输出：content 空且无 tool_calls"):
        self.root = root
        self.identities = list(identities)
        self.error = error
        self.calls: list[dict] = []

    def __call__(self, bank, qid, **kw):
        self.calls.append(kw)
        idx = len(self.calls) - 1
        ctx_ref, ctx_version = (self.identities[idx] if idx < len(self.identities)
                                else (f"refU{idx}", "v1"))
        session = _session(self.root, f"s{len(self.calls)}",
                           ctx_ref=ctx_ref, ctx_version=ctx_version, error=self.error)
        return {"id": qid, "status": "completed", "verdict": "fail",
                "reason": "模型零输出", "terminal": "failed",
                "session_dir": str(session), "diff": "", "judged": {},
                "rounds": 1, "tokens_in": 4321, "tokens_out": 0}


class _Bank:
    """跑批层只读本册的几个键（跑批循环用得到的那些）。"""

    def __init__(self):
        self.run = {"transport_retry_max": 2, "judge_retry_max": 0,
                    "abort_kinds": ["crash", "guardrail", "copy_pollution",
                                    "transport", "truncated", "empty"]}
        self.questions = {}
        self.selection = {}


class FuseSignatureTest(unittest.TestCase):
    """R3：签名＝请求身份（`ctx_ref`＋`ctx_version`），随死位不漂移。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def _run(self, identities):
        fake = _ScriptedDeath(self.root, identities)
        orig = runnermod.run_real
        runnermod.run_real = fake
        try:
            out = runnermod.run_real_iterative(_Bank(), "probe/mini",
                                                provider="scripted-writer",
                                                judge_retry_max=0)
        finally:
            runnermod.run_real = orig
        return out, fake

    def test_same_request_identity_fuses_after_two_runs(self):
        """⑥ 同一请求身份连续 2 次零输出 → 熔断（只开 2 局，不再重放）。"""
        out, fake = self._run([("refAAA", "v1"), ("refAAA", "v1")])
        self.assertEqual(len(fake.calls), 2, fake.calls)
        self.assertIn("确定性熔断", str(out.get("reason")), out)
        self.assertIn("不再重放", str(out.get("reason")), out)
        # 签名＝请求身份（不再用 tokens_in）。
        self.assertIn("probe/mini#refAAA#v1", str(out.get("reason")), out)

    def test_different_request_identity_does_not_fuse(self):
        """⑦ 不同请求身份 → 不熔断（重试可能有用，不许误杀）。"""
        out, fake = self._run([("refAAA", "v1"), ("refBBB", "v1")])
        self.assertEqual(len(fake.calls), 3, fake.calls)      # 首发 ＋ 2 次重开
        self.assertNotIn("确定性熔断", str(out.get("reason")), out)
        self.assertIn("传输重试2次后仍死", str(out.get("reason")), out)


class RequestLevelRetryTest(unittest.TestCase):
    """R4：请求级退避重试（≤3 次，进程内）＋ 两层各记各账。"""

    def test_429_retries_same_request_at_most_three_times(self):
        """⑧ 429 → 同请求就地退避重发，≤3 次；次数随死因落账。

        走**默认 transport**（请求级退避就在那一层；注入 transport 时那一层不参与）。
        """
        calls = {"n": 0}

        def fake_urlopen(req, timeout=None):
            calls["n"] += 1
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests",
                                         {}, None)

        prov = providers.OpenAICompatible("http://example.invalid/v1", "k", "m")
        with mock.patch.object(providers.urllib.request, "urlopen", fake_urlopen):
            with mock.patch.object(providers, "RETRY_SLEEPS", (0.01, 0.02)):
                with self.assertRaises(providers.TransportError) as ctx:
                    prov.complete(dict(REQUEST))
        self.assertEqual(ctx.exception.kind, "http", ctx.exception)
        # 首发 ＋ 3 次重试＝4 发（重试上限 3：REQUEST_RETRY_MAX）。
        self.assertEqual(calls["n"], 4, calls)
        self.assertEqual(ctx.exception.request_retries, 3, ctx.exception)
        self.assertEqual(providers.REQUEST_RETRY_MAX, 3)

    def test_two_layers_keep_separate_books(self):
        """⑨ 请求级（`request_retries`）与整题级（成绩行「传输重试N:」）各记各的。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake = _ScriptedDeath(root, [("refA", "v1"), ("refB", "v1")],
                                  error="[empty] 模型零输出")
            orig = runnermod.run_real
            runnermod.run_real = fake
            try:
                out = runnermod.run_real_iterative(_Bank(), "probe/mini",
                                                    provider="scripted-writer",
                                                    judge_retry_max=0)
            finally:
                runnermod.run_real = orig
            # 整题层：重开一局的标记在回执 reason 的前缀里（成绩行同口径）。
            self.assertIn("传输重试1:", str(fake.calls[1].get("reason_prefix")), fake.calls)
            self.assertIn("传输重试2次后仍死", str(out.get("reason")), out)
            # 请求层：那一局的死因载荷里另记请求级重试次数（两层不混）。
            session = root / "sessions" / "s1"
            ledger = (session / "ledger.ndjson").read_text(encoding="utf-8")
            self.assertIn('"request_retries": 2', ledger, ledger[-400:])
            detail = runnermod.session_death_detail(str(session))
            self.assertEqual(detail.get("kind"), "empty", detail)
            self.assertEqual(detail.get("request_retries"), 2, detail)


# ══════════════════════════════════════════════════════════════════════
# R5 席卡模型名 ＋ 开跑前 probe
# ══════════════════════════════════════════════════════════════════════

class SeatCardModelTest(unittest.TestCase):
    """R5：席卡模型名对齐 ＋ probe fail-closed。"""

    def test_probe_refuses_when_model_not_served(self):
        """⑩ 模型名不在 `/v1/models` 清单 → fail-closed（拒跑，不再白烧）。"""
        cards = {"local-qwen": {"model": "qwen3.8-27b",
                                "base_url": "http://127.0.0.1:1/v1"}}

        def opener(url, timeout=None):
            self.assertTrue(url.endswith("/models"), url)
            return json.dumps({"data": [{"id": "other-model"}]})

        res = runnermod.probe_model_available("local-qwen", opener=opener,
                                               cards=cards)
        self.assertFalse(res.get("ok"), res)
        self.assertIn("qwen3.8-27b", str(res.get("error")), res)

    def test_probe_passes_when_model_served(self):
        """清单里有那个模型名 → 放行（不拦）。"""
        cards = {"local-qwen": {"model": "qwen3.8-27b",
                                "base_url": "http://127.0.0.1:1/v1"}}

        def opener(url, timeout=None):
            return json.dumps({"data": [{"id": "qwen3.8-27b"}]})

        res = runnermod.probe_model_available("local-qwen", opener=opener,
                                               cards=cards)
        self.assertTrue(res.get("ok"), res)

    def test_seat_card_model_wins_over_agent_card_model(self):
        """⑪ 席卡 `model` 生效：请求里的模型名＝端口服务着的那个名字。"""
        card = runnermod.seat_card("local-qwen")
        self.assertEqual(str(card.get("model") or ""), "qwen4-35b-a3b", card)
        with tempfile.TemporaryDirectory() as tmp:
            eng = Engine(Path(tmp) / "run")
            agent = {"id": "writer", "provider": "local-qwen", "model": "demo"}
            with mock.patch.dict("os.environ", {}, clear=False):
                import os
                os.environ.pop("SIH_MODEL", None)
                prov = eng._provider(agent)
            self.assertEqual(getattr(prov, "model", ""), "qwen4-35b-a3b", prov.model)


# ══════════════════════════════════════════════════════════════════════
# 丙 三开关
# ══════════════════════════════════════════════════════════════════════

class SwitchFlipTest(unittest.TestCase):
    """丙（2026-11-25 撤回版）：`ctx_first` 与 `intent_loop_seat` 默认关，`freeze_split` 关。

    批㉓丙（11-24）曾把前两个开关翻开；11-25 打捞出实锤后撤回（理由见两册注释）：
    它们都在 SWE 跑批不经过的路径上，翻开了对跑分零作用，且各自有已知断点或未修的
    致碎项。本组考题锁住「默认关」这个事实，并记录真实断点——不拿 mock 假件绕过。
    """

    def test_ctx_first_switch_is_off_by_default(self):
        """⑫ `ctx_first = false`（撤回）——引擎加载后 recreate_loop 上也是 false。"""
        import tomllib
        doc = tomllib.loads((RUNTIME / "agents" / "plan.toml").read_text(encoding="utf-8"))
        plan = doc["plan"]["recreate_loop"]
        self.assertIs(plan.get("ctx_first"), False, plan)
        with tempfile.TemporaryDirectory() as tmp:
            eng = Engine(Path(tmp) / "run")
            self.assertIs(eng.plans["recreate_loop"].get("ctx_first"), False,
                          eng.plans.get("recreate_loop"))

    def test_swe_plan_has_no_ctx_first_key(self):
        """⑫b SWE 跑批走的 fix_bug_pre 计划上没有 ctx_first 键——这是「翻了也对
        跑分无作用」的机械事实，锁住以免将来有人以为翻开关就接上了。"""
        import tomllib
        doc = tomllib.loads((RUNTIME / "agents" / "plan.toml").read_text(encoding="utf-8"))
        self.assertNotIn("ctx_first", doc["plan"]["fix_bug_pre"], doc["plan"]["fix_bug_pre"])

    def test_intent_loop_seat_is_absent_by_default(self):
        """⑬ `intent_loop_seat = ""`（撤回）——恢复 2026-11-18 裁定的「缺席」缺省。"""
        import tomllib
        doc = tomllib.loads((RUNTIME / "bench" / "bank.toml").read_text(encoding="utf-8"))
        seat_name = str((doc.get("run") or {}).get("intent_loop_seat") or "")
        self.assertEqual(seat_name, "", seat_name)

    def test_seat_card_name_is_not_a_builtin_provider(self):
        """⑬b 真实断点记录：席卡名 local-qwen 不在 providers 名录里——席适配工厂
        只认剧本演员与 openai-compatible。所以「翻开 intent_loop_seat」会抛
        IntentSeatError 再回退。此断点接通前本考题必须保持为真。"""
        self.assertNotIn("local-qwen", providers.PROVIDERS, list(providers.PROVIDERS))

    def test_swe_task_class_does_not_use_intent_pre_plan(self):
        """⑬c 真实断点记录：bugfix_nodes 类任务绑的是 fix_bug_pre，不是带拆解步的
        intent_pre——bench 跑批完全不经过意图拆解。改绑计划前本考题必须保持为真。"""
        import tomllib
        doc = tomllib.loads((RUNTIME / "agents" / "tasks.toml").read_text(encoding="utf-8"))
        self.assertEqual(doc["task"]["bugfix_nodes"]["plan"], "fix_bug_pre",
                         doc["task"]["bugfix_nodes"])

    def test_freeze_split_stays_off(self):
        """⑭ `freeze_split` 留关 → 回归面照旧（不拆批）。"""
        import tomllib
        doc = tomllib.loads((RUNTIME / "bench" / "bank.toml").read_text(encoding="utf-8"))
        self.assertFalse((doc.get("run") or {}).get("freeze_split", False),
                         doc.get("run"))


if __name__ == "__main__":
    unittest.main()

"""ctx-first 循环实验批考题（runtime/tests/test_ctx_loop.py）。

六题（PLAN 件 T）＋预注册判读（跑前冻结，不得事后改）：
  ① 投影集两路独立重算 → version 与 plan_hash 逐字节同（预期①）
  ② 缺省不变：不开 ctx-first ⇒ 装配输出与**冻结基线**逐字节同（预期②）
  ③ 路标真长出：插 batch.judged fail ⇒ 冷面路标非空且带轮间差分；无 fail ⇒ 空（预期③）
  ④ 越闭集拒载：判卷载荷多一格即拒（负例红）；闭集内即绿（预期④）
  ⑤ 拒写只发生在被测物集：ctx-first 下被测物写被拒＋留痕；非被测物写照旧；
     chat 模式**无**防线（预期⑤）
  ⑥ jf_streak 两形态：同指纹连续计数／指纹变化即重置

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


from sihruntime import coldface, context as ctxmod  # noqa: E402
from sihruntime import engine as engmod, gateway as gwmod  # noqa: E402
from sihruntime import workorder as womod  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.canon import canonical_json, sha16  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
ROOT = boot.repo_root(Path(__file__))
PATHS = boot.paths(ROOT)
RUNTIME = PATHS.get("engine_runtime")

AGENT = {"id": "writer", "charter": "你是写手。", "tools": ["read_file"]}
TASK = "把 calc.py 的加法修对"

#: 冻结基线（chat-first 缺省装配面）：CTX-28 批重新冻结——装配单新增显式 slot／
#: declared_slot，plan_hash 随合法声明面换版；request 正文不变。开 ctx-first 开关
#: 不许再改这两个值（预期②）。
BASELINE_PLAN_HASH = "88ac51fd547c6027835d12f0f914940918ab6107dc446a7d5f4936b1f6fa878c"
BASELINE_REQUEST_SHA = "94e758f451e73632"


def _judged(verdict: str, exit_code, ref: str) -> dict:
    """一条判卷事件（夹具用；载荷只带机械字段）。"""
    return {"type": "batch.judged",
            "payload": {"verdict": verdict, "exit_code": exit_code,
                        "evidence_ref": ref, "sealed_hash": "h1"}}


class CtxLoopTest(unittest.TestCase):
    """ctx-first 实验批六题。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    # ---- ① 投影集两路独立重算（预期①）----
    def test_projection_two_independent_folds_are_byte_identical(self):
        events = [_judged("fail", 1, "artifact:aaa.json"),
                  {"type": "model.requested", "payload": {}},
                  _judged("fail", 1, "artifact:bbb.json"),
                  {"type": "model.requested", "payload": {}},
                  _judged("pass", 0, "artifact:ccc.json")]
        one = ctxmod.projection_fold(events)
        two = ctxmod.projection_fold(events)
        self.assertEqual(one["version"], two["version"])
        self.assertEqual(canonical_json(one), canonical_json(two))
        # 机械 delta（判卷 diff 现算，模型不写结论）：上批未过、这批过了 ⇒ fixed。
        self.assertTrue(one["hot"]["delta"]["fixed"])
        self.assertEqual(one["hot"]["delta"]["broken"], [])
        self.assertEqual(one["hot"]["delta"]["basis"], "judged-diff")

    def test_ctx_first_plan_hash_stable_across_two_assemblies(self):
        proj = ctxmod.projection_fold([_judged("fail", 1, "artifact:aaa.json")])
        first = self._assemble(mode="ctx-first", projection=proj)
        second = self._assemble(mode="ctx-first", projection=proj)
        self.assertEqual(first["plan_hash"], second["plan_hash"])

    # ---- ② 缺省不变（预期②）----
    def test_default_assembly_matches_frozen_baseline(self):
        built = self._assemble()
        self.assertEqual(BASELINE_PLAN_HASH, built["plan_hash"])
        self.assertEqual(BASELINE_REQUEST_SHA,
                         sha16(canonical_json(built["request"])))

    def test_explicit_chat_first_mode_same_as_default(self):
        default = self._assemble()
        explicit = self._assemble(mode="chat-first")
        self.assertEqual(default["plan_hash"], explicit["plan_hash"])
        self.assertEqual(canonical_json(default["request"]),
                         canonical_json(explicit["request"]))

    def test_ctx_first_drops_history_and_carries_projection(self):
        proj = ctxmod.projection_fold([_judged("fail", 1, "artifact:aaa.json")])
        built = self._assemble(mode="ctx-first", projection=proj,
                               history=[{"tool": "read_file",
                                         "args": {"path": "calc.py"},
                                         "result": {"ok": True},
                                         "out_hash": "deadbeefdeadbeef"}])
        self.assertEqual([], built["request"]["history"])
        self.assertIn("ctx_projection", built["request"])
        kinds = [c["kind"] for c in built["blob"]["sections"]]
        self.assertIn("route-pointer", kinds)

    # ---- ③ 路标真长出（预期③）----
    def test_route_pointer_grows_on_judged_fail(self):
        events = [_judged("fail", 1, "artifact:aaa.json"),
                  {"type": "model.requested", "payload": {}},
                  _judged("fail", 1, "artifact:bbb.json")]
        folded = coldface.fold(events, ctxmod.registry()["cold_face"], "cfg@1")
        routes = folded["route_pointers"]
        self.assertEqual(2, len(routes))
        self.assertTrue(routes[1]["moved"])          # 轮间差分：失败位置挪了
        self.assertTrue(routes[1]["prev_jf_fp"])
        self.assertEqual(routes[0]["jf_fp"], routes[0]["jf_fp"])

    def test_no_fail_batch_gives_empty_route_list(self):
        events = [_judged("pass", 0, "artifact:ccc.json")]
        folded = coldface.fold(events, ctxmod.registry()["cold_face"], "cfg@1")
        self.assertEqual([], folded["route_pointers"])

    def test_unknown_verdict_never_enters_route_pointers(self):
        events = [_judged("unknown", None, "artifact:ddd.json")]
        folded = coldface.fold(events, ctxmod.registry()["cold_face"], "cfg@1")
        self.assertEqual([], folded["route_pointers"])

    # ---- ④ 越闭集拒载（预期④）----
    def test_judged_payload_inside_closed_set_passes(self):
        policy = womod.load_policy()
        payload = engmod._judged_payload(
            policy, verdict="fail", exit_code=1, evidence_ref="artifact:x.json",
            sealed_hash="h1", attempt_fp="a", delta_ref="jd:d",
            jf_fp="f", jf_streak=1)
        womod.check_judged_payload(payload, policy)   # 不抛＝绿
        closed, _required = womod.judged_payload_closed(policy)
        self.assertEqual(set(payload), set(closed))

    def test_judged_payload_outside_closed_set_is_rejected(self):
        policy = womod.load_policy()
        payload = {"verdict": "fail", "exit_code": 1,
                   "evidence_ref": "artifact:x.json", "sealed_hash": "h1",
                   "attempt_fp": "a", "delta_ref": "jd:d", "jf_fp": "f",
                   "jf_streak": 1, "rogue": 1}
        with self.assertRaises(womod.WorkorderError):
            womod.check_judged_payload(payload, policy)

    # ---- ⑤ 拒写只发生在被测物集（预期⑤）----
    def test_ctx_first_rejects_write_to_acceptance_target(self):
        gw = self._gateway(ctx_first=True)
        with self.assertRaises(gwmod.Reject):
            gw.invoke("writer", "write_file",
                      {"path": "tests/test_calc.py", "content": "x"})
        denies = [e for e in gw.ledger.events
                  if e["type"] == "effect.decided"
                  and e["payload"].get("decision") == "deny"]
        self.assertTrue(denies)                     # 拒写留痕（账上看得见）
        self.assertFalse((self.tmp / "work" / "tests" / "test_calc.py").exists())
        # 非被测物写不受影响
        gw.invoke("writer", "write_file",
                  {"path": "src/calc.py", "content": "x"})
        self.assertTrue((self.tmp / "work" / "src" / "calc.py").exists())

    def test_chat_mode_has_no_readonly_defense(self):
        gw = self._gateway(ctx_first=False)
        gw.invoke("writer", "write_file",
                  {"path": "tests/test_calc.py", "content": "x"})
        self.assertTrue((self.tmp / "work" / "tests" / "test_calc.py").exists())

    # ---- ⑥ jf_streak 两形态 ----
    def test_jf_streak_counts_same_fingerprint_and_resets_on_change(self):
        same = [{"verdict": "fail", "jf_fp": "A"}]
        other = [{"verdict": "fail", "jf_fp": "B"}]
        self.assertEqual(2, engmod._jf_streak([same], same))
        self.assertEqual(1, engmod._jf_streak([other], same))
        self.assertEqual(0, engmod._jf_streak([same], [{"verdict": "pass",
                                                        "jf_fp": "A"}]))

    # ---- 夹具 ----
    def _assemble(self, mode: str = "chat-first", projection=None,
                  history=None) -> dict:
        art = Artifacts(self.tmp / "artifacts")
        return ctxmod.assemble_for_turn(
            agent=AGENT, task=TASK, history=list(history or []),
            session="s", turn=0, step="investigate",
            artifacts_dir=self.tmp / "artifacts", budget=8000, store=art,
            mode=mode, projection=projection)

    def _gateway(self, ctx_first: bool):
        work = self.tmp / "work"
        work.mkdir(exist_ok=True)
        ledger = Ledger(self.tmp / "ledger.ndjson")
        ledger.append("workorder.sealed", {
            "accept_cmds": [{"cmd": "python3 -m pytest tests/test_calc.py",
                             "provenance": "user"}]})
        art = Artifacts(self.tmp / "artifacts")
        agents = {"writer": {"id": "writer", "charter": "写手。",
                             "tools": ["write_file"], "budget": {"calls": 10}}}
        gw = gwmod.Gateway(ledger, art, agents, work, require_approval=False)
        gw.ctx_first = ctx_first
        return gw


    def test_ctx_first_profile_shares_sum_within_budget(self):
        """回归钉（考场移植批随修 2026-11-17）：ctx-first 模式 × long_horizon_bugfix
        profile＝share 总和不得越界。swe-lite 全量实证：ctx-loop 批改 skill 基础值
        .10→.09（腾给 route-pointer）后，ctx-profiles 的覆盖值 .02 未随基础值重算
        ——合计 1.01 越界，CTX-02 拒装全会话秒死。修复＝覆盖值随基础值重算 .01。
        """
        import tomllib
        repo = Path(__file__).resolve().parents[2]
        kinds = tomllib.loads((repo / "core/law/context-kinds.toml").read_text(encoding="utf-8"))
        prof = tomllib.loads((repo / "runtime/agents/ctx-profiles.toml").read_text(encoding="utf-8"))
        base = {k: float(v.get("budget_share", 0)) for k, v in (kinds.get("kinds") or {}).items()}
        ov = (prof["profile"]["long_horizon_bugfix"].get("shares") or {})
        total = 0.0
        for k, v in base.items():
            total += float(ov.get(k, v))
        for k, v in ov.items():
            if k not in base:
                total += float(v)
        self.assertLessEqual(round(total, 6), 1.0, f"份额合成合计 {total} 越界（数据件腾挪未对齐）")

#!/usr/bin/env python3
"""批 88a：意图树指纹挂进现有工单可选格（两线合流第一批）。

一句话：intentpipe 的树指纹随工单封口走，但**旧五格工单逐字节不变**、sealed_hash
不变；不另造平行 TaskPacket。

考题（先红后绿）：

法源锚：INT-27（意图树与工单同会话绑定——`intent.compiled(e) →
intent.workorder.link_hash(e) = workorder.sealed_hash(e)`，挂 AX-HASH／AX-CANON-SUBSET；
执法点＝runtime/sihruntime/workorder.py 的 validate_envelope＋py/chat_entry.py 的
ChatEngine._intent_tree_cells，登记见 core/law/enforcement-registry.toml 的 INT-27 行）。
  ① 旧五格工单序列化/sealed_hash 与基线逐字节一致（钉基线读数）；
  ② 新可选格三件齐全且类型合法→封口成功；hash 包含新格（封口后不可变）；
  ③ 可选格越型（int/list/空 ref/非 artifact 引用）→拒载；
  ④ chat 出生点有 intent.compiled→三格真填且与账一致；无 compiled→不填；
  ⑤ 非 intent_pre 会话旧路径零漂移（键集与哈希都不动）。

跑法：
  cd runtime && env PYTHONPATH=. python3 -m unittest tests.test_b88a_intent_workorder_bridge -v
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(REPO / "py"))                    # chat 写侧（e2e 对表用）

import chat_entry as ce                                # noqa: E402  chat 写侧
import intent_events as ie                             # noqa: E402  侧账 API（写侧）
from sihruntime import workorder as womod              # noqa: E402  runtime 读账侧
# 待开口：sihruntime 的函数级读面（Engine／Session／Ledger／Gateway／Artifacts／
# devices／providers／context／workorder 等）无命令口——CLI 注册表只有「runtime」
# 行（runtime/bin/sih，总台转发面），没有按设备分列的子命令；待设备开口
# 「可传仓根与账路的分设备命令口」。

INTENT = "给 demo.py 加乘法并补测试"

#: 旧五格工单的基线封口哈希——**改码前**（git HEAD 的 workorder.envelope_sha16）
#: 照同一份包线快照算出的读数，钉死：旧工单的 sealed_hash 逐字节不变。
OLD_BASELINE_SEALED_HASH = "39f689f04ead52f6"

#: 旧五格包线快照（缺省不带可选格的形状）——基线件。
OLD_ENVELOPE = {
    "source_hyp": "ih:abc123def456",
    "kappa_at_seal": 0.8,
    "accept_cmds": [{"cmd": "python3 -m py_compile py/x.py", "provenance": "compiled"}],
    "output_schema": {"targets": ["py/x.py"]},
}
OLD_FIELDS = ("accept_cmds", "kappa_at_seal", "output_schema", "sealed_hash", "source_hyp")

TREE_SHA = "0123456789abcdef"
PIPE_SHA = "fedcba9876543210"
TREE_DIGEST = "aaaabbbbccccdddd"
TREE_REF = f"artifact:{TREE_DIGEST}.json"


def _sealed(envelope: dict) -> dict:
    """给包线快照补封口哈希（照 workorder.envelope_sha16 同式——哈希不含自身）。"""
    out = dict(envelope)
    out["sealed_hash"] = womod.envelope_sha16(out)
    return out


class PolicySurface(unittest.TestCase):
    """政策件面：三格名与类型住法源侧数据件，代码零私设。"""

    def setUp(self):
        self.policy = womod.load_policy()

    def test_bridge_section_declares_three_cells(self):
        bridge = self.policy["intent_bridge"]
        self.assertEqual(bridge["event"], "intent.compiled")
        self.assertEqual(bridge["fields"],
                         ["intent_tree_sha16", "intent_pipeline_sha", "intent_tree_ref"])
        self.assertEqual(bridge["ref_field"], "intent_tree_ref")
        self.assertTrue(bridge["ref_pattern"])

    def test_three_cells_declared_optional_str(self):
        opt = self.policy["envelope_fields_optional"]
        for name in ("intent_tree_sha16", "intent_pipeline_sha", "intent_tree_ref"):
            self.assertIn(name, opt)
            self.assertEqual(opt[name], "str")

    def test_optional_types_closed(self):
        for name, tname in self.policy["envelope_fields_optional"].items():
            self.assertIn(tname, womod.OPTIONAL_TYPES, name)


class OldFiveCellBaseline(unittest.TestCase):
    """① 旧五格工单逐字节不变（基线钉死）。"""

    def setUp(self):
        self.policy = womod.load_policy()

    def test_old_five_cell_hash_matches_pinned_baseline(self):
        self.assertEqual(womod.envelope_sha16(OLD_ENVELOPE), OLD_BASELINE_SEALED_HASH)

    def test_old_five_cell_serialisation_unchanged(self):
        env = _sealed(OLD_ENVELOPE)
        self.assertEqual(sorted(env), list(OLD_FIELDS))
        self.assertEqual(
            json.dumps(env, ensure_ascii=False, sort_keys=True),
            '{"accept_cmds": [{"cmd": "python3 -m py_compile py/x.py", "provenance": '
            '"compiled"}], "kappa_at_seal": 0.8, "output_schema": {"targets": ["py/x.py"]}, '
            '"sealed_hash": "39f689f04ead52f6", "source_hyp": "ih:abc123def456"}')

    def test_old_five_cell_still_valid(self):
        self.assertEqual(womod.validate_envelope(_sealed(OLD_ENVELOPE), self.policy), [])


class NewCells(unittest.TestCase):
    """②③ 新可选格：类型合法则封口成功且 hash 覆盖；越型即拒载。"""

    def setUp(self):
        self.policy = womod.load_policy()

    def _new_env(self, **over):
        env = dict(OLD_ENVELOPE)
        env.update({"intent_tree_sha16": TREE_SHA, "intent_pipeline_sha": PIPE_SHA,
                    "intent_tree_ref": TREE_REF})
        env.update(over)
        return _sealed(env)

    def test_three_cells_seal_ok(self):
        env = self._new_env()
        self.assertEqual(womod.validate_envelope(env, self.policy), [])

    def test_hash_covers_new_cells(self):
        env = self._new_env()
        self.assertNotEqual(env["sealed_hash"], OLD_BASELINE_SEALED_HASH)
        # 封口后不可变：动一格→哈希对不上（跑批期重算对不上即作废，AGT-18）
        tampered = dict(env)
        tampered["intent_tree_sha16"] = "ffffffffffffffff"
        problems = womod.validate_envelope(tampered, self.policy)
        self.assertTrue(any("sealed_hash" in p for p in problems), problems)

    def test_wrong_type_rejected(self):
        for bad in (1, 1.5, True, ["x"], {"a": 1}, "", "   "):
            env = self._new_env(intent_tree_sha16=bad)
            problems = womod.validate_envelope(env, self.policy)
            self.assertTrue(problems, f"越型未拒：{bad!r}")

    def test_wrong_type_rejected_on_pipeline_sha(self):
        env = self._new_env(intent_pipeline_sha=42)
        self.assertTrue(womod.validate_envelope(env, self.policy))

    def test_wrong_type_rejected_on_ref(self):
        for bad in (1, ["artifact:x.json"], "", "not-an-artifact-ref"):
            env = self._new_env(intent_tree_ref=bad)
            problems = womod.validate_envelope(env, self.policy)
            self.assertTrue(problems, f"越型未拒：{bad!r}")

    def test_ref_shape_must_be_artifact_ref(self):
        env = self._new_env(intent_tree_ref="file:aaaabbbbccccdddd.json")
        problems = womod.validate_envelope(env, self.policy)
        self.assertTrue(any("形状不合" in p for p in problems), problems)

    def test_missing_optional_cells_is_default(self):
        """可选格缺省＝不带（旧工单照旧合规）——不报缺不报多。"""
        self.assertEqual(womod.validate_envelope(_sealed(OLD_ENVELOPE), self.policy), [])


class _Env:
    """测试内临时环境变量（addCleanup 自动还原）。"""

    def __init__(self, test, **kv):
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


class ChatBirth(unittest.TestCase):
    """④⑤ chat 出生点：有 intent.compiled→三格真填；无→不填（旧路径零漂移）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.intents = self.tmp / "intent-events.ndjson"
        _Env(self, SIH_INTENT_EVENTS=str(self.intents))
        self.chat_led = self.tmp / "chat-session.ndjson"
        self.errs: list[str] = []
        self.sess = ce.Session(self.chat_led, clock=lambda: 1790000000.0)
        self.sess.append("session.opened", {"sid": "b88a", "source": "scripted"})
        seat = ce.DecomposerSeat(ce.ScriptedDecomposer(), ce.ScriptedDecomposer(),
                                 lambda t: self.sess.append("hypothesis.progress",
                                                            {"note": t}))
        self.eng = ce.ChatEngine(self.sess, seat, self.errs.append, root=self.tmp)
        # 意图步 → 立假设 → 交规划（不进干活循环，直接调出生点）
        self.eng.feed(INTENT)
        self.eng.plan_build()
        ie.confirm_hypothesis(ce.hyp_id(INTENT))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- 夹具小件 ----
    def _compiled(self, **over):
        payload = {"tree_sha16": TREE_SHA, "pipeline_sha": PIPE_SHA, "tree_ref": TREE_REF}
        payload.update(over)
        self.sess.append("intent.compiled", payload)

    def _artifact(self, digest: str = TREE_DIGEST):
        arts = self.tmp / "artifacts"
        arts.mkdir(parents=True, exist_ok=True)
        (arts / f"{digest}.json").write_text('{"tree": {}}', encoding="utf-8")

    def _seal(self) -> dict:
        self.eng._birth_workorder(ce.last_plan(self.sess.events))
        snaps = sorted(self.tmp.glob("workorder-p*.json"))
        self.assertTrue(snaps, f"没封出工单快照（errs={self.errs}）")
        return json.loads(snaps[-1].read_text(encoding="utf-8"))

    # ---- ④ 有 compiled ----
    def test_three_cells_filled_and_match_ledger(self):
        self._artifact()
        self._compiled()
        env = self._seal()
        self.assertEqual(env["intent_tree_sha16"], TREE_SHA)
        self.assertEqual(env["intent_pipeline_sha"], PIPE_SHA)
        self.assertEqual(env["intent_tree_ref"], TREE_REF)
        # 与账一致：封口事件与快照同源（sealed_hash 覆盖三格）
        self.assertEqual(env["sealed_hash"], womod.envelope_sha16(env))
        self.assertEqual(womod.validate_envelope(env, womod.load_policy()), [])

    def test_cells_not_copied_into_targets_or_cmds(self):
        self._artifact()
        self._compiled()
        env = self._seal()
        blob = json.dumps(env["output_schema"], ensure_ascii=False) + \
            json.dumps(env["accept_cmds"], ensure_ascii=False)
        for token in (TREE_SHA, PIPE_SHA, TREE_REF, "artifact:"):
            self.assertNotIn(token, blob, f"树内容漏进验收面：{token}")

    def _assert_base_shape_no_tree_cells(self, env: dict) -> None:
        """无树基线形（P0-4 收口后）：旧五格＋覆盖表／covers／policy_fp（封口强制
        面开时），且**不含任何意图树三格**——树没编译出来就不填（88a 行为保真点）。"""
        policy = womod.load_policy()
        tv = womod.task_validity(policy)
        want = set(OLD_FIELDS)
        if tv and tv.get("seal_requires_clauses"):
            want |= {tv["clauses_field"], tv["law_fp_field"]}
            for row in env["accept_cmds"]:
                self.assertIn(tv["covers_field"], row)
        self.assertEqual(sorted(env), sorted(want))
        for key in ("intent_tree_sha16", "intent_pipeline_sha", "intent_tree_ref"):
            self.assertNotIn(key, env)

    def test_ref_not_in_session_library_fills_nothing(self):
        self._compiled()                       # 引用在账里，但物件库里没有这一件
        env = self._seal()
        self.assertNotIn("intent_tree_ref", env)
        self.assertNotIn("intent_tree_sha16", env)
        self._assert_base_shape_no_tree_cells(env)

    def test_partial_compiled_fills_nothing(self):
        self._artifact()
        self._compiled(tree_ref="")            # 缺一格＝整组不填
        env = self._seal()
        self._assert_base_shape_no_tree_cells(env)

    # ---- ⑤ 无 compiled（旧会话）----
    def test_no_compiled_keeps_five_cells_byte_identical(self):
        env = self._seal()
        self._assert_base_shape_no_tree_cells(env)
        self.assertEqual(env["sealed_hash"], womod.envelope_sha16(env))
        # 封口哈希覆盖全形（含覆盖表与钉版格）：动一格→重算对不上
        body = {k: v for k, v in env.items() if k != "sealed_hash"}
        self.assertEqual(env["sealed_hash"], womod.envelope_sha16(body))

    def test_no_compiled_snapshot_has_no_intent_keys(self):
        self._seal()
        snaps = sorted(self.tmp.glob("workorder-p*.json"))
        raw = snaps[-1].read_text(encoding="utf-8")
        for token in ("intent_tree_sha16", "intent_pipeline_sha", "intent_tree_ref"):
            self.assertNotIn(token, raw)


if __name__ == "__main__":
    unittest.main()

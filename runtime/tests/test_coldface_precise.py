"""冷面归属精确链考卷（2026-12-02 施工微批 law/coldface-precise-ownership）。

被考对象：runtime/sihruntime/coldface.py 的 gate fail 条目归属（冷面摘要指路）。

    两跳精确链（门 fail 的「试过什么」）：
      第一跳  gate.evaluated.payload.evidence（ev:<id> 列表）
             → 账上 payload.id 匹配的 evidence.produced 事件；
      第二跳  evidence.produced.payload.refs（out_hash 列表）
             → 账上 payload.out_hash 匹配的 tool.returned，取 tool＋args_hash。

    回退（口径 b·fail-closed 窄门）：两跳任一解析不出（evidence id 无对应
    produced／refs 指空）⇒ 条目仍在 entries，tried 两格置空串（照 dropped 源
    无归属条目的既有形）——**不静默误归属**到别的调用上。

四题：
  ① 真实形态主例（先红后绿）：同轮还落了 report_verdict，门 fail 仍须归
     run_tests（启发式旧行为取同轮最后一条 ⇒ 归错 report_verdict）；
  ② 回退例：evidence id 无对应 produced／refs 指空 ⇒ tried 两格空串，
     death/ledger 照常（条目不许消失）；
  ③ 不误伤例：账上只有 pass 门 ⇒ entries 不含 gate 条目（回归哨）；
  ④ 重放确定性：同账两次 fold，entries 规范序列化逐字节同（既有考题⑤形）。

夹具取自真实账 runtime/.sessions/s1418f4cb77/ledger.ndjson（只读参照）：
  idx 61  tool.returned    run_tests       out_hash=601f210a8aa54696
                                              args_hash=5f201d544b77cb15
  idx 97  evidence.produced id=ev:61a794ffbcbf28f4 refs=[601f210a8aa54696 ×3]
  idx 98  gate.evaluated   gate=tests_pass verdict=fail evidence=[ev:61a794ff…]
  idx 96  tool.returned    report_verdict  （同轮最后一条＝启发式误归属现场）

跑法：
  python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path


from sihruntime import coldface  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
ROOT = boot.repo_root(Path(__file__))
PATHS = boot.paths(ROOT)
RUNTIME = PATHS.get("engine_runtime")

#: 政策夹具（照 test_ctx_cold_hot.py 的 POLICY 形——[cold_face] 段两格）。
POLICY = {"source_whys": ["duplicate-identical", "cold-evidence"], "entry_cap": 12}

#: 真实账 s1418f4cb77 的真值（只读参照——误归属现场）。
REAL_OUT_HASH = "601f210a8aa54696"        # run_tests 的 out_hash
REAL_ARGS_HASH = "5f201d544b77cb15"       # run_tests 的 args_hash
REAL_EVIDENCE_ID = "ev:61a794ffbcbf28f4"
OTHER_OUT_HASH = "611119d78d32cf12"        # report_verdict 的 out_hash
OTHER_ARGS_HASH = "ada7a59981df5089"      # report_verdict 的 args_hash


# ---------------------------------------------------------------------------
# 夹具（纯 dict，形状照 runtime/sihruntime/ledger.py 落的事件）
# ---------------------------------------------------------------------------

def _ev(etype: str, **payload) -> dict:
    return {"type": etype, "payload": payload}


def _tool_returned(tool: str, args_hash: str, out_hash: str,
                   actor: str = "verifier", step: str = "verify") -> dict:
    return _ev("tool.returned", actor=actor, tool=tool, args_hash=args_hash,
               out_hash=out_hash, step=step,
               summary={"output_sha": "0fb7d19f7b52a434", "passed": False,
                        "returncode": 1})


def _evidence(ev_id: str, refs, verdict: str = "fail",
              claim: str = "tests_pass") -> dict:
    return _ev("evidence.produced", id=ev_id, claim=claim, producer="verifier",
               subject="writer", verdict=verdict, refs=list(refs))


def _gate(verdict: str, evidence, gate: str = "tests_pass") -> dict:
    return _ev("gate.evaluated", gate=gate, verdict=verdict, evidence=list(evidence))


def _real_shape_events() -> list[dict]:
    """真实形态事件序列：run_tests → 证据 → 门 fail → 同轮再落 report_verdict。"""
    return [
        _tool_returned("run_tests", REAL_ARGS_HASH, REAL_OUT_HASH),
        _evidence(REAL_EVIDENCE_ID, [REAL_OUT_HASH] * 3),
        _gate("fail", [REAL_EVIDENCE_ID]),
        _tool_returned("report_verdict", OTHER_ARGS_HASH, OTHER_OUT_HASH),
    ]


# ---------------------------------------------------------------------------
# ① 真实形态主例（先红后绿）
# ---------------------------------------------------------------------------

class GateFailOwnership(unittest.TestCase):
    """① 门 fail 的「试过什么」走两跳精确链——不许指错路。"""

    def test_real_shape_owns_run_tests(self):
        """真实形态：同轮还落了 report_verdict，门 fail 仍须归 run_tests。"""
        res = coldface.fold(_real_shape_events(), POLICY, "cfg@1")
        self.assertEqual(res["count"], 1)
        entry = res["entries"][0]
        self.assertEqual(entry["tried"], {"tool": "run_tests",
                                          "args_fp": REAL_ARGS_HASH})
        self.assertEqual(entry["death"]["event"], "gate.evaluated")
        self.assertEqual(entry["death"]["verdict"], "fail")
        self.assertEqual(sorted(entry), ["death", "ledger", "tried"])

    def test_never_misattributes_to_same_round_last_tool(self):
        """附哨：条目不许指向 report_verdict（启发式旧行为＝误归属现场）。"""
        res = coldface.fold(_real_shape_events(), POLICY, "cfg@1")
        tried = res["entries"][0]["tried"]
        self.assertNotEqual(tried["tool"], "report_verdict",
                            "门 fail 指到 report_verdict ＝ 冷面摘要指错路")
        self.assertNotEqual(tried["args_fp"], OTHER_ARGS_HASH)

    def test_repeated_out_hash_resolves_to_same_tool(self):
        """真实账里 run_tests 同 out_hash 落了三回、refs 也重复三回——仍归 run_tests。"""
        events = [
            _tool_returned("run_tests", REAL_ARGS_HASH, REAL_OUT_HASH),
            _tool_returned("run_tests", REAL_ARGS_HASH, REAL_OUT_HASH),
            _evidence(REAL_EVIDENCE_ID, [REAL_OUT_HASH] * 3),
            _gate("fail", [REAL_EVIDENCE_ID]),
        ]
        res = coldface.fold(events, POLICY, "cfg@1")
        self.assertEqual(res["count"], 1)
        self.assertEqual(res["entries"][0]["tried"],
                         {"tool": "run_tests", "args_fp": REAL_ARGS_HASH})


# ---------------------------------------------------------------------------
# ② 回退例（口径 b·fail-closed 窄门）
# ---------------------------------------------------------------------------

class GateFailFallback(unittest.TestCase):
    """② 两跳解析不出 ⇒ 条目仍在、tried 两格空串（不许静默误归属，也不许消失）。"""

    def test_fallback_when_evidence_id_has_no_produced(self):
        """evidence id 无对应 produced ⇒ 空串两格；death/ledger 照常。"""
        events = [
            _tool_returned("run_tests", REAL_ARGS_HASH, REAL_OUT_HASH),
            _gate("fail", ["ev:nosuchevidence"]),
        ]
        res = coldface.fold(events, POLICY, "cfg@1")
        self.assertEqual(res["count"], 1, "死状是账面事实，不许因归属解析失败而消失")
        entry = res["entries"][0]
        self.assertEqual(entry["tried"], {"tool": "", "args_fp": ""})
        self.assertEqual(entry["death"]["event"], "gate.evaluated")
        self.assertEqual(entry["death"]["verdict"], "fail")
        self.assertIn("line", entry["ledger"])

    def test_fallback_when_refs_point_nowhere(self):
        """refs 指空（空列表／指不存在的 out_hash）⇒ 空串两格。"""
        for refs in ([], ["deadbeefdeadbeef"]):
            events = [
                _tool_returned("run_tests", REAL_ARGS_HASH, REAL_OUT_HASH),
                _evidence(REAL_EVIDENCE_ID, refs),
                _gate("fail", [REAL_EVIDENCE_ID]),
            ]
            res = coldface.fold(events, POLICY, "cfg@1")
            self.assertEqual(res["count"], 1, f"refs={refs}：条目不许消失")
            self.assertEqual(res["entries"][0]["tried"], {"tool": "", "args_fp": ""},
                             f"refs={refs}：解析不出就不许静默误归属")

    def test_fallback_does_not_borrow_other_tool(self):
        """附哨：回退时也不许拿账上别的调用充数（不许静默误归属）。"""
        events = [
            _tool_returned("run_tests", REAL_ARGS_HASH, REAL_OUT_HASH),
            _tool_returned("report_verdict", OTHER_ARGS_HASH, OTHER_OUT_HASH),
            _gate("fail", ["ev:nosuchevidence"]),
        ]
        res = coldface.fold(events, POLICY, "cfg@1")
        tried = res["entries"][0]["tried"]
        self.assertEqual(tried, {"tool": "", "args_fp": ""})


# ---------------------------------------------------------------------------
# ③ 不误伤例（回归哨）
# ---------------------------------------------------------------------------

class GatePassNotInColdFace(unittest.TestCase):
    """③ 账上只有 pass 门 ⇒ entries 不含 gate 条目。"""

    def test_pass_gate_never_enters_cold_face(self):
        events = [
            _tool_returned("run_tests", REAL_ARGS_HASH, REAL_OUT_HASH),
            _evidence(REAL_EVIDENCE_ID, [REAL_OUT_HASH]),
            _gate("pass", [REAL_EVIDENCE_ID]),
        ]
        res = coldface.fold(events, POLICY, "cfg@1")
        self.assertEqual(res["count"], 0,
                         f"pass 门不该进冷面：{res['entries']}")
        self.assertEqual([e for e in res["entries"]
                          if e["death"]["event"] == "gate.evaluated"], [])


# ---------------------------------------------------------------------------
# ④ 重放确定性（既有考题⑤形）
# ---------------------------------------------------------------------------

class ReplayDeterminism(unittest.TestCase):
    """④ 同账两次 fold，entries 规范序列化逐字节同。"""

    def test_replay_is_byte_identical(self):
        events = _real_shape_events()
        one = coldface.fold(events, POLICY, "cfg@1")
        two = coldface.fold(events, POLICY, "cfg@1")
        self.assertEqual(json.dumps(one["entries"], ensure_ascii=False, sort_keys=True),
                         json.dumps(two["entries"], ensure_ascii=False, sort_keys=True))
        self.assertEqual(json.dumps(one, ensure_ascii=False, sort_keys=True),
                         json.dumps(two, ensure_ascii=False, sort_keys=True))

    def test_replay_is_byte_identical_on_fallback_shape(self):
        events = [_tool_returned("run_tests", REAL_ARGS_HASH, REAL_OUT_HASH),
                  _gate("fail", ["ev:nosuchevidence"])]
        one = coldface.fold(events, POLICY, "cfg@1")
        two = coldface.fold(events, POLICY, "cfg@1")
        self.assertEqual(json.dumps(one, ensure_ascii=False, sort_keys=True),
                         json.dumps(two, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    unittest.main()

"""会话逐环验证器考题（批⑥，2026-11-19）——`sihruntime/trace.py`。

考题全部用**合成会话夹具**（手工造账＋工件，不依赖真跑模型、不出网）：

  1. 拒收药：现仓代码报 ✓；把 `_project_result` 白名单临时换回旧 keys
     （monkeypatch）后报 ✗ 并指名「③投影丢弃」——旧病回归样。
  2. 摘录药：run_tests fail 带 failure_excerpt → 链全通 ✓；pass 局不进药单。
  3. 提醒药：model.requested 带 stall_nudge 标记＋notices 文本 → 链全通 ✓。
  4. 断链样：工件被删 → 报 ②工件 ✗。
  5. `--turns` 摘要与 `--turn N` 的渲染段可信（渲染消息里能 grep 到拒因）。
  6. `--grep` 找得到该塞进 notices 的文本、找不存在于渲染层的文本。
  7. `--deaths`：AGT-05/network 计传输病、AGT-08 计真判负。
  8. `--json` 与文本输出同构（键面一致）。
  9. 零 LLM 守门：源码无出网词。

跑法：`env PYTHONPATH=src python3 -m unittest discover -s tests -p "test_trace.py"`
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME))

from sihruntime import providers, trace  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.canon import canonical_json, sha16  # noqa: E402
from sihruntime.engine import STALL_NUDGE_MARK  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 设备原话（devices 的 0 命中拒收文案）——逐字照抄，不自造文案。
REJECT_DETAIL = ("old 片段出现 0 次，必须恰好一次（模糊回退也未命中唯一窗口）；"
                 "引用与文件对不上时，大段修改请改用 write_file 整文件落笔（选笔规则），"
                 "或先重读目标文件段再引用")
#: run_tests 的失败摘录（合成断言行）。
EXCERPT = "E   AssertionError: usage 进 stderr"
#: 停滞提醒正文（提醒药的目标字样）。
NUDGE_NOTICE = ("【停滞】你已经连续 3 轮没有新证据——收个方案，别再读新文件了。")
ACTOR = "writer"


def _build(root: Path, *, excerpt: bool = True, nudge: bool = True) -> dict:
    """造一个合成会话：账（哈希链）＋工件（内容寻址），不跑模型。

    轮迹：
      轮1 请求 → propose_patch 被拒（拒收药）
      轮2 请求（带拒收结果＋停滞提醒＋stall_nudge 标记）
      轮3 请求（带拒收结果＋失败摘录结果）
    """
    sdir = root / "sess"
    sdir.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(sdir / "ledger.ndjson")
    arts = Artifacts(sdir / "artifacts")
    ctx: dict = {"dir": sdir, "ledger": ledger, "artifacts": arts,
                 "rej_hash": "", "test_hash": "", "ctx_ref": {}, "payload_ref": {}}

    ledger.append("session.opened", {"task": "修一个 bug", "plan": "fix_bug_pre",
                                     "arm": "A", "task_class": ""})

    def assemble(turn: int, request: dict, sections: list[dict]) -> None:
        """落一轮的 ctx 装配（blob＋归档 request 原文）＋ context.assembled 事件。"""
        blob = {"ctx_version": "ctx@2", "kinds_version": "k@1",
                "estimator": "est:chars4@1", "tokens": 120, "budget": 4000,
                "token_source": "estimate", "foreign_root": False,
                "sections": sections, "dropped": [], "candidates": []}
        ctx_ref = arts.put(blob)
        payload_ref = arts.put(request)
        ctx["ctx_ref"][turn] = ctx_ref
        ctx["payload_ref"][turn] = payload_ref
        ledger.append("context.assembled", {
            "actor": ACTOR, "turn": turn, "step": "investigate",
            "ctx_version": blob["ctx_version"], "ctx_ref": ctx_ref,
            "kinds_version": blob["kinds_version"], "estimator": blob["estimator"],
            "tokens": blob["tokens"], "budget": blob["budget"],
            "sections": sections, "dropped": [], "stale": [],
            "plan_ref": ctx_ref, "plan_hash": "0" * 64,
            "payload_hash": sha16(canonical_json(request)), "payload_ref": payload_ref,
        })

    def request(turn: int, history: list[dict], notices: list[str]) -> dict:
        return {"agent": ACTOR, "charter": "写手工牌", "task": "修一个 bug",
                "turn": turn, "step": "investigate", "session": sdir.name,
                "history": history, "notices": notices}

    # ---- 轮 1：请求（无历史）→ propose_patch 被拒 ----
    assemble(1, request(1, [], []), [])
    ledger.append("model.requested", {"actor": ACTOR, "turn": 1,
                                      "ctx_ref": ctx["ctx_ref"][1],
                                      "ctx_version": "ctx@2"})

    args = {"path": "a.py", "old": "x = 1", "new": "x = 2"}
    rejected = {"error": REJECT_DETAIL, "tool": "propose_patch", "rejected": True}
    rej_hash = arts.put(rejected)
    ctx["rej_hash"] = rej_hash
    ledger.append("tool.invoked", {"actor": ACTOR, "tool": "propose_patch",
                                   "args_ref": arts.put(args),
                                   "args_hash": sha16(canonical_json(args)),
                                   "turn": 1, "step": "investigate"})
    ledger.append("tool.rejected", {"actor": ACTOR, "tool": "propose_patch",
                                    "args_hash": sha16(canonical_json(args)),
                                    "out_hash": rej_hash, "rule": "AGT-03",
                                    "detail": REJECT_DETAIL, "step": "investigate"})

    # ---- 轮 2：请求带拒收结果（＋停滞提醒）----
    notices = [NUDGE_NOTICE] if nudge else []
    hist2 = [{"tool": "propose_patch", "args": args, "result": rejected,
              "out_hash": rej_hash}]
    assemble(2, request(2, hist2, notices),
             [{"id": f"tool:{rej_hash[:8]}", "kind": "tool-result", "mode": "inline",
               "tokens": 30, "version": rej_hash, "trust": "untrusted",
               "derivation": ""}])
    marks = {STALL_NUDGE_MARK: True} if nudge else {}
    ledger.append("model.requested", {"actor": ACTOR, "turn": 2,
                                      "ctx_ref": ctx["ctx_ref"][2],
                                      "ctx_version": "ctx@2", **marks})

    # ---- 轮 3：run_tests 失败（带摘录）→ 请求带失败摘录结果 ----
    test_result = {"passed": False, "returncode": 1, "summary": "1 failed",
                   "failure_excerpt": EXCERPT} if excerpt else {
        "passed": True, "returncode": 0, "summary": "1 passed"}
    test_hash = arts.put(test_result)
    ctx["test_hash"] = test_hash
    ledger.append("tool.invoked", {"actor": ACTOR, "tool": "run_tests",
                                   "args_ref": arts.put({"selector": ""}),
                                   "args_hash": sha16(canonical_json({"selector": ""})),
                                   "turn": 2, "step": "investigate"})
    ledger.append("tool.returned", {"actor": ACTOR, "tool": "run_tests",
                                     "args_hash": sha16(canonical_json({"selector": ""})),
                                     "out_hash": test_hash, "unc": 0.0,
                                     "step": "investigate",
                                     "summary": {"passed": test_result["passed"]}})
    hist3 = hist2 + [{"tool": "run_tests", "args": {"selector": ""},
                      "result": test_result, "out_hash": test_hash}]
    sections3 = [{"id": f"tool:{rej_hash[:8]}", "kind": "tool-result", "mode": "inline",
                  "tokens": 30, "version": rej_hash, "trust": "untrusted",
                  "derivation": ""}]
    if excerpt:
        sections3.append({"id": f"tool:{test_hash[:8]}", "kind": "tool-result",
                          "mode": "inline", "tokens": 30, "version": test_hash,
                          "trust": "untrusted", "derivation": ""})
    assemble(3, request(3, hist3, []), sections3)
    ledger.append("model.requested", {"actor": ACTOR, "turn": 3,
                                      "ctx_ref": ctx["ctx_ref"][3],
                                      "ctx_version": "ctx@2"})

    # ---- 终局：传输病（AGT-05/network）＋真判负（AGT-08）----
    ledger.append("task.failed", {"rule": "AGT-05", "reason": "模型调用失败：404 Not Found",
                                  "reason_code": "network"})
    ledger.append("task.failed", {"rule": "AGT-08", "reason": "验收未过（门或证据不是 pass）",
                                  "reason_code": "real"})
    return ctx


class TraceTestBase(unittest.TestCase):
    """合成会话夹具（每个考题一份，避免互相污染）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.ctx = _build(self.root)
        self.addCleanup(self._tmp.cleanup)

    def chain(self) -> list[dict]:
        return trace.SessionTrace(self.ctx["dir"]).chain()

    def dose(self, rows: list[dict], kind: str) -> dict:
        hit = [r for r in rows if r["kind"] == kind]
        self.assertTrue(hit, f"药单里没有 {kind} 药：{[r['kind'] for r in rows]}")
        return hit[0]


class RejectedDose(TraceTestBase):
    """① 拒收药：现仓白名单放行拒因（批④修后）；换回旧 keys 即报 ③投影丢弃。"""

    def test_current_projection_delivers_rejection_reason(self):
        """现仓代码：拒收药五环全通 ✓。"""
        row = self.dose(self.chain(), "rejected")
        self.assertTrue(row["delivered"], row)
        self.assertEqual(row["break_at"], "")
        self.assertIn(REJECT_DETAIL, row["text"])

    def test_old_whitelist_reports_projection_drop(self):
        """旧病回归样：把 `_project_result` 换回旧 keys → ③投影丢弃 ✗。"""
        original = providers._project_result

        def old_project(tool, result):
            """批④修前的白名单（无拒绝透传；run_tests 白名单无 failure_excerpt）。"""
            if tool == "propose_patch":
                keys = ("path", "kind", "changed", "old_sha", "new_sha", "diff")
                return ({k: result.get(k) for k in keys},
                        [k for k in result if k not in keys])
            if tool == "run_tests":
                keys = ("passed", "returncode", "summary")
                return ({k: result.get(k) for k in keys},
                        [k for k in result if k not in keys])
            return original(tool, result)

        providers._project_result = old_project
        self.addCleanup(lambda: setattr(providers, "_project_result", original))
        row = self.dose(self.chain(), "rejected")
        self.assertFalse(row["delivered"], row)
        # 断链位置：「③投影丢弃：dropped=[…]」——点名丢的是哪几个字段。
        self.assertIn("③投影丢弃", row["break_at"])
        self.assertIn("dropped=[", row["break_detail"])
        self.assertIn("error", row["break_detail"])
        # 断在第③环：②工件还在（原件取回得到）。
        self.assertTrue(row["rings"][1]["ok"], row)


class ExcerptDose(TraceTestBase):
    """② 失败摘录药：run_tests fail 带 failure_excerpt → 链全通；pass 局不进药单。"""

    def test_excerpt_dose_delivered(self):
        row = self.dose(self.chain(), "excerpt")
        self.assertTrue(row["delivered"], row)
        self.assertEqual(EXCERPT, row["text"])
        self.assertTrue(all(r["ok"] for r in row["rings"]), row)

    def test_pass_run_is_not_a_dose(self):
        """pass 局（无 failure_excerpt）不计入药单。"""
        with tempfile.TemporaryDirectory() as tmp:
            ctx = _build(Path(tmp), excerpt=False)
            rows = trace.SessionTrace(ctx["dir"]).chain()
            kinds = [r["kind"] for r in rows]
            self.assertNotIn("excerpt", kinds)


class NudgeDose(TraceTestBase):
    """③ 提醒药：带 stall_nudge 标记的 model.requested＋notices 文本 → 链全通 ✓。"""

    def test_nudge_dose_delivered(self):
        rows = self.chain()
        row = self.dose(rows, "nudge")
        self.assertTrue(row["delivered"], row)
        self.assertEqual(STALL_NUDGE_MARK, row["mark"])
        self.assertIn(NUDGE_NOTICE, row["text"])
        self.assertTrue(all(r["ok"] for r in row["rings"]), row)

    def test_nudge_mark_read_from_engine_constant(self):
        """药单的标记名现读引擎常量（不硬编码题目知识）。"""
        self.assertIn(STALL_NUDGE_MARK, trace.NUDGE_MARKS)
        self.assertIn("stall_nudge", trace.NUDGE_MARKS)


class BrokenChain(TraceTestBase):
    """④ 断链样：工件被删 → ②工件 ✗。"""

    def test_deleted_artifact_breaks_ring_two(self):
        mirror = self.ctx["dir"] / "artifacts" / f"{self.ctx['rej_hash']}.json"
        self.assertTrue(mirror.is_file())
        mirror.unlink()
        row = self.dose(self.chain(), "rejected")
        self.assertFalse(row["delivered"], row)
        self.assertEqual(2, row["rings"][1]["ring"])
        self.assertFalse(row["rings"][1]["ok"])
        self.assertIn("②", row["break_at"])


class TurnsAndGrep(TraceTestBase):
    """⑤⑥ 轮迹／查字：摘要可信、渲染段能 grep 到拒因。"""

    def test_turns_rows(self):
        rows = trace.SessionTrace(self.ctx["dir"]).turns()
        tools = [r["tool"] for r in rows]
        self.assertIn("propose_patch", tools)
        self.assertIn("run_tests", tools)
        rejected = [r for r in rows if r["tool"] == "propose_patch"][0]
        self.assertEqual("rejected", rejected["outcome"])
        self.assertIn("path=a.py", rejected["args_summary"])
        self.assertIn("error", rejected["visible_fields"])   # 拒因在模型可见字段里
        ran = [r for r in rows if r["tool"] == "run_tests"][0]
        self.assertEqual("败", ran["tests"])

    def test_turn_detail_shows_rendered_messages(self):
        detail = trace.SessionTrace(self.ctx["dir"]).turn_detail(2)
        self.assertTrue(detail["rows"])
        blob = json.dumps(detail["rows"], ensure_ascii=False)
        self.assertIn("old 片段出现", blob)          # 渲染消息里能 grep 到拒因
        self.assertIn(NUDGE_NOTICE, blob)            # 提醒也在渲染面里

    def test_grep_hits_and_misses(self):
        report = trace.SessionTrace(self.ctx["dir"]).grep(NUDGE_NOTICE)
        self.assertTrue(report["hits"])
        self.assertIn(2, [h["turn"] for h in report["hits"]])
        miss = trace.SessionTrace(self.ctx["dir"]).grep("这串字不在渲染层里出现过")
        self.assertEqual([], miss["hits"])


class Deaths(TraceTestBase):
    """⑦ 死因分类：AGT-05/network 计传输病、AGT-08 计真判负。"""

    def test_transport_and_true_negative(self):
        report = trace.SessionTrace(self.ctx["dir"]).deaths()
        self.assertEqual(1, report["transport"])
        self.assertEqual(1, report["true_negative"])
        kinds = {row["rule"]: row["kind"] for row in report["deaths"]}
        self.assertEqual("transport", kinds["AGT-05"])
        self.assertEqual("true_negative", kinds["AGT-08"])


class JsonSurface(TraceTestBase):
    """⑧ `--json` 与文本输出同构（键面一致，只加不减）。"""

    def test_same_key_surface_across_modes(self):
        keys = set()
        for mode in ("chain", "turns", "turn", "grep", "deaths"):
            out = trace.run(self.ctx["dir"], mode=mode, turn=2, grep_text=NUDGE_NOTICE)
            keys.add(tuple(sorted(out["json"].keys())))
        self.assertEqual(1, len(keys), "各子命令的 JSON 键面应一致")

    def test_json_carries_the_text_verdict(self):
        out = trace.run(self.ctx["dir"], mode="chain")
        text = "\n".join(out["text"])
        self.assertIn(out["json"]["verdict"], text)
        rows = out["json"]["chain"]["rows"]
        self.assertEqual(len(rows), out["json"]["doses"])
        for row in rows:
            self.assertIn(row["dose_id"], text)
            self.assertIn(row["break_at"] or row["label"], text)

    def test_run_is_deterministic(self):
        first = trace.run(self.ctx["dir"], mode="chain")
        second = trace.run(self.ctx["dir"], mode="chain")
        self.assertEqual(first["text"], second["text"])
        self.assertEqual(first["json"], second["json"])


class ZeroLLMGuard(TraceTestBase):
    """⑨ 零 LLM 守门：本件源码无出网词（判卷器同款）。"""

    def test_source_has_no_network_words(self):
        src = (PATHS.get("runtime_sihruntime") / "trace.py").read_text(encoding="utf-8")
        banned = re.compile(
            r"\b(requests|urllib|httpx|aiohttp|socket|http://|https://|openai|"
            r"api_key|base_url|anthropic|chat/completions)\b")
        hit = banned.search(src)
        self.assertIsNone(hit, f"trace.py 出现出网词：{hit.group(0) if hit else ''}")

    def test_no_model_call_in_trace(self):
        src = (PATHS.get("runtime_sihruntime") / "trace.py").read_text(encoding="utf-8")
        for word in ("complete(", "model_call", "provider.complete"):
            self.assertNotIn(word, src)


if __name__ == "__main__":
    unittest.main()

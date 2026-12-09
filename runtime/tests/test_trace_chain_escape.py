"""trace 送达链审计环②③的 JSON 转义双形比对（bench 复核批，2026-12-04）。

病根（四题复核 trace 审计实锤，sphinx 局2 s334e1e23a5：29 味摘录药里 27 味
环②③报缺）：环②③拿**原文形态**对工件／投影做子串比对，而这两处的对照面是
**JSON 序列化文本**——多行摘录（换行／引号）在件里是 `\n` 转义形，原文形态
永不命中 ⇒ 工件明明含原文却大量报缺（假阴性）。环④早已双形比对
（`text in blob or _json_escaped(text) in blob`）。

修法：环②③照环④做双形比对（原文＋JSON 转义形）。只加命中、不删命中——
真缺失（两形都不在场）照旧报缺。

考题：
  ① 多行摘录药（换行＋引号）：环②③④⑤全通——修前环②③假红。
  ② 单行摘录药照旧全通（单行原文＝转义形，双形不漂移）。
  ③ 真缺失照旧红：多行摘录在场但 ctx 装配单缺对应节 → ⑤缺节（②③不因双形
     比对误绿）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


from sihruntime import trace  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.canon import canonical_json, sha16  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

ACTOR = "writer"
#: 多行失败摘录：换行＋引号双料——原文形态在 JSON 文本里必然不命中。
MULTI_LINE_EXCERPT = ('E   AssertionError: expected "base\\n" != "GOOD\\n"\n'
                      'E    +  where "base\\n" = <Result at 0x7f>.text')
#: 单行摘录（对照药：双形同形，修前就不该红）。
SINGLE_LINE_EXCERPT = "E   AssertionError: usage 进 stderr"


def _build(root: Path, *, excerpt: str, with_section: bool) -> dict:
    """造一个合成会话：run_tests 失败（给定摘录）→ 下一轮请求带结果。

    `with_section=False` 时 ctx 装配单**故意缺**该结果的节——真缺失对照样。
    """
    sdir = root / "sess"
    sdir.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(sdir / "ledger.ndjson")
    arts = Artifacts(sdir / "artifacts")
    ctx: dict = {"dir": sdir, "test_hash": ""}

    ledger.append("session.opened", {"task": "修一个 bug", "plan": "fix_bug_pre",
                                     "arm": "A", "task_class": ""})

    def request(turn: int, history: list[dict]) -> dict:
        return {"agent": ACTOR, "charter": "写手工牌", "task": "修一个 bug",
                "turn": turn, "step": "investigate", "session": sdir.name,
                "history": history, "notices": []}

    def assemble(turn: int, req: dict, sections: list[dict]) -> None:
        blob = {"ctx_version": "ctx@2", "kinds_version": "k@1",
                "estimator": "est:chars4@1", "tokens": 120, "budget": 4000,
                "token_source": "estimate", "foreign_root": False,
                "sections": sections, "dropped": [], "candidates": []}
        ctx_ref = arts.put(blob)
        payload_ref = arts.put(req)
        ledger.append("context.assembled", {
            "actor": ACTOR, "turn": turn, "step": "investigate",
            "ctx_version": blob["ctx_version"], "ctx_ref": ctx_ref,
            "kinds_version": blob["kinds_version"], "estimator": blob["estimator"],
            "tokens": blob["tokens"], "budget": blob["budget"],
            "sections": sections, "dropped": [], "stale": [],
            "plan_ref": ctx_ref, "plan_hash": "0" * 64,
            "payload_hash": sha16(canonical_json(req)), "payload_ref": payload_ref,
        })

    # 轮 1：请求（空历史）
    assemble(1, request(1, []), [])
    ledger.append("model.requested", {"actor": ACTOR, "turn": 1,
                                      "ctx_ref": "x", "ctx_version": "ctx@2"})
    # run_tests 失败（带给定摘录）
    test_result = {"passed": False, "returncode": 1, "summary": "1 failed",
                   "failure_excerpt": excerpt}
    test_hash = arts.put(test_result)
    ctx["test_hash"] = test_hash
    args = {"selector": "tests/test_x.py"}
    ledger.append("tool.invoked", {"actor": ACTOR, "tool": "run_tests",
                                   "args_ref": arts.put(args),
                                   "args_hash": sha16(canonical_json(args)),
                                   "turn": 1, "step": "investigate"})
    ledger.append("tool.returned", {"actor": ACTOR, "tool": "run_tests",
                                    "args_hash": sha16(canonical_json(args)),
                                    "out_hash": test_hash, "unc": 0.0,
                                    "step": "investigate",
                                    "summary": {"passed": False}})
    # 轮 2：请求带该结果（历史＋装配单）
    hist2 = [{"tool": "run_tests", "args": args, "result": test_result,
              "out_hash": test_hash}]
    sections = ([{"id": f"tool:{test_hash[:8]}", "kind": "tool-result",
                  "mode": "inline", "tokens": 40, "version": test_hash,
                  "trust": "untrusted", "derivation": ""}]
                if with_section else [])
    assemble(2, request(2, hist2), sections)
    ledger.append("model.requested", {"actor": ACTOR, "turn": 2,
                                      "ctx_ref": "x", "ctx_version": "ctx@2"})
    return ctx


def _excerpt_row(root: Path, **kw) -> dict:
    ctx = _build(root, **kw)
    rows = trace.SessionTrace(ctx["dir"]).chain()
    hit = [r for r in rows if r["kind"] == "excerpt"]
    assert hit, f"药单里没有摘录药：{[r['kind'] for r in rows]}"
    return hit[0]


class MultiLineExcerpt(unittest.TestCase):
    """① 多行摘录药：环②③④⑤全通（修前②③假红——原文形态永不命中转义形）。"""

    def test_multi_line_excerpt_all_rings_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            row = _excerpt_row(Path(tmp), excerpt=MULTI_LINE_EXCERPT,
                               with_section=True)
            self.assertIn("\n", row["text"], "夹具必须是多行摘录")
            by_ring = {g["ring"]: g for g in row["rings"]}
            self.assertTrue(by_ring[2]["ok"],
                            f"环②假阴性：{by_ring[2]['detail']}")
            self.assertTrue(by_ring[3]["ok"],
                            f"环③假阴性：{by_ring[3]['detail']}")
            self.assertTrue(by_ring[4]["ok"], f"环④红：{by_ring[4]['detail']}")
            self.assertTrue(by_ring[5]["ok"], f"环⑤红：{by_ring[5]['detail']}")
            self.assertTrue(row["delivered"], row)


class SingleLineExcerpt(unittest.TestCase):
    """② 单行摘录药照旧全通（原文＝转义形，双形比对不漂移既有判定）。"""

    def test_single_line_excerpt_still_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            row = _excerpt_row(Path(tmp), excerpt=SINGLE_LINE_EXCERPT,
                               with_section=True)
            self.assertTrue(row["delivered"], row)


class TrueMissingStillRed(unittest.TestCase):
    """③ 真缺失照旧红：摘录在工件里（②③绿），但装配单缺对应节 → ⑤缺节。"""

    def test_missing_section_breaks_ring_five_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            row = _excerpt_row(Path(tmp), excerpt=MULTI_LINE_EXCERPT,
                               with_section=False)
            by_ring = {g["ring"]: g for g in row["rings"]}
            # ②③不因双形比对误绿——摘录确实在件里，双形比对如实放行。
            self.assertTrue(by_ring[2]["ok"], by_ring[2]["detail"])
            self.assertTrue(by_ring[3]["ok"], by_ring[3]["detail"])
            # 真缺失（装配单没节）照旧红，断点＝⑤。
            self.assertFalse(by_ring[5]["ok"], by_ring[5]["detail"])
            self.assertFalse(row["delivered"], row)
            self.assertIn("⑤", row["break_at"], row["break_at"])


if __name__ == "__main__":
    unittest.main()

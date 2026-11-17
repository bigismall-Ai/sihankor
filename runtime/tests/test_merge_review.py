"""合并审批员影子批（merge-review-shadow）考题桩八道——骨架布景先行（红），
施工目标＝全绿（先红后绿双阶段：红由布景提交实证）。

口径（experiments/exp-merge-review/SPEC-dispatch.md 定死）：
①模板 lint  ②出口三值闭集  ③无引用拒收  ④升级线标记
⑤影子账落行＋人签实判留空列  ⑥政策装载即验  ⑦震荡桥三针入队  ⑧材料包装配
考题面全部夹具化：不真调远端（provider 注入假席），queue/ledger 走临时路径。
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sihruntime import merge_reviewer as MR  # noqa: E402
from sihruntime.merge_reviewer import (  # noqa: E402
    MergeReviewPolicyError, ReviewOutputError, build_material, check_escalate,
    lint_commit_msg, load_policy, parse_review_output, register_merge_finding,
    review_merge,
)

GOOD_MSG = "feat: mr-shadow 影子批三件全落"
VALID_JSON = json.dumps({
    "verdict": "approve", "confidence": "high",
    "reasons": ["runtime/sihruntime/engine.py L120 与验收契约一致，另见 L45"],
})


class _FakeSeat:
    """假席（考题夹具）：providers 现役协议形——.complete(request)->{"text": ...}。"""

    name = "fake-seat@1"

    def complete(self, request):
        return {"action": "final", "text": VALID_JSON}


class TestMergeReview(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.policy = load_policy()          # ⑥ 合形读法顺带覆盖

    # ① 模板 lint：不合形拒并回样例（样例自洽过 lint）；合形过
    def test_1_lint_commit_msg(self):
        bad = lint_commit_msg("updated some stuff", self.policy)
        self.assertFalse(bad["ok"])
        self.assertTrue(bad["sample"])
        self.assertTrue(lint_commit_msg(bad["sample"], self.policy)["ok"])
        self.assertTrue(lint_commit_msg(GOOD_MSG, self.policy)["ok"])

    # ② 出口三值闭集：越集拒收重审；合法三值过
    def test_2_parse_close_set(self):
        got = parse_review_output(VALID_JSON, self.policy)
        self.assertEqual(got["verdict"], "approve")
        self.assertEqual(got["confidence"], "high")
        with self.assertRaises(ReviewOutputError):
            parse_review_output(VALID_JSON.replace("approve", "maybe"), self.policy)

    # ③ 无引用拒收：依据无 diff 行引用＝拒收；有引用过
    def test_3_parse_needs_citation(self):
        nocite = json.dumps({"verdict": "approve", "confidence": "high",
                             "reasons": ["看起来没问题"]})
        with self.assertRaises(ReviewOutputError):
            parse_review_output(nocite, self.policy)

    # ④ 升级线：材料含 core/law/ 路径触碰＝escalate 标记（影子期只标记不拦截）
    def test_4_escalate_marker(self):
        hot = build_material("s", "d", [], "g", "t",
                             "c touches core/law/merge-review-policy.toml", self.policy)
        self.assertTrue(check_escalate(hot, "approve", "high", self.policy))
        cold = build_material("s", "d", [], "g", "t", "c", self.policy)
        self.assertFalse(check_escalate(cold, "approve", "high", self.policy))
        self.assertTrue(check_escalate(cold, "approve", "low", self.policy))

    # ⑤ 影子账：append 一行带席位＋模型＋判决＋审阅稿哈希；人签实判留空列
    def test_5_shadow_ledger_row(self):
        led = self.tmp / "shadow.ndjson"
        out = review_merge("s", "d", [], "g", "t", "c",
                           provider=_FakeSeat(), policy=self.policy, ledger_path=led)
        self.assertEqual(out["verdict"], "approve")
        rows = [json.loads(x) for x in led.read_text(encoding="utf-8").splitlines()
                if x.strip()]
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["model"], "fake-seat@1")
        self.assertEqual(row["verdict"], "approve")
        self.assertEqual(len(row["review_hash"]), 16)
        self.assertEqual(row["human_verdict"], "")

    # ⑥ 政策装载即验：缺段／越闭集拒载（fail-closed）
    def test_6_policy_load_validation(self):
        real = MR.POLICY_PATH.read_text(encoding="utf-8")
        with self.assertRaises(MergeReviewPolicyError):
            load_policy(self._write("no-exit.toml", 'schema = "merge-review-policy/v1"\n'))
        over = real.replace('values = ["approve", "reject", "escalate"]',
                            'values = ["approve", "reject", "escalate", "maybe"]')
        self.assertIn('"maybe"', over)       # 换样须真发生
        with self.assertRaises(MergeReviewPolicyError):
            load_policy(self._write("over.toml", over))

    # ⑦ 震荡桥：夹具走通三针校验入队路径（queue/ledger 临时路径，不写真账）
    def test_7_register_merge_finding_bridge(self):
        q = self.tmp / "feedback-queue.ndjson"
        led = self.tmp / "feedback.ndjson"
        row = register_merge_finding("AGT-05", "abc12345678",
                                     "py/gates.py 第 12 行 RED",
                                     queue=q, ledger=led)
        self.assertEqual(row["kind"], "registered")
        self.assertIn("AGT-05", q.read_text(encoding="utf-8"))

    # ⑧ 材料包装配：固定句逐字在材料头；六节按政策件顺序；门禁读数取传入现算
    def test_8_material_assembly(self):
        mat = build_material("SPEC-SUM", "DIFF-TEXT", ["f.py | 2 +"],
                             "GATE-READING-9", "TEST-READING-3", "CHAIN-1",
                             self.policy)
        self.assertTrue(mat.startswith(self.policy["material"]["fixed_sentence"]))
        self.assertIn("GATE-READING-9", mat)
        sections = self.policy["material"]["sections"]
        pos = [mat.find(s) for s in sections]
        self.assertTrue(all(p >= 0 for p in pos))
        self.assertEqual(pos, sorted(pos))

    def _write(self, name, text):
        p = self.tmp / name
        p.write_text(text, encoding="utf-8")
        return p


if __name__ == "__main__":
    unittest.main()

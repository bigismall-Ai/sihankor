"""施工单预测面（prediction face）执法面考题（OPT-N2·report-only）。

法源：core/law/taskbook-policy.toml（[[close_checks]] 的 prediction_reconcile 项）；
判据三态语义**对齐 py/certificates.py 的证据欠账三态**（绿＝proof/property/
counterexample、黄＝none、红＝falsified）——本面不自造第二套词汇表。

考题五型（每型必须红得起来——断言「拒」而不是「没发生」）：
  ① 差异预测对账：预测绿的门真绿＝predicted-fixed；预测绿实际红＝missed；
     两态都进 detail 与侧车档；检查 ok 恒 true（落空只记账不阻塞）；
  ② 「预测：无差异预测」＝计黄一行，不算命中也不算 miss；
  ③ 无预测节（旧格式施工单）→ detail 标「本单无预测面」，不阻塞；
  ④ 侧车档 JSON 字段闭集（spec_sha/predictions/actual/states）且只写一次；
  ⑤ 词汇对齐钉：detail 三态词与 certificates.py 欠账三态注释成对出现（防词汇漂移）。

跑法：`env PYTHONPATH=runtime python3 -m unittest discover -s runtime/tests -p "test_prediction_face.py" -v`
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "py"))

import taskbook as TB  # noqa: E402  任务书闸执法面（py/taskbook.py）

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

# 门名册＝py/gates.py 的 GATES 表（门名唯一事实源在那件）。
ROSTER = TB._prediction_gate_roster()

# 夹具：带「预测」节的施工单（两行差异预测——一门真绿、一门预期绿实际红）。
SPEC_WITH_PRED = """# 预测面批 · 施工图（考题夹具）

> 你在 /tmp/xxx（git worktree，基线 abc1234，分支 law/x）干活。
> 一句话目标：**给施工单加预测面。**
> 用户裁定原话（2026-12-03）：「全部通过」。
> 先读：py/taskbook.py。

## 预测

预测：覆盖：绿
预测：聊天口：绿
"""

# 夹具：无差异预测行（显式标计黄，防仪式化）。
SPEC_NO_DIFF = """# 预测面批 · 施工图（考题夹具·无差异）

> 你在 /tmp/xxx（git worktree，基线 abc1234，分支 law/x）干活。
> 一句话目标：**给施工单加预测面。**
> 用户裁定原话（2026-12-03）：「全部通过」。
> 先读：py/taskbook.py。

## 预测

预测：无差异预测
"""

# 夹具：旧格式施工单（无预测节）。
SPEC_NO_FACE = """# 预测面批 · 施工图（考题夹具·无预测节）

> 你在 /tmp/xxx（git worktree，基线 abc1234，分支 law/x）干活。
> 一句话目标：**给施工单加预测面。**
> 用户裁定原话（2026-12-03）：「全部通过」。
> 先读：py/taskbook.py。

## 边界

不 push、不合并。
"""


class PredictionFaceTest(unittest.TestCase):
    """预测面五型考题。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.wt = Path(self._tmp.name)
        self.chk = {"id": "prediction_reconcile", "kind": "prediction_reconcile",
                    "sidecar_dir": "generated/predictions"}
        # 第二趟门结果：覆盖门绿（不在红名单），聊天口红（在红名单）。
        self.prior = [{"id": "gates_compare", "kind": "gates_twice",
                       "second": ["聊天口"], "baseline": ["聊天口"]}]

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write_spec(self, name: str, text: str) -> Path:
        p = self.wt / name
        p.write_text(text, encoding="utf-8")
        return p

    # —— ① 差异预测对账：三态入 detail 与侧车档；ok 恒 true ——
    def test_diff_predictions_reconcile_three_states(self) -> None:
        spec = self._write_spec("spec.md", SPEC_WITH_PRED)
        res = TB.check_prediction_reconcile(
            TB.load_policy(), self.wt, self.chk,
            spec_path=str(spec), run_id="tb-test-001", prior_results=self.prior)
        self.assertTrue(res["ok"], "预测面对账 report-only：ok 恒 true（落空不阻塞）")
        states = res["states"]
        self.assertEqual(states.get("覆盖"), "predicted-fixed",
                         "预测绿的门真绿＝predicted-fixed")
        self.assertEqual(states.get("聊天口"), "missed",
                         "预测绿实际红＝missed（只报告不阻塞）")
        detail = res["detail"]
        self.assertIn("predicted-fixed", detail)
        self.assertIn("missed", detail)
        # 侧车档两态都在
        sidecar = Path(res["sidecar"])
        self.assertTrue(sidecar.is_file(), "侧车档须落盘")
        payload = json.loads(sidecar.read_text(encoding="utf-8"))
        self.assertEqual(payload["states"].get("覆盖"), "predicted-fixed")
        self.assertEqual(payload["states"].get("聊天口"), "missed")

    # —— ② 无差异预测＝计黄一行，不算命中也不算 miss ——
    def test_no_diff_prediction_counts_yellow_only(self) -> None:
        spec = self._write_spec("spec.md", SPEC_NO_DIFF)
        res = TB.check_prediction_reconcile(
            TB.load_policy(), self.wt, self.chk,
            spec_path=str(spec), run_id="tb-test-002", prior_results=self.prior)
        self.assertTrue(res["ok"])
        counts = res["counts"]
        self.assertEqual(counts.get("predicted-fixed"), 0, "无差异预测不算命中")
        self.assertEqual(counts.get("missed"), 0, "无差异预测不算 miss")
        self.assertEqual(counts.get("unresolved"), 1, "无差异预测计黄一行")
        self.assertEqual(res["states"].get("无差异预测"), "unresolved")

    # —— ③ 无预测节（旧格式施工单）：detail 标「本单无预测面」，不阻塞 ——
    def test_missing_prediction_section_is_yellow_not_blocking(self) -> None:
        spec = self._write_spec("spec.md", SPEC_NO_FACE)
        res = TB.check_prediction_reconcile(
            TB.load_policy(), self.wt, self.chk,
            spec_path=str(spec), run_id="tb-test-003", prior_results=self.prior)
        self.assertTrue(res["ok"], "无预测节不得阻塞（黄提示路径）")
        self.assertIn("本单无预测面", res["detail"])
        self.assertEqual(res["states"], {})

    # —— ④ 侧车档：字段闭集＋只写一次 ——
    def test_sidecar_field_closure_and_write_once(self) -> None:
        spec = self._write_spec("spec.md", SPEC_WITH_PRED)
        first = TB.check_prediction_reconcile(
            TB.load_policy(), self.wt, self.chk,
            spec_path=str(spec), run_id="tb-test-004", prior_results=self.prior)
        sidecar = Path(first["sidecar"])
        self.assertTrue(sidecar.is_file())
        payload = json.loads(sidecar.read_text(encoding="utf-8"))
        self.assertEqual(set(payload.keys()), {"spec_sha", "predictions", "actual", "states"},
                         "侧车档字段闭集＝四项，多一项少一项皆红")
        self.assertEqual(payload["spec_sha"], TB._sha256_text(SPEC_WITH_PRED))
        before = sidecar.read_bytes()
        second = TB.check_prediction_reconcile(
            TB.load_policy(), self.wt, self.chk,
            spec_path=str(spec), run_id="tb-test-004", prior_results=self.prior)
        self.assertEqual(sidecar.read_bytes(), before, "侧车档只写一次（第二趟不重写）")
        self.assertIn("不重写", second["detail"])
        files = list((self.wt / "generated" / "predictions").glob("*.json"))
        self.assertEqual(len(files), 1, "侧车档只追加一次——只许一个文件")

    # —— ⑤ 词汇对齐钉：detail 三态词与 certificates.py 欠账三态成对出现 ——
    def test_vocabulary_alignment_with_certificates_tiers(self) -> None:
        spec = self._write_spec("spec.md", SPEC_WITH_PRED)
        res = TB.check_prediction_reconcile(
            TB.load_policy(), self.wt, self.chk,
            spec_path=str(spec), run_id="tb-test-005", prior_results=self.prior)
        detail = res["detail"]
        for word in ("predicted-fixed", "missed", "unresolved"):
            self.assertIn(word, detail, f"detail 须带三态词 {word}")
        # certificates.py 欠账三态词（绿／黄／红）须与本面三态成对出现在 detail 里
        for tier in ("proof", "none", "falsified"):
            self.assertIn(tier, detail, f"detail 须与 certificates.py 欠账三态成对：{tier}")
        # 源码面对齐注释（防词汇漂移——注释与 certificates.py 同时在位）
        tb_src = (PATHS.get("taskbook_src")).read_text(encoding="utf-8")
        self.assertIn("certificates.py", tb_src, "本面须注明与 certificates.py 的对齐")
        for tier in ("proof", "none", "falsified"):
            self.assertIn(tier, tb_src, f"对齐注释须带 certificates.py 欠账三态词 {tier}")
        cert_src = (PATHS.get("file_py_certificates_py")).read_text(encoding="utf-8")
        for tier in ("proof", "none", "falsified"):
            self.assertIn(tier, cert_src, f"certificates.py 欠账三态词 {tier} 须在位")

    # —— 附带：lint 面黄提示（缺预测节＝黄，不进 violations）——
    def test_lint_prediction_hint_is_yellow_not_red(self) -> None:
        policy = TB.load_policy()
        no_face = TB.lint(policy, SPEC_NO_FACE, None)
        hints = no_face.get("prediction_hints", [])
        self.assertTrue(any(h.get("level") == "yellow" for h in hints),
                        "缺预测节＝黄提示")
        self.assertFalse(any(h.get("id", "").startswith("prediction") for h in no_face["violations"]),
                         "预测面黄提示不得进 violations（红条计派工闸）")
        with_face = TB.lint(policy, SPEC_WITH_PRED, None)
        self.assertEqual(with_face.get("prediction_hints", []), [],
                         "有差异预测行＝无黄提示")


if __name__ == "__main__":
    unittest.main()
